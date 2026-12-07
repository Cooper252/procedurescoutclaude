"""Phase 2, step 2a: download each price file of one state, check what is inside, delete it.

No prices are loaded yet. For every price file assigned to one of our
facilities this module:

1. picks one file per facility (when a facility has several links, the one
   whose server reports the newest Last-Modified date, decided by Cooper on
   2026-11-06; the others are reported, not read);
2. streams it to a temporary file while computing its SHA-256 (a size limit
   stops runaway downloads);
3. works out the format from the bytes (JSON, CMS CSV tall or wide, ZIP) and
   reads it once, in bounded memory, to record the header exactly as
   published (hospital name, last_updated_on, version, attestation) and
   counts (charge items, payer names, code types, settings);
4. stores the result in src.transparency_file (object_store_key NULL: the file
   is not kept) and deletes the temporary file.

Dates are taken as published; a last_updated_on older than a year is flagged
because CMS requires an annual update. Nothing is rounded or converted;
numbers are read as Decimal and only counted.
"""

from __future__ import annotations

import contextlib
import csv
import gzip
import hashlib
import io
import json
import re
import shutil
import sys
import time
import zipfile
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import IO, Any, cast

import httpx
import ijson  # type: ignore[import-untyped]
from sqlalchemy import Connection, text

from procedurescout_core.enums import FileFormat, Severity

from .discovery import RATE_LIMIT_WAITS, RETRY_STATUSES
from .reference.common import LoadStats

# 32 GiB per file (D-069): Cooper raised it to 16 GiB on 2026-11-15 for
# Northwestern Memorial, then to 32 GiB on 2026-11-17 for Mayo Clinic Arizona
# ("I want every hospital"). Files are streamed to a temporary file, read piece
# by piece, then deleted; the runner has about 40 GB free after cleanup.
DEFAULT_MAX_BYTES = 32 * 1024 * 1024 * 1024
# one slow server can't use up a run; 60 minutes lets a 32 GiB file arrive at
# about 9 MB/s
DEFAULT_MAX_DOWNLOAD_SECONDS = 60 * 60
FAILURE_WAITS = (30, 60, 120, 300, 600)  # after 3, 4, 5... files fail in a row
MAX_FAILURES_IN_A_ROW = 8  # then the run stops cleanly and the next run carries on
CHUNK = 1024 * 1024
MAX_PAYER_NAMES = 2000
MAX_TEXT = 2000
STALE_DAYS = 365
csv.field_size_limit(16 * 1024 * 1024)


# ------------------------------------------------------------------ download
@dataclass(frozen=True, slots=True)
class Download:
    url: str
    path: Path | None = None
    sha256: str | None = None
    nbytes: int | None = None
    http_status: int | None = None
    final_url: str | None = None
    content_type: str | None = None
    last_modified: str | None = None
    error: str | None = None
    fetched_via: str = "github"  # or "home_runner": downloaded on Cooper's computer


Downloader = Callable[[str, Path], Download]


class _SavedDownload:
    """Where a download is written. A file that isn't a ZIP is saved
    gzip-compressed (fast setting): a price CSV shrinks about ten times, so a
    30 GB file fits on GitHub's runner beside the work database (Mayo Clinic
    Arizona, University of Kansas, 2026-11-18). `open_raw` reads it back."""

    def __init__(self, dest: Path) -> None:
        self._raw = dest.open("wb")
        self._gz: gzip.GzipFile | None = None
        self._first = True

    def write(self, chunk: bytes) -> None:
        if self._first:
            self._first = False
            if not chunk.startswith((b"PK", GZIP_MAGIC)):
                self._gz = gzip.GzipFile(fileobj=self._raw, mode="wb", compresslevel=1, mtime=0)
        (self._gz or self._raw).write(chunk)

    def close(self) -> None:
        if self._gz is not None:
            self._gz.close()
            self._gz = None
        self._raw.close()

    def __enter__(self) -> _SavedDownload:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


GZIP_MAGIC = b"\x1f\x8b"


def open_raw(path: Path) -> IO[bytes]:
    """A downloaded file's bytes as the hospital published them (a file saved
    gzip-compressed, or published that way, is read uncompressed)."""
    with path.open("rb") as f:
        magic = f.read(2)
    if magic == GZIP_MAGIC:
        return cast(IO[bytes], gzip.open(path, "rb"))
    return path.open("rb")


# Files that didn't finish in an earlier run (slow_tries, 0032) go first and
# may download for longer: the run's own deadline still applies (Community
# Hospital East, 2026-11-25: 7.8 GB, still downloading after 60 minutes)
SLOW_FILE_DOWNLOAD_SECONDS = 120 * 60
SLOW_URLS: set[str] = set()
SLOW_FIRST_TRIES = 2  # runs a slow file goes first before it moves to the end


def http_downloader(
    client: httpx.Client,
    max_bytes: int = DEFAULT_MAX_BYTES,
    sleep: Callable[[int], None] = time.sleep,
    max_seconds: int = DEFAULT_MAX_DOWNLOAD_SECONDS,
    must_end_by_ns: int | None = None,
) -> Downloader:
    """Plain GET, streamed to `dest`. One retry after a 429/502/503/504 or a
    dropped connection; any other refusal (403, 404, ...) is recorded as it is."""

    def once(url: str, dest: Path) -> Download:
        digest = hashlib.sha256()
        n = 0
        started = time.monotonic_ns()
        try:
            with client.stream("GET", url) as resp:
                base = {
                    "url": url,
                    "http_status": resp.status_code,
                    "final_url": str(resp.url),
                    "content_type": resp.headers.get("content-type"),
                    "last_modified": resp.headers.get("last-modified"),
                }
                if resp.status_code != 200:
                    return Download(**base, error="HTTP error")
                with _SavedDownload(dest) as out:
                    for chunk in resp.iter_bytes(CHUNK):
                        if must_end_by_ns is not None and time.monotonic_ns() > must_end_by_ns:
                            # the run's time is nearly up: the next run starts it early
                            out.close()
                            dest.unlink(missing_ok=True)
                            return Download(
                                **base, error="the run's time ran out; the next run tries again"
                            )
                        limit = SLOW_FILE_DOWNLOAD_SECONDS if url in SLOW_URLS else max_seconds
                        if time.monotonic_ns() - started > limit * 10**9:
                            # a slow server must not hold the whole run (2026-11-12)
                            out.close()
                            dest.unlink(missing_ok=True)
                            return Download(
                                **base,
                                error=f"took longer than {limit // 60} minutes; stopped",
                            )
                        n += len(chunk)
                        if n > max_bytes:
                            out.close()
                            dest.unlink(missing_ok=True)
                            return Download(
                                **base, error=f"larger than the {max_bytes} byte limit; stopped"
                            )
                        digest.update(chunk)
                        out.write(chunk)
        except httpx.HTTPError as exc:
            dest.unlink(missing_ok=True)
            return Download(url, error=f"{type(exc).__name__}: {exc}")
        return Download(**base, path=dest, sha256=digest.hexdigest(), nbytes=n)

    def download(url: str, dest: Path) -> Download:
        result = once(url, dest)
        dropped = result.http_status is None and result.error is not None
        if result.http_status in RETRY_STATUSES or dropped:
            sleep(RATE_LIMIT_WAITS[0])
            result = once(url, dest)
        return result

    return download


def load_home_price_files(base_dir: Path) -> dict[str, Download]:
    """Price files downloaded live on Cooper's computer earlier in the same run
    (scripts/fetch_prices_home.ps1), keyed by URL. Used only when GitHub's own
    download of that URL fails."""
    index = base_dir / "prices.json"
    if not index.is_file():
        return {}
    records = json.loads(index.read_text(encoding="utf-8-sig"))
    if isinstance(records, dict):  # PowerShell writes one object for one record
        records = [records]
    out: dict[str, Download] = {}
    for rec in records:
        url = str(rec.get("url") or "")
        if not url.startswith(("https://", "http://")):
            continue
        status = rec.get("http_status")
        http_status = int(status) if isinstance(status, int) else None
        final_url = str(rec["final_url"]) if rec.get("final_url") else None
        name = rec.get("file")
        path = base_dir / str(name) if name else None
        if rec.get("error") or path is None or path.parent != base_dir or not path.is_file():
            out[url] = Download(
                url,
                http_status=http_status,
                final_url=final_url,
                error=str(rec.get("error") or "file missing"),
                fetched_via="home_runner",
            )
            continue
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(CHUNK), b""):
                digest.update(chunk)
        out[url] = Download(
            url,
            path=path,
            sha256=digest.hexdigest(),
            nbytes=path.stat().st_size,
            http_status=http_status,
            final_url=final_url,
            fetched_via="home_runner",
        )
    return out


def with_home_fallback(primary: Downloader, home: dict[str, Download]) -> Downloader:
    """Try GitHub first; if that fails and Cooper's computer has the same URL,
    use that live download instead and say so in the error-free result."""

    def download(url: str, dest: Path) -> Download:
        result = primary(url, dest)
        if result.error is None:
            return result
        alt = home.get(url)
        if alt is None:
            return result
        if alt.error is not None:
            return Download(
                url,
                http_status=result.http_status,
                error=f"{result.error}; from Cooper's computer: {alt.error} "
                f"(status {alt.http_status})",
            )
        return alt

    return download


# ------------------------------------------------------------------ reading
@dataclass(slots=True)
class FileCheck:
    format: FileFormat = FileFormat.UNKNOWN
    header: dict[str, Any] = field(default_factory=dict)
    summary: dict[str, Any] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    # worth knowing, but not a reason to hold the file back (stored in the summary)
    notes: list[str] = field(default_factory=list)
    inner_name: str | None = None

    def get(self, *names: str) -> str | None:
        """First header value whose key matches one of `names` (case and
        surrounding spaces ignored)."""
        wanted = {n.casefold() for n in names}
        for key, value in self.header.items():
            if key.strip().casefold() in wanted and value not in (None, ""):
                return str(value)
        return None

    @property
    def version(self) -> str | None:
        return self.get("version")

    @property
    def last_updated_raw(self) -> str | None:
        return self.get("last_updated_on")

    @property
    def attester_name(self) -> str | None:
        return self.get("attester_name", "attestation.attester_name")

    @property
    def attestation_text(self) -> str | None:
        found = self.get("attestation.attestation", "affirmation.affirmation")
        if found:
            return found
        for key in self.header:
            if key.strip().casefold().startswith("to the best of its knowledge"):
                return key.strip()
        return None


def _clip(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_TEXT:
        return value[:MAX_TEXT] + "…"
    return value


def sniff(path: Path) -> str:
    """'json', 'zip', 'xlsx' or 'text', from the first bytes."""
    with open_raw(path) as f:
        head = f.read(4096)
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
        except zipfile.BadZipFile:
            return "text"
        return "xlsx" if any(n.startswith("xl/") for n in names) else "zip"
    stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped[:1] in (b"{", b"["):
        return "json"
    return "text"


class _Payers:
    def __init__(self) -> None:
        self.names: set[str] = set()
        self.capped = False

    def add(self, name: object) -> None:
        if not isinstance(name, str) or not name.strip():
            return
        if len(self.names) < MAX_PAYER_NAMES:
            self.names.add(name.strip())
        elif name.strip() not in self.names:
            self.capped = True

    def summary(self) -> dict[str, Any]:
        return {
            "payer_names_distinct": len(self.names),
            "payer_names_capped": self.capped,
            "payer_names": sorted(self.names)[:200],
        }


BIG_JSON_ARRAYS = frozenset({"standard_charge_information", "modifier_information"})
SCI = "standard_charge_information.item"
SC = SCI + ".standard_charges.item"
PI = SC + ".payers_information.item"


def read_json(stream: IO[bytes]) -> FileCheck:
    """CMS JSON (v2.x or v3.0), read as a stream of events."""
    from .price_parser import skip_bom

    stream = skip_bom(stream)
    check = FileCheck(format=FileFormat.JSON)
    items = charges = payer_rows = modifiers = gross = cash = 0
    code_types: Counter[str] = Counter()
    settings: Counter[str] = Counter()
    methodologies: Counter[str] = Counter()
    payers = _Payers()
    header = check.header
    try:
        for prefix, event, value in ijson.parse(stream, use_float=False):
            if event == "start_map":
                if prefix == SCI:
                    items += 1
                elif prefix == SC:
                    charges += 1
                elif prefix == PI:
                    payer_rows += 1
                elif prefix == "modifier_information.item":
                    modifiers += 1
                continue
            if event in ("start_array", "end_array", "end_map", "map_key"):
                continue
            # scalar events
            if prefix == SCI + ".code_information.item.type":
                code_types[str(value)] += 1
            elif prefix == PI + ".payer_name":
                payers.add(value)
            elif prefix == PI + ".methodology":
                methodologies[str(value)] += 1
            elif prefix == SC + ".setting":
                settings[str(value)] += 1
            elif prefix == SC + ".gross_charge":
                gross += 1
            elif prefix == SC + ".discounted_cash":
                cash += 1
            else:
                top = prefix.split(".", 1)[0]
                if top in BIG_JSON_ARRAYS or prefix.count(".") > 2:
                    continue
                key = prefix.replace(".item", "")
                val = _clip(str(value) if value is not None else None)
                if prefix.endswith(".item"):
                    existing = header.setdefault(key, [])
                    if isinstance(existing, list) and len(existing) < 50:
                        existing.append(val)
                else:
                    header[key] = val
    except ijson.JSONError as exc:
        check.problems.append(f"not valid JSON: {exc}")
    check.summary.update(
        {
            "charge_items": items,
            "standard_charges": charges,
            "payer_rows": payer_rows,
            "modifier_items": modifiers,
            "gross_charges": gross,
            "discounted_cash": cash,
            "code_types": dict(code_types.most_common(30)),
            "settings": dict(settings),
            "methodologies": dict(methodologies),
            **payers.summary(),
        }
    )
    return check


def _text_lines(stream: IO[bytes], errors: str = "replace") -> Iterator[str]:
    wrapper = io.TextIOWrapper(
        cast(io.BufferedReader, stream), encoding="utf-8-sig", errors=errors, newline=""
    )
    yield from wrapper


def _windows_text(cell: str) -> tuple[str, bool, bool]:
    """(text, was not UTF-8, still unreadable). Cells that aren't UTF-8 are
    read as Windows-1252, as the price reader does (price_parser._fix_cell);
    only bytes that are text in neither count as unreadable."""
    try:
        cell.encode("utf-8")
        return cell, False, False
    except UnicodeEncodeError:
        raw = cell.encode("utf-8", "surrogateescape")
        try:
            return raw.decode("cp1252"), True, False
        except UnicodeDecodeError:
            return raw.decode("cp1252", errors="replace"), True, True


def _head(stream: IO[bytes]) -> bytes:
    """The first bytes, read before parsing (the CSV reader closes the stream)."""
    try:
        if stream.seekable():
            head = stream.read(300)
            stream.seek(0)
            return head
        peek = getattr(stream, "peek", None)
        return bytes(peek(300)[:300]) if peek is not None else b""
    except (OSError, ValueError):
        return b""


def _starts_with(head: bytes) -> str:
    """The first characters of a file that isn't a price file (often a web page
    or a "file moved" notice), so the report says what was actually served."""
    shown = re.sub(r"\s+", " ", head.decode("utf-8", "replace"))
    shown = "".join(ch for ch in shown if ch.isprintable())[:160].strip()
    return f" (starts with: {shown!r})" if shown else " (empty file)"


def read_csv(stream: IO[bytes]) -> FileCheck:
    """CMS CSV template: row 1 header labels, row 2 their values, row 3 the
    column names, then one row per charge. Tall = one row per payer/plan
    (payer_name column); wide = payer and plan inside column names
    (standard_charge|payer|plan|...)."""
    check = FileCheck()
    head = _head(stream)
    reader = csv.reader(_text_lines(stream, errors="surrogateescape"))
    try:
        labels = next(reader)
        values = next(reader)
        columns = next(reader)
        labels, values, columns = (
            [_windows_text(c)[0] for c in r] for r in (labels, values, columns)
        )
    except StopIteration:
        check.problems.append(
            "fewer than three rows: not the CMS CSV template" + _starts_with(head)
        )
        return check
    except csv.Error as exc:
        check.problems.append(f"not readable as CSV: {exc}")
        return check
    for i, label in enumerate(labels):
        if label.strip():
            check.header[label.strip()] = _clip(values[i].strip() if i < len(values) else None)
    cols = [re.sub(r"\s*\|\s*", "|", c.strip()).casefold() for c in columns]
    payers = _Payers()
    wide_payer_cols = [
        c
        for c in columns
        if c.count("|") >= 3 and c.strip().casefold().startswith("standard_charge")
    ]
    if "payer_name" in cols:
        check.format = FileFormat.CSV_TALL
    elif wide_payer_cols:
        check.format = FileFormat.CSV_WIDE
        first_seen: dict[str, str] = {}
        for c in wide_payer_cols:
            label = c.split("|")[1].strip()
            first_seen.setdefault(" ".join(label.split()).casefold(), label)
        for label in first_seen.values():
            payers.add(label)
    else:
        check.problems.append(
            "column row has neither payer_name nor standard_charge|payer|... columns"
        )
    idx = {c: i for i, c in enumerate(cols)}
    payer_i = idx.get("payer_name")
    setting_i = idx.get("setting")
    gross_i = idx.get("standard_charge|gross")
    cash_i = idx.get("standard_charge|discounted_cash")
    type_is = [i for c, i in idx.items() if c.startswith("code|") and c.endswith("|type")]
    rows = ragged = wider = replaced = windows = gross = cash = 0
    code_types: Counter[str] = Counter()
    settings: Counter[str] = Counter()
    width = len(columns)
    try:
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            rows += 1
            if len(row) > width and any(c.strip() for c in row[width:]):
                wider += 1  # values past the last column: refused when loading
            elif len(row) != width:
                ragged += 1  # shorter, or longer only by empty cells: lines up
            # Windows-1252 text (a file saved by older Windows tools, e.g. a registered sign)
            # is read correctly; only bytes that are text in neither count
            fixed = [_windows_text(cell) for cell in row]
            if any(f[1] for f in fixed):
                row = [f[0] for f in fixed]
                if any(f[2] for f in fixed):
                    replaced += 1
                else:
                    windows += 1
            if payer_i is not None and payer_i < len(row):
                payers.add(row[payer_i])
            if setting_i is not None and setting_i < len(row) and row[setting_i]:
                settings[row[setting_i]] += 1
            if gross_i is not None and gross_i < len(row) and row[gross_i].strip():
                gross += 1
            if cash_i is not None and cash_i < len(row) and row[cash_i].strip():
                cash += 1
            for ti in type_is:
                if ti < len(row) and row[ti].strip():
                    code_types[row[ti].strip()] += 1
    except csv.Error as exc:
        check.problems.append(f"CSV error after {rows} rows: {exc}")
    if wider:
        # those rows are refused when loading; the file is held back for a
        # look only when they are more than 1 in 100
        wide_msg = (
            f"{wider} rows have values past the last column (split by an unquoted comma?); "
            "they are not loaded"
        )
        (check.notes if wider * 100 <= max(rows, 1) else check.problems).append(wide_msg)
    if ragged:
        check.notes.append(
            f"{ragged} rows are shorter than the header or longer only by empty cells "
            "(read normally)"
        )
    if windows:
        check.notes.append(
            f"{windows} rows are in Windows-1252 text rather than UTF-8 (read correctly)"
        )
    if replaced:
        # a few stray characters (usually in descriptions) don't make the prices
        # wrong; only hold the file when more than 1% of rows have them
        message = (
            f"{replaced} rows contain bytes that are not text (neither UTF-8 nor Windows-1252)"
        )
        (check.notes if replaced * 100 <= max(rows, 1) else check.problems).append(message)
    check.summary.update(
        {
            "rows": rows,
            "columns": width,
            "gross_charges": gross,
            "discounted_cash": cash,
            "code_types": dict(code_types.most_common(30)),
            "settings": dict(settings),
            **payers.summary(),
        }
    )
    return check


def read_file(path: Path) -> FileCheck:
    kind = sniff(path)
    if kind == "json":
        with open_raw(path) as f:
            return read_json(f)
    if kind == "text":
        with open_raw(path) as f:
            return read_csv(f)
    if kind == "xlsx":
        return FileCheck(problems=["Excel workbook: not a CMS machine-readable format"])
    with zipfile.ZipFile(path) as z:
        members = [
            m
            for m in z.infolist()
            if not m.is_dir() and m.filename.lower().endswith((".json", ".csv"))
        ]
        if not members:
            names = ", ".join(z.namelist()[:10])
            return FileCheck(format=FileFormat.ZIP, problems=[f"ZIP has no JSON/CSV: {names}"])
        member = max(members, key=lambda m: m.file_size)
        with z.open(member) as inner:
            check = (
                read_json(inner) if member.filename.lower().endswith(".json") else read_csv(inner)
            )
        check.inner_name = member.filename
        if len(members) > 1:
            check.problems.append(
                f"ZIP has {len(members)} JSON/CSV files; read the largest ({member.filename})"
            )
        check.summary["zip_member"] = member.filename
        return check


@contextmanager
def open_payload(path: Path, check: FileCheck) -> Iterator[IO[bytes]]:
    """The bytes the check read: the file itself, or the ZIP member it chose."""
    if check.inner_name is None:
        with open_raw(path) as f:
            yield f
        return
    with zipfile.ZipFile(path) as z, z.open(check.inner_name) as inner:
        yield inner


LOADABLE = frozenset({FileFormat.JSON, FileFormat.CSV_TALL, FileFormat.CSV_WIDE})
DEFAULT_MIN_FREE_BYTES = 4 * 1024 * 1024 * 1024


def parse_published_date(raw: str | None) -> date | None:
    if not raw:
        return None
    value = raw.strip()
    # two-digit years too: "06-30-26" (AHMC Anaheim, California, 2026-11-18)
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d", "%m-%d-%Y", "%m-%d-%y", "%m/%d/%y"):
        try:
            return datetime.strptime(value, fmt).date()  # noqa: DTZ007 (a calendar date)
        except ValueError:
            continue
    return None


def _server_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ the run
@dataclass(frozen=True, slots=True)
class Candidate:
    source_id: str
    url: str
    facility_id: str
    ccn: str | None  # providers outside the CMS lists may have none
    name: str
    reported_bytes: int | None
    last_modified: str | None


def candidates(conn: Connection, state_code: str) -> list[Candidate]:
    rows = conn.execute(
        text(
            """
            SELECT s.id, s.url, f.id, f.ccn, f.name, p.content_length, p.last_modified
            FROM src.transparency_source s
            JOIN ref.facility f ON f.id = s.facility_id
            LEFT JOIN LATERAL (
                SELECT content_length, last_modified FROM src.source_probe
                WHERE source_id = s.id ORDER BY probed_at DESC, id DESC LIMIT 1
            ) p ON true
            WHERE s.active AND f.state_code = :s
            ORDER BY f.ccn, s.url
            """
        ),
        {"s": state_code},
    ).all()
    return [Candidate(str(r[0]), r[1], str(r[2]), r[3], r[4], r[5], r[6]) for r in rows]


def _mark_slow(conn: Connection, source_id: str) -> None:
    """A file that couldn't finish in a run: the next run starts with it (0032)."""
    conn.execute(
        text(
            "UPDATE src.transparency_source SET slow_until = now(), "
            "slow_tries = slow_tries + 1 WHERE id = CAST(:s AS uuid)"
        ),
        {"s": source_id},
    )


def _clear_slow(conn: Connection, source_id: str) -> None:
    conn.execute(
        text(
            "UPDATE src.transparency_source SET slow_until = NULL, slow_tries = 0 "
            "WHERE id = CAST(:s AS uuid) AND slow_tries > 0"
        ),
        {"s": source_id},
    )


def choose_per_facility(
    cands: list[Candidate],
) -> tuple[list[Candidate], list[tuple[Candidate, Candidate]]]:
    """One file per facility: the newest server Last-Modified wins. If any of a
    facility's links has no usable date, all its links are kept (no guessing).
    Returns (chosen, [(skipped, winner)])."""
    by_fac: dict[str, list[Candidate]] = {}
    for c in cands:
        by_fac.setdefault(c.facility_id, []).append(c)
    chosen: list[Candidate] = []
    skipped: list[tuple[Candidate, Candidate]] = []
    for group in by_fac.values():
        dated: list[tuple[datetime, Candidate]] = []
        for c in group:
            when = _server_date(c.last_modified)
            if when is not None:
                dated.append((when, c))
        if len(group) == 1 or len(dated) < len(group):
            chosen.extend(group)
            continue
        winner = max(dated, key=lambda dc: dc[0])[1]
        chosen.append(winner)
        skipped.extend((c, winner) for c in group if c is not winner)
    # small files first, unknown sizes last, so one slow giant cannot starve the rest
    chosen.sort(key=lambda c: (c.reported_bytes is None, c.reported_bytes or 0, c.ccn or ""))
    return chosen, skipped


BIG_FILE_WINDOW_MINUTES = 90


class _NoTimeLeftError(Exception):
    """This run has no time left for the next file (sizes only grow from here)."""


def minutes_needed(reported_bytes: int) -> int:
    """A guess of how long one file takes to download and read: about 250 MB a
    minute, plus 10 minutes (Mayo Clinic Florida: 39 minutes of reading)."""
    return 10 + reported_bytes // (250 * 10**6)


# A file that would need longer than this can't finish within one run (the
# price step has 180 minutes, the steps before it use some): it is reported, not
# started, so it can't stop every later run of the state (University of Utah's
# 33.7 GB file, Utah passes 2-4, 2026-11-22). Reading such files while they
# download is planned.
MAX_FILE_MINUTES = 110


def check_price_files(
    conn: Connection,
    state_code: str,
    downloader: Downloader,
    workdir: Path,
    today: date | None = None,
    load: bool = False,
    min_free_bytes: int = DEFAULT_MIN_FREE_BYTES,
    skip_unchanged: bool = True,
    after_load: Callable[[Connection, str], None] | None = None,
    max_files: int | None = None,
    stop_at_ns: int | None = None,
    rows_conn: Connection | None = None,
    sleep: Callable[[int], None] = time.sleep,
    commit: Callable[[], None] | None = None,
    must_end_by_ns: int | None = None,
    space_check: Callable[[], str | None] | None = None,
) -> LoadStats:
    """Download, check and delete each file; with `load`, also read its prices
    into a staged dataset (price_load) before deleting it.

    National refreshes (D-048): a file whose server date and size match the
    last file we read from that link, for a facility whose prices are already
    published, is not downloaded again; a downloaded file whose SHA-256 equals
    the last one read is not loaded again.

    `after_load(conn, facility_id)` runs after each file's prices are staged:
    the production run publishes and removes the staged rows right away, so
    the database never holds a whole state's prices at once (D-054).

    `max_files` stops after that many downloads (the all-states test run);
    `stop_at_ns` (a time.monotonic_ns() value) stops cleanly before a time limit such
    as GitHub's 6 hours, so finished files stay saved and the next run carries
    on from there (published, unchanged files are skipped)."""
    stats = LoadStats()
    today = today or datetime.now().astimezone().date()
    chosen, skipped = choose_per_facility(candidates(conn, state_code))
    for old, winner in skipped:
        stats.count("older_duplicate_skipped")
        stats.reject(
            f"ccn:{old.ccn}",
            "older_link_skipped",
            f"{old.url} (server date {old.last_modified}) skipped; using {winner.url} "
            f"(server date {winner.last_modified})",
            Severity.INFO,
        )
    workdir.mkdir(parents=True, exist_ok=True)
    totals = {"bytes": 0, "downloads": 0}

    def one(c: Candidate) -> None:
        who = f"ccn:{c.ccn}"
        last = (
            conn.execute(
                text(
                    """
                    SELECT t.server_last_modified, t.bytes, t.sha256,
                           EXISTS (SELECT 1 FROM price.published_file p
                                   WHERE p.facility_id = CAST(:f AS uuid))
                    FROM src.transparency_file t WHERE t.source_id = CAST(:s AS uuid)
                    ORDER BY t.downloaded_at DESC LIMIT 1
                    """
                ),
                {"s": c.source_id, "f": c.facility_id},
            ).first()
            if skip_unchanged
            else None
        )
        if (
            last is not None
            and last[3]
            and c.last_modified
            and c.reported_bytes is not None
            and last[0] == c.last_modified
            and last[1] == c.reported_bytes
        ):
            stats.count("unchanged_skipped")
            return
        if c.reported_bytes is not None and minutes_needed(c.reported_bytes) > MAX_FILE_MINUTES:
            stats.count("too_big_for_one_run")
            stats.reject(
                who,
                "download_failed",
                f"{c.name} | {c.url} | about {c.reported_bytes // 10**9} GB: too big to read "
                "within one run; not started",
            )
            return
        left_ns = None if must_end_by_ns is None else must_end_by_ns - time.monotonic_ns()
        if (
            left_ns is not None
            and c.reported_bytes is not None
            and left_ns < minutes_needed(c.reported_bytes) * 60 * 10**9
            # a file too big for any run's window is still tried when a run
            # reaches it with plenty of time left
            and left_ns < BIG_FILE_WINDOW_MINUTES * 60 * 10**9
        ):
            # a big file left for the next run, where it starts early (Florida pass
            # 1, 2026-11-18: Mayo Clinic's 43.5 million prices took 39 minutes to
            # read, started late, and the step ran past its limit). Files are in
            # size order, so the rest are as big or bigger.
            stats.count("stopped_for_time")
            stats.summary["stopped_early"] = (
                f"{c.name}'s file ({c.reported_bytes // 10**6} MB) left for the next run"
            )
            raise _NoTimeLeftError
        if commit is not None:
            # don't leave a transaction open on the live database while a
            # big file downloads (up to 40 minutes)
            commit()
        dest = workdir / f"price-file-{c.ccn}-{c.source_id[:8]}"
        totals["downloads"] += 1
        started = time.monotonic()
        d = downloader(c.url, dest)
        from .home_downloads import looks_blocked, mark_blocked

        if d.fetched_via == "home_runner" or (d.error is not None and looks_blocked(d)):
            # refused to GitHub's computers: Cooper's computer downloads it (0033)
            mark_blocked(conn, c.source_id)
        try:
            if d.error is not None or d.path is None or d.sha256 is None or d.nbytes is None:
                if d.error is not None and d.error.startswith("took longer than"):
                    _mark_slow(conn, c.source_id)
                stats.count("download_failed")
                stats.reject(
                    who,
                    "download_failed",
                    f"{c.name} | {c.url} | {d.error} (status {d.http_status})",
                    Severity.WARNING,
                )
                return
            try:
                check = read_file(d.path)
            except (OSError, zipfile.BadZipFile, UnicodeError, ValueError) as exc:
                check = FileCheck(problems=[f"could not read: {type(exc).__name__}: {exc}"])
            seconds = round(time.monotonic() - started)
            totals["bytes"] += d.nbytes
            file_id = _record(conn, c, d, check, today, stats, seconds)
            if load and last is not None and last[3] and last[2] == d.sha256:
                stats.count("same_content_not_reloaded")
                return
            if load:
                if rows_conn is not None:
                    # the work database holds one file at a time: start empty
                    # so its disk never fills with leftovers (2026-11-12)
                    rows_conn.execute(text("TRUNCATE price.price"))
                    rows_conn.commit()
                _load(
                    conn,
                    c,
                    d.path,
                    check,
                    file_id,
                    state_code,
                    stats,
                    min_free_bytes,
                    workdir,
                    rows_conn,
                )
                if after_load is not None:
                    after_load(conn, c.facility_id)
        finally:
            dest.unlink(missing_ok=True)
            if d.path is not None:
                d.path.unlink(missing_ok=True)

    # Files cut off at the time limit before (Indiana, 2026-11-24: Community
    # Hospital East's 7.8 GB file, behind 59 others, never had time). Cooper:
    # "I want every hospital price listed", so none is skipped: a file cut off
    # once goes first and gets the whole run; one cut off again even then goes
    # last, where it can't stop the rest of its state.
    tries = {
        str(r[0]): int(r[1])
        for r in conn.execute(
            text(
                "SELECT id, slow_tries FROM src.transparency_source "
                "WHERE slow_tries > 0 AND id = ANY(CAST(:ids AS uuid[]))"
            ),
            {"ids": [c.source_id for c in chosen]},
        ).all()
    }
    SLOW_URLS.clear()
    SLOW_URLS.update(c.url for c in chosen if c.source_id in tries)
    chosen = (
        [c for c in chosen if 1 <= tries.get(c.source_id, 0) <= SLOW_FIRST_TRIES]
        + [c for c in chosen if c.source_id not in tries]
        + [c for c in chosen if tries.get(c.source_id, 0) > SLOW_FIRST_TRIES]
    )
    failures_in_a_row = 0
    for c in chosen:
        if stop_at_ns is not None and time.monotonic_ns() >= stop_at_ns:
            stats.count("stopped_for_time")
            stats.summary["stopped_early"] = "time limit reached; run again to continue"
            break
        if max_files is not None and totals["downloads"] >= max_files:
            stats.summary["stopped_early"] = f"file limit {max_files} reached"
            break
        # the live database's disk (2026-12-01: it filled during Alabama and the
        # site went down): no new file once it is nearly full (db_space)
        full = space_check() if space_check is not None else None
        if full is not None:
            stats.count("stopped_database_full")
            stats.summary["stopped_early"] = full
            print(full, file=sys.stderr, flush=True)
            break
        stats.rows_in += 1
        # progress in the run's log, so a long file can be seen (2026-11-23:
        # Indiana pass 2 ran past the step's limit with nothing in the log)
        print(
            f"price file {stats.rows_in}/{len(chosen)}: {c.name} "
            f"({'?' if c.reported_bytes is None else c.reported_bytes // 10**6} MB)",
            file=sys.stderr,
            flush=True,
        )
        # The live run saves after every hospital (`commit`); without it (tests,
        # one-off runs inside a bigger transaction) each file gets a savepoint.
        savepoint = conn.begin_nested() if commit is None else None
        try:
            one(c)
            if c.source_id in tries:
                _clear_slow(conn, c.source_id)
            if savepoint is not None:
                savepoint.commit()
            elif commit is not None:
                commit()
            failures_in_a_row = 0
        except _NoTimeLeftError:
            if savepoint is not None:
                savepoint.commit()
            stats.rows_in -= 1
            break
        except KeyboardInterrupt:
            # the step's hard time limit is near (cli's watchdog): stop this file,
            # keep everything saved so far and write the report, instead of
            # GitHub killing the step with no report (Indiana pass 2, 2026-11-23)
            if savepoint is not None:
                with contextlib.suppress(Exception):
                    savepoint.rollback()
            else:
                with contextlib.suppress(Exception):
                    conn.rollback()
            if rows_conn is not None:
                with contextlib.suppress(Exception):
                    rows_conn.rollback()
            with contextlib.suppress(Exception):
                _mark_slow(conn, c.source_id)
                if commit is not None:
                    commit()
            stats.count("cut_off_at_time_limit")
            stats.reject(
                f"ccn:{c.ccn}",
                "file_failed",
                f"{c.name} | {c.url} | still being read at the step's time limit; "
                "left for the next run",
                Severity.WARNING,
            )
            pos = chosen.index(c)
            others_left = [
                x for x in chosen[pos + 1 :] if tries.get(x.source_id, 0) <= SLOW_FIRST_TRIES
            ]
            if tries.get(c.source_id, 0) >= SLOW_FIRST_TRIES:
                # cut off even when started first: it goes last from now on and
                # needs downloading from Cooper's computer
                stats.count("too_slow_for_a_run")
                stats.reject(
                    f"ccn:{c.ccn}",
                    "download_failed",
                    f"{c.name} | {c.url} | too slow to finish within one run even when "
                    "started first; needs a download from Cooper's computer",
                    Severity.WARNING,
                )
                if others_left:  # the rest of the state still gets its run
                    stats.summary["stopped_early"] = (
                        f"{c.name}'s file is too slow for a run; the rest of the state next"
                    )
            else:
                stats.summary["stopped_early"] = (
                    f"{c.name}'s file was still being read at the time limit; the next run "
                    "starts with it"
                )
            break
        except Exception as exc:
            # One file's trouble (a dropped database connection, storage or a
            # file nobody expected) never stops the state (2026-11-12). Both
            # connections are reset; a dropped one reconnects on next use.
            failures_in_a_row += 1
            if savepoint is not None:
                with contextlib.suppress(Exception):
                    savepoint.rollback()
            else:
                with contextlib.suppress(Exception):  # broken: next use reconnects
                    conn.rollback()
            if rows_conn is not None:
                with contextlib.suppress(Exception):
                    rows_conn.rollback()
            stats.count("file_failed")
            stats.reject(
                f"ccn:{c.ccn}",
                "file_failed",
                f"{c.name} | {c.url} | {type(exc).__name__}: {exc}"[:2000],
                Severity.WARNING,
            )
            if failures_in_a_row >= MAX_FAILURES_IN_A_ROW:
                stats.summary["stopped_early"] = (
                    f"{failures_in_a_row} files failed in a row (database or storage "
                    "unreachable?); run again to continue"
                )
                break
            if failures_in_a_row >= 3:
                wait = FAILURE_WAITS[min(failures_in_a_row - 3, len(FAILURE_WAITS) - 1)]
                stats.count("waited_after_failures")
                sleep(wait)
    total = totals["bytes"]
    stats.summary["bytes_downloaded"] = total
    stats.summary["files_chosen"] = len(chosen)
    if load:
        # every state's partition (Nevada has its own; other states use the default)
        size_sql = text(
            "SELECT coalesce(sum(pg_total_relation_size(relid)), 0), "
            "coalesce(sum(pg_relation_size(relid)), 0), pg_database_size(current_database()) "
            "FROM pg_partition_tree('price.price') WHERE isleaf"
        )
        try:
            sizes = conn.execute(size_sql).one()
        except Exception:
            # a connection broken by a cut-off file: reset it and ask again
            conn.rollback()
            sizes = conn.execute(size_sql).one()
        stats.summary["price_total_bytes"] = int(sizes[0])
        stats.summary["price_table_bytes"] = int(sizes[1])
        stats.summary["database_bytes"] = int(sizes[2])
    return stats


def _load(
    conn: Connection,
    c: Candidate,
    path: Path,
    check: FileCheck,
    file_id: str,
    state_code: str,
    stats: LoadStats,
    min_free_bytes: int,
    workdir: Path,
    rows_conn: Connection | None = None,
) -> None:
    from . import price_load, price_parser

    who = f"ccn:{c.ccn}"
    if check.format not in LOADABLE:
        stats.count("load_skipped_format")
        return
    free = shutil.disk_usage(workdir).free
    # the staged rows take several times the file's size (2026-11-12)
    need = max(min_free_bytes, 3 * path.stat().st_size)
    if free < need:
        stats.count("load_skipped_low_disk")
        stats.reject(
            who,
            "load_skipped_low_disk",
            f"{c.name} | only {free} bytes free; prices not loaded",
            Severity.WARNING,
        )
        return
    started = time.monotonic()
    savepoint = conn.begin_nested()
    rows_savepoint = rows_conn.begin_nested() if rows_conn is not None else None
    try:
        with open_payload(path, check) as payload:
            result = price_load.load_prices(
                conn,
                file_id=file_id,
                facility_id=c.facility_id,
                state_code=state_code,
                records=price_parser.parse(payload, check.format),
                rows_conn=rows_conn,
            )
    except Exception as exc:  # one bad file must not stop the others
        if rows_savepoint is not None:
            rows_savepoint.rollback()
        savepoint.rollback()
        stats.count("load_failed")
        stats.reject(
            who, "load_failed", f"{c.name} | {type(exc).__name__}: {exc}"[:2000], Severity.WARNING
        )
        return
    if rows_savepoint is not None:
        rows_savepoint.commit()
    savepoint.commit()
    summary = result.summary()
    summary["seconds"] = round(time.monotonic() - started)
    conn.execute(
        text(
            "UPDATE src.transparency_file SET read_summary = read_summary || "
            "jsonb_build_object('load', CAST(:s AS jsonb)) WHERE id = :f"
        ),
        {"s": json.dumps(summary), "f": file_id},
    )
    stats.count("files_loaded")
    stats.count("price_rows_loaded", result.rows_loaded)
    stats.count("price_rows_rejected", result.rows_rejected)
    stats.reject(
        who,
        "prices_loaded",
        f"{c.name} | {result.rows_loaded} prices staged | {result.rows_rejected} refused "
        f"{dict(result.rejects_by_rule)} | {summary['seconds']}s",
        Severity.INFO,
    )
    for ex in result.examples:
        stats.reject(
            who, f"price_{ex.rule}", f"{ex.raw_row_ref}: {ex.message}"[:500], Severity.INFO
        )


def _record(
    conn: Connection,
    c: Candidate,
    d: Download,
    check: FileCheck,
    today: date,
    stats: LoadStats,
    seconds: int,
) -> str:
    who = f"ccn:{c.ccn}"
    problems = list(check.problems)
    version = check.version
    if version is not None:
        # "V3.0.0" (Karmanos Cancer Center, Michigan pass 1) is version 3.0.0
        version = re.sub(r"^\s*v\s*", "", version, flags=re.IGNORECASE)
        # "2" (Hamilton Center, Indiana) is version 2: the major number alone
        if re.fullmatch(r"\s*\d+\s*", version):
            version = version.strip() + ".0"
    if version is None:
        problems.append("no version in the header")
    elif version.strip().startswith(("4.", "5.")) and check.format in LOADABLE:
        # newer than the templates we know; every price is still read by its
        # field name and the 1%-refused rule still applies (all-states test)
        check.notes.append(f"version {version!r} is newer than the CMS templates we know")
    elif re.fullmatch(r"\s*20\d\d(\.\d+)*\s*", version) and check.format in LOADABLE:
        # the hospital's own release number, not the template's ("2026.1.0",
        # Riverside University Health System, California): the columns are the
        # CMS template's, every price is read by its field name and the usual
        # checks still apply
        check.notes.append(f"version {version!r} is the hospital's own release number")
    elif not version.strip().startswith(("2.", "3.")):
        problems.append(f"version {version!r} is not a CMS 2.x/3.x template")
    raw_date = check.last_updated_raw
    published = parse_published_date(raw_date)
    if raw_date is None:
        problems.append("no last_updated_on in the header")
    elif published is None:
        problems.append(f"last_updated_on {raw_date!r} is not a date")
    elif (today - published).days > STALE_DAYS:
        problems.append(f"last_updated_on {published} is more than a year old")
    summary = dict(check.summary)
    summary["seconds"] = seconds
    summary["problems"] = problems
    if check.notes:
        summary["notes"] = list(check.notes)
    file_id = conn.execute(
        text(
            """
            INSERT INTO src.transparency_file
                (source_id, sha256, bytes, http_status, reported_last_updated, schema_version,
                 format, object_store_key, attester_name, attestation_text, final_url,
                 content_type, server_last_modified, last_updated_raw, header, read_summary,
                 read_error, fetched_via)
            VALUES (:s, :sha, :b, :st, :rlu, :v, CAST(:fmt AS src.file_format), NULL, :an,
                    :at, :fu, :ct, :lm, :lur, CAST(:h AS jsonb), CAST(:rs AS jsonb), :err, :via)
            ON CONFLICT (source_id, sha256) DO UPDATE SET downloaded_at = now(),
                read_summary = EXCLUDED.read_summary, read_error = EXCLUDED.read_error
            RETURNING id
            """
        ),
        {
            "s": c.source_id,
            "sha": d.sha256,
            "b": d.nbytes,
            "st": d.http_status,
            "rlu": published,
            "v": version,
            "fmt": check.format.value,
            "an": check.attester_name,
            "at": check.attestation_text,
            "fu": d.final_url,
            "ct": d.content_type,
            "lm": d.last_modified,
            "lur": raw_date,
            "h": json.dumps(check.header, default=str),
            "rs": json.dumps(summary, default=str),
            "err": "; ".join(problems) or None,
            "via": d.fetched_via,
        },
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO src.file_facility (file_id, facility_id) VALUES (:f, :fac) "
            "ON CONFLICT DO NOTHING"
        ),
        {"f": file_id, "fac": c.facility_id},
    )
    stats.rows_loaded += 1
    stats.count(f"format_{check.format.value}")
    size = summary.get("rows", summary.get("charge_items"))
    line = (
        f"{c.name} | {check.format.value} | version {version} | last_updated_on {raw_date} | "
        f"{d.nbytes} bytes | {size} rows/items | "
        f"{summary.get('payer_names_distinct')} payer names | {seconds}s"
    )
    if d.fetched_via == "home_runner":
        line += " | downloaded on Cooper's computer"
    stats.reject(who, "file_read", line, Severity.INFO)
    if problems:
        stats.count("files_with_problems")
    for p in problems:
        stats.reject(who, "file_problem", f"{c.name} | {p}", Severity.WARNING)
    for n in check.notes:
        stats.reject(who, "file_note", f"{c.name} | {n}", Severity.INFO)
    return str(file_id)
