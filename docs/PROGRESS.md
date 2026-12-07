# Progress

Status levels: Implemented → Tested → Deployed → Verified in production. Only evidence counts.

## 2026-12-07 — The live database filled up and the site went down; loads now stop before that

Render emailed Cooper that the database was out of space and the site was down. What happened (from GitHub's run logs): "Load every state" #139 (Indiana, last pass, 2026-11-26) ended with the database at 17.1 GB of 20 (`"database_bytes": 17136237591`). The monthly refresh started on 2026-12-01 (#140, Alabama) and its price step ended at 19.9 GB (`"database_bytes": 19911506967`); the code index step then lost the database (`SSL connection has been closed unexpectedly`) and Render suspended it. #141 and #142 failed the same way.

Where the space went, as far as the logs show: #139's cleanup listed the largest tables as `price.file_code_summary` 6,322 MB, `ref.code_index` 1,008, `ref.facility` 908, `ref.code` 691, `ref.code_index_next` 667, `ref.facility_npi` 253, `ref.facility_provider_type` 250, `price.file_payer_summary` 45: about 10.1 GB of the 17.1. That list only looked at four schemas, so about 7 GB was not explained; the new report shows every schema, old row copies (dead rows) per table, and space no table owns (files a crash on a full disk can leave behind). Not yet measured: the database was suspended, and Render's own Table Sizes panel showed "No tables yet" after it was resumed.

With Cooper's OK the database disk was raised from 20 to 30 GB on Render (12/7 1:33 PM PST; $19 compute + $9 storage) and the database resumed. Checked afterwards from the browser: `/api/v1/meta/version` answers, and a cash search for a brain MRI near 85004 returned 22 places (the first answer took 12.7 s while the database warmed up).

Changes (D-074):
- `db_space.py`: `space_report` (every schema, largest tables with index size and live/dead rows, space no table owns), `too_full` (85% of `DB_DISK_LIMIT_GB`, default 30), `vacuum` (plain VACUUM, 4 minutes per table at most).
- Price files: no new file once the database is nearly full; the state is left unfinished (`check_price_files(space_check=...)`).
- Code index: skipped when nearly full; afterwards a plain VACUUM of its three tables.
- `prune-published` prints the space report; new `space-check` prints it and fails when nearly full.
- `.github/workflows/load-all-states.yml` (protected: a copy for Cooper in `Claude outputs`): the first step also runs `space-check`, so the chain stops instead of filling the disk.

Tests: `test_space_report_shows_where_the_disk_goes`, `test_limits_come_from_settings`, `test_too_full_only_past_the_line`, `test_a_full_database_stops_new_price_files`, `test_room_left_reads_every_file`, `test_vacuum_frees_old_rows_without_full_locks`.

`pytest tests/test_db_space.py`: `6 passed in 0.93s`. With the price-file, code-index, home-download, publish, discovery, migration and no-float suites: `93 passed in 3.61s`. ruff and mypy (strict, `packages`): `All checks passed!`, `Success: no issues found in 64 source files`. The full `make check` was not run this time (this session's copy of the website's API code is older than the repository's).

GitHub's CI on the push: `1 failed, 467 passed` — `test_room_left_reads_every_file` assumed only its own two hospitals were in the test database; CI's has another test's hospital too (3 downloads). The test now checks that both of its files were read and that nothing stopped for a full database. `pytest tests/test_db_space.py tests/test_price_files.py`: `41 passed in 2.28s`.

## 2026-11-23 — Search engines were using every database connection

Cooper: no suggestions when typing "MRI", and the free-care check said "Something went wrong". Render's API log: `QueuePool limit of size 10 overflow 15 reached`, with almost every request a city page (`/v1/places/city/wi/kohler`, `/pa/great-bend`, ...) rendered for search-engine crawlers; each one grouped every facility in its state (offices included). From the browser, `/v1/places/zip/89123` and `/v1/services/suggest?q=mri` did not answer within 20 seconds.

Fix: requests from the website's own server (pages rendered for crawlers and visitors; no public address) now share 4 slots, waiting up to 20 seconds and then answering 503 so the page keeps its cached copy; people's own requests (search box, ZIP, free-care check) never wait for them (`ratelimit.PAGE_RENDER_SLOTS`). Each state's city list is kept for an hour instead of being rebuilt for every page (`places.cities`). Test: `test_pages_rendered_by_the_website_share_a_few_slots`.

`make check`: `452 passed, 1 skipped`.

## 2026-11-26 — Cooper's approvals: database housekeeping, downloads on Cooper's computer, bigger database if needed

Approved by Cooper today: (1) the database cleanup, (2) using his computer for hospitals that refuse GitHub, with a check that it has the disk space, (3) Render's 1c-2g database ($40/month instead of $19) if searches are still slow after the speed fixes.

- **Housekeeping (D-073):** `cleanup.clean_up`, run by `prune-published` at the end of every load (3 minutes at most; code index now 9). Test: `test_cleanup_removes_replaced_files_bookkeeping_only_when_safe`.
- **Downloads on Cooper's computer (D-072):** links refused to GitHub are marked (migration `0033_blocked_sources.py`); `home_downloads.run_home_downloads` (CLI `home-downloads`) runs on his computer from `.github/workflows/home-downloads.yml` (a protected workflow file: Cooper copies it in) and never keeps a file there or lets the disk go under 10 GB free; the load uses the copies (`home_downloads.with_home_copies`). Tests: `test_what_counts_as_refused_to_github`, `test_refused_links_are_downloaded_at_home_and_used_by_the_load`, `test_no_download_without_room_on_the_computer`.
- Links refused to GitHub in the last 60 days' reports, in every state, are marked when the computer's job starts (`home_downloads.mark_from_recent_reports`, test `test_links_refused_in_recent_reports_are_marked_in_every_state`), so it doesn't wait for each state's next run. The job's first run stalled in `actions/setup-python` (its installer); `home-downloads.yml` now unzips a portable Python (NuGet `python` 3.12.10) into the runner folder instead. The job prints each file as it starts. First real runs (read from the runner's own log files on Cooper's computer, since GitHub never received them): run #4 downloaded for 12 hours, then the computer lost its internet connection ("failed to resolve host") and the database connection it had held open the whole time was gone, so the run's report was lost; the files it had already put in the bucket are kept (the next run found 28 of them and skipped them as fresh). Run #7: "links refused to GitHub: 207" (the recent reports in every state). Now the job uses the database only for a moment before and after the downloads (`home_downloads.download_list`, `cli.cmd_home_downloads`), downloads for at most 3 hours per run plus 2 hours for its last file, inside the job's 330-minute limit.

`make check`: `461 passed, 1 skipped`.

## 2026-11-26 — Indiana: every file tried; the 7.8 GB file gets a longer download; a broken file keeps its good rows

Indiana pass 1 (with website search, after the "never skip" change) tried all 92 files in one run and finished (8 loaded, 57 unchanged, 16 same content). Three files still have no prices:
- Community Hospital East (7.8 GB): its download passed the 60-minute limit (`took longer than 60 minutes`). Files that didn't finish before now go first and may download for up to 120 minutes (the run's own deadline still applies) for two runs, then move to the end of the line (`price_files.SLOW_FILE_DOWNLOAD_SECONDS`, `SLOW_FIRST_TRIES`).
- Community Surgery Center South: an unclosed quote after 2,180,109 good rows ("field larger than field limit") threw the whole file out. The rows before the break are now read and the break is reported as one refused line, "the file can't be read past this line" (`price_parser._csv_rows`, `parse_csv`). Test: `test_a_broken_csv_keeps_the_rows_before_the_break`.
- OrthoIndy Hospital: answers 403 to GitHub's computers (for the download from Cooper's computer).

Test updated: `test_a_file_cut_off_at_the_limit_goes_first_next_time_and_is_never_skipped` (two first-in-line tries, then last; the count starts over once the file is read).

`make check`: `456 passed, 1 skipped`.

## 2026-11-25 — Reruns read (VA, NC, UT, PA, TX x2, IN x4); a file too slow for any run now waits two weeks

- Virginia: 19 files loaded (3.2 million prices), including the 5 Sentara hospitals from their new links (D-063); the old Sentara links still answer 404 and are reported.
- North Carolina 8 loaded (30.1 million), Utah 2, Pennsylvania 4 (Penn Highlands and St. Luke's as before), Texas pass 1 15 (69.2 million) and pass 2 61 (51.3 million): Texas is finished.
- Indiana pass 1: 4 more loaded. Passes 2, 3 and 4 each spent the whole run on Community Hospital East's file (its server sends it very slowly) until the watchdog cut it off; the watchdog worked (reports written: "COMMUNITY HOSPITAL EAST's file was still being read at the time limit; left for the next run"), but the chain kept running Indiana again for the same file.

Fix (revised the same day, Cooper: "Why are we skipping anything? I want every hospital price listed."): nothing is skipped. Community Hospital East's file is 7.8 GB and was 60th of 92 in line, so it only ever started late. A file cut off at the time limit (or whose download runs past an hour) now goes first in the next run, with the whole run to itself; only if it is cut off even then does it move to the end of the line, where it is still tried every run but can't stop the rest of its state, and the report says it "needs a download from Cooper's computer". Later passes of a state also skip the website search (done in pass 1; it took 40 of the 180 minutes each pass), so price files get that time. Migrations `0031_slow_price_files.py`, `0032_slow_price_file_tries.py` (`src.transparency_source.slow_tries`), `price_files.check_price_files`, `reference/cli` (`PASS_IN`). Test: `test_a_file_cut_off_at_the_limit_goes_first_next_time_and_is_never_skipped`.

`make check`: `455 passed, 1 skipped` (after the revision).

## 2026-11-23 — Why the site is slow: search engines crawling city pages, and one lookup reading a whole table

After the nearby-hospitals fix deployed, the same request still took 5.9 s. Render's logs showed why:
- The API log is mostly the website rendering "prices for SERVICE in CITY" pages for search-engine crawlers (searches in Pennsylvania, Wisconsin, Alabama, Iowa, Maryland, California... within seconds of each other), some answered "503 busy" by the page-render limit.
- The database log shows those searches taking 3-44 s, and a small lookup in every search, `SELECT DISTINCT system::text, code FROM ref.code WHERE system::text || ':' || code = ANY(...)`, taking 2-10 s: written that way it can't use ref.code's index and reads the whole code table each time.

Fixes: that lookup now joins on (system, code), which uses ref.code's primary key (`search.same_code_spellings`); pages rendered for crawlers get 2 database slots at a time instead of 4 (`ratelimit.PAGE_RENDER_SLOTS`), leaving the rest for people. Tests: `test_search_and_review.py` (page-render slots, code spellings), whole suite.

`make check`: `454 passed, 1 skipped`.

## 2026-11-23 — Indiana pass 2 ran past its limit with no report; the code index runs in pieces

Reports read: Pennsylvania pass 1 rerun (8 files loaded; the database restarted mid-run, before the code-index fix: "service temporarily unavailable"; Penn Highlands (7) answers 403; St. Luke's (7) links return 404), Indiana pass 1 (11 files, 61.8 million prices, stopped for time as planned) and Indiana pass 2.

Indiana pass 2 (GitHub log): the reference and website steps took 48 minutes, then the price step ran until GitHub stopped it at 180 minutes, so no report was written (only "report before price files"); the log has nothing about which file was running. Then the code-index step, reading every published file's summary as one stream, ran past its 20 minutes too.

Fixes:
- **Watchdog.** 12 minutes before the price step's limit, the file being read is interrupted; everything saved so far is kept, the file is reported as "still being read at the time limit; left for the next run" and the report is written (`reference/cli.PRICE_WATCHDOG_MINUTES`, `price_files.check_price_files`). Each file's start is printed to the log ("price file 12/92: NAME (MB)"). Test: `test_a_file_still_running_at_the_hard_limit_is_cut_off_and_the_report_kept`.
- **Code index in pieces.** Each run takes away files retired since the last run and adds newly published ones (oldest first, for at most 11 minutes, saving every 20 files) into `ref.code_index_next`, and copies the totals into `ref.code_index` only once every published file is counted, so search keeps the previous index meanwhile. A place has one published file at a time, so each file is one place for its codes; the wording shown is that of the file with the most prices for the code. Migration `0030_code_index_incremental.py`; `code_index.rebuild_code_index`. The first live runs will need several states to count every file. Tests: `test_the_code_index_counts_files_over_several_runs`, `test_code_index`, `test_publish`.
- Free-care check re-run live with Cooper's numbers (4 people, $80,000, 89123): answered (25 hospitals, 0.6 s), but the nearby-hospitals request took 6.8 s. Cause: it walked the map index outward past every nearby office (Las Vegas has thousands from the national provider list) until 50 hospitals turned up. It now starts from the places of the chosen kind (hospitals) and keeps those within the distance (`search.nearby`). Tests: the help-paying tests in `test_bundles_assistance.py` and `test_search_and_review.py`. Live timing to be checked after deploy (a load run was also using the database at the time).

`make check`: `454 passed, 1 skipped`.

## 2026-11-23 — Home page: search box without scrolling, "free, no account" said first, free-care check in one step

From Cooper's home-page test (screenshot: "How do you want to be seen" ran over "How are you paying"; typing "mri" showed no suggestions; the free-care check asked for the ZIP on a second page, then said "Something went wrong"):
- **Overlap.** The form's layout depended on the facility-type list loading (`.search:has(.type)`); when that request failed (the database was restarting, see the entry below) the two choice rows ran into each other. The full form now has its own class (`search full`) and a fixed layout, the facility-type list retries once, and the two choice rows can never be wider than their column. `apps/web/components/SearchForm.tsx`, `apps/web/app/globals.css`.
- **Suggestions.** The suggestion list works live (checked in the browser at 1440 wide: "mri" lists the MRI services); it came back empty only when the request failed during the database restarts. The request now retries once and late answers are ignored. `SearchForm.tsx`.
- **Above the fold.** Smaller hero, the search box first; at 1000-1179 px wide the search box gets the full width and the free-care box moves under it; the free-care strip is hidden on phones on the home page. Measured with Playwright on a local build: the Search button's bottom edge is at 662-700 px at 1024x700, 1280x720, 1366x768 and 1920x1080 (including the 33 px preview bar the live site doesn't have), and 808 px on a 390x844 phone.
- **Free to use, said first.** Four badges under the title: 100% free · No account or sign-up · No email · No credit card (English and Spanish). `apps/web/app/page.tsx`, `apps/web/lib/i18n.ts`.
- **Free-care check in one step.** The home panel asks for the ZIP too and goes straight to the answer (`components/FreeCare.tsx`); the help page retries the nearby-hospitals and check requests once before saying something went wrong (`app/help-paying/page.tsx`). The original failure could not be re-run because Cooper's computer went offline; it most likely came from the same database restarts.
- **Replacement links (D-063).** Sentara moved its standard-charges files from `/Documents/s/` to `/en/health-care/documents/general-documents/s/` (same document numbers): Halifax Regional (490013), Leigh (490046), Norfolk General (490007), RMH (490004), Williamsburg Regional (490066), read from Sentara's own Estimating Hospital Charges page. Sentara Princess Anne's link on that page is itself broken; Asante Ashland, Davis Medical Center and St. Michael wait for the browser. `data/reference/price_file_sources_reviewed.csv`.

`make check`: `452 passed, 1 skipped`. Website: `tsc` clean, `npm test` passed, `npm run build` passed.

## 2026-11-23 — Medicare's amount for the doctor's bill a hospital doesn't publish (D-071)

Cooper asked for the Medicare option on missing pieces, clearly labeled as billed separately and possibly different. In the whole-cost panel, a doctor's piece the place didn't publish (for example Banner Boswell's radiologist reading) now reads "billed separately · Medicare pays about $66.89 here" (Phoenix, CPT 70551-26), with a note that the doctor's own price or the plan's rate could differ, plus a quieter "rough total with the doctor at Medicare's amount". The place's own total and search ranking are unchanged. Data: CMS PFS National Payment Amount File PFREV26A (545 rows: 59400, 59510, 66984, 70551-26, 88305-26 in all 109 localities) and the CMS ZIP-to-locality file (11,050 ZIP ranges), copied into `data/reference/medicare_physician_fees.csv` and `medicare_zip_localities.csv`; migration `0029_medicare_reference.py`; loaders `catalog.load_medicare_fees` / `load_medicare_zips` (catalog step); lookup `bundles.medicare_amount`; `apps/web/components/WholeCost.tsx`. Status: Implemented, Tested; not yet deployed.

Tests: `test_a_doctors_piece_not_published_shows_medicares_amount_labeled`, `test_the_committed_medicare_files_load_and_place_phoenix`. `make check`: `451 passed, 1 skipped`.

## 2026-11-23 — Why Render kept emailing "server failed": the database filled its disk at the end of every state

Render's logs (Cooper signed in): the live database crashed five times in 12 hours ("PANIC: could not write to file pg_wal/xlogtemp: No space left on device", 21:32, 22:40, 03:47, 06:12, 08:28), each time at the end of a load run. Its disk sits at about 70% of 20 GB and jumped to 100% each time. The GitHub log of Texas pass 4 shows what was running: the code-index rebuild (`INSERT INTO ref.code_index ... FROM price.file_code_summary`), whose single query sorted every published file's code summary on the database's disk; the connection then dropped ("SSL connection has been closed unexpectedly"). While the database restarted, the API answered every request with an error and missed Render's health checks, which is what the emails were. The "step 17 timed out" failures were the same crash.

Fix: the rebuild now reads the summaries as one stream (`COPY ... TO STDOUT`, no sorting or temporary files on the database) and adds them up on the loading computer, then writes the index back with `COPY` (`code_index.rebuild_code_index`). A place has one published file at a time (publishing retires the previous one), so each summary row is one place for its code. Same results: `test_code_index` (3 passed).

`make check`: `449 passed, 1 skipped`.

## 2026-11-23 — Whole-cost panel, insurance ranking, insurance picker headings, big files, step 17

From Cooper's MRI search near 85053 with Blue Cross Blue Shield of Arizona:
- **Whole-cost panel.** Banner Boswell showed $756.08 for both the scan and the radiologist's reading: the hospital's file doesn't label the doctor's part, and the panel priced the reading from the hospital's own rows. The doctor's piece is now priced only from rows labeled as the doctor's part (professional, or modifier 26); a hospital price labeled as covering both parts shows "included in the price above"; otherwise "not published here". The panel also said "not published" for the scan while the card showed the plan rate: it looked for the code only as written in the bundle and never used the insurer's one-rate-for-all-plans; it now matches the code and plan exactly as search does (D-065), labeled. A line under the list says each part is its own charge and the total adds them. `packages/core/procedurescout_core/bundles.py`, `apps/web/components/WholeCost.tsx`. Test: `test_the_doctors_piece_never_reuses_the_hospitals_price`.
- **Ranking.** In an insurance search, places are ranked by what the person would pay: the plan rate, or the cash price when that is lower (the card already says "Cash price is lower"). `apps/web/app/search/page.tsx`.
- **Insurance picker.** Company headings are a solid dark band in capitals so they no longer look like a plan above "All plans". `apps/web/app/globals.css`.

Loading:
- Utah passes 2-4 each timed out on the University of Utah's 33.7 GB file. A file that can't be read within one run (more than 110 minutes at about 250 MB a minute) is now reported "too big to read within one run; not started" and the run moves on (`price_files.MAX_FILE_MINUTES`). Test: `test_a_file_too_big_for_any_run_is_reported_not_started`.
- Step 17 ("Refresh code index…") timed out in the code index's insurer-name list (one insert per spelling). It now inserts 5,000 at a time (`code_index.rebuild_payer_index`). Test: `test_code_index` (3).
- The API's health check now answers on its own, so Render doesn't restart the API when every worker is busy with a slow search (`apps/api/procedurescout_api/main.py`). Why Render keeps emailing "server failed" still needs Render's log (sign-in needed).

`make check`: `449 passed, 1 skipped`. Website: `tsc` clean, `npm test` passed.

## 2026-11-20 — Search results say why a place has no price

Cooper: "I just don't want it to show 45 hospitals and 9 prices because it just looks like we're not good at finding prices." Checked live (MRI within 25 miles of 85053): of 40 hospitals, 15 priced, 9 psychiatric hospitals that post prices but not MRIs, 10 whose price file we don't have yet (Abrazo, St. Joseph's, Valleywise, Mayo, HonorHealth Tempe, City of Hope...), 4 federal or state-run, 2 psychiatric with no file.
- API (`search.FacilityResult.reason`, `FacilityOut.reason`, `psychiatric`): "prices", "not_listed" (posts a price list, but not this), "federal" (CMS ownership: Veterans Health Administration, Government - Federal, Department of Defense, Tribal: not required to post prices), "no_file" (we don't have its price list yet).
- Website (`app/search/page.tsx`, `ResultCard.tsx`, `lib/i18n.ts`, English and Spanish): the count says how many places post a price ("15 places post a price for this within 25 miles"), not how many places are nearby. With insurance, places with a rate for that insurance come first, then "Also nearby: a cash price, but no rate listed for your insurance". Places without a price are folded under "Other places nearby without a price for this", grouped: "Post insurance rates for this, but no cash price", "Post their prices, but this isn't on their list" (psychiatric hospitals say so), "We don't have their price list yet", "Federal hospitals: not required to post prices". Wording says what we know: a hospital that doesn't list a procedure "may not offer it", never "doesn't do it".
- Test: `test_each_place_without_a_price_says_why`. Web: `npx tsc --noEmit`, `npm test`, `npx next build` pass; checked in the preview build.

`make check`: `447 passed, 1 skipped`.

## 2026-11-20 — The live database filled its disk; New York, Pennsylvania, Ohio, Texas

**Outage.** The live database's 10 GB disk filled (it grew from about 8.1 GB before Texas to 10.1 GB after Ohio pass 1, per the reports' `database_bytes`). Pennsylvania pass 2's hospital step, Ohio pass 2's report, Texas pass 2 and Ohio pass 3 failed with "No space left on device", the chain stopped, and the live site answered every request with an error. Cooper raised the disk to 20 GB on Render ($6 a month instead of $3); the site works again (checked: ZIP lookup, Phoenix MRI search 15 priced hospitals, New York City 22). `render.yaml` and `DEPLOYMENT_PLAN.md` updated. A first search in an area took about 26 seconds right after the restart, then about 4 seconds.

Reports (all four New York passes and Pennsylvania pass 1 finished their price files before the disk filled):
- New York: the website steps found 108 hospitals on health-system sites; 85 files loaded over four passes (139 million prices). Catholic Health's Sisters of Charity and Mercy Hospital of Buffalo files have 7% of rows with more values than the header (refused, files held); Brylin and SUNY Downstate post the old 1.0 template; Ellis Hospital put dollar amounts in its percentage column; Upstate University Hospital answers 403; Clifton-Fine answers "202, not ready".
- Pennsylvania: 231 more hospitals' sites (91 verified, 126 named on system sites, 14 by address); 105 files loaded over two passes. UPMC's file host dropped many connections mid-download (12 files); Penn Highlands (7) answers 403; Bucktail and Geisinger Jersey Shore files aren't in the CMS layout.
- Ohio pass 1: 273 more hospitals' sites; 59 files loaded (84 million prices) before Parma's 3.3 GB file was left for the next run.
- Texas pass 3 loaded nothing: the website steps (793 candidate sites, many price-file headers read for each) used almost all of the run, and the new time check left even the first file for later. Pass 4 loaded 33 more (68.5 million prices).

Fix: the website steps now share one allowance of 1,500 price-file header reads and stop looking for sites after 40 minutes of the run, so price files always get the rest (`reference/cli.WEBSITE_HEAD_READS`, `WEBSITE_MINUTES`). Test: `test_the_website_steps_have_a_header_allowance_and_a_time_limit`.

`make check`: `446 passed, 1 skipped`.

## 2026-11-19 — Connecticut, Delaware, DC, Alabama, Idaho reruns; Texas pass 1

- Texas pass 1: the website steps found 519 Texas hospitals' sites (188 verified from lists, 71 of them by their price file's address; 207 named on a health system's site and 106 linked by address there; 18 guessed). 112 of 225 files loaded (39.7 million prices) before the run left the rest for pass 2 ("CHRISTUS Jasper Memorial's file left for the next run": the new time check). Columbus Community Hospital wrote dollar amounts in its percentage column ("1721.53"); those rows are refused as before.
- Connecticut: 2 loaded; Day Kimball and UConn John Dempsey (connection reset by their file host) and Stamford (403) failed.
- Delaware, DC: every file unchanged.
- Alabama: 24 loaded; the health-system check linked 16 more hospitals and 6 more sites were verified. Evergreen (403) and Hill Hospital (connection reset) failed; Clay County's file isn't in the CMS layout; Troy Regional's file is the old 1.0 template.
- Idaho: 3 loaded, 5 more hospitals linked; Treasure Valley's file isn't in the CMS layout.

Insurers (D-047): Texas Medicaid's STAR ("Star KM", "Chip KM", "Star Kids KM"), Superior HealthPlan as plain "Superior" in Texas, Wellpoint "AMGRP STAR PLUS", Blue Cross Blue Shield of Texas's "Blue Advantage HMO". Re-running every earlier report's unmatched spellings: no change. Test: `test_mississippi_and_minnesota_spellings` (now also Texas).

`make check`: `445 passed, 1 skipped`.

## 2026-11-19 — Massachusetts, Florida, Georgia, Kentucky, Colorado reruns

Checked on GitHub: Massachusetts, Florida pass 2, Georgia, Kentucky and Colorado finished their price files; Florida pass 1 wrote its report but its step ran past 180 minutes. The health-system check found Florida 27, Kentucky 12, Georgia 2 more hospitals; Colorado 7 more websites were verified.
- Florida pass 1: Mayo Clinic's 43.5 million prices took 39 minutes to read; it started before the 130-minute mark and the step still ran out. Now a file is left for the next run when the time left before the step's end (less a 45-minute reserve) is less than it likely needs (10 minutes plus a minute per 150 MB reported) and less than 90 minutes; a run reaches it early next time. Files already unchanged are still skipped first. Test: `test_a_big_file_waits_for_a_run_with_time_for_it`.
- The insurance step again hit its 20-minute limit in that run. Every approved spelling and insurer name is now read once at the start of the run instead of one query per spelling (`plan_resolver`); results identical to the GitHub version (843 of 843).
- Kentucky: Eastern State Hospital loaded from UK HealthCare's new link (published 2026-11-19); the old link's 404 still shows in the report. 10 failed on apps.para-hcfs.com; Crittenden's certificate has expired.
- More file hosts refuse GitHub's computers ("403"): Northside Hospital (4, Georgia), Lee Health, Jupiter, BayCare St. Anthony's, Tampa General Brooksville (Florida), Hamilton Medical Center (Georgia). Their earlier prices stay. Downloading these on Cooper's computer is the way around it, planned after the state list is done.
- Memorial Hospital West (Florida) still fails: a field over 16 MB after 5.9 million rows, most likely a quote never closed. Wellstar (Georgia) and UCHealth (Colorado) post files dated 2025.

`make check`: `445 passed, 1 skipped`.

## 2026-11-18 — Kansas, Louisiana, New Jersey, Illinois, Maryland, Michigan reruns

All finished their price files ("Price files: success" on GitHub); Illinois pass 1 stopped cleanly at its time limit and pass 2 finished. The health-system website check found more hospitals: Illinois 77 (named on a system site), New Jersey 7, Michigan 9 plus 8 verified, Kansas 2, Louisiana 1.
- Kansas: 24 downloads failed (19 on apps.para-hcfs.com). The University of Kansas Hospital's Kansas City file is over 32 GiB (its own page lists only that CSV). Salina and Lindsborg's own files (D-063) are not in the CMS layout. Ascentist's site certificate is not trusted (not bypassed); Southwest Medical Center's link is 404.
- Louisiana: 14 failed, 11 of them "403 Forbidden" from the file hosts (revenuemasters.com sites, Terrebonne General, North Oaks, West Calcasieu Cameron, Pointe Coupee) that served these files before: the hosts now refuse GitHub's computers. Minden lost its database connection mid-load (it loads next run). Beauregard Memorial and Specialists Hospital Shreveport link to a web app page, not a file; Claiborne posts an Excel workbook.
- New Jersey: Jefferson Stratford loaded (NUL-byte fix). Saint Peter's University Hospital refused 489,344 of 2.56 million amounts.
- Illinois: Southern Illinois Healthcare's four JSON files hold more than one JSON document joined together ("}{"), so they can't be read as one; Loretto (63,938) and Anderson (59,368) refused many amounts; Weiss and West Suburban (Resilience) links return errors; Saint Francis Evanston and Saint Joseph (Joliet) return 403.
- Maryland: 15 loaded; Brook Lane's host answered "202, not ready yet".
- Michigan: 17 loaded; Lake Huron still answers 307 with nowhere to go.

Changes:
- The report now shows two of the refused rows for each file that refused many, so the reason can be read next time (`price_file_problems`, "example:" lines). Test: `test_report_lists_which_price_files_failed`.
- Downloads that aren't ZIP files are saved gzip-compressed on the runner and read back as published (`price_files._SavedDownload`, `open_raw`): a price CSV shrinks about ten times, so a 30 GB file no longer risks filling the disk. Test: `test_downloader_streams_hashes_and_limits`.

`make check`: `444 passed, 1 skipped`.

## 2026-11-18 — California reruns; Indiana pass 4

- California pass 1 stopped cleanly at its time limit ("run again to continue") with the report written: the timing fix works. Pass 2 went through all 191 files: 105 loaded or refreshed, 148 unchanged or the same content, 18 failed (17 on apps.para-hcfs.com; San Joaquin General's file host timed out).
- The health-system website check (D-070) found 37 more California hospitals (23 named on a sibling's system site, 10 by their price file's address, 4 more in pass 2), and 11 more websites were verified from lists and guesses.
- Indiana pass 4 ran before the timing fix was on GitHub and stopped the same way; it goes back on the list.
- Fixed: AHMC Anaheim's date "06-30-26" (two-digit years are read); Riverside University Health System's version "2026.1.0" on a CMS-template file is the hospital's own release number, a note, not a reason to hold the file. Test: `test_two_digit_years_and_a_hospitals_own_release_number`.
- PIH Health Good Samaritan refused 37,827 of 1.37 million rows ("bad_amount"): the report now names such files (`many_refused`); the rest of its prices loaded.
- Still not loaded: Palo Verde Hospital's file is not in the CMS layout.

`make check`: `444 passed, 1 skipped`.

## 2026-11-17 — Why Indiana keeps stopping, and the insurance step running out of time

Read on GitHub (run #58, Indiana pass 3): the price step hit its 180-minute limit, and the next step ("Refresh code index, insurance names") hit its 20-minute limit while matching insurance names. Indiana passes 1-3 of this round all ended the same way, so "Load every state" kept retrying Indiana.
- Price step: the 130-minute "start no new file after this" budget was counted from the start of price files, but the reference data and website steps run first in the same GitHub step and now take longer, so a big file could still start near minute 170. Now the budget counts from the program's start (`reference/cli.PROCESS_START_NS`), and a download still running 45 minutes before the step's end is stopped ("the run's time ran out; the next run tries again"), leaving time to read the last file and write the report. The new health-system website check reads at most 400 price-file headers per state (`website_verify.MAX_SIBLING_READS`). Test: `test_a_download_stops_when_the_runs_time_is_nearly_up`.
- Insurance names: about 48,000 spellings were matched one database query at a time against the hosted database. Repeated lookups (an insurer's name, its plans, a naming rule's result) are now remembered for the run (`plan_resolver._memo`). Re-running every earlier report's unmatched spellings: results identical to the GitHub version (843 of 843).

`make check`: `443 passed, 1 skipped`.

## 2026-11-17 — Indiana, Hawaii, Vermont reruns

- Indiana: the report again holds only the part written before price files (the run was stopped while price files loaded, before it could add the rest). Its website step already used the new health-system check (D-070): 5 more hospitals linked (4 by their price file's address, 1 by name). Its previous run's problems list includes Hamilton Center's file refused for version "2"; a version written as one number is now that major version (`price_files.py`). Test: `test_a_version_written_as_one_number_is_that_version`. Community Hospital's bad-byte rows were from before Windows-1252 reading (2026-11-15). Community Surgery Center South's file has a field over 16 MB (most likely a quote never closed), so it still fails.
- Hawaii: 7 files refreshed, 9 unchanged. Molokai General (Queen's site said "too many requests") and Pali Momi and Straub (connection reset by the file host) failed this time; they loaded before and keep their prices.
- Vermont: 4 more hospitals' websites verified (2 by their price file's address); 4 files loaded or refreshed (0.9 million prices).

`make check`: `442 passed, 1 skipped`.

## 2026-11-17 — Why most Phoenix hospitals showed no birth price (D-070)

Cooper searched "Vaginal birth (hospital stay)" within 25 miles of 85053 with BCBS Federal Employee Program and got 7 priced places of 50. Checked on the live site:
- The 7 are all Banner. The same 7 show with no insurance at all, so the insurer was not the cause.
- 16 of the 40 hospitals nearby have no price file at all: Abrazo (4), St. Joseph's, Valleywise, HonorHealth Tempe, City of Hope and others. They had no website on any list, or their health system's cms-hpt.txt names them differently from CMS ("St. Joseph's" vs "ST JOSEPHS"), so their price files were never linked.
- Others (HonorHealth, Phoenix Children's, psychiatric hospitals) have files; the psychiatric ones don't do births, and HonorHealth's prices for the birth codes are being checked next.
- The other 10 of the 50 places were not hospitals (chiropractors, pharmacies, home health): a service search listed every kind of place nearby, and they pushed farther hospitals out of the first 50. Fixed: a service search now lists only the kinds of place that offer the service (its `provider_types`; a birth is hospitals and birth centers), plus any practice that priced that very service and places whose kind isn't known yet (`search.py`). Test: `test_a_service_search_lists_only_places_that_offer_it`.

Fixed now (D-070): apostrophes no longer stop a name match; health system sites already verified for one hospital in a state are read for the state's hospitals with no price file, linking listed locations by name or by their file's header address (`website_verify.sibling_sites`); `data/reference/website_candidates.csv` adds researched sites (Abrazo, Valleywise, Dignity Health in Arizona), accepted only by the usual automatic checks. Tests: `test_an_apostrophe_is_punctuation`, `test_hospitals_on_a_system_site_verified_for_another_hospital`, `test_researched_sites_are_checked_like_every_candidate`.

These take effect as each state is loaded again; Arizona and every rerun state pick them up.

`make check`: `441 passed, 1 skipped`.

## 2026-11-17 — Rhode Island rerun

All 9 Rhode Island files were unchanged since pass 1, so nothing reloaded. One insurer rule: "Multiplan, Inc" is MultiPlan. The rest of its unmatched names stay as written: Harvard Pilgrim is placed only in the states it sells in (CT, MA, ME, NH), ConnectiCare only in Connecticut, and plan names such as "RI Preferred", "Nexus" or "Tufts CareLink" don't say which kind of plan they are.

## 2026-11-17 — Per-file limit 32 GiB (D-069)

Cooper approved raising the per-file download limit to 32 GiB so Mayo Clinic Arizona's file (over 16 GiB) loads; one download may now take 60 minutes. `price_files.DEFAULT_MAX_BYTES`, `DEFAULT_MAX_DOWNLOAD_SECONDS`. Arizona goes back on the rerun list.

`make check`: `437 passed, 1 skipped`.

## 2026-11-17 — Alaska, Arkansas, Arizona reruns

Cooper is now running the remaining states and the reruns back to back (list in the 2026-11-16 entries).
- Alaska: 5 of 15 files loaded or refreshed. 8 failed on apps.para-hcfs.com (Alaska Native Medical Center, Bartlett, Central Peninsula, Fairbanks Memorial: they loaded in pass 1, before that site's certificate broke, so their earlier prices stay). Mat-Su's file is dated 2024.
- Arkansas: 21 of 54 loaded or refreshed, 31 unchanged. Chambers Memorial failed on apps.para-hcfs.com; CHI St. Vincent Hot Springs' link now returns 404 (CommonSpirit's price page needs a site approval to read; left for later).
- Arizona: 27 of 62 loaded or refreshed. Mayo Clinic Arizona's file is over the 16 GiB per-file limit (D-068); Destiny Springs' link returns 404; Kingman failed on apps.para-hcfs.com; several files are dated 2024.

Insurers (D-047): an insurer's name followed by "all plans" ("UHC - ALL PLANS", "CIGNA - ALL PLANS", "MULTIPLAN-ALL PLANS") is now that insurer, by rule or by its own name (`plan_resolver._ALL_PLANS_SUFFIX`). New rules: UMR and Meritain Health by name, Moda "Health Plans", QualChoice of Arkansas, Arkansas "BLUE CROSS EXCHANGE" (marketplace). Re-running every earlier report's unmatched spellings against the GitHub version: 16 more placed (14 above, plus Louisiana "UMR [1070] | LCMC HEALTH NETWORK (UMR)" and Massachusetts "MERITAIN [100063] | HB XR AETNA HMO POS TMC", both one-rate plan administrators), nothing else changed. Test: `test_mississippi_and_minnesota_spellings` (now also Alaska and Arkansas).

`make check`: `437 passed, 1 skipped`.

## 2026-11-16 — New Mexico and Hawaii pass 1

- New Mexico: all 29 price files loaded (19.6 million prices). Carlsbad, Eastern New Mexico and Mountain View post files dated 2024; Memorial Medical Center's ZIP holds two files (the larger is read).
- Hawaii: all 19 loaded (10.6 million prices; this run predates most insurer fixes, and its 'Ohana and AlohaCare spellings already resolve now).

Every state loaded so far now has a report on file.

Insurers (D-047): Hawaii's Medicaid, QUEST Integration ("HMSA | QUEST ABD", "Kaiser | QUEST"), and Coventry Health Care (Aetna). Re-running every earlier report's unmatched spellings against the GitHub version: only those three Hawaii spellings changed. Test: `test_mississippi_and_minnesota_spellings` (now also Hawaii and New Mexico).

Hospital policies (D-060): UNM Hospital (financial assistance program, revised 10/27/2017: up to 300% of FPL, everything beyond a $25/$75/$300 per-stay copay written off; New Mexico residents). Checked against the live names: CHRISTUS (2 in New Mexico) and Hawai'i Pacific Health (4) match as before. Not added: Queen's (its policy's income table, Attachment C, is not in the posted copy) and Presbyterian (no posted policy with income levels found).

`make check`: `437 passed, 1 skipped`.

## 2026-11-16 — New Jersey pass 2

New Jersey pass 2 finished: 4 more files loaded (15.9 million prices), the rest unchanged. Jefferson Stratford Hospital still failed on NUL bytes (fixed in the previous change, not yet pushed when it ran). 489,344 rows were refused, but the report didn't say by which file or why. The state report's `price_file_problems` now also names each file that refused 1,000 rows or more, with its reasons (`many_refused`, `reference/cli.py`). Test: `test_report_lists_which_price_files_failed`. No new insurer spellings.

Planned (`GO_LIVE.md`): home-page totals (hospitals, procedures, prices) once every state is loaded.

`make check`: `437 passed, 1 skipped`.

## 2026-11-16 — Kentucky and New Jersey pass 1

- Kentucky: 37 of 47 loaded (8.5 million prices). 9 failed on apps.para-hcfs.com, including 7 Baptist Health hospitals (Baptist Health's own price page links only there, so there is no other link). Eastern State Hospital's link returned 404; UK HealthCare's own page now links the file under /sites/ukhc/files/, added to `price_file_sources_reviewed.csv` (CCN 184004, D-063).
- New Jersey: 50 files done (136 million prices) before the time limit; a rerun continues. Jefferson Stratford Hospital's file failed to load because its text has NUL bytes, which PostgreSQL refuses. NUL bytes are now dropped from text (never from amounts, so an amount with one is still refused; `price_parser._text`). Test: `test_nul_bytes_in_text_are_dropped`.
- Louisiana pass 1's report (an earlier run than pass 2, already read) has nothing new.
- Still no report seen for Hawaii; New Mexico has hospitals on the live site but no report yet.

Insurers (D-047): Passport by Molina (Kentucky Medicaid), "Aetna PPO/POS | Commercial", "United Healthcare HMO", Anthem's "Traditional/HMO/PPO" and "PPO/HMO" (all plans) and "PathwayHMO" (marketplace), CareSource Kentucky (misspelled), NJ FamilyCare (New Jersey Medicaid), Oxford Health Plans (UnitedHealthcare) and AmeriChoice (UnitedHealthcare Community Plan's former name). Re-running every earlier report's unmatched spellings against the previous version: one more placed (Connecticut "OXFORD [100103]"), nothing else changed. Test: `test_mississippi_and_minnesota_spellings` (now also Kentucky and New Jersey).

Hospital policies (D-060): the CommonSpirit row for Kentucky now also covers CHI Saint Joseph Health's hospitals, whose live names drop "CHI" (Saint Joseph Hospital, East, London, Mount Sterling), as CommonSpirit's own Kentucky page lists them. Not added: Appalachian Regional Healthcare (its posted policy leaves out the sliding fee scale). New Jersey hospitals already show New Jersey's charity care law.

New Jersey joins the rerun list (time limit).

`make check`: `437 passed, 1 skipped`.

## 2026-11-16 — Minnesota, Mississippi, Missouri, Montana, Nebraska, New Hampshire

Reports from Cooper's downloads:
- Minnesota pass 1 stopped before price files (its report now still shows everything up to that point, as fixed on 2026-11-15); pass 2: 24 of 57 files loaded or refreshed, 29 unchanged. Failed: Appleton Area Health and Lakewood (apps.para-hcfs.com certificate), St. Francis Regional (Allina's own cms-hpt.txt still lists the link that now returns 404), United Hospital District (404; its own page links only a price-search site, no file). Winona Health's file has no CMS header or payer columns. Carris Health and CentraCare Surgery Center files are dated 2024.
- Mississippi: 41 of 42 loaded (23.5 million prices). Wayne General failed on apps.para-hcfs.com. Six Merit Health hospitals and Noxubee General post files more than a year old.
- Missouri: 71 of 72 loaded (137 million prices). Hermann Area failed on apps.para-hcfs.com. Six hospitals post old files.
- Montana: 17 of 24 loaded. 7 failed on apps.para-hcfs.com. Billings Clinic Broadwater and Stillwater Billings Clinic also post a non-CMS file.
- Nebraska: 23 of 31 loaded. 6 failed on apps.para-hcfs.com, Henderson Community Hospital's own site has a certificate computers don't trust (not bypassed), and Antelope Memorial's link returns 403.
- New Hampshire: all 14 loaded (12.4 million prices).

Live check of every state (2026-11-16, procedurescout.com): 26 states and DC had hospitals; 24 had none yet (MS, MO, MT, NE, NH loaded since). Rerun list for the end, in order: IN (empty reports, time limit), CA (pass 2 stopped early, 91 of 152 files), KS (University of Kansas files over the old size limit; Salina and Lindsborg links), LA, IL, MD, MI (Karmanos), MA (Baystate Noble), FL, GA, CO, CT, DE, DC (website step failed on an old bug), AL, ID; optional: AK, AR, AZ, RI, VT (first states, before most fixes).

Insurers (D-047): numbers in square brackets are now always a hospital's own ids ("CIGNA [41]"), and "UNITEDHEALTHCARE | UNITED HEALTHCARE" counts as the same name. New: MississippiCAN plans (Molina, Magnolia, TrueCare and their CHIP plans), Ambetter from Magnolia, Cigna Connect (marketplace), Cigna True Choice and HealthSpring (Medicare Advantage), Claritev (MultiPlan's new name), "AETNA HEALTH INC. PPO/POS", UnitedHealthcare's commercial and exchange slots, UMR spelled out, First Health with network letters, Minnesota's PMAP (Medicaid) and "Commercial/Federal", Healthy Montana Kids (CHIP), Nebraska's "managed care" slots and Molina Nebraska/Iowa. Harvard Pilgrim and Tufts Health Plan now have HMO, POS and PPO plans, Anthem New Hampshire a POS plan. Re-running every earlier report's unmatched spellings against the GitHub version: two more placed (Arkansas "UNITED HEALTHCARE | UNITED HEALTH CARE", Louisiana "AETNA HEALTH INC. PPO/POS"), nothing else changed. Test: `test_mississippi_and_minnesota_spellings`.

Hospital policies (D-060), from each system's own documents and checked against the live names (no hospital matched two rows): Allina Health (Partners Care, 275% of FPL), CentraCare (discounts under 250%), Bozeman Health (free to 150%, sliding to 40% at 250%), Benefis (free under 200%, a discount under 400%). Fixed: Methodist Olive Branch (its live name is "Methodist Healthcare - Olive Branch Hospital") and Saint Luke's Hospital of Kansas City ("ST LUKES ..."). Not added: Mercy (its policy's income table, Exhibit A, is blank in the posted copy), Baptist Memorial (its summary gives 50-100% with no income levels).

`make check`: `436 passed, 1 skipped`.

## 2026-11-15 — Michigan pass 1

From Cooper's download (load-MI-pass1): 69 of 71 price files loaded (93.5 million prices). Holland Hospital failed on apps.para-hcfs.com's certificate (not bypassed); Lake Huron Medical Center's link answers HTTP 307 with nowhere to go (no replacement link found on its own site). Deckerville, Hills & Dales, Marlette and McKenzie posted out-of-date files (shown with their dates).

Karmanos Cancer Center's file says version "V3.0.0"; it was refused as an unknown version. A leading "v" is now dropped before the version check (`price_files.py`). Test: `test_a_version_written_with_a_v_is_that_version`.

Insurers (D-047), Michigan only unless noted: HAP (Health Alliance Plan), "Medicare Plus Blue" (BCBSM Medicare Advantage), "Wellcare Meridian" (Wellcare Medicare Advantage, any state), "Blue Cross PPO Traditional HMO Blue Care Network" (BCBSM, every plan). Re-running every earlier report's unmatched spellings against the GitHub version: no change. Test: `test_michigan_spellings`.

Hospital policies (D-060), checked against the live names: the Corewell Health row now also covers hospitals still named Beaumont, Spectrum Health or Lakeland; the Munson row now matches "Charlevoix Hospital" as well as "Charlevoix Area Hospital". Fixed a quoting slip in the Corewell row's note that `test_committed_files_load` caught. Not added: Trinity Health Michigan (its discount sheet gives free care at or below 200% FPL but no clear amount for 201-400%) and MyMichigan (its page doesn't say which income gets which discount or which hospitals are covered); those hospitals keep the general message until a full policy is read.

`make check`: `435 passed, 1 skipped`.

## 2026-11-15 — Replacement links for hospitals blocked by apps.para-hcfs.com (D-063)

Looked for price files that the blocked hospitals also post on their own websites. Salina Regional Health Center's own "Health System Pricing Schedule" page (www.srhc.com/about-us/cdm.php) links CSV files for Salina Regional Health Center (CCN 170012) and Lindsborg Community Hospital (171358), both blocked in Kansas pass 1; added to `data/reference/price_file_sources_reviewed.csv` with the page as evidence (`reviewed_by = "Claude (delegated by Cooper, D-063)"`). They load on Kansas's next pass. Waverly Health Center's own "Cost of Services" page links only to apps.para-hcfs.com, as most of these small hospitals do; the rest stay blocked until the site owner fixes its certificate. `make check`: `433 passed, 1 skipped`.

## 2026-11-15 — Massachusetts, Nevada, Iowa, Kansas pass 1; Indiana pass 4

Reports from Cooper's downloads:
- Massachusetts: 31 of 32 price files loaded (21.9 million prices). Baystate Noble flagged for non-UTF-8 bytes (now read as Windows-1252, D-067 follow-up); Taravista Behavioral is not a CMS template.
- Nevada (monthly refresh): 5 files loaded (10.7 million prices), 21 unchanged or same content. Grover C. Dils (the host name no longer exists) and Mesa View (certificate) failed; Pershing General's file is dated 2024; South Lyon's file isn't a CMS template.
- Iowa: 38 of 50 loaded (35.5 million prices). 10 downloads failed on apps.para-hcfs.com's certificate; Montgomery County Memorial timed out.
- Kansas: 37 of 61 loaded (32.3 million prices). 18 downloads failed on apps.para-hcfs.com's certificate; three University of Kansas Health System files (Kansas City, Olathe, Miami County) were over the old 4 GiB limit (16 GiB since D-068); Southwest Medical Center's link returns 404.
- Indiana pass 4: the report holds one line again (like passes 1 and 2), so the run most likely ran out of time before writing it. The report was written only at the very end of the load, so a run that GitHub stops during a huge price file (the price step has a 180-minute limit) left nothing. Now (`reference/cli.py`): the report so far is written before price files load, and again when the run is stopped (GitHub's interrupt and SIGTERM become `KeyboardInterrupt`, the report is written, the run still ends as stopped). The load workflows' `tee` now has `-i`, so the report keeps reaching the file after the interrupt (protected workflow files: Cooper copies them in). Test: `test_a_stopped_price_file_step_still_writes_the_report`.

apps.para-hcfs.com (a price-file host used by small hospitals): now 31 hospitals fail there (Kansas 18, Iowa 10, Illinois 8 earlier, Louisiana 2, Nevada 1). Checked in the built-in browser on Cooper's computer: Chrome also refuses the site ("ERR_CERT_AUTHORITY_INVALID": its certificate is not from an authority computers trust). The site owner has to fix it; certificate checks are never turned off.

Insurers (D-047): Tufts Medical Center's plan texts ("HB XR AETNA PPO TMC": the "HB XR" prefix, and "TMC" only after it), MassHealth (Massachusetts Medicaid) and "Qualified Health Plan" spelled out, Mass General Brigham Health Plan added (Massachusetts only), "Kansas BCBS", "IVLHIX" (individual exchange plan), Aetna "Medicaid/Medicare replacement" slots. Re-running every earlier report's unmatched spellings against the GitHub version: no change. Test: `test_massachusetts_and_kansas_spellings`.

Hospital policies (D-060), checked against the live names: Massachusetts (Mass General Brigham 9, Beth Israel Lahey 9), Kansas (AdventHealth 3, Ascension 3, Saint Luke's 1, Stormont Vail 2) and Iowa (MercyOne 12, CHI 3, Avera 2, Sanford 1) matched as written; no hospital matched two rows. UnityPoint matched only 2 Iowa hospitals because most keep their own names; from Schedule D of UnityPoint's own policy, its row now also covers Allen, Finley, St. Luke's (Cedar Rapids), St. Luke's Regional (Sioux City), Trinity Regional, Trinity Bettendorf, Trinity Muscatine, Grinnell Regional and Jones Regional.

`make check`: `433 passed, 1 skipped`.

## 2026-11-15 — Live check (commit 59)

Verified in production: the birth price list near 89123 shows "Epidural for labor (CPT 01967)" with the anesthesia time-billing note, the "only insurance rates" notice with "See prices with my insurance", and no total where an item is missing. New words work: "birth control" (IUDs and the implant, no birth stays), "bone density" (DEXA first), "mole removal", "kidney stone" (stays and lithotripsy). "Iron infusion" listed only the iron drugs (5); it now also lists giving it by IV (CPT 96360-96379) (`code_ranges.py`). `make check`: `431 passed, 1 skipped`.

## 2026-11-15 — Price list: offer the insurance switch

On the live birth price list near 89123 (cash), most hospital-stay lines say "Insurance rates only". `app/price-list/page.tsx` now says that some places published only what insurance plans pay for some items and offers the same "See prices with my insurance" button as the results page (`lib/i18n.ts` `listRatesOnlyNote`, English and Spanish). `npx tsc --noEmit` clean, `npm test` passed, `npx next build` compiled.

## 2026-11-15 — Louisiana hospital policies checked against live names

Checked the Louisiana policy rows (D-060) against the 153 live Louisiana hospital names: Ochsner (10, not Ochsner LSU Health), CHRISTUS (4) and Lake Charles Memorial matched as written. The FMOL Health row missed the three hospitals whose names now start with "FMOL HEALTH" ("FMOL HEALTH OUR LADY OF THE ANGELS", "FMOL HEALTH | OUR LADY OF THE LAKE", "FMOL HEALTH ST FRANCIS"); its pattern now allows that prefix (5 hospitals). Added from the hospitals' own documents: Willis-Knighton (free care at or below 200% of the poverty guideline, 76% off between 200% and 400%) and Touro (free at or below 250%, reduced rates to 400%; the summary is from 2018, noted on the row). No hospital matched two rows. `make check`: `431 passed, 1 skipped`.

## 2026-11-15 — Maine and Maryland pass 1 reports

Maine pass 1: 18 of 18 price files loaded (8.9 million prices), no file problems. Maryland pass 1: 38 of 38 loaded (36.0 million prices); 16 files flagged, 15 of them for "bytes that are not valid UTF-8" (the University of Maryland Medical System files: about 400,000 rows each), plus two files dated more than a year ago (Frederick Health, Mount Washington Pediatric). With more than 1 in 100 rows flagged, those hospitals' first files were held back.

Windows text: the price reader already reads non-UTF-8 cells as Windows-1252 (the encoding older Windows tools save, with signs such as the registered mark), but the file check counted every such row as broken. `price_files.py` now reads them the same way (`_windows_text`); rows in Windows-1252 are a note ("read correctly"), and only bytes that are text in neither encoding count as a problem (still held when more than 1 in 100). The Maryland hospitals publish on their next pass if their other checks pass. Tests: `test_windows_1252_text_is_read_and_does_not_hold_the_file`, `test_read_csv_flags_bad_bytes_and_non_template` (a byte that is text in neither).

Insurers (D-047), from both states' most-used unmatched spellings: "Harvard" (Harvard Pilgrim, New England states only), "CHO" (Community Health Options, Maine only), "Martin's Point" with an apostrophe, "Blue Cross Blue Shield of ME Anthem", Medicare contractor regions such as "Medicare A ME JK", "Wellcare Health Plan Inc MCR Adv", plain "Traditional Medicaid" in Maine (MaineCare) and Maryland (Maryland Medicaid), "MARYLAND PHYSICIANS MEDICAID"; plan texts "All HMO Products"/"All PPO Products", Anthem's "Pathway" individual-plan network (marketplace), and a plan number in front ("19_HUMANA 20170101"); the insurer as the file wrote it is now also taken out of the plan text ("United Healthcare All HMO Products" -> HMO). Community Health Options and Harvard Pilgrim are placed only in their states (`payer_states.csv`). Re-running every earlier report's unmatched spellings: 5 changed, all intended (Colorado and Georgia Anthem "Pathway" plans -> marketplace; DC UnitedHealthcare "All HMO/PPO Products"). Test: `test_maine_and_maryland_spellings`.

Hospital policies (D-060), checked against the live Maryland and Maine hospital names: MedStar (7), Johns Hopkins (4 incl. Suburban) and MaineHealth (8) matched as written. Added from the systems' own policy documents: University of Maryland Medical System (11 hospitals: free care up to 200% of the Maryland Department of Health income limits, sliding-scale reduced-cost care to 300%, hardship help) and Northern Light Health (9 hospitals: free care below 200% of the federal poverty level for Maine residents, emergency care for anyone). No hospital matched two rows.

`make check`: `431 passed, 1 skipped`.

## 2026-11-15 — Live check (commit 57): code names, checkups, Q-codes

Verified in production: "colonoscopy" now opens with the colonoscopies (G0121, G0105, CPT 45378), then anesthesia; "flu shot" opens with giving a flu shot and flu vaccines; "checkup" lists the Medicare wellness visits and all 14 preventive-visit codes (99381-99397) with the checkup services.

Fixed:
- A searched code's name used one hospital's wording for that exact spelling ("Pf crna neuraxial delivery vaginal w mdp" for CPT 01967; a whole AMA-style sentence for 99285). An approved service for the code, in any spelling, now names it ("Epidural for labor", "Emergency room visit, most serious (level 5)") (`search.py` `_code_name`).
- MS-DRG titles written with "WITHOUT MCC" / "WITH CC" in full are now written out like the short forms ("without major complications") (`code_names.py`).
- The search box listed "Annual physical, adult 40 to 64" twice (two of its codes matched): a service is listed once (`search.py` `suggest`).
- Flu vaccine Q-codes (Q2035-Q2039) were grouped as supplies: HCPCS Q-codes are drugs, except Q4xxx skin substitutes (`code_search.py`).

Tests: `test_a_service_is_suggested_once_even_when_two_of_its_codes_match`, `test_a_searched_code_of_a_service_is_named_by_the_service`, `test_medicare_g_codes_are_grouped_with_what_they_are` (Q-codes). `make check`: `429 passed, 1 skipped`.

## 2026-11-15 — More everyday words; testing handoff updated

`code_ranges.py` now covers about 190 everyday words (was about 130): circumcision, IUD and birth-control implant ("birth control" no longer pulls in births), mole/wart/skin-tag removal, skin biopsy, cortisone/joint injections, casts and splints, hearing tests and aids, ear tubes, IV and iron infusions, Botox, sleep apnea and CPAP, nerve blocks, epidural steroid injections (apart from labor epidurals), colposcopy, bone density (DEXA), Holter monitors, nuclear stress tests, PET scans, kidney stones, prostate, thyroid and sinus surgery, deviated septum, lumpectomy, mastectomy, breast and dental implants. "Implant" alone is left to wording (it could be dental, breast, hearing or birth control). Test: `test_more_everyday_words_and_ambiguous_ones`. `make check`: `427 passed, 1 skipped`.

`docs/TESTING_HANDOFF.md` lists everything added since 2026-11-14 for the full test run; `docs/FEATURE_MATRIX.md` has rows for D-066, D-067/D-068 and the estimate panel.

## 2026-11-15 — Live check of the search changes (commit 55)

Verified in production: "x-ray" lists X-rays (imaging) first, "std test" lists syphilis, chlamydia/gonorrhea and hepatitis tests first, "flu shot" now finds 400 options and "checkup" 31 (was 14). Still off, fixed here: Medicare's G-codes were all "other", so "colonoscopy" opened with an "Other codes" group (G0121/G0105 screening colonoscopy) and "flu shot" with G0008; G0104-G0121 are now grouped as procedures and G0008-G0010 (giving a vaccine) and G0402/G0438/G0439 (wellness visits) as visits (`code_search.py` `group_for`). The flu-shot code list was a span that also held the rabies (90675) and pneumococcal (90677) vaccines; it now lists only influenza vaccine codes (`code_ranges.py`). "Checkup" means a preventive visit; sick visits stay under "office visit". Test: `test_medicare_g_codes_are_grouped_with_what_they_are`. `make check`: `426 passed, 1 skipped`.

## 2026-11-15 — Louisiana pass 2 report; misaligned rows refused (D-067); 16 GiB file limit (D-068)

Louisiana pass 2 (report from Cooper's downloads): 105 price files chosen, 27 loaded (77.7 million prices), 69 unchanged and skipped, 5 same content, 2 downloads failed (Bayou Bend and East Carroll on apps.para-hcfs.com: self-signed certificate; certificate checks stay on), 2 Excel/unknown formats. 9 hospitals' first files were held only because some rows had a different number of columns than the header; 4 for files dated more than a year ago (Beacon Behavioral x3, Caldwell Memorial, Serenity Springs); Freedom Behavioral and Regions Behavioral for non-CMS templates; Claiborne Memorial for an Excel workbook. Prices reachable through a service: 0.6% (most prices are drug and supply codes; the all-options list reaches the rest by word). 38,085 insurer spellings unmatched nationally; Louisiana's most-used are Tricare, Humana, Aetna and Medicaid plans written with billing numbers ("TRICARE [8002]").

D-067: rows with values past the last column were read by position (a price could land under the wrong heading); they are now refused, and rows that only differ by empty cells no longer hold a file. The 9 Louisiana hospitals (and others held the same way) publish on their next pass if their other checks pass, since held first files are downloaded and checked again. D-068: per-file limit raised from 4 to 16 GiB for Northwestern Memorial (Cooper, 2026-11-15).

Insurers (D-047), from Louisiana's most-used unmatched spellings: names followed by billing numbers ("AETNA [1001] | AETNA COMMERCIAL [100112]") now match: billing numbers (four digits or more) in the plan text are ignored, shorter numbers such as "/65" still count (`plan_resolver.py` `_billing_number`); Vantage Health Plan added (Louisiana, owned by Blue Cross and Blue Shield of Louisiana since 2018; sources in `payer_name_rules.csv`); plain "MEDICAID" in a Louisiana hospital is Louisiana Medicaid (Louisiana only); GNOCHC (a former New Orleans program for uninsured adults) is left unmatched. Tricare, vision and psychiatric plans stay unmatched by design. Re-running every earlier report's unmatched spellings: no other spelling changed. Test: `test_louisiana_billing_numbers_and_plain_medicaid`.

Tested: `test_a_row_split_by_an_unquoted_comma_is_refused_not_misread` (the split row is refused, the short row read), `test_rows_with_values_past_the_last_column_are_flagged`, `test_read_csv_wide_and_ragged_row` (a row longer only by an empty cell is a note). `make check`: `425 passed, 1 skipped`.

## 2026-11-15 — Closest groups first; dental codes once; checkups; plain names for codes; joint and spine stays

Live checks of the all-options list (commit 54) showed:
- "x-ray" listed "Surgery" first (HCPCS 23350 "Injection for shoulder x-ray"), "ct scan" listed spinal injections first, "ultrasound" listed hospital stays first. Groups now come in order of their closest match (`code_search.py` `tier`: 0 the thing's own codes, 1 every typed word in the name or wording, 2 a wider word), so the X-rays, CT scans and ultrasounds (imaging) come first; each hospital's own item codes stay last. The API keeps that order (`search_routes.py`).
- Among groups with equally close matches, the one whose closest match is most widely published comes first ("colonoscopy": the colonoscopies before the anesthesia for one). "blood test" no longer widens to the bare word "blood" (it listed blood-disorder hospital stays and epidural blood patches); it uses blood count, CBC, metabolic/lipid panel and the blood-test codes.
- "emergency room" grouped "99283-XU" (an ER visit with a billing modifier) under lab tests because of the trailing U: a modifier after the code no longer changes its kind (`group_for`). "flu shot" found 1 option: flu vaccine codes (CPT 90630, 90653-90694, G0008, Q2034-Q2039), vaccines in general (CPT 90476-90759 and their giving, 90460-90474, G0008-G0010), shingles, tetanus/Tdap, HPV and pneumonia vaccines added (`code_ranges.py`), with influenza/vaccine/immunization wording (`code_search.py`).
- "std test" found nothing and "eye exam" listed anesthesia first: code ranges added for Pap tests (CPT 88141-88175, P3000-P3001, Q0091, G0101, G0123-G0124), STD tests (chlamydia, gonorrhea, trichomonas, HIV, syphilis, herpes, hepatitis), eye exams (CPT 92002-92015), allergy tests (CPT 95004-95078), pregnancy, strep, flu and COVID tests, with the matching wording.
- "teeth cleaning" listed D1110 twice (labeled HCPCS by some files, CDT by others): dental D-codes are one code (`_merge_spellings`, `same_code_spellings`).
- "checkup" found only office visits: yearly preventive visits (CPT 99381-99397, Medicare wellness G0438/G0439, G0402) added for checkup, physical, annual, wellness, well child, well baby (`code_ranges.py`). A word inside a longer matched phrase no longer adds its own codes ("physical" in "physical therapy"; "knee" in "knee replacement").

Also:
- A searched code now has a plain name on its results page and price-list chips ("Neuraxial labor analgesia/anesthesia for planned vaginal delivery (CPT 01967)" instead of "CPT 01967"): `search.py` `_code_name` (official MS-DRG/HCPCS title written out, else the hospitals' wording with short forms written out), `code_name` in the API, `app/search/page.tsx`, `app/price-list/page.tsx`, `lib/types.ts`.
- "Add up the whole cost" marks anesthesia parts as billed by time (`components/WholeCost.tsx`).
- Same-stay codes (D-066) for "Hip or knee replacement" (APR-DRG 301/302 severity 1-2) and "Spinal fusion" (APR-DRG 304 severity 1-2) (`service_catalog.csv`).

Tested: `test_closest_groups_first_and_dental_codes_once`, `test_a_word_inside_a_longer_phrase_does_not_add_its_codes`, `test_a_searched_code_gets_a_plain_name`. `make check`: `421 passed, 1 skipped`; website `npx tsc --noEmit` clean, `npm test` passed, `npx next build` compiled.

## 2026-11-14 — Live checks after commit 53; anesthesia prices labeled as time-billed

Verified in production (commit 53, migration 0028): first-time all-options lists: knee 1.45 s (was 19.2 s), hernia 0.79 s (was 3.3 s), colonoscopy 1.08 s; search box: knee 0.54 s, birth 0.90 s. The price list page with real data near 89123 (vaginal birth stay, labor epidural, doctor's care, newborn stay) lists Sunrise, North Vista and UMC with each item's price or "Insurance rates only" / "Not published", and no total where an item is missing.

Found there: Sunrise publishes a $72-$119 cash price for CPT 01967 (labor epidural anesthesia, professional part). Anesthesia is billed by time, so such a price may be a starting or per-unit charge, not the whole bill. The price is still shown as published, now with a note: on a search result page for any CPT anesthesia code (00100-01999, also written without zeros or labeled HCPCS) and on price-list lines for those codes and the "Epidural for labor" service (`lib/priceList.ts` `isAnesthesiaCode`/`anesthesiaKey`, `app/search/page.tsx`, `app/price-list/page.tsx`, `lib/i18n.ts`).

Tested: `lib/priceList.test.mts` (`price list tests passed`); `npx tsc --noEmit` clean; `npx next build` compiled.

## 2026-11-14 — Word searches fast (migration 0028); insurance list under the box; doctor's care optional; copay up front

Checked on the live site after commit 52 (the range fix): "knee" still took 19.2 s, "hernia" 3.3 s, a made-up word 1.2 s. Cause: the word index on `ref.code_index` covers every code, and most rows are hospitals' own item codes, so a common word matched tens of thousands of rows that were all sorted. New migration `db/migrations/versions/0028_code_search_indexes.py` (built CONCURRENTLY): a word index over codes that mean the same thing everywhere only, and one over the official MS-DRG/HCPCS titles. `code_search.py` searches procedure codes through it and looks up hospitals' item codes apart (all matches, then 100: a plain LIMIT made PostgreSQL walk the whole table, 6 s here); the title lookup now uses the code index. `search_routes.py` keeps search-box and all-options answers for 15 minutes (`OPTIONS_CACHE_SECONDS`; 0 in tests, `tests/conftest.py`). Timed here on a 1.6-million-row index (1.5 million item codes all containing "knee"): procedure-code query 472 ms → 5 ms; knee 0.16 s, birth 0.05 s, anesthesia 0.08 s, heart 0.04 s.

Cooper's screenshots:
- The insurance list opened below the photo button and the help line: the list was placed under the whole picker. `InsurancePicker.tsx` wraps the box and its list (`.ins-field`); checked here: the list starts 6 px under the box.
- "Add up the whole cost" showed a different price and forced "Doctor's care" in ("always part of it"). The doctor's prenatal and delivery care (CPT 59400 / 59510) is now optional, still ticked at first, in the vaginal-birth and C-section bundles (`data/reference/bundles.csv`; it can be an OB-GYN's bill or a copay), and the intro says the price above is only the place's own part (`wcIntro`).
- "Why is there no copay?" The copay box existed but was folded away under "What will I pay?". `app/search/page.tsx`: the panel is open from the start, copay first, with a note that a copay is often on the card and that yearly checkups are often $0 as preventive care; `ResultCard.tsx` now gives an estimate for a range of rates too (lowest to highest).

Tested: `make check`: `418 passed, 1 skipped` (the migration runs in the test database rebuild); website `npx tsc --noEmit` clean, `npm test` passed, `npx next build` compiled.

## 2026-11-14 — Code-range lookups made fast (live "knee" timed out)

Checked on the live site after commit 51: `/v1/services/options?q=hernia` took 9.5 s and "knee" returned a server error (timed out). Cause: the code-range lookups (`code_ranges.py`) turned every code in the national code index into a number, a full scan per range, and "knee" has about 9 ranges. Fix: `code_ranges.string_ranges` turns each range into text ranges of one length ("1958"-"1969" and "01958"-"01969" for CPT 01958-01969; "64"-"66" and "064"-"066" for MS-DRG; "G0105"-"G0121"), looked up through the code index's own order (`code_search.py`); the code-type filter now uses the index too. Timed here on a 1.6-million-row code index: knee 0.49 s, birth 0.10 s, anesthesia 0.11 s, heart 0.03 s, hernia 0.02 s (the search box about the same).

Tested: `test_ranges_are_looked_up_as_index_ranges`; all `tests/test_code_search.py` pass. `make check`: `418 passed, 1 skipped`.

## 2026-11-14 — "$0.00 with your coinsurance share" fixed; same stay under other codes (D-066)

Cooper: "Why does some pricing say 'You'd pay about $0.00 with your coinsurance share'?" `apps/web/lib/estimate.ts` treated empty plan boxes as 0% coinsurance and $0 deductible, so every insurance rate became "$0.00". Now no estimate is shown until coinsurance (or a copay) is typed; a deductible alone gives an estimate only when the price is within it; a 0% typed on purpose still gives $0. Tested in `lib/estimate.test.mts` (`estimate tests passed`).

Cooper: "we are only searching one of the codes when there might be 7 codes that are the same thing." Checked on the live site near 89123 (25 miles, cash search): MS-DRG 807 is published by all 9 Las Vegas hospitals (8 with insurance rates only, North Vista $6,983); MS-DRG 775 and APR-DRG 5601/5602/5603 are published by Sunrise, Southern Hills and MountainView, which also publish 807, so here no place was missed. The 786/787/788 C-section codes are severity levels of one stay with very different prices, and stay separate. Elsewhere hospitals that publish only APR-DRG or the pre-2018 numbers would be missed, so (D-066): the birth and newborn stays now list same-stay codes as labeled fallbacks (`service_catalog.csv`: vaginal birth ~MS-DRG 775, ~APR-DRG 5601; with complications ~774, ~5602-5604; C-section ~766, ~5401; with complications ~765, ~5402-5404; newborn ~APR-DRG 6401). `reference/catalog.py` loads `~` codes as role 'variant'; `search.py` (`_variant_codes`, `prefer_own_codes`) uses them at a place only when it published none of the service's own codes, and returns `priced_as`; the API and `ResultCard.tsx` / the price list label those prices. APR-DRG severities written "560-1" or "560.1" now count as 5601, and MS-DRG "64" as "064" (`same_code_spellings`).

Tested: `test_other_system_codes_price_a_place_only_when_it_lacks_the_own_code`, `test_same_stay_codes_load_as_variants_and_apr_spellings_match`. `make check`: `417 passed, 1 skipped`; website `npx tsc --noEmit` clean, `npm test` passed, `npx next build` compiled. The new catalog rows reach the live site when the next state's load reloads reference data.

## 2026-11-14 — Every common procedure, not just births

Verified in production (commit 50, D-065): near 89123 a search for CPT "1967" now also searches HCPCS 1967, CPT 01967 and HCPCS 01967 and finds Sunrise Hospital ($72) and North Vista; "birth" lists MS-DRG 807, 806, 787, 788 first and anesthesia as CPT 01967 (34 places), 01961, 01960.

Cooper: "these fixes should be for everything and every procedure, not just for birth correct?" What already applied to every search: every published code is searchable by its wording and official title; grouping by kind; one option per CPT number however written; short forms written out; broken text repaired; each hospital's own item codes last. What only covered a few words: the code ranges (births, C-sections, newborns, anesthesia). New `packages/core/procedurescout_core/code_ranges.py` gives code ranges for about 110 everyday words: joint replacements, knee/hip/shoulder/back, spinal fusion, colonoscopy (with HCPCS G0105/G0121), endoscopy, cataract, MRI, CT, X-ray, mammogram, ultrasound, heart tests, heart cath/stents, heart attack, heart failure, bypass, pacemaker, stroke, pneumonia, sepsis, COPD, kidney failure, appendix, gallbladder, hernia, tonsils, hysterectomy, tubes tied, vasectomy, carpal tunnel, weight-loss surgery, ER and office visits, physical/occupational/speech therapy, sleep study, dialysis, chemo, blood and urine tests, and dental (cleaning, exam, X-rays, fillings, crowns, root canals, extractions, wisdom teeth, implants). Ranges can have letter codes (G0105, D1110), and missing leading zeros and CPT-labeled-HCPCS still count. Every search now orders each group: the thing's own codes first, then options whose name or wording has every word typed, then options found by a wider word (`code_search.py`, `core`).

Tested: `test_every_common_procedure_lists_its_own_codes_first` (knee finds MS-DRG 470, CPT 27447 and the knee MRI even when the wording doesn't say "knee", and a knee brace found by wording comes after them; colonoscopy's G0105; teeth cleaning's D1110). `make check`: `415 passed, 1 skipped`.

## 2026-11-14 — Birth list cleaned further; one CPT number however written (D-065)

Verified in production (commit 49): "birth" now lists 321 hospital stays, 20 anesthesia options ("Neuraxial labor anesthesia vaginal delivery", "Anesthesia cesarean delivery only"…) and 59 procedures; "anesthesia" lists 400 anesthesia codes. Still wrong, fixed now in `packages/core/procedurescout_core/code_search.py` and `search.py`:

- Epidural steroid shots and blood patches (CPT 62273, 64483…) were listed under birth: "epidural" was still in birth's word list (an earlier edit missed it). Removed; labor anesthesia comes from its codes (01958-01969).
- A birth's own codes now come first in each group and in the search box (`core`), so "Vaginal birth (hospital stay)" (MS-DRG 807) is above "Postpartum diagnoses" (776), which has as many places.
- Checked live near 89123: CPT "1967" (the national list's top spelling) had no places, while Sunrise publishes "01967". A code search now also finds the same number's other spellings (`same_code_spellings`), and the all-options list shows one option per CPT number (`_merge_spellings`), D-065.

Tested: `test_birth_lists_its_own_codes_first_and_no_back_pain_injections`, `test_one_option_per_cpt_number_however_written`, `test_a_code_search_finds_every_spelling_of_the_same_number`; `test_api_lists_all_options_grouped` updated for the new order. `make check`: `414 passed, 1 skipped`.

## 2026-11-14 — All-options list tuned on real data; why the state chain stopped

Verified in production (commit 46): `/v1/services/options` answers on procedurescout.com. "birth" 400 options (183 hospital stays, MS-DRG 807 shown as "Vaginal birth (hospital stay)", 379 places), "c-section" 303, "anesthesia" 400, "epidural" 305, "mri" 400. Problems seen in the real data and fixed in `packages/core/procedurescout_core/code_search.py`:

- "birth" also found stents and drug implants "with delivery system": the bare word "deliv*" is gone; birth now uses "vaginal delivery", cesarean, labor, obstetric, newborn… plus the code ranges that are births whatever the wording (`CODE_RANGES`: MS-DRG 768, 783-798, 805-807; APR-DRG 540-566 and 580-640, also with the severity digit; CPT 59000-59899 and obstetric anesthesia 01958-01969; similar ranges for C-section, newborn and anesthesia).
- Many hospitals publish anesthesia codes without the leading zero ("CPT 1967"): they are now found and grouped as anesthesia. CPT numbers labeled HCPCS ("HCPCS 59514") are grouped like CPT; HCPCS C8900-C8999 (MRA) are imaging.
- Names write out common short forms (`plain_wording`: "Neuraxl lbr anes vag dlvr" → "Neuraxial labor anesthesia vaginal delivery"); the hospital's wording stays beside it, labeled.

Tested: `test_real_file_habits_are_grouped_and_device_delivery_is_not_a_birth`, `test_short_forms_written_out_with_hospital_wording_kept`. `make check`: `411 passed, 1 skipped`.

Load chain: Cooper's screenshot shows "IN (pass 4)" failed after 2 min 45 s with both the price-file and office steps skipped, so a step before them failed, and "Start the next run" (which needs the database version check to pass) did not run, ending the chain. The work-database setup at that commit (1ec8e11) was rerun here on an empty database and works ("work database ready"). The likeliest cause is the live database not answering the version check (the same outages as Idaho pass 1 and Indiana pass 3). `.github/workflows/load-all-states.yml` (protected; Cooper copies it in): the version check now waits for the live database (30 s to 5 min, about 12 minutes) before failing, and the install step retries once.

## 2026-11-14 — À la carte price list: tick what you need, see one total per place

Cooper: "when they search Birth, or MRI ... it gives them checkboxes as to what they need ... Almost like an à la carte price list once they select the main procedure." Built:

- `apps/web/components/OptionPicker.tsx`: the all-options list is now a checklist. Hospital stays are pick-one (choosing a stay replaces another); every other option can be added. Each option also has "Prices for just this".
- `apps/web/app/options/page.tsx`: tick items; a bar fixed to the bottom of the screen counts them and opens "See prices for these". A ZIP box shows when no place is known.
- New `apps/web/app/price-list/page.tsx`: the chosen items as chips (remove any, "+ Add or change items" opens the checklist with its own search box, e.g. add "epidural"), cash / my insurance switch with the insurance picker, then every place near the person with each item's price (its lowest published price, a range when several) and the total. Places with a price for every item come first, cheapest total first; places missing some items follow, with "Not published" (or "Insurance rates only" in a cash search) on the missing lines and no total. Up to 8 items. Each item is fetched with the existing search, so plan matching and labels are unchanged.
- `apps/web/lib/priceList.ts`: item keys, links, and totals added exactly as published (BigInt, no rounding, no floats); a total only when every item has a dollar price.
- `app/search/page.tsx`: a single-item result now offers "+ Add anesthesia, the doctor, newborn care or anything else, and see one price list". Texts in English and Spanish (`lib/i18n.ts`); styles in `app/globals.css`.

Tested: `lib/priceList.test.mts` (exact sums, no total when an item is missing, links), in `npm test`: `price list tests passed`. `npx tsc --noEmit` clean; `npx next build` built `/options` and `/price-list`. `make check`: `409 passed, 1 skipped`. Checked on a phone-size screen: the checklist with a local API and sample index rows (removed afterwards), and the price list with the site's labeled preview data (3 places with totals, 2 with "Not published" lines). Not yet deployed.

## 2026-11-14 — Every published option for what people type (D-064)

Cooper: "EVERY code, or at least most of them, should be searchable ... I want 20 options if that's what there is ... Where is anesthesia, c-section, epidural?" Checked on the live site: the search box listed at most 8 items; "anesthesia" showed only codes whose wording said "without anesthesia"; "birth" showed 4 services and unrelated codes; "c-section" showed broken text ("Maternity Ã» C-Section").

New `packages/core/procedurescout_core/code_search.py` (`find_options`): matches the words typed against every published code's hospital wording and the official MS-DRG and HCPCS titles, widens everyday words to the words those use (birth → delivery, cesarean, labor, obstetric, newborn, neonate, epidural…; c-section → cesarean; anesthesia → the whole CPT anesthesia section 00100-01999; about 60 everyday words), drops matches that only say "without …", repairs broken accents and ALL CAPS in hospital wording (`clean_wording`), writes out DRG abbreviations in hospital-stay wording (`code_names.py`: VAG, DELIV, STERIL, W/CC, W/O MCC/CC…), groups options by kind and ranks them by how many places publish a price. New API `GET /v1/services/options?q=` (`apps/api/procedurescout_api/search_routes.py`), up to 400 options. The search box (`search.py` `suggest`) uses the same finder, lists 10, and ends with "See every price option for …"; pressing Search without picking now opens the full list. New page `apps/web/app/options/page.tsx`: every option grouped, 8 per group with "Show all", a box to narrow the list, a ZIP box, and each option opens its prices near the person (`lib/api.ts`, `lib/types.ts`, `lib/i18n.ts` English and Spanish, `components/SearchForm.tsx`, `app/globals.css`).

Tested: `test_birth_lists_every_delivery_c_section_and_newborn_option`, `test_c_section_finds_cesarean_wording_and_hospital_items_last`, `test_anesthesia_lists_the_anesthesia_section_not_without_anesthesia`, `test_search_box_offers_the_most_published_options_first`, `test_groups_and_wording`, `test_api_lists_all_options_grouped` (`tests/test_code_search.py`). `make check`: `409 passed, 1 skipped, 1 warning in 36.73s`. Website: `npx tsc --noEmit` clean, `npm test` passed, `npx next build` built `/options`. Checked on a phone-size screen against a local API with sample index rows (removed afterwards): "birth" listed 5 hospital stays, the labor epidural, 4 delivery procedures, the ICD C-section code (accents repaired) and one hospital's item code last. Not yet deployed.

## 2026-11-14 — How many prices a search can reach; more colonoscopy services

Cooper: "we have millions of prices for each state and I'm getting very few when I search". Checked: the site has 247 services and 229 of them find prices through exactly one code (colonoscopy: CPT 45378 and 45380 only; vaginal birth: MS-DRG 807 only, while many hospitals list births under APR-DRG). Most rows in a hospital file are its own charge lines, drugs and supplies (CDM, revenue, NDC, local codes), which no service can stand for; but common procedure codes with many prices were reachable only by typing the code number.

New `packages/ingest/procedurescout_ingest/coverage.py`, in every state's load report (`service_coverage`) and in the all-states check (`scripts/state_check.py`): for the state's current published hospital files, the prices under a code some approved service uses (overall and for procedure codes only: CPT, HCPCS, CDT and the DRG families), prices by code type, and the 40 procedure codes with the most places that no service uses, with the hospitals' own wording. Each report now shows which services and codes to add next (D-061).

Services added now (D-061, from official code definitions): Screening colonoscopy (HCPCS G0121 and G0105, CMS HCPCS Level II) and Colonoscopy with polyp removal (CPT 45385 and 45384, code numbers only), with search words ("colon cancer screening", "polyp removal", "polypectomy"). 249 services.

Tested: `test_state_report_measures_prices_reachable_by_services`; `test_committed_catalog_files_load_with_review_state` loads the new services. `make check`: `403 passed, 1 skipped`.

## 2026-11-14 — Indiana pass 3; loads survive brief database outages

Indiana pass 3: 14 more price files loaded (116.0 million prices), 27 skipped as already loaded and unchanged, 7 in an unknown format, 1 failed to load, 2 downloads failed; it stopped itself at its time limit ("run again to continue"). The 27 unchanged files show passes 1 and 2 did load prices; their reports held only one line, most likely because GitHub ended those runs at its 6-hour limit before the report was written. Then the live database dropped the connection ("SSL connection has been closed unexpectedly", then "service temporarily unavailable") during insurance matching, and the whole run crashed (the same outage as Idaho pass 1), so this report has no price-file problem list.

`reference/cli.py`: a step that hits a lost or refused database connection now waits for the database (30 s, 60 s, 2, 4 and 5 minutes; about 12 minutes in all) and runs again, up to twice; counting loads also waits instead of crashing. Bad files and bad queries are not repeated. Steps are safe to repeat (price-file loads skip unchanged files).

Tested: `test_a_step_waits_for_the_database_and_runs_again`, `test_db_down_only_for_lost_connections`. `make check`: `402 passed, 1 skipped`.

## 2026-11-14 — "Claude outputs" kept out of the project

The Claude app saved copies of files sent in chat into a "Claude outputs" folder inside the repository, and 9 of them were pushed (commits "Bold teal look…", "40", "41"). `.gitignore` now lists `Claude outputs/`; files are now saved straight into place without being sent as chat attachments. The 9 copies already on GitHub are duplicates and can be deleted.

## 2026-11-14 — Births searched with cash: "insurance rates only"; insurance companies easier to see; D-063

Cooper searched "Vaginal birth (hospital stay)" near 89123, within 10 miles, cash: every hospital said "No published price". Checked on the live site: University Medical Center, Sunrise, MountainView, Southern Hills, St. Rose and West Henderson publish hundreds of insurer rates for MS-DRG 807 (per stay, per day, percent of charges, plus min/max), but no cash price and no full price for a birth stay, so the cash search found nothing to show. Within 25 miles only North Vista publishes a cash price ($6,983). Fix (`packages/core/procedurescout_core/search.py`, `apps/api/procedurescout_api/search_routes.py`, `apps/web/components/ResultCard.tsx`, `app/search/page.tsx`, `lib/i18n.ts`, `lib/types.ts`): cash and list searches also read insurer rates only to note that a place publishes them (`plan_rates_only`); the card says "No cash price published" and that the place published what insurance plans pay; when no place nearby has a cash price, a note says how many publish insurance rates, with a "See prices with my insurance" button. An insurer rate is never shown or compared as a cash price.

Insurance picker (`components/InsurancePicker.tsx`, `app/globals.css`): Cooper found the insurance company too small ("it's easy to miss that the HMO is BCBS HMO"). Each company is now a large shaded header with its number of plans, and every plan row starts with the company's name ("Anthem Blue Cross Blue Shield (Nevada) · HMO") unless the plan name already includes it.

D-063 (Cooper, 2026-11-14): Claude approves replacement price-file links found on a hospital's own website. The four Southern Illinois Healthcare links are now approved in `price_file_sources_reviewed.csv`; they load on Illinois's next run.

Verified in production (commit "43"): the same search near 89123, 10 miles, cash, shows "None of these places published a cash price for this. 7 published what insurance plans pay." with the button, and each card says "No cash price published"; typing "Blue" near Las Vegas shows "Anthem Blue Cross Blue Shield (Nevada) (7 plans)" with rows like "Anthem Blue Cross Blue Shield (Nevada) · HMO".

Tested: `test_cash_search_says_when_only_insurance_rates_are_published`, `test_cash_search_with_a_cash_price_is_not_flagged`. `make check`: `400 passed, 1 skipped`. Website: `tsc --noEmit`, `npm test`, `npm run build` passed; the insurance list checked at phone width (390px).

## 2026-11-14 — Illinois load (pass 1); Indiana runs stopped

Illinois pass 1: 83 of 96 price files loaded (91.0 million prices). The new failed-file list (first real use) names the 13 failures: 8 hospitals whose files are on apps.para-hcfs.com fail certificate checks ("self-signed certificate in certificate chain"; certificate checks are never switched off); 4 Southern Illinois Healthcare hospitals whose cms-hpt.txt links return 404; Northwestern Memorial's file is over the 4 GiB per-file limit (`PRICE_FILE_MAX_BYTES`, part of Cooper's download approval, D-025; raising it is Cooper's call). 5 files loaded with notes (ragged rows at Lurie, non-UTF-8 bytes at three hospitals, Evanston's file dated 2025-01-01).

Southern Illinois Healthcare's own price page has new 2026 files with the same tax ID and NPI numbers as the dead links: added to `data/reference/price_file_sources_reviewed.csv` (CCNs 140164, 141334, 140011, 140210) without a reviewer, so they stay off until Cooper approves hand-checked price-file links.

Indiana passes 1 and 2: each report has only its first line ("AHRQ step skipped"), so both runs stopped right after starting; the reason is in the GitHub Actions log, not the report.

Insurers (D-047): Illinois's most-used unmatched spellings were Northwestern Lake Forest's ("NLFH BCBS PPO"). `plan_resolver.py`: the "NLFH" billing-location prefix is ignored like St. Luke's "HB" prefixes; an insurer's initials without its state count as its name ("BCBS" for Blue Cross and Blue Shield of Illinois); "ALTERNATE" in the insurer slot is a second record for the same insurer. Rules from the file: Humana and (in Illinois) Blue Cross "MEDICARE ADV", "MULTIPLAN/PHCS", "FIRST HEALTH PLAN". Re-running every report's spellings: only the intended spellings changed. Left unmatched: doctors' groups (IPA), Health's Finest Network, BlueChoice products, employee plans, non-contracted rates.

Hospital policies (D-060), checked against the live Illinois names: Northwestern now includes Lake Forest; Cook County's Provident is "PROVIDENT HOSPITAL OF CHICAGO"; Ascension's Illinois row now names its hospitals as CMS lists them (Alexian Brothers, St Alexius, Presence Saint Joseph Chicago); UnityPoint's Illinois row includes Trinity Rock Island. OSF, Advocate, Carle, Rush, Lurie and Endeavor matched as written; no hospital matched two rows.

Tested: `test_reviewed_insurer_names_place_real_hospital_spellings` (Illinois cases). `make check`: `398 passed, 1 skipped`.

## 2026-11-14 — Handoff for full testing

`docs/TESTING_HANDOFF.md`: where testing stands (suite counts, the out-of-date `TEST_PLAN.md`, untested feature-matrix rows), what full back-end and front-end testing covers, and the limits (no direct access to the live site from the cloud workspace; nothing written to the live site without Cooper's OK). No code changed.

## 2026-11-14 — Facility page: the searched price first on a phone

`app/facility/[id]/page.tsx`: when someone opens a facility from a search (a service is chosen), "Prices here" now comes right after the name, call and directions buttons, before the provider's own page, hours and photos; on a phone it was about four screens down and now starts on the first screen (price table at 811px of an 844px-tall iPhone screen). Opening a facility without a service keeps the old order. `app/globals.css`: smaller facility name on phones.

Tested: `tsc --noEmit`, `npm test`, `npm run build` passed; checked at phone width (page width 390px, no sideways scrolling).

## 2026-11-14 — ChristianaCare policy; more retries

D-060: ChristianaCare (Delaware) added: its policy revised 01/01/2025 and its 2024 scale agree that service-area residents up to 400% of the poverty guidelines get full (100%) assistance; uninsured patients above that get 15% off (earlier skipped because an older summary disagreed). Checked against the live Delaware name (Christiana and Wilmington share one CMS number). 239 health-system rows. Not added: Hartford HealthCare (its sliding scale is only in an appendix that would not open), Renown and Sarasota Memorial (no income tiers readable), Lee Health (only a 2021 revision, review overdue). Yale New Haven Health was already covered.

Tested: `make check`: `398 passed, 1 skipped`.

## 2026-11-14 — Earlier states' unmatched spellings re-checked

Re-ran the 443 most-used unmatched spellings from every load report so far (16 states) through the current rules: 69 now match. From what remains, placed with evidence: AvMed's, Simply Healthcare's and AmeriHealth Caritas Florida's marketplace plans (Florida's 2026 ACA individual carrier list; AmeriHealth Caritas Florida also its Medicaid plan); Florida's "MGMCRHMO" code (managed Medicare HMO, like MGMCR) and "ManagedCareHMO"; California's "HMO/POS/PPO/EPO" (every kind of commercial plan, like the existing "HMO/POS/PPO"). Still left as written on purpose: network and product names without a public definition (Aetna "Rental Network", United "Navigate", Cigna "Local Plus", Florida Blue "MBN"/"SBN"/"PHS", Colorado public-option product names), two-kind rates ("HMO/POS"), unknown local plans and workers' compensation.

Tested: `test_reviewed_insurer_names_place_real_hospital_spellings` (FL, HI, GA cases). `make check`: `398 passed, 1 skipped`.

## 2026-11-14 — Idaho load (pass 2): St. Luke's insurance spellings

Idaho pass 2 loaded 15 of 17 price files (24.1 million prices; 1 download failed, 1 file in an unknown format); this run started before the report change, so it doesn't list which files failed. The "nppes_offices failed" and "service_catalog failed" counts in the report are database-wide (about 20 states are loading at the same time), not Idaho's steps.

Idaho's most-used unmatched spellings were all St. Luke's: plan names start with its billing location ("HB NAMPA CIGNA", "HB WR AETNA MED ADV"; WR is Wood River) and Medicare Advantage insurers are written backwards ("MEDICARE ADVANTAGE AETNA"). `plan_resolver.py`: "MED ADV" is read as Medicare Advantage; the "HB <location>" prefix is ignored when deciding whether the plan text only repeats the insurer; an insurer's initials count as its name ("BCI" for Blue Cross of Idaho). Rules (D-047, evidence from the file): "MEDICARE ADVANTAGE" followed by Aetna, UHC, Regence, PacificSource, Molina or Humana; "BLUE CROSS/MEDICARE ADVANTAGE" and "BCI" are Blue Cross of Idaho in Idaho; "Blue Cross Idaho" without "of". When the insurer slot only names a kind of coverage ("COMMERCIAL", "MEDICARE ADVANTAGE GENERIC"), the insurer is taken from the plan text, but only when what is left after the billing location and kind-of-plan words exactly matches one reviewed naming rule ("COMMERCIAL | HB NAMPA CIGNA" is Cigna; "HB NAMPA ST LUKES EMPLOYEE" stays unmatched). Earlier matches of a generic slot are never reused for another plan text (found while testing: one "COMMERCIAL" match would otherwise have made every "COMMERCIAL" spelling that insurer; no reviewed alias or earlier rule used a generic slot, so live data was not affected). Left unmatched: "BP AETNA", "BCI PPO FEP".

Tested: `test_reviewed_insurer_names_place_real_hospital_spellings` (Idaho cases). `make check`: `398 passed, 1 skipped`.

## 2026-11-14 — More health-system assistance policies (large systems retried)

D-060, each from the system's own document: Johns Hopkins (free to 200%; 75%, 50%, 35% off to 250%, 300%, 400%; effective 06/01/2025) for its Maryland hospitals, Sibley Memorial (DC) and Johns Hopkins All Children's (Florida); Orlando Health (60% off for uninsured patients up to 300% and insured up to 225%; revised 1/26); Sharp HealthCare (free to 200%, Medicare rates to 400%; effective 2/22/2022); Memorial Hermann (free to 200% for uninsured patients; insured to 400% at amounts generally billed; published 10/04/2022). 238 health-system rows. Florida, DC and California rows checked against live hospital names with no overlaps; the Maryland and Texas patterns will be checked when those states load. Not added: Northwell (uses New York's statewide form, which the New York law box already covers), UNC Health (its brochure and 2024 sheet disagree), Vanderbilt (no tiers on its summary), OhioHealth (policy file would not open).

Tested: `make check`: `398 passed, 1 skipped`.

## 2026-11-14 — Medicaid plans for the remaining states; possessive spellings fixed

So the remaining states place their Medicaid plans on the first load (D-047; each from the state's own list, sources in `payer_name_rules.csv`): Maryland (Maryland Physicians Care, Priority Partners, Jai Medical Systems, CareFirst Community Health Plan, Wellpoint Maryland), Michigan (Blue Cross Complete, HAP CareSource, Upper Peninsula Health Plan), Minnesota's county plans (PrimeWest, South Country, IM Care), Mississippi (TrueCare), Missouri, North Carolina and South Carolina's Healthy Blue (each state's own plan), New Hampshire (NH Healthy Families, AmeriHealth Caritas New Hampshire), North Carolina (AmeriHealth Caritas North Carolina and the Tailored Plans Alliance, Partners, Trillium Health Resources and Vaya; Oregon's Trillium stays Oregon's), Pennsylvania (Highmark Wholecare, AmeriHealth Caritas Pennsylvania/Northeast, Jefferson Health Plans EverWell), South Carolina (Medical Home Network), Texas (Community First, FirstCare), Utah (Health Choice Utah, SelectHealth Community Care), Virginia (Anthem HealthKeepers Plus, Sentara Community Plan), West Virginia (Highmark Health Options of West Virginia, The Health Plan of West Virginia, Wellpoint of West Virginia) and Wisconsin's BadgerCare HMOs (Chorus Community Health Plans, formerly Children's Community Health Plan; both Group Health Cooperatives; iCare; MercyCare; MHS Health Wisconsin). Humana Healthy Horizons "of" a state and Wellpoint with a state name are now recognized.

Fixed: "Cook Children's Health Plan", "Texas Children's Health Plan" and "Driscoll Children's Health Plan" never matched their rules (the apostrophe becomes a space when names are compared), and "EmblemHealth" written as one word didn't match. Not placed (no official list found yet): Tufts Health Together, Mass General Brigham Health Plan, Hennepin Health.

Tested: `test_reviewed_insurer_names_place_real_hospital_spellings` (13 more states). `make check`: `398 passed, 1 skipped`.

## 2026-11-14 — Verified in production: new look, phone layout, report details

After Cooper's push (GitHub commit "39", every changed file matched) and deploy, checked procedurescout.com in the browser: the home page top section is teal with the white Bricolage Grotesque headline and Plus Jakarta Sans text; Got a bill? has the teal page top; a real search (MRI of the brain near 89502) showed 50 places with the Filters button ("25 mi · All types · Lowest price") and in-person/online inside it, first result Saint Mary's Regional Medical Center at a $259 cash price. The Medicaid plans and hospital policies take effect at each state's next load (catalog and resolve steps); the price-file problem list appears in the next state reports.

## 2026-11-14 — Louisiana and Kentucky Medicaid plans ready

Insurers (D-047), from each state's own lists, ready before these states load: AmeriHealth Caritas Louisiana and Healthy Blue (Louisiana; formerly Amerigroup Louisiana, contract ends Dec 31 2026, so only placed in Louisiana), Humana Healthy Horizons (Humana's Medicaid plan), WellCare of Kentucky (Wellcare's Kentucky Medicaid plan) and "PHP by Molina" (Passport Health Plan). Sources in `payer_name_rules.csv` (Louisiana Department of Health notice, Kentucky's 2025 plan guide). A bare "AmeriHealth Caritas" stays the Delaware plan in Delaware and becomes the Louisiana plan in Louisiana. Because Wellcare now has a Medicaid plan, "Allwell" (always Wellcare's Medicare Advantage brand) is pinned to Medicare Advantage.

Tested: `test_reviewed_insurer_names_place_real_hospital_spellings` (LA and KY cases). `make check`: `398 passed, 1 skipped`.

## 2026-11-13 — Ready for the next states: Medicaid plans and hospital policies

Insurers (D-047), from each state's own Medicaid site, so the next loads place them on the first run: Hawaii's QUEST Integration plans (AlohaCare, 'Ohana Health Plan; HMSA, Kaiser and UnitedHealthcare Community Plan were already placed; https://medquest.hawaii.gov), Illinois's HealthChoice Illinois plans (CountyCare Health Plan, Cook County; "Blue Cross Community Health Plans" is BCBS of Illinois's Medicaid plan; Aetna Better Health, Meridian and Molina were already placed; https://hfs.illinois.gov). Indiana (Anthem, CareSource, Managed Health Services, Humana, UnitedHealthcare) and Iowa (Iowa Total Care, Molina, Wellpoint) were already covered. "'Ohana" is also an everyday Hawaiian word, so it is placed only in Hawaii.

Hospital policies (D-060): fixed Idaho's Intermountain row: it matched Boise's INTERMOUNTAIN HOSPITAL, a separate psychiatric hospital, while Intermountain's only Idaho hospital in its policy is Cassia Regional (pattern now `^CASSIA REGIONAL HOSPITAL$`). Fixed Colorado's Intermountain row, which missed Good Samaritan (Lafayette) and Saint Joseph (Denver). Added Kootenai Health with St. Mary's and Clearwater Valley (free to 250%, approved 05/05/2025), HCA's Idaho hospitals (Eastern Idaho Regional, West Valley; emergency care), OSF HealthCare in Illinois (free to 250%; 75%, 50%, 25% off to 300%, 350%, 400%) and Cook County Health's Stroger and Provident hospitals (CareLink: free to 250%, half off to 350%, for Cook County residents). 232 health-system rows. Idaho rows checked against the live Idaho hospital names; Illinois is not loaded yet, so the OSF and Cook County patterns will be checked when it is. Not added: St. Luke's (Idaho; up to 400% but no discount amounts), UI Health Care (up to 350%, no amounts), Eskenazi (clinic sliding fee only). Montana's Intermountain row (`^INTERMOUNTAIN`) likely matches none of its Montana hospitals (St. Vincent, Holy Rosary, St. James); fix when Montana loads.

Tested: `test_reviewed_insurer_names_place_real_hospital_spellings` (HI and IL cases, and "Ohana" not placed in Georgia). `make check`: `398 passed, 1 skipped`.

## 2026-11-14 — Easier to use on a phone

Cooper asked for the site to be extremely easy on a phone. Checked every main page at iPhone width (390px): none scrolls sideways. Changes:

- Search results (`app/search/page.tsx`, `lib/i18n.ts`, `app/globals.css` "Phone-friendly results"): before, in-person/online, distance, type and sort filled the first screen and the first price was below it. On phones they now fold into one "Filters" button showing a short summary ("25 mi · All types · Lowest price"); "How are you paying?" stays visible because it changes the prices. The first price now shows on the first screen. On computers everything stays visible as before (in-person/online moved down next to the other filters). Spanish words added.
- Result cards: Details, Directions and Email this to me sit on one row (each at least 44px tall); the email form opens on its own row.
- Home page on phones: less space above the headline, ZIP code and distance side by side, the online-visit buttons use the full card width.

Tested: `tsc --noEmit` passed; `npm test` passed; `npm run build` compiled. Screenshots at phone width (home, search, help paying, bill, how it works, bundles, providers, learn; page width 390px on all) and computer width (search).

Inner pages match the home page: a teal top section with white heading (`components/PageIntro.tsx`, used on Got a bill?, How it works, Learn and Whole procedure estimates; the For providers top section gets the same look with a coral "Claim your listing" button). Help paying keeps its green free-care look. Checked by screenshots at phone width (390px, no sideways scrolling) and computer width; `tsc --noEmit`, `npm test` and `npm run build` passed.

## 2026-11-14 — New home page look ("bold teal", Cooper chose option A)

Cooper found the site plain and picked option A of three mockups. `apps/web/app/globals.css` (block "Bold teal look"): the home page's top section is now deep teal with a white headline, the search and free-care boxes float on it, the coral search button glows, popular searches are see-through pills; the free-care strip under the menu is dark teal on every page; the current menu item is solid teal; cards lost their gray borders for soft shadows, with teal and coral edges on the two lower cards. New fonts, self-hosted from npm so no outside font service is used: Plus Jakarta Sans for text and Bricolage Grotesque for headings (`@fontsource/plus-jakarta-sans` 5.2.8, `@fontsource/bricolage-grotesque` 5.2.10, imported in `app/layout.tsx`). Text on teal keeps at least 4.5:1 contrast.

Tested: `npm run build` compiled; `tsc --noEmit` passed; `npm test` passed; `npm audit`: `found 0 vulnerabilities`. Checked by screenshots at computer and phone width (home and help-paying pages).

## 2026-11-14 — State reports name the failed price files

Each state's load report (`report` step, `reference/cli.py` `cmd_report`) now has a `price_file_problems` list: for the state's latest price-file run, every hospital file that failed to download, failed to load or had a problem, with the file name, address and reason (from `src.reference_reject`). Before, the reports showed only counts (Georgia "download_failed": 5, Florida pass 2: 8), so the failures could not be looked into. The next state reports will show them; Florida and Georgia show them after their next run.

Tested: `test_report_lists_which_price_files_failed`. `make check`: `398 passed, 1 skipped`.

## 2026-11-14 — Florida and Georgia loads: insurers and hospital names

The Florida (two passes, 126 price files, 184 million prices) and Georgia (72 of 77 price files, 62 million prices) loads finished with no failed steps (the website-step fix is in use).

Insurers placed from their most-used unmatched spellings (D-047, sources in `payer_name_rules.csv`): Florida files' plan codes "MGMCR", "MCRHMO", "MCRPPO" (managed Medicare, Medicare HMO/PPO) and "PFFS" (private fee-for-service, a Medicare Advantage type) are read as Medicare Advantage (`plan_resolver._TYPES`); Freedom Health and Optimum HealthCare (Florida Medicare Advantage plans, Elevance); Oscar's and Sunshine Health's marketplace plans (Ambetter from Sunshine Health); CareSource by its own name in its states (with a Medicare Advantage plan); Ambetter from Peach State; Aetna's POS plan; "Aetna First Health" is the First Health network. Unexplained network codes (Cigna "NBN", BCBS "PHS"/"MBN"), workers' compensation, prisons, combined "HMO/POS" rates and unknown local plans stay as written.

Health-system patterns checked against the live Florida and Georgia hospital names: fixed Baptist Health Jacksonville ("BAPTIST HEALTH MEDICAL CENTER - JACKSONVILLE", "BAPTIST MEDICAL CENTER  BEACHES") and Cleveland Clinic Weston ("CLEVELAND CLINIC HOSPITAL"). Added Tallahassee Memorial (free under 200%, AGB to 400%), Lakeland Regional (free to 200%, 80% off to 400% uninsured), NCH Naples (free to 200%, 75% off to 400%), Archbold (Georgia; 62-66% off at 200-325% for county residents) and HCA's Georgia hospitals (Memorial Health Savannah, Meadows, Satilla, Doctors Hospital of Augusta, Fairview Park) under HCA's company-wide emergency-care policy (228 health-system rows). Not added: Piedmont and Emory (their policy PDFs are blocked to automated reading; Piedmont's web page gives no income levels), Jackson Health and Nicklaus Children's (no income levels readable), Southeast Georgia Health (only a 2020 copy).

Tested: `test_reviewed_insurer_names_place_real_hospital_spellings` (FL and GA cases added). `make check`: `397 passed, 1 skipped`.

## 2026-11-13 — Website security warning fixed; more hospital policies for loaded and next states

Website (`apps/web/package.json`, `package-lock.json`): `npm audit` reported a high-severity PostCSS issue (GHSA-qx2v-qp2m-jg93 and related) through Next.js 15.5.28, which pins PostCSS 8.4.31. PostCSS is now set to 8.5.29 with an npm `overrides` entry (published 2026-10-05); Next.js is unchanged. `npm audit`: `found 0 vulnerabilities`; `npm run build` compiled; `npm test` and `tsc --noEmit` passed.

State laws re-checked: Oregon's 2026 change (HB 4040) only raised the insured pre-screening threshold to $1,500, with the same income levels, so the Oregon box stays correct; Maine's LD 1937 (free care to 200%, payments capped at 4% of income to 400%) matches the Maine box. Virginia, Indiana and Pennsylvania have no statewide income levels to show.

Hospital policies added (D-060, each from the hospital's own document; 223 health-system rows now): Alabama (live): Huntsville Hospital, DCH, Ascension St. Vincent's, USA Health and North Mississippi Health's Hamilton and Winfield hospitals; Arizona (live): Northern Arizona Healthcare and Yuma Regional; Florida: Cleveland Clinic Florida, UF Health, Baptist Health Jacksonville; Georgia: Children's Healthcare of Atlanta and Grady; Illinois: Northwestern Medicine, Rush, Lurie Children's, Carle and Endeavor Health; Kansas: Stormont Vail; Iowa: MercyOne; Kentucky: UofL Health and St. Elizabeth; Mississippi: North Mississippi Health Services; Michigan: Michigan Medicine, Munson Healthcare, Hurley; Minnesota and Wisconsin: HealthPartners, North Memorial; Pennsylvania: Children's Hospital of Philadelphia, St. Luke's University Health Network; Ohio: Cincinnati Children's, MetroHealth; Texas: UT Southwestern, Harris Health, UTMB; Washington: UW Medicine; Virginia: UVA Health; Oklahoma: OU Health, Saint Francis Health System. Checked against live hospital names in Alabama and Arizona. Skipped (no income tiers, or only an old or undated copy): Broward Health, Piedmont (would not open), Saint Alphonsus Idaho (tiers only for Oregon), UChicago Medicine (2020 summary), University of Kansas Health System, ARH, UMMC, University Health Kansas City (2019), Washington Regional, Tucson Medical Center, Hennepin Healthcare, University of Utah Health.

Tested: `make check`: `397 passed, 1 skipped`.

## 2026-11-13 — Washington, DC load: insurers and hospital policies

The DC load (4 price files, 6.0 million prices) finished; its "find websites" step still failed with the database check, because the running "load every state" run started before that fix was pushed. Later runs have the fix.

Insurers placed from DC's most-used unmatched spellings (D-047, sources in `payer_name_rules.csv`): DC's Medicaid plans by the DC Department of Health Care Finance's list (AmeriHealth Caritas DC, MedStar Family Choice, also Maryland's, and Health Services for Children with Special Needs), CareFirst BlueChoice and CareFirst Advantage (CareFirst's HMO and Medicare Advantage companies), "Aetna US HealthCare", "Cigna HealthCare Mid Atlantic" and "Private HealthCare Systems (PHCS)". Rental networks (NCPPO, MD-IPA), another state's Blue (Anthem in DC), "MCO" alone and VA programs stay as written.

Hospital policies (D-060): Children's National (free to 400% for DC, Maryland and Virginia residents of 6 months) and Howard University Hospital (free to 200%, discounts to 600%). MedStar's DC hospitals were already covered. Checked against DC's live hospital names.

Tested: `test_reviewed_insurer_names_place_real_hospital_spellings` (DC cases added). `make check`: `397 passed, 1 skipped`.

## 2026-11-13 — Health-system name patterns checked on the live site; Los Angeles insurers

Verified in production (browser, procedurescout.com): the Los Angeles insurance list (`/api/v1/plans` near Los Angeles) no longer shows Nevada-only insurers (Anthem Nevada, Select Health, Teachers Health Trust); 31 insurers, all California or national.

Checked every health-system assistance pattern against the hospital names loaded live in CA, CO, CT, DE, RI, VT, AZ, AR, AL and AK (`/api/v1/facilities/near`), and fixed the ones that missed or over-matched (`data/reference/assistance_policies.csv`): Cedars-Sinai Marina del Rey is listed as "CEDAR-SINAI"; the UCLA pattern caught Los Angeles County's Olive View-UCLA (a county hospital, not UCLA Health) and now names UCLA's own hospitals; UCHealth Memorial ("UCH-MEMORIAL"); HCA HealthONE hospitals ("HCA HEALTHONE ROSE", "HCA-HEALTHONE DBA SWEDISH..."); the UVM Medical Center ("UNIV. OF VERMONT - FLETCHER ALLEN"); Providence Kodiak ("...MEDICAL CTR"). No hospital is matched by two systems. Added for hospitals already loaded (D-060): UC San Diego Health and UCI Health (free to 400% uninsured), Loma Linda University Medical Center (free to 200%, then 25-85% of the Medicare rate to 400%), John Muir Health (free to 400% uninsured), MemorialCare (free to 250%, partial to 400%), Connecticut Children's (free to 250%, 45% off to 500%) and AdventHealth's Colorado hospitals (free to 250%). Not added: CommonSpirit's Colorado and California hospitals, Hartford HealthCare, Trinity Health Of New England, Children's Hospital Colorado and Denver Health (tiers not stated, or only an undated summary); Colorado's and California's state laws still show for them.

Tested: `make check`: `397 passed, 1 skipped`.

## 2026-11-13 — State hospital-bill laws for Ohio, Tennessee, Delaware and North Carolina

Implemented (`apps/web/lib/stateLaws.ts`, D-056, each from the state's own source): Ohio's Hospital Care Assurance Program (free basic hospital care for Ohio residents not on Medicaid at or below the poverty line; Ohio Administrative Code 5160-2-17), Tennessee's cap for uninsured patients (no more than 175% of cost at hospitals, surgery centers and outpatient imaging centers; Tenn. Code § 68-11-262), and Delaware's new law (SS 1 for SB 13, signed July 20, 2026: free care for residents to 300% of poverty, 75% off to 350%, 50% to 400%, insured or not), shown as starting January 1, 2027, and North Carolina's Medical Debt Relief program, which every eligible acute care hospital joined (50-100% off to 300% of poverty, applied automatically, no debt sales or credit reporting; ncdhhs.gov/medicaldebt), labeled as a state program. Now 20 states. Virginia's law (§ 32.1-137.010) sets screening and payment-plan rules but no income levels, so it is not shown. GO_LIVE's assistance-policy line updated to the real coverage.

Tested: `lib/stateLaws.test.mts` (official https source, both languages); `npm test` passed; `tsc --noEmit` clean.

## 2026-11-13 — Load fix (guessed websites) and insurers from the CO, CT, DE reports

Found in the load reports (CA pass 2, CO, CT, DE, all marked "Failure"): every state's "find websites" step stopped at the database check because the second website pass (sites guessed from hospital names) recorded no source. The prices, insurers and other steps still ran. Fixed: that pass now records its source (`reference/cli.py`), and a test checks that every load step names one (`test_every_reference_load_names_its_source`). CA pass 2's "catalog" error came from a run that started before migration 0027's code was pushed; runs started after the push don't have it.

Insurers placed from the reports' most-used unmatched spellings (D-047, sources in `payer_name_rules.csv`): Kaiser Permanente HMO and PPO plans (Colorado files' "Kaiser | Commercial|HMO", "Commercial (PPO)"; Kaiser sells both in Colorado, kaiserpermanente.org); "Denver Health" in Colorado is Denver Health Medical Plan; "Commercial|All Plans" means one rate for all plans; "MOLINA dba CONNECTICARE" is Molina (bought ConnectiCare in 2025, Molina 10-K); Health New England; "Health Options" in Delaware is Highmark Health Options; "Jefferson Health Plan" (singular); HealthSpring (Medicare Advantage, now HCSC). Named products (UnitedHealthcare Navigate, Anthem tiered networks, Colorado Option plans, "Indemnity"), behavioral carve-outs and unknown names (Peak Health) stay as written. Applied on each state's next load.

Tested: `test_reviewed_insurer_names_place_real_hospital_spellings` (CO, CT and DE cases added). `make check`: `397 passed, 1 skipped`.

## 2026-11-13 — More health-system assistance policies (228 system rows)

Implemented (`data/reference/assistance_policies.csv`, D-060, each from the system's own document): Texas Children's, Parkview (IN, OH), Baptist Health Kentucky (and Floyd, IN), Franciscan Missionaries of Our Lady (LA, St. Dominic MS), UK HealthCare (free to 300%; not UK King's Daughters), McLaren (MI; free to 400%, assets over $100,000 not eligible), Marshfield Medical Centers (WI; free to 200%, 75% off to 300%, 65% to 400%), Cone Health (NC; free to 200%, partial to 400%), Erlanger (TN; free to 300%), Lake Charles Memorial (LA; free to 138%, small per-$1,000 charges to 200%, AGB to 275%), Cook Children's (free to 400%), Covenant Health (East Tennessee; free to 200%, 90% off to 300%), University of Michigan Health-Sparrow (free to 300%), University Health San Antonio (free to 100%, 50% off to 175%, 25% to 250%), Children's Health Dallas/Plano (free to 200%, 85% to 300%, 70% to 400%), Geisinger (PA; free to 300%: the 2026 income table is 300% of the HHS guidelines), Hackensack Meridian Health and RWJBarnabas Health (NJ; free to 200%, then New Jersey's sliding share). Then: Mass General Brigham (MA; free to 150%, 85% to 250%, 70% to 300%; Wentworth-Douglass NH free to 250%), Beth Israel Lahey Health (MA; free to 400%), WVU Medicine (WV; free to 200%), Dartmouth Health (NH, VT; free to 250%, 75/50/40% to 400%), MaineHealth (Maine residents; free under 200%), UVM Health Vermont (free to 250%, 40% off AGB to 400%), Brown University Health (RI; free under 200%, 90% off outpatient to 300%), Legacy Health (OR, WA; free to 300%, 75% to 400%), OHSU (free under 300%, 65% to 400%), Main Line Health (PA; free to 300%, 86% to 500%), Scripps (free to 250%), Cedars-Sinai and Huntington Hospital (free to 400%, sliding to 600%), Stanford Health Care (free to 400%), UCLA Health (free to 400%, partial to 450%), Bayhealth (DE; free to 300%, 50% to 350%), Beebe (DE; free to 200%, 59% to 400%) and Hawai'i Pacific Health (free to 200%, 85% to 400%). Nevada's St. Rose Dominican hospitals already have their own rows. AnMed (SC, GA residents; free to 200%, 85% to 300%, 75% to 400%), Spartanburg Regional (SC; free to 200%), Phoebe Putney (GA; free to 200%, 58-97% off to 400%) and Northeast Georgia Medical Center (free to 300%, 75% to 400%), Methodist Health System Dallas (free to 200%; at most 10% of charges to 500% when bills are large), Riverside Health System (VA; free to 200%, 75% off to 400% uninsured) and Bronson (MI; free to 200%, 90/80/75% to 350%). WMCHealth (NY; uninsured free to 400%) was added from its 2026 New York uniform application; New York's state minimum is not yet a rule here. Every name pattern was checked to compile as a PostgreSQL regular expression (word boundaries use `\y`, not `\b`). Parkland, Renown, Queen's, Sharp, Sarasota Memorial and Nebraska Medicine (no clear income tiers, or only a 2016 policy), ChristianaCare (its summary and policy disagree), Lee Health (summary uses 2021 figures), Roper St. Francis (only a 2022 copy opened), Deaconess (no tiers), Northwell (no discount levels beyond New York's state rule), Lehigh Valley (addendum without tiers), Willis-Knighton (document would not open) and Trinity Health Michigan (charity adjustments of 67-78% at 200% and below, unclear) are not added. Not yet checked against the live hospital names: the computer link was down.

Tested: `make check`: `396 passed, 1 skipped`.

## 2026-11-12 — Health-system assistance policies; 69 regional insurers

Implemented:
- A financial assistance policy row can cover every hospital of a health system in a state ("system:AZ:^BANNER", matched on the hospital's CMS name; a hospital's own row wins) (`catalog.load_assistance_policies`). Added from each system's own document (D-060): Banner Health (all Banner hospitals except California: AZ, CO, WY, NE; free under 200% of poverty level, 75% off to 300%, 50% to 400%), Kaiser Permanente California (free to 200%, 50% off to 400%), Sutter Health (free to 400% for the uninsured), Providence Alaska Medical Center and Kodiak (free to 300%, 75% off to 350%). Later the same day: HonorHealth (Arizona; free to 200%, 87% off to 400%), AdventHealth (FL, GA, KS, KY, WI; free to 250%), Wellstar (Georgia; free to 125%, then 97%, 90%, 80% off to 300%), Ochsner (LA, MS; free to 200%; Ochsner LSU Health excluded, it has its own policy) Intermountain (UT, ID, CO, MT; free to 250%), Novant Health North Carolina (free to 300% uninsured), Corewell Health Michigan (free to 250%) Sanford (SD, ND, MN, IA; free to 225%, sliding discount to 375%), Atrium Health (NC, SC, GA, AL residents; free to 300%, partial help to 400%), UPMC Pennsylvania (free to 300% uninsured, 90% off to 400%; not UPMC Washington or Greene), Baylor Scott & White (Texas; free to 200%), CHRISTUS (TX, LA, NM; free under 300%, 2021 summary), Henry Ford (Michigan; free to 250%, sliding to 400%), Mayo Clinic (MN, AZ, FL, WI, IA; free to 200%, about 50% off to 400%), Essentia (MN, ND, WI; free to 200%, 50% off to 300%), Avera (SD, MN, IA, NE; free to 250%, up to 90% off above), Penn State Health (Hershey, Hampden, Lancaster; free to 300%), Cleveland Clinic Ohio (free to 250%, AGB to 400%), Texas Health Resources (free to 250%, 95% off to 500%), IU Health (free to 200-300% by household), Inova (free to 400%), Sentara Virginia (free to 300%, 80% off to 400% uninsured), MedStar (MD, DC; free under 200%, reduced to 400%), Duke (free to 200%, sliding to 300%), Advocate Illinois and Aurora Wisconsin (free to 300%), UCHealth Colorado (free to 250%), Providence Oregon and Washington (free to 300%, 75% off to 400%) MultiCare Washington (free to 300%, 95%-70% off to 500%), Ascension (WI, TX, IL, TN, IN, OK, KS, Sacred Heart FL; free to 250%, discounts to 400%; former Ascension Michigan hospitals under Henry Ford's summary), Bon Secours (VA, SC) and Mercy Health (OH, KY) (free to 200%, sliding to 400%), CommonSpirit CHI hospitals (NE, IA, ND, MN, KY, TX, AR, TN; Finance G-003 effective July 1, 2026: free to 200%, AGB to 400%), HCA (HCA Florida, HCA Houston and Medical City, TriStar, LewisGale; emergency care free under 200%, capped at 4% of income to 400%), UnityPoint (IA, IL; free to 200%, then 65%, 45%, 25%, 5% off to 400%), Norton (KY, IN; free to 350%) and Froedtert (WI; free to 250%). Also Yale New Haven Health (CT, Westerly RI; free to 250%, 65-75% off to 550%), BayCare (free to 250%), Baptist Health South Florida (free to 300%, income up to $75,000), Memorial Healthcare System (free to 200%, 79-90% off to 400%), Tampa General (free to 300%), Northside Georgia (free to 300%), HealthONE Colorado (HCA; free to 250%), Houston Methodist (free to 200%, AGB to 500%), University Hospitals Ohio (free to 250%), BJC (MO, IL; free to 200%, 80% off to 300%), Saint Luke's Kansas City (free to 200%, small co-pays to 300%), ECU Health (free to 300%, 50%/25% to 400%), WakeMed (free to 300%), MUSC (free under 300%), INTEGRIS (free to 200%), UAB (free to 200%, discounts to 400%), M Health Fairview (free to 200%, about 54-59% off to 400%), Penn Medicine (free under 300%), Jefferson Health (PA, NJ; free to 200%, partial to 500%), ProMedica (OH, MI; free under 200%, reduced to 400%), Kettering (free to 250%, 80% off to 400%), Ballad Health (TN, VA; free under 225%, sliding to 450%), Methodist Le Bonheur (TN, MS; free to 200%, 90%/80% to 250%), CommonSpirit (Dignity Health) Phoenix-area hospitals, Alaska Regional Hospital (HCA) and Phoenix Children's (free to 225%, AGB to 400%). Name patterns were checked against the hospital names on the live site ("CHI-ST VINCENT INFIRMARY" led to matching CHI with a hyphen too; Tucson's unrelated St. Joseph's is not matched) (e.g. "HONOR HEALTH JOHN C. LINCOLN", "CALIFORNIA PACIFIC MEDICAL CTR"). Baptist Health Arkansas and Mercy were checked but their documents give no income limits, WellSpan's and Johns Hopkins' summaries give no income limits, Memorial Hermann's, UNC Health's, Orlando Health's Trinity Health Michigan's, Baptist Memorial's, OSF's, CentraCare's, Gundersen's, UAMS's, Valleywise's, Tenet's, Abrazo's, Vanderbilt's, CoxHealth's, Carilion's, Allina's, UW Health's, AHN's, Ohio State's and Nationwide Children's do not say clearly which level is free, and Piedmont's and OhioHealth's documents could not be opened, so they are not added.
- 69 regional and Medicaid health plans by their own names (Priority Health, HAP, Medica, HealthPartners, UCare, Geisinger, UPMC, Fidelis, Healthfirst, EmblemHealth, PacificSource, Moda, Superior HealthPlan, Sentara, Wellpoint/Amerigroup, the Centene state plans and more), each with its source; names other organizations share (Presbyterian, Meridian, Network Health, Trillium, Magnolia, Optima, HAP, GHI/HIP, "First Choice") only in the plan's states. Aetna Better Health is Aetna's Medicaid plan; Molina and UnitedHealthcare Community Plan spellings in any state. Texas Medicaid's STAR program names are read as Medicaid.

- The load report now lists the 25 most-used unmatched insurance spellings for each state (`unresolved_by_state`), so each state's names can be added from its own hospitals' files.

Tested: `test_health_system_policy_covers_its_hospitals_in_a_state`; `test_new_spellings_are_matched_only_when_certain` (per-state list); `test_regional_insurers_by_their_own_names` (Florida's Health First and New Jersey's Hackensack Meridian stay unmatched). `make check`: `396 passed, 1 skipped`.

## 2026-11-12 — Regional insurers for the next states (CO, CT, FL, GA)

Ahead of those states' loads: Peach State Health Plan (its "Managed Medicaid" spelling is already in loaded files), Sunshine Health, Simply Healthcare, AvMed, Capital Health Plan, ConnectiCare, Rocky Mountain Health Plans, Denver Health Medical Plan and Colorado Access, each matched only by its own name and only in its state (sources in `payer_name_rules.csv`). Test case added to `test_state_medicaid_programs_by_their_names`. `make check`: `394 passed, 1 skipped`.

## 2026-11-12 — Nevada employer plans and Select Health limited to their states

Seen live: Los Angeles listed Nevada's "Teachers Health Trust" and "Select Health (Intermountain)". 28 Las Vegas-area employer and union plans are now placed only in Nevada hospitals, and Select Health in Utah, Idaho, Nevada and Colorado (`payer_states.csv`; selecthealth.org). Applied on the next state load. `make check`: `394 passed, 1 skipped`.

## 2026-11-12 — Every state's own Medicaid program

Implemented: 45 state Medicaid programs (`payers.csv`, `payer_states.csv`, `payer_name_rules.csv`), matched in their own state's hospitals by the state's name ("Ohio Medicaid", "Medicaid-Texas") or program name (TennCare, MassHealth, Apple Health, SoonerCare, MO HealthNet, BadgerCare, HUSKY, Health First Colorado, Denali Care and others; medicaid.gov state overviews). A plain "Medicaid" stays as the hospital wrote it.

Tested: `test_state_medicaid_programs_by_their_names` (another state's program name is not matched). `make check`: `394 passed, 1 skipped`.

## 2026-11-12 — Every state's Blue Cross Blue Shield company (D-062)

Implemented (`data/reference/payers.csv`, `payer_name_rules.csv`, `payer_states.csv`; `plan_resolver.NameRule.states`):
- 43 more Blue Cross Blue Shield companies, each limited to its own states (BCBSA company list): the 11 other Anthem states, Florida Blue, HMSA, the HCSC plans (IL, MT, NM, OK, TX), Horizon, CareFirst, Wellmark, Premera, Regence, Highmark (West Virginia, Pennsylvania), Independence, Capital, Excellus, Anthem/Empire (New York), Blue Cross of Idaho, both Kansas plans and the rest.
- Where a state has one Blue company, a hospital's plain "BCBS"/"Blue Cross" means it; where it has two (CA, ID, KS, MO, NY, PA, VA, WA) only the company's own name is matched. Naming rules can be limited to states (`states` column).
- The federal employee plan ("BCBS FEDERAL", "FEP") is matched in every state.

Tested: `test_plain_blue_cross_is_the_states_own_blue_company` (12 states, including the two-Blue states staying unmatched); three earlier "never guessed" cases (Delaware, Arkansas, Arizona) now go to that state's only Blue company. `make check`: `393 passed, 1 skipped`.

## 2026-11-12 — Insurance names per state; California insurers (D-062)

Found in Cooper's California load report: California hospitals' "Blue Cross" and "Anthem" rates were matched to Anthem Nevada (one spelling could mean only one plan nationwide), and the biggest unmatched names were Blue Shield of California and the Medi-Cal plans.

Implemented:
- Migration `0027_state_plan_alias.py`: `ref.plan_alias.state_code` ('' = every state) and `ref.payer.only_states`. Reviewed and automatic matches of one-state insurers are saved for their state(s) only (`catalog.load_payer_states`, `catalog.load_payer_aliases`, `plan_resolver.resolve_new_spellings`); old every-state automatic matches of one-state insurers are removed and matched again per state.
- `plans.Spellings`: search, the nearby insurance list, "not sure which plan", the "all plans" fallback and bundle estimates match each price as spelled in its hospital's state (`search.py`, `plans.py`, `bundles.py`, `search_routes.py`).
- Naming rules for one-state insurers apply only to that state's hospitals, so "Blue Cross" is Anthem Blue Cross in California and stays unmatched elsewhere.
- California: Anthem Blue Cross (California), Blue Shield of California (incl. Blue Shield Promise), Medi-Cal fee for service, L.A. Care, IEHP, CalOptima and 12 more county Medi-Cal plans (DHCS list); Health Net and Kaiser plan kinds; Molina, Kaiser, SCAN, Alignment, Aetna and Cigna California spellings. Medi-Cal, Healthy Families, Covered California, "Senior" and "65 Plus" are read as plan kinds; PACE, "non-contracted" and "supp" are left out.

Tested: `test_one_state_insurer_spellings_count_only_in_its_state` (a one-state insurer's spelling stops counting for another state's hospital in search and the nearby list, and counts again when its state is added); `test_reviewed_insurer_names_place_real_hospital_spellings` now resolves each state's real spellings in that state (AL, RI, DE, VT, AR, AZ, CA; 27 California spellings). `make check`: ruff, mypy clean, `392 passed, 1 skipped`.

Not done: deployed; the next state loads apply it (each load's catalog step rewrites the reviewed matches per state).

## 2026-11-12 — Insurer names for Arkansas and Arizona (D-047)

From the real insurer and plan names published by Arkansas and Arizona hospitals on procedurescout.com (Cooper's load reports):

Implemented (`data/reference/payers.csv`, `payer_name_rules.csv`, `payer_states.csv`, `packages/ingest/procedurescout_ingest/plan_resolver.py`):
- 14 new insurers: Arkansas Blue Cross and Blue Shield, Health Advantage, QualChoice, the four Arkansas Medicaid PASSEs (Arkansas Total Care, Summit Community Care, Empower, CareSource), Arkansas Medicaid; Blue Cross Blue Shield of Arizona, Health Choice Arizona, Mercy Care, Banner University Health Plans, Arizona Complete Health, Arizona Medicaid (AHCCCS fee for service). All one-state (`payer_states.csv`). 28 new or widened naming rules, each with its source.
- Naming rules can name a plan ("AHCCCS Molina" is Molina's Medicaid plan) or require the plan text to say the kind of plan (short names such as "Empower", "Summitt", "MEDIPAK").
- The kind of plan is also read from the insurer text when the plan text is a code ("ARKANSAS_BLUE_MEDICARE | 344_1" is Medicare Advantage, never "all plans").
- AHCCCS, "community plan" and PASSE mean a Medicaid plan; "care advantage" and "mcare" mean Medicare Advantage; "CONTRACTED" (Mercy's files) is ignored; "/" and "-" separate words.
- Safer one-state rule: a one-state insurer's automatic match is kept only while every hospital that writes that spelling is in its state (matches are shared by all hospitals, so a Missouri hospital's "Care Source | Medicaid" can never get Arkansas's PASSE).
- Generic names ("Blue Cross", "Medicaid", "Health Choice") stay unmatched: they name a different insurer in each state.

Tested: 47 Arkansas/Arizona spellings added to `test_reviewed_insurer_names_place_real_hospital_spellings` (placed or deliberately left unmatched); `test_one_state_insurers_are_matched_only_in_their_state` (Arkansas Medicaid never matched from a Nevada hospital). `make check`: ruff, mypy clean, `391 passed, 1 skipped`.

Not done: Alaska (only a few hospitals' names seen so far: Premera, Moda, Aetna); applies to live data on the next state load.

## 2026-11-12 — State laws on hospital bills (D-056)

Implemented: Help paying shows the person's state's law on hospital bills for 16 states: Nevada (30% off for some uninsured stays), California (Hospital Fair Pricing Act, 400% FPL, Medicare/Medi-Cal cap), New York (PHL 2807-k(9-a)), New Jersey (115% of Medicare under 500% FPL), Illinois (Uninsured Patient Discount Act, 20% of income cap), Colorado (Hospital Discounted Care, 250% FPL), Maryland (HG 19-214.1), Washington (RCW 70.170.060), Oregon (ORS 442.614), Connecticut (CGS 19a-673), Vermont (18 V.S.A. 9482), Rhode Island (216-RICR-40-10-23.14), Maine (22 M.R.S. 1716-A), New Mexico (Patients' Debt Collection Protection Act, 200% FPL), Massachusetts (Health Safety Net, 150%/300% FPL), Minnesota (Minn. Stat. 144.589, under $125,000). Each is from the state's statute, regulation or agency page, linked on the page, in English and Spanish (`apps/web/lib/stateLaws.ts`, `app/help-paying/page.tsx`).

Tested: `lib/stateLaws.test.mts` (every entry has an official https source and both languages); `npm test`, `tsc` clean; browser check: the Nevada box shows for a Las Vegas ZIP.

## 2026-11-12 — Live check after deploy; two fixes

Checked on procedurescout.com after Cooper's push (deployed): card-reader files served (`/ocr/worker.min.js` 200), page counting answers 204, "birth" suggests "Vaginal birth (hospital stay)" with its explanation, the pediatrician type exists, insurance near Birmingham lists Blue Cross Blue Shield of Alabama and Viva Health plans from the new naming rules.

Fixed:
- A bundle ("vaginal-birth-complete") was offered in the search box as if it were a service; suggestions now list services only (`search.suggest`); test added to `test_childbirth_is_findable_in_plain_words_with_an_explanation`.
- "SilverSummit Healthplan (Centene) · Medicare Advantage" was listed near Birmingham: Nevada's reviewed "Centene" spellings made the automatic rule treat Alabama's "Centene | Medicare Advantage" as Nevada's plan. Insurers that only cover one state (`data/reference/payer_states.csv`) now get spellings automatically only from their own state's hospitals, and earlier wrong automatic matches are removed on the next load (`plan_resolver.py`); `test_one_state_insurers_are_matched_only_in_their_state`. Full suite `391 passed, 1 skipped`.

## 2026-11-12 — Accessibility check of the new features

- axe-core (WCAG 2.0/2.1 A and AA) on the home page with the insurance and facility-type menus open, results with the whole-cost panel, details, email form and plan tips open, and Help paying, at 1280 px and 390 px: no violations.
- Found and fixed: the insurance list could only be used with a mouse. Arrow keys, Enter and Escape now work, with `aria-activedescendant` for screen readers (`components/InsurancePicker.tsx`); checked in a browser (ArrowDown twice + Enter picked "Sample Health PPO").

## 2026-11-12 — More hospitals found; insurer names for AL, RI, DE, VT

Why only 3 of 17 Vermont hospitals: the website hints (DoltHub) list only 10 Vermont hospitals, some with old addresses, and a health system's cms-hpt.txt names its sister hospitals in ways that matched none of ours.

Implemented:
- Discovery reads the header of each listed location's price file when its name matches no hospital; when the header's address gives exactly one hospital's street number and ZIP in the state, the name is saved as an approved alias (D-058's evidence) and that hospital gets its prices; a match in another state records that hospital's website for its own run (`discovery.discover(head=)`, `cmd_discover`).
- Website hints also try the price page's own site from the same list (`website_verify.dolthub_candidates`).
- Insurer names: reviewed naming rules (`data/reference/payer_name_rules.csv`, D-047) and 17 new insurers (`payers.csv`) for the loaded states; the resolver understands more plan wordings and never matches workers' comp, transplant, behavioral, prison, VA or out-of-state contracts (`plan_resolver.py`). The rules run on every state's load, for all states' spellings. Spellings were read from the live site's per-hospital plan lists (`/v1/facilities/{id}/plans`) for Alabama, Rhode Island, Delaware and Vermont.

Tested: `test_a_listed_location_is_matched_by_its_price_file_address`, `test_reviewed_insurer_names_place_real_hospital_spellings` (35 real spellings, incl. ones that must stay unmatched); full suite `389 passed, 1 skipped`; ruff, mypy clean.

- Hospitals on no website list: likely domains are tried from each hospital's name ("Northeastern Vermont Regional Hospital" → nvrh.org, "Copley Hospital" → copleyvt.org), 16 at a time within 10 minutes per state, and accepted only by the usual cms-hpt.txt / price-file header checks (`website_verify.guess_origins`, `guessed_candidates`, `cli._fetch_hpt_many`); `test_hospitals_on_no_list_are_found_by_likely_domains`. All 7 missing Vermont hospitals' real domains are among the guesses.

## 2026-11-12 — Cooper's list: prices explained, whole cost, childbirth, online visits, email, analytics, card photos

Implemented:
- Several prices for one plan explained: published files' `billing_class`, `modifiers`, `other_codes` are now read (`price_store.py`); the headline is the hospital's part and the doctor's part is shown beside it (`pricing._parts`, `doctor_fee`); a card shows lowest–highest when several rates exist; the details list is grouped by part with plain notes, percentages explained ("24.99% of the hospital's total bill, not a set dollar amount") and duplicates shown once (`components/PriceDetails.tsx`). The "what you'd pay" estimate is shown only from one clear rate.
- "Add up the whole cost" checkboxes on result cards for services with a bundle (`components/WholeCost.tsx`); bundles priced by part, for a plan or "not sure which plan", with a total range (`bundles.py`). Medical bundles approved and added: colonoscopy, upper endoscopy, vaginal birth, C-section, MRI of the brain, cataract surgery (D-061; migration 0025 lets a bundle list one code for two parts).
- Childbirth and children's care: 14 new services (vaginal birth, with complications, C-section with complications, newborn care, epidural, doctor's pregnancy care, pregnancy ultrasounds, newborn exam, well-baby/child/teen checkups), 53 everyday words ("birth", "having a baby"…), explanations shown in suggestions and on results; services always before billing codes; exact words rank first; codes named in plain English (`code_names.py`).
- Every major kind of care: 19 new provider types (pediatrician, community health center, pharmacy, midwife, birth center, general surgeon, neurosurgeon, speech/occupational therapy, dietitian, acupuncture, ABA, addiction treatment, dialysis, infusion, home health, hospice, nursing home, medical equipment) and 33 national-list mappings, incl. nurse practitioners and marriage & family therapists.
- Online visits: "In person / Online (video visit)" on the home form and results page, an online-visits card on the home page; online search covers the whole state (`search.py`).
- Fixed: after "Change", "Search prices" kept the form open.
- "Email this to me" (`price_email.py`, `email_routes.py`, `components/EmailMe.tsx`).
- Owner analytics at `/admin/analytics` (`site_stats.py`, `analytics_routes.py`, migration 0026): visitors, page views, devices, languages, referrers, searches by kind, most searched, searches with no prices, searches by state, emails sent; places, price files by state, kinds of care; provider accounts, claims, pages, prices, specials, reviews, requests, reports.
- Read an insurance card photo on the device (`lib/cardRead.ts`, tesseract.js served from `/ocr`, copied by `scripts/copy-ocr.mjs` before each build).
- D-061: Claude approves services, words, explanations and bundles from official code definitions.

Tested: `test_doctor_part_is_shown_beside_the_hospital_part_not_as_the_price`, `test_a_bundle_prices_the_doctor_and_hospital_parts_from_their_own_rows`, `test_childbirth_is_findable_in_plain_words_with_an_explanation`, `test_online_visits_are_found_anywhere_in_the_state`, `test_email_this_to_me`, `test_email_this_to_me_through_the_api`, `test_visits_are_counted_once_per_visitor_per_day_without_addresses`, `test_owner_sees_the_analytics_page`, `lib/cardRead.test.mts`; full suite `387 passed, 1 skipped`; ruff, ruff format, mypy, tsc clean; `next build` compiled; browser check at 390 px (preview data): card photo read in about 2 s and matched the insurer and plan type, whole-cost total updates with the boxes, details grouped by part, email sent message, online toggle, Change → Search shows results, no page errors, no sideways scrolling.

Not done yet: matching insurer spellings (incl. Medicare names) for Alabama, Rhode Island, Delaware and Vermont (D-047); Vermont load found websites for only 3 of 17 hospitals (see chat).

Deployed / verified in production: not yet.

## 2026-11-12 — Help people find their insurance plan (Cooper: "15 options came up and I don't know which one I belong to")

Implemented:
- The insurance list only shows insurers that places near the person's ZIP (or location) published prices for: `GET /v1/plans` and `/v1/payers/suggest` take `lat`/`lng` (`plans.nearby_published`, `plans.plans_near`, `search.payer_suggestions(facility_ids=)`), reading the new published-only view `price.published_payer` (migration `0025_published_payers.py`).
- The list is grouped by insurance company with its plans underneath, and "Not sure which plan? See the range for <company>" first. That searches all the company's approved work and individual plans (`search(payer_id=)`, `plans.insurer_spellings`), shown as a lowest–highest range per place with a labeled note; Medicare Advantage and Medicaid plans are left out of the range (their rates are much lower). No "what you'd pay" estimate is shown for a range.
- "How do I know which plan I have?" under the box: 7 short tips on reading an insurance card (company, PPO/HMO/EPO/POS, Medicare, Medicaid, Marketplace, federal employees, call member services). English and Spanish.
- The results page uses the same picker instead of a list of every plan in the country (`app/search/page.tsx`, `components/InsurancePicker.tsx`).
- Not done (needs Cooper's decision): reading a photo of the card. See the chat of 2026-11-12.

Tested: `test_insurance_picker_lists_only_insurers_near_the_person`, `test_not_sure_which_plan_shows_the_insurers_range`, `test_api_plans_and_plan_search` (updated); full suite `379 passed, 1 skipped`; ruff, ruff format, mypy, tsc clean; `next build` compiled; browser check at 1280 px and 390 px (preview data): grouped list, "not sure" choice, range "$423–$453" with note, plan tips open, no page errors, no sideways scrolling.

Deployed / verified in production: not yet.

## 2026-11-12 — Search form changes and coral accent (Cooper's requests)

Implemented (website, API):
- "Type of facility" with "All facility types"; several kinds can be ticked at once (`components/TypePicker.tsx`; `search.py` takes a comma list; `/v1/services?provider_types=`).
- "Search within" distance on the home form (5/10/25/50/100 miles).
- "How are you paying?" on the home form, with an insurance picker (`components/InsurancePicker.tsx`) so insurance prices show on the first results page.
- In insurance mode, a place with no rate listed for that insurance shows its cash price with a note ("no price listed for your insurance"), and "Cash price is lower" when cash beats the insurance rate (`FacilityResult.no_plan_rate`, `ResultCard.tsx`). Hospital files don't say whether a place accepts an insurer, so the site never claims it doesn't.
- Free care is labelled "Not a loan or credit card. Nothing to pay back." everywhere, with a "What is this?" link to a short explainer on Help paying (`/help-paying#what`).
- Government and .org site names in Help paying and Got a bill? are links that open in a new tab (`components/ExtText.tsx`).
- Coral from the logo used for the search button, eyebrows, the lowest-price card and badge (`globals.css` `--accent*`; coral text uses darker shades for contrast).

Tested (this session): `test_insurance_search_shows_cash_when_no_rate_for_that_insurance`, `test_several_kinds_of_care_in_one_search`; full suite `377 passed, 1 skipped`; ruff and mypy clean; `tsc` clean; `next build` compiled; preview crawl at 1280 px and 390 px: no page errors, no sideways scrolling, type menu 6 checkboxes, help-paying explainer opens from `#what`.

Deployed / verified in production: not yet (needs Cooper's push).

## 2026-11-12 — Upload hardened before the next all-states run; logo; first approved assistance policies

**Upload (Cooper: "anticipate anything that could go wrong")**
- One file's trouble no longer ends a state: `price_files.check_price_files` wraps every hospital; any error (storage, a dropped live connection, an unexpected file) is recorded as `file_failed`, both connections are reset (a dropped one reconnects), and the next hospital is read. Three failures in a row wait 30 s to 10 min; eight stop the state cleanly ("run again"). Tested: `test_one_files_trouble_never_stops_the_state`, `test_files_failing_in_a_row_wait_then_stop_cleanly`, `test_a_dropped_database_connection_reconnects` (kills a real connection).
- The live run saves after every hospital and before each download (no transaction open during a 40-minute download): `test_the_live_run_saves_after_each_hospital`.
- A slow server can't hold a run: 40-minute cap per download (`test_a_slow_download_is_stopped`). Disk check scales with the file (3× its size). The work database is emptied (TRUNCATE) before each file.
- Map locations: chunks of 2,000, saved one by one, four sent at a time, with a time limit; when the Census geocoder is down or time runs out, places get their ZIP location now, marked `census_zcta_deferred`, and the exact address is tried next run; one-address-at-a-time fallback only for under 200 addresses (`test_geocoding_in_saved_chunks_with_retry_next_run`).
- `load-all-states.yml` rewritten as a chain: each run loads one state and starts the next (the old matrix stalled on "Queued"); a state whose price files didn't all get tried (no "done" note) or whose offices failed is run again, up to 4 passes; one state's trouble never stops the others; every step has a time limit (325 of 350 minutes), so "Start the next run" always runs; the national provider list is downloaded once (resumable, retried) and cached for later states; its monthly link is found automatically. The chain's shell logic was run here for 7 cases (finished, unfinished, offices failed, pass 4, last state, offices done, monthly).
- `load-state-production.yml`: same limits, retries and geocode step.

**Logo:** original mark chosen by Cooper (option C of several): a map pin with a coral medical cross on the brand teal (`components/Icons.tsx`); browser-tab icon `app/icon.svg`, `app/favicon.ico` (16/32/48), `app/apple-icon.png` (180). Checked on light and dark tabs.

**Assistance policies (D-060):** all 13 Nevada drafts checked against each hospital's own document and approved as `Claude (delegated by Cooper, D-060)`; Renown and Banner corrected to their exact published tiers; UMC copays and residency, HCA emergency-only noted. Then 19 Alabama hospitals from their own policies: UAB (University Hospital, Medical West, five St. Vincent's; 2026 policy), Huntsville Hospital Health System (Huntsville, Marshall, Decatur Morgan, Athens Limestone, Helen Keller), Infirmary Health (Mobile Infirmary, Thomas, North Baldwin), USA Health (University, Children's & Women's, Providence) and Jackson Hospital. Then 14 in Rhode Island, Delaware and Vermont (Brown University Health, Care New England, ChristianaCare, Bayhealth, UVM Health, Rutland). 46 approved in all; they reach the live site with the next state load (the catalog step loads the whole file). Hospitals that publish no income limits (Valley Health System in Las Vegas, Southeast Health in Dothan) stay "not reviewed" (never guessed).

Full run: `375 passed, 1 skipped`; ruff, mypy, tsc clean.

## 2026-11-12 — Full go-live check, part 2

- **Live API checked** (through the website, as visitors call it): services, kinds of care, suggestions (including script text), ZIPs (good, unknown, invalid), cities, nearby, plans, insurer names, bundles, help-paying message and health centers, and searches by service, code, list price, insurance and online, plus bad inputs (unknown service, out-of-range location). All answered correctly; only speed was a problem (fixed in part 1).
- **Price accuracy:** North Vista Hospital's own file (`649HOS47_NorthVistaHospital_standardcharges.json`, read in the browser up to the 50 MB limit) for CPT 45385 shows discounted cash 1301, gross 3686.44 and Aetna Commercial 1210 / Aetna Medicare 1301.6. The live site shows exactly $1,301, $3,686.44 and $1,210 (to $1,301.60).
- **Staff link:** `MeOut.staff`; the account page shows "Staff review" links for staff. Review pages opened in a browser without a sign-in go to the account page (sign-in / authenticator) instead of JSON (`main._review_pages_in_a_browser`).
- **A place's service list:** `/v1/services?provider_types=` and the facility page show only services that kind of place offers (a hospital listed Botox and braces). This found 17 core services with no kinds of care in `service_catalog.csv` (MRI, CT, colonoscopy, blood tests, Botox, filler...); filled in, and `test_every_service_names_the_kinds_of_care_that_offer_it` keeps it so. The live catalog updates with the next state load (its catalog step).
- **Sitemap** split into files of 40,000 (`app/sitemaps/sitemap.ts`), listed at `/sitemap.xml`; built against a stand-in API with 54,120 addresses: 2 files (40,000 + 14,120).
- **CI** now builds and tests the website (`website` job, passed on GitHub). **Uptime:** `site-check.yml` runs every 15 minutes.
- **Help paying (live):** the check works (Medicaid and marketplace limits match 2026 guidelines, health centers, Nevada 30% law), but no hospital policy is approved yet, so every hospital says "not reviewed" (decision Q37 for Cooper).
- **Spanish (live)** search page fully translated.
- Tested: full run `369 passed, 1 skipped` with the local settings and again with CI's exact settings; ruff, mypy, tsc and `npm test` clean.

## 2026-11-12 — Full go-live check, part 1 (Cooper: "test everything")

- **Repo vs GitHub:** a fresh clone of GitHub (commit 9b08240) matches this workspace file-for-file (code, workflows, data). The fresh clone passes ruff, mypy, `365 passed, 1 skipped`, `npm test`, and the website build with `RENDER=true`.
- **Emails sent many times (live, Cooper got 8):** `send_pending` ended with `DELETE FROM prov.outbox ...`, which the hosted portal role may not do (`permission denied for table outbox` in the Render log). That undid the "sent" marks, so the 5-minute retry re-sent each email for an hour. Fix: the clean-up moved to `mailer.delete_old_sent`, run by `prune-published` (owner) after each load.
- **Root cause, tests ran as the owner:** every API test client ran as the database owner, while the hosted site uses `ps_api` (search) and `ps_portal` (portal). Tests now switch to those roles (`conftest.as_role` and `api_conn_for`; `scripts/db_init.sql` grants the roles to `ps_owner` so tests can switch). The mailer test and the real-commit email test now run as `ps_portal`, and both fail on the old code with the live error.
- **Review pages were off on the live site:** `ADMIN_DATABASE_URL` was never set, so `/admin/*` returned 404 and nobody could approve provider prices, listing requests, wrong-price reports or new services. Now: the review pages use the owner connection hosting already provides (`settings._api_url_from_parts`), and `OWNER_EMAILS` (Render setting) makes those emails admin reviewers on their first sign-in with the email link and authenticator app (`admin_routes.reviewer`). No command line needed.
- **Rate limits:** pages the website builds on its server (city/service pages, crawled by search engines) reached the API from one internal address and shared one 300-a-minute limit, so busy times would show "no prices", cached for hours. A typed first X-Forwarded-For entry also dodged limits. Now: the right-most public address counts, and the website's own server is not limited (`ratelimit._client`).
- **Website click-through (preview mode, labeled sample data):** Playwright visited 220 pages at desktop and phone width: no page errors, no console errors, no broken internal links, no sideways scrolling.
- **Slow searches near Las Vegas (live: 8-11 s; Reno 0.2 s):** the search and nearby queries measured the distance to, and ran two price checks on, every place within 25 miles (thousands of offices) before keeping 50. Now `search.search` looks only at places that can answer plus the nearest 50 straight from the map index (`ORDER BY geom <-> point`), and `search.nearby` the same. With 12,000 synthetic offices in a rolled-back transaction: nearby 1.82 s → 0.02 s, full search 0.02 s. Priced-first order unchanged (`test_places_with_prices_are_not_pushed_out_by_nearer_offices` passes).
- Tested: `test_owner_email_becomes_admin_on_first_sign_in`, `test_review_page_needs_a_sign_in_without_the_shared_password`, `test_typed_addresses_and_the_website_server`, `test_sends_clears_link_and_retries` (as ps_portal), `test_sign_in_email_is_really_sent_after_the_row_is_saved` (as ps_portal, plus the retry sends nothing again). Full run: `367 passed, 1 skipped`; ruff and mypy clean.

## 2026-11-12 — Live checks: search slowdowns, the Alabama load, faster office loading

- **Verified in production:** Las Vegas search for "MRI of the brain" shows 7 hospitals with prices (UMC $75 cash, Sunrise $241, ...), priced places first.
- **Found in the Render logs:** search-engine crawlers on the city/service pages used up the API's 5 + 10 database connections (`QueuePool limit of size 5 overflow 10 reached`), so real searches waited 30 s and failed. Fixes:
  - `search_routes.get_conn`: pool 10 + 15, 10 s wait, pre-ping.
  - `object_store.S3Store.duckdb`: one shared DuckDB per store setup (cursor per request) with file-footer and data caches on, instead of a fresh DuckDB + httpfs + secret on every search.
  - `provider_stats.record_search`: impressions written in 2 set-based statements (was 2 per place shown, ~100 round trips per search, queuing on row locks in the database log).
  - Website: page data kept 6 hours (`lib/server.ts` REVALIDATE_SECONDS); `robots.ts` asks crawlers for a 2-second delay.
- **Alabama (first state of "Load every state"):** price files loaded; the office step failed after 18 minutes with `SSL connection has been closed unexpectedly` (no database restart in the logs: the connection was cut). Fixes:
  - `cli.cmd_nppes_offices`: the national file is read before the database connection opens.
  - `cli._engine`: TCP keepalives and pre-ping.
  - `nppes_offices.load`: bulk COPY into a temporary table plus set-based updates (was 5-6 round trips per office: hours for big states over the internet).
- The all-states run stayed "Queued" after Alabama without starting Alaska; to be cancelled and restarted after this push.
- Tested: `test_bulk_load_counts_moves_and_leaves_hospitals_alone`, `test_a_search_listing_a_place_twice_counts_it_once`, the bucket test now reads twice through the shared DuckDB (runs on CI, where httpfs installs). Full run: `365 passed, 1 skipped`; ruff, mypy, `npm test` and `tsc` clean.
- Not yet deployed.

## 2026-11-11 — Sign-in emails weren't sent (fixed), and a 5-minute retry

- Found on the first live sign-in: FastAPI 0.162 runs background tasks *before* the request's database connection commits (checked: `['dep start', 'background', 'dep exit']`), so the email sender couldn't see the new email yet. `portal_routes._save_now` now commits before the email is queued (sign-in and review-request); `get_portal_conn` commits or rolls back explicitly.
- `main.py`: the API now retries waiting emails every 5 minutes by itself (`_retry_mail_forever`), so a link queued while the email key was missing still goes out.
- Test fix: the rolled-back test connection's "don't commit" flag stayed on the pooled connection and leaked into later tests; `conftest.conn` clears it.
- Tested: `test_sign_in_email_is_really_sent_after_the_row_is_saved` (real commits), `test_waiting_emails_are_retried_every_few_minutes`. Full run: `363 passed, 1 skipped`. ruff and mypy clean.
- Second cause, found in the Render logs: `TypeError: sender_from() takes from 2 to 7 positional arguments but 8 were given`. The updated `mailer.py` (reply-to support) had never been copied into the repo, while `settings.py` had. Fixed by copying it; every file changed on 2026-11-10/11 was then compared with the repo copy (only `mailer.py` and `tests/test_publish.py` were missing).
- Not yet deployed or verified in production (Cooper to push, then retry sign-in).

## 2026-11-11 — Resend verified; replies go to a real inbox
- Cooper added procedurescout.com in Resend; "Auto configure" added the DKIM, SPF and MX (send.) records at IONOS; all three show Verified. IONOS mail (root MX) untouched.
- `EMAIL_REPLY_TO` (Render, optional): our emails come from noreply@procedurescout.com; replies now go to this inbox (`mailer.ResendSender.reply_to`, SMTP `Reply-To`). Test: `test_resend_request_shape`. `pytest -q` → `361 passed, 1 skipped, 1 warning in 17.91s`.

## 2026-11-11 — In person vs online prices, copays, "What will I pay?"
- Migration `0024_delivery_copay.py`: `prov.listing_price.delivery` (in_person / online / both; the same service can be listed once each way), `copay_kind` ('standard' = "with insurance: standard copay", or 'amount' with `copay_amount`); `prov.published_listing` shows them.
- `provider_prices.save_listing(delivery=, copay_kind=, copay_amount=)`; portal form and price-list template have both (template columns `in_person_or_online`, `copay`).
- Search: `online=true` ("Online visits only") shows only providers who price that service online (hospital files don't say whether a price is for a video visit, so they're left out of that filter); results and provider price lists show "Online visit" / "In person or online" and the copay text.
- "What will I pay?" (`apps/web/lib/estimate.ts`, search page in "My insurance" mode): deductible left, coinsurance %, out-of-pocket left, copay; each result with this plan's negotiated rate shows "You'd pay about $X" and why. Whole cents with BigInt; never from a list price; kept in the browser tab only. `npm test` → `estimate tests passed`.
- Tests: `test_online_and_in_person_prices_and_copay`, `test_price_list_template_and_upload` (online consult, standard copay). `pytest -q` → `361 passed, 1 skipped, 1 warning in 17.48s`; ruff, mypy, tsc, next build clean. Phone-width check of the Prices tab: no sideways scroll, no page errors.
- Not done yet: marketplace plans' own copays from CMS plan files (GAP 3.1 second half).

## 2026-11-11 — Price-list templates with upload checking (Cooper's idea)
- `procedurescout_core/price_templates.py`, routes `GET /v1/portal/price-template?types=…` (CSV, opens in Excel) and `POST /v1/portal/facilities/{id}/price-upload` (check, then confirm). One file for several kinds of care; a shared service goes in the more specialised section. Each line: ready / skipped (blank price) / problem (shown on its line) / new to our list. Lines with only a code are matched by code. Nothing is sent until there are no problems and the practice confirms; prices then go to the usual review.
- Migration `0023_price_upload_suggestions.py`: `prov.service_suggestion` and a staff queue "New services from price lists" on /admin/providers.
- New kinds: Orthodontist, Oral surgeon (NUCC Dentist specializations); orthodontic consult, retainer, IV sedation, bone graft; braces/aligners and extractions/wisdom teeth/implant posts filed under them; teeth cleaning (adult) now listed for dental offices.
- Portal "Prices" tab: tick your kinds of care, download, upload, see every line's result, confirm (English and Spanish).
- Load workflows: a newer database is accepted (the site can be updated during the week-long all-states run).
- Tests: `test_price_list_template_and_upload` (sections, no duplicates, $ and commas accepted, 3 decimals refused, code match, confirm refused while problems remain, 4 sent for review, 1 suggestion, staff marks it added). `pytest -q` → `360 passed, 1 skipped, 1 warning in 18.31s`; ruff, mypy, tsc clean.

## 2026-11-11 — Nevada is live (first real load), and a search fix
- Run 43046998045 succeeded (1 h 23 min). Price files: 25 chosen, 11 read this run (17,776,924 prices, 0 refused) plus 10 already published by the earlier run, 3 downloads failed, 1 not a price file. Live database 79 MB afterwards (was 6.3 GB of leftovers before `clear-staged`).
- Checked on the live API: hospitals with prices for a brain MRI include University Medical Center ($250 list), Sunrise ($241), North Vista, MountainView, St. Rose (2), Southern Hills (Las Vegas); Saint Mary's, Carson Tahoe, Banner Churchill (Reno area); Northeastern Nevada Regional (Elko). 60 Nevada cities.
- Bug found: a search without a type picked the 50 nearest places, all unpriced offices, so no hospital prices showed in Las Vegas. Places with a published file or a provider price for the service now come first (`search.py`). Test: `test_places_with_prices_are_not_pushed_out_by_nearer_offices`. `pytest -q` → `359 passed, 1 skipped, 1 warning in 20.64s`; ruff clean.
## 2026-11-11 — Specialists, psychiatrists, referral label, more services, unpriced places folded
- Migration `0022_specialties_referral.py`: `ref.provider_type.grouping` and `.referral` ('hmo' / 'none'). 19 new types (psychiatry, dermatology, cardiology, orthopedics, OB-GYN, ENT, gastroenterology, urology, allergy, neurology, endocrinology, rheumatology, pulmonology, nephrology, oncology, pain medicine, sleep medicine, fertility, plastic surgery); 27 NUCC taxonomy rows mapped (spellings are checked against NUCC by the next offices load).
- Search menu grouped (Specialists, Mental health, Cosmetic and weight loss, ...); facility pages say when a referral is usually needed; proper names in English and Spanish.
- 27 new services (cosmetic surgery, psychiatry, fertility, specialist visit, skin check, IUD, hearing aids) with Spanish names and 49 everyday search words ("boob job", "nose job", "lipo", "bbl", "med management").
- Search: places without prices fold under "N more nearby that haven't posted prices".
- Correction to my earlier message: therapy sessions, first therapy visit, GLP-1 programs and telehealth visits were already in the list since 2026-11-08.
- Tests: `test_committed_catalog_files_load_with_review_state` (35 types; psychiatry 'hmo', OB-GYN 'none'). `pytest -q` → `358 passed, 1 skipped, 1 warning in 22.00s`; ruff, mypy, tsc clean.

## 2026-11-11 — First live load: what broke and the fix (D-059)
- Run 1 stopped at the safety check (database address). Run 2 (1 h 50 min): reference data, websites and discovery loaded into the live database (46 hospitals, 68 surgery centers, codes, service list, insurance names, 204 help-paying limits, 80 health centers); then staging a big price file inside the live database made it unavailable (`FATAL: service temporarily unavailable`, after `cannot allocate memory for output buffer`); disk 63% used afterwards.
- Live API log: searches failed with `ValueError: endpoint must look like https://host[:port], got 'https://…r2.cloudflarestorage.com/procedurescout-prices'` — the bucket name on the end of the address. `S3Store` now accepts it (`test_settings_validation`).
- Fix: price rows staged in a throwaway database on the GitHub computer (`WORK_DATABASE_URL`, `prepare-work-db`, `rows=`/`rows_conn=` in `publish.py`, `price_load.py`, `price_files.py`); `clear-staged` frees the live database. Checked locally with two real databases: 1 file published, 2 code summaries in the live database, 0 price rows left in either. Tests: `test_rows_kept_elsewhere_publish_or_are_set_aside`, `test_rows_kept_elsewhere_publish_with_summaries`. `pytest -q` → `358 passed, 1 skipped, 1 warning in 25.18s`; ruff, mypy clean.

## 2026-11-10 — Hosting live (not yet on procedurescout.com); every-state loader
- Cooper signed up for Cloudflare R2 and Render; the Blueprint created the database, API and website. Checked from the browser: API `/healthz` 200, website loads with no sample-data label and reaches the API through `/api`. Database empty until the first load. Status: **Deployed** (onrender.com addresses); data not loaded.
- First live load started: Nevada (`load-state-production.yml`).
- New `.github/workflows/load-all-states.yml`: every state in one run (one job per state, one at a time, a state's failure doesn't stop the rest), plus a monthly refresh on the 1st (price files only). Not run yet.

## 2026-11-10 — Second "Test every state" run (after the fixes)
- `all-states (1).zip`: 50 of 51 states fully ok (was 34). Hospitals with a verified website 1,392 → 2,174 of 5,306 (41%); hospitals with a price link 1,432 → 2,156; files published 109 → 133 of 153 read; download failures 1 → 0; read failures 6 → 0. Connecticut, Iowa, Minnesota now publish 3, 3, 2.
- Louisiana: the hospital is found by search but its most-listed code has no cash, list or insurer dollar amount (not a failure of search; worth a look).
- Remaining gap: 59% of hospitals still have no verified website. Known causes: sites refusing GitHub's computers, names that differ with no usable address in the file header, and hospitals in the DoltHub list but not in CMS's hospital list (DoltHub has 7,231 hospitals; CMS's list gives us 5,306). DoltHub also lists a price-file link for 4,205 hospitals (often old) — a possible next source, checked by the same header-address rule.

## 2026-11-10 — Fixes from the state logs (CA, CT, IA, MN, SC)
- Connecticut (Nuvance) JSON files start with a byte-order mark: now skipped (`price_parser.skip_bom`, used by the check and the reader).
- Iowa files say template version 4.0.0: a note now, not a file problem (every price is still read by field name; 0 of 216,335 refused in the test run).
- Minnesota: a few rows with stray bytes (13 of 151,276; 4,069 of 1.9 million) are a note when at most 1% of rows.
- South Carolina (Prisma Health): the 3 links served ~1 KB each, not price files; the report now shows what the file starts with.
- California: 131 hospitals were refused because the system's list names them differently; new header-address check (D-058, `website_verify.header_address_keys`). 94 sites answered 403 to GitHub's computers (still a limit); 256 DoltHub hospitals aren't in CMS's hospital list.
- Tests: `test_all_states_findings_bom_bad_bytes_and_newer_version`, `test_newer_template_version_is_a_note`, `test_header_address_keys_from_json_and_csv`, `test_a_system_file_listing_the_hospitals_address_verifies_it`. `pytest -q` → `356 passed, 1 skipped, 1 warning in 17.21s`; ruff, mypy clean.
- Next: run "Test every state" again and compare.

## 2026-11-10 — First "Test every state" run (all 51, 3 price files each)
- Result (`all-states.zip`): every state loaded with no failed steps; 5,306 hospitals; cities and nearby search worked in all 51. 34 states fully ok.
- Bug found and fixed: the price read capped rows for the WHOLE search (5,000), so a big hospital with thousands of insurer rates for a code hid nearby hospitals' prices (13 states showed "published prices not found by search"). `price_store.find_prices` now caps per facility and `search.py` asks only for the price types it shows. Test: `test_a_big_hospital_cannot_crowd_others_out_of_a_search`.
- `scripts/state_check.py` now also tries an insurer search (the hospital's most-listed insurer) and tells "hospital missing" apart from "no price of that kind". Checked locally: `search_cash "80", search_list "100.1", search_plan "75.25"`.
- Still open: CT, IA, MN, SC published none of their 3 files (reasons in their state downloads); hospital websites found for 1,392 of 5,306 hospitals (26%), so most hospitals have no price link yet.
- Tests (this session): `pytest -q` → `352 passed, 1 skipped, 1 warning in 20.42s`; ruff and mypy clean.

## 2026-11-10 — Pre-launch check: every state, Cooper's answers, fixes found
- Cooper's answers: first files publish automatically (D-055, live-load default on); domain procedurescout.com (D-057: `render.yaml` domains, `SITE_URL`, `EMAIL_FROM`); Claude confirms state rules with sources (D-056).
- Help paying, all states: `data/reference/coverage_limits.csv` now has 204 rows (51 states + DC x adults, children, pregnancy, marketplace), each with its official source (MACPAC Exhibits 35/36, July 2025, + 5-point disregard; expansion status checked against healthinsurance.org, updated 2026-03-31).
- Nevada uninsured discount (NRS 439B.260/439B.115) confirmed from the Legislature's site and shown on the help-paying page for Nevada (English + Spanish).
- Free all-states test: `.github/workflows/test-all-states.yml` + `scripts/state_check.py` (loads each state into a throwaway database like the live run, reads a few price files, publishes to a temp folder, then asks the real API for cities, nearby places and a priced search; one summary table).
- Fixes found by the review:
  - Website built without `API_URL` silently became the sample-data preview; live builds now stop instead (`next.config.ts`).
  - Help pages assumed Nevada when no place was chosen; facility help used Nevada's poverty amounts for every state (now the facility's own state; matters for Alaska and Hawaii).
  - Price-file size summary measured only Nevada's partition (now every state).
  - Price-file size check re-probed every state on each state's run (now one state).
  - Big states: price files stop cleanly before GitHub's limit (`PRICE_TIME_BUDGET_MINUTES`) and continue on the next run; the live run checks the database version first.
  - Spanish city page said "Precios de Medical"; `/admin` now goes to the review page.
- Checked: Render plan names valid (render.com/docs/compute-plans.md), Hobby workspace has no fee and includes 2 custom domains (render.com/pricing.md).
- End to end on a local throwaway database (synthetic file): load → publish → code index → `state_check.py` → `cities 1, nearby 5, facility_page 200, search_cash "80", search_list "100.1", priced_search_works true`. Site built against that API and walked in English and Spanish: every page 200, no console errors, except expected 404s.
- Tests (this session): `ruff check .` → All checks passed!; `mypy` → Success: no issues found in 63 source files; `pytest -q` → `351 passed, 1 skipped, 1 warning in 20.43s`; `tsc --noEmit` ok; `next build` ok.
- Not done: "Test every state" has not been run yet (Cooper starts it in GitHub); its results decide what else to fix before sign-up.
- Status: Implemented + Tested (synthetic). Not deployed.

## 2026-11-10 — Ready for national loading: websites found automatically, file-by-file publishing, rate limits, all states
- Hospital websites: `website_verify.dolthub_candidates` (DoltHub `standard-charge-files`, 7,143 homepages, CC BY-SA 4.0; only hints) + automatic check by cms-hpt.txt; runs as the `find_websites` step of every state run and as `find-websites`.
- File-by-file publishing (D-054): migration `0021_published_summaries.py`; `publish.write_summaries` on every approval, `publish.prune_published`, code and insurer indexes from summaries, insurance-name matching reads summaries; `check_price_files(after_load=…)`; production mode (`PUBLISH_AS_YOU_GO`, optional `AUTO_PUBLISH_FIRST_FILES`, Q35) commits after each file; `prune-published` command; new workflow `.github/workflows/load-state-production.yml` (writes to the live database and R2; needs secrets).
- Rate limits on the API (`ratelimit.py`: sign-in and review emails 10 per 10 minutes, reports 20 per 10 minutes, other changes 60 a minute, reads 300 a minute, per visitor, in memory only).
- Website lists every state and DC; free-clinic help points to 211 outside Nevada.
- Go-live checklist: `docs/GO_LIVE.md`.
- Tests (this session): `ruff check .` → All checks passed; `mypy` → Success: no issues found in 63 source files; `tsc --noEmit` ok; `pytest -q` → `348 passed, 1 skipped, 1 warning in 16.37s` (new: `test_after_publishing_staged_rows_go_but_index_and_search_remain`, `test_first_files_publish_automatically_only_when_allowed`, `test_publish_as_you_go_hook_runs_after_each_file`, `test_dolthub_candidates_page_through_and_validate`, `test_sign_in_is_limited_per_visitor_and_health_is_not`).
- Not done: the live-load run hasn't run (no hosting yet); the DoltHub list hasn't been queried from a real run (checked by hand: Nevada rows match our reviewed websites).
- Status: Implemented + Tested (synthetic). Not deployed.

## 2026-11-10 — First real office load: Nevada (any-state run, NPPES November 2026)
- Run "Reference data — any state" for NV with offices ticked (report `reference-nv (15).zip`). Every step succeeded.
- NPPES: 9,891,116 rows read; **8,238 Nevada offices added**; 63 NPIs already belonged to hospitals or surgery centers and were not duplicated. All 25 approved taxonomy rows matched the NUCC list (179 codes; no `taxonomy_not_in_nucc`).
- By type (places / with a map location): doctor's office 2,726/2,725; mental health 2,191/2,190; dental 1,364/1,362; physical therapy 583/583; eye care 500/499; chiropractor 429/429; surgery center 185/185 (117 from NPPES + CMS ASCs); urgent care 163/162; laboratory 161/161; podiatry 138/138; hearing 67/67; imaging 61/61; massage 50/50; hospital 46/46.
- Map locations for offices: 7,877 by street address, 355 at the ZIP's center, 6 none.
- Names come from the NPPES file (d/b/a name when given); some read as legal names ("… LLC"); providers can correct them when they claim their page.
- Status: Verified in a throwaway run (nothing kept); not deployed.

## 2026-11-09 — Email, staff logins, reports, stars, billing (off), national offices, any-state run
- Email (D-053): `mailer.py` sends `prov.outbox` through Resend or SMTP, right after each request (background) and by `send-email`; bodies with links cleared after sending; 5 retries within an hour; sent rows deleted after 30 days.
- Review pages (ADM-02, D-053): per-person staff accounts (`prov.staff`, `add-staff`) signed in with the email link + authenticator; shared password only outside production; `/admin/*` reachable through the website.
- Wrong-price reports: `price_reports.py`, `POST /v1/price-reports`, review-page queue, "Report a wrong price" on result details and facility pages; nothing about the person stored.
- Review stars in search results; Sponsored spots returned apart from results (at most 2, labeled).
- Billing (D-051, off): `billing.py` (plans by provider type, Stripe Checkout + customer portal, signed webhooks applied once, Sponsored slots), `bill.listing_shown()` gates the provider's own content only once a fee start date passes; "Plan" tab says listing is free; provider page says "Free to list".
- National offices (D-052): `reference/nppes_offices.py` + `nppes-offices` command (streams the NPPES zip; organizations only; taxonomy map checked against NUCC; NPIs of hospitals/ASCs never duplicated; deactivated → inactive); practices can ask to be added (`listing_requests.py`, account form, review queue). Taxonomy map waits for approval (Q33).
- Any-state pipeline: `.github/workflows/reference-state.yml` (state input, optional offices load); `website_verify.py` + `verify-websites` accept proposed hospital websites only when their cms-hpt.txt names the hospital (D-048); price-file refreshes skip files whose server date and size are unchanged and don't reload identical content.
- Migration `0020_national_offices_billing_staff.py`.
- Accessibility: axe-core 4.10.2 (WCAG 2.0/2.1 A and AA rules) on 11 pages in preview: one problem found (a link inside the account tab list) and fixed; final run reports no violations. Automated checks only; a screen-reader pass by a person is still needed.
- Tests (this session): `ruff check .` → All checks passed; `mypy` → Success: no issues found in 62 source files; `tsc --noEmit` ok; `next build` ok; `pytest -q` → `343 passed, 1 skipped, 1 warning in 14.85s` (new: `test_mailer.py` 3, `test_billing_reports.py` 4, `test_nppes_offices.py` 4, `test_website_verify.py` 1, `test_refresh_skips_a_file_with_the_same_content`, `test_review_pages_need_staff_with_authenticator`). Phone width checked (390 = screen).
- Not done: the date/size skip before download is not covered by a test (the same-content skip is); no real NPPES or Stripe run yet; candidate websites for ~6,000 hospitals still need a source (Q34).
- Status: Implemented + Tested (synthetic). Not deployed.

## 2026-11-08 — Provider price entry: prices, specials, packages (PRV-02/08/09)
- Database: `0019_provider_price_review.py` (a live price stays live while a change waits, `proposed_price`; review fields for specials and packages; published views `prov.published_listing/offer/package/package_item` for the public API; withdrawn specials no longer checked against the regular price).
- Core: `provider_prices.py` (exact dollar parsing, refuses fractions of cents; standard service or official code; sessions; specials checked against the regular price; packages up to 12 pieces; review; specials automatically withdrawn when a lowered regular price makes them no longer lower; public read and search shaping). `search.py` now includes reviewed provider regular prices (labeled `provider_entered`, counted in comparisons per D-042) and each facility's best active special (never in comparisons).
- API: portal routes for prices, specials and packages; `GET /v1/facilities/{id}/provider-prices`; search results carry `special` with its own `regular`; review page queues for prices (changes show old → new and flag more-than-double/half), specials and packages.
- Website: "Prices" tab in the provider account (add/change/remove prices, specials, packages, statuses and review notes); "Prices from the provider" on facility pages; result cards compare a special with the provider's own regular price. English and Spanish.
- Tests (this session): `ruff check .` → All checks passed; `mypy` → Success: no issues found in 56 source files; `tsc --noEmit` ok; `next build` ok; `pytest -q` → `329 passed, 1 skipped, 1 warning in 15.84s` (new: 6 in `tests/test_provider_prices.py`, `test_provider_prices_over_http`). Preview screenshots at desktop and iPhone 13 width (a phone overflow in the package form found and fixed; final width 390 = screen).
- Not done: patients can't yet search providers that aren't in public records (non-hospital providers, NPPES not loaded); the website hasn't run against a live API.
- Status: Implemented + Tested (synthetic). Not deployed.

## 2026-11-08 — Provider homepages, provider account, reviews and counts (D-050)
- Database: `0018_provider_portal.py` (accounts, sign-in links, sessions, memberships, homepage versions, images, reviews, review links, replies, reports, email outbox, daily counts; published views for the public API; new `ps_portal` role, no DELETE on reviews). `scripts/db_init.sql` and `scripts/prod_db_setup.py` create the portal role.
- Core: `portal_auth.py` (email link, authenticator app TOTP, lockout after 5 wrong codes, claiming with automatic domain match or manual check), `provider_pages.py` (homepage drafts reviewed before publishing, image checks for PNG/JPEG/WebP ≤ 2 MB), `reviews.py` (email-confirmed and provider-invited reviews, moderation, replies with a HIPAA warning, reports, public removed count), `provider_stats.py` (daily totals, 0.1° search grid, numbers under 10 hidden, boost estimates). Images stored with `put_media`/`get_media` in both stores.
- API: `portal_routes.py` (public homepage, reviews, images, counting, review flow; portal sign-in, authenticator, claims, homepage editor, uploads, numbers, invites, replies, reports; custom header required on every change), `admin_portal_routes.py` (review page at `/admin/providers`). Searches are counted in the background.
- Website: facility pages show logo, about, hours, languages, access, insurance note, booking and website links, photos and reviews, and count views and clicks; `/review` (write a review from a link); real provider sign-in and `/providers/sign-in/verify`; `/providers/account` (authenticator setup, claiming, Overview numbers + nearby demand + Sponsored-spot estimates, page editor with images, reviews with invite links, replies and reports). English and Spanish (`lib/i18n_portal.ts`). Preview data only in `lib/synthetic_portal_demo.ts`.
- Tests (this session): `ruff check .` → All checks passed; `mypy` → Success: no issues found in 55 source files; `tsc --noEmit` ok; `next build` ok; `pytest -q` → `322 passed, 1 skipped, 1 warning in 13.89s` (new: 19 in `test_provider_portal.py`, 5 in `test_portal_api.py`). Preview screenshots checked at desktop and iPhone 13 width (no horizontal scroll, no browser errors).
- Not done: the website has not been run against a live API in a browser (needs a database with real facilities; synthetic rows may not go into `ref`). No email service yet (Q26), so sign-in and review emails wait in `prov.outbox`. Price entry in the portal is not built. Payments not built (Q30).
- Status: Implemented + Tested (synthetic). Not deployed.

## 2026-11-08 — Hosting prepared (R2 store, Render blueprint); provider pages specified
- `S3Store` in `object_store.py`: uploads published Parquet byte for byte with boto3, refuses to overwrite, validates keys, never shows its secret; the API reads with DuckDB httpfs. `open_store()` picks folder or `s3://` bucket from settings (API, admin page, CLI).
- `render.yaml`: website 0.5c-512mb ($7), API 1c-2g ($25), PostgreSQL 16 0.5c-1g ($19 + storage), plans and prices checked on render.com 2026-11-08. `scripts/prod_db_setup.py` (PostGIS + `ps_api` role, repeatable), `scripts/install_duckdb_extensions.py`, host URLs normalized to psycopg (`db_url.py`), website accepts a bare `host:port` API address. Guide: `docs/DEPLOYMENT_PLAN.md`.
- New packages: boto3/botocore 1.43.126; moto[server] 5.2.5 (tests only).
- Tests (this session): `ruff check .` → All checks passed; `mypy` → Success: no issues found in 49 source files; `tsc --noEmit` ok; `pytest -q` → `298 passed, 1 skipped, 1 warning in 11.27s` (skipped: `test_duckdb_reads_exact_amounts_from_the_bucket`, DuckDB extension download blocked in this sandbox; runs in GitHub Actions).
- Provider homepages, dashboard analytics, reviews and payments readiness written up as a proposal: `docs/PROVIDER_PAGES_SPEC.md` (Q30–Q32). Nothing built.
- Status: Implemented + partly Tested. Not deployed.

## 2026-11-08 — Repository going public (D-049, answers Q29)
- Cooper chose public so national downloads run on free GitHub runners.
- Checked before switching (workspace copy): no keys or tokens in committed files; `.env` is git-ignored; workflow passwords are throwaway CI-only values; run artifacts hold public hospital data only.
- Required setting right after switching (GitHub shows it only on public repositories): Actions → "Require approval for all external contributors" (protects the self-hosted runner on Cooper's computer).
- Switched to public by Cooper (2026-11-08); an unauthenticated clone succeeded. Full history (25 commits, all branches) scanned: no keys, tokens or private-key files; only local development passwords (`postgres_dev_only`, `minio_dev_password`, CI-only values). Commit author email cooper252@gmail.com is visible in history.
- Status: done (public, approval setting on).

## 2026-11-08 — Hosting approved, national scope (D-048)

Cooper approved about $53 a month of hosting (Render + Cloudflare R2) and a national site. No code changed in this entry; plan recorded in D-048, open question Q29 (where national downloads run). Corrected estimate: national Parquet is about 55 GB (0.28 GB for 29 Nevada hospitals), not 15 GB as said earlier; still under $1 a month on R2.


- `procedurescout_ingest/plan_resolver.py` + CLI `resolve-plans` (run in `nv-all` after prices load): a new spelling is matched only when its insurer is already known unambiguously (approved spellings all point to one insurer, or it is the insurer's own name) and the plan text is a plain type (HMO, PPO, EPO, POS, Medicaid, Medicare Advantage, marketplace, all plans) the insurer has a card name for. Recorded as `reviewed_by = "automatic rule (D-047)"`. Everything else is listed in the run report (`unresolved_top`) for Claude to research; it stays findable as written.
- Test: `test_new_spellings_are_matched_only_when_certain`.

`make lint typecheck test`: `294 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `294 passed, 1 warning in 10.59s`.


Also added 10 provider networks people see on their cards (MultiPlan, PHCS, First Health, Prominence HealthFirst, Health Services Coalition, Beech Street, Coventry, Three Rivers, Universal Health Network, Nevada Preferred Professionals) as "Network on your card", with 47 hospital spellings. Matched spellings now cover 94.3% of Nevada plan prices in run #15 (was 80.9%); the rest are workers' comp, jails, hospice, behavioral-only, research and catch-all rows, plus 2 with an unclear company, all findable as written.

16 more Nevada spellings matched with evidence in `payer_aliases.csv` notes; 2 new card names (Sierra Health and Life PPO; Sierra Health, one rate for both companies). CLAUDE.md rules 9 and 10 updated for the delegation. Remaining unmatched Nevada spellings are networks, workers' comp, jails/hospice and other non-plan rows, plus 2 with an unclear company; all stay findable as written.

`make lint typecheck test`: `293 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `293 passed, 1 warning`.


- Cooper approved 6 of the 12 new Humboldt General spellings (One Health, Silver Summit ×2, CareSource Medicaid, Saint Mary's Health, TriWest); added "Saint Mary's Health Plan / All plans". The other 6 stay out (state not stated, networks, workers' comp, unclear company).
- `ref.payer_index` (migration 0017) rebuilt with the code index; `search(payer_raw=...)` shows negotiated rates published under exactly that spelling (validated against the index, rule 12); `GET /v1/payers/suggest`; search param `payer`.
- Website: "Don't see your plan? Search the insurance name as hospitals write it" under the plan picker, with a labeled note on results.
- Test: `test_any_published_insurer_name_can_be_searched_as_written`.

`make lint typecheck test`: `293 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `293 passed, 1 warning`. Website `tsc` clean, build succeeded, insurer-name search walked at 390 px without horizontal scroll.


Every step succeeded. Highlights from `reference-nv-report.txt`:
- `hrsa_health_center_sites`: 80 Nevada health center sites loaded, all with a location (the column names guessed from HRSA's published layout matched).
- `service_catalog`: 202 services, 161 synonyms, 16 provider types, 2 approved packages (3 medical bundles still proposed), 159 card-name plans, 431 approved hospital spellings (11 payer spellings shared by several companies), 4 coverage limits approved, 13 assistance policies still proposed.
- Prices: 29 of 31 files loaded, 48,972,607 prices staged, 16 refused (same as run #13); Parquet round trip exact, lookup 81 ms vs 418 ms.
- `payer-plan-names.csv`: 639 spellings, 12 new since run #14 (all Humboldt General Hospital, whose file changed); approved aliases cover 80.9% of plan prices. The 12 new spellings need review (Q24).
- The code index was not built in this run because nothing is published in the throwaway database; it builds after each approval or automatic publish.


- Migration `0017_code_index_provider_packages.py`: `ref.code_index` (API read), provider prices by approved service or official code with `quantity`, `prov.package` and `prov.package_item` (trigger: pieces must be approved services or official codes).
- `procedurescout_ingest/code_index.py` + CLI `code-index` (also run after `approve` and `auto-publish`).
- `search.suggest` adds billing codes (by number or by hospital wording); `search()` returns `code_description` for code searches. API: suggestion `kind`, `code_system`, `code`; search `code_description`.
- Website: code suggestions ("CPT 70551 · …", tagged "billing code"); results by code show "As hospitals describe it".
- Tests: `tests/test_code_index.py` (2).

`make lint typecheck test`: `292 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `292 passed, 1 warning in 8.67s`. Website `tsc` clean, build succeeded; typing "7055" suggested CPT 70551 and the code search showed results with the hospital wording (preview data).


Cooper approved: the standard service list (184 new services, 131 synonyms, 5 provider types; all now reviewed_by Cooper), the two dental packages (the 3 medical bundles still wait for a clinician), and the 4 Nevada coverage limits. Website: the "Full price" choice is gone from search and the bundle builder; it stays in Details and the bill steps; "No cash price published" is shown where there is none. Tests updated to the approved files.

`make lint typecheck test`: `290 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `290 passed, 1 warning`. Website `tsc` clean, build succeeded, no horizontal scroll at 390/1280 px.


- Migration `0016_help_paying_sources.py`: `ref.health_center` (HRSA sites, API read) and `ref.coverage_limit` (proposed until reviewed), dataset `hrsa_health_center_sites`.
- `reference/health_centers.py` + CLI `health-centers` (run in `nv-all`): loads HRSA's "Health Center Service Delivery and Look-Alike Sites" CSV for the state (active sites, location). The workspace cannot reach data.hrsa.gov (proxy 403), so the file is fetched in the GitHub run; columns are found by name and the step stops with the headers it saw if a required one is missing. **Not yet run on the real file.**
- `data/reference/coverage_limits.csv` (proposed): Nevada adults Medicaid up to 138%, children (Medicaid or Nevada Check Up) up to 205%, pregnancy up to 205% (DWSS MAGI chart effective 4/1/2025), marketplace premium tax credit 138 to 400% (KFF: enhanced credits ended after 2025). `catalog.load_coverage_limits`; `assistance.coverage` turns approved limits into dollars for the household; the help check returns `coverage`.
- API: `GET /v1/health-centers/near`.
- Website help page: "You may also qualify for" (programs with dollar limits and apply links), community health centers near you (call, directions, website), free and charitable clinics (Nevada 211 link).
- Tests: `tests/test_help_paying.py` (4), nv-all step list updated.

`make lint typecheck test`: `290 passed, 1 warning` (3.13). Website `tsc` clean, build succeeded; help page walk-through at 390 px (2 people, $25,000: three Medicaid lines, two sample centers, 211 link), no horizontal scroll.


- Migration `0015_master_catalog_offers.py`: `ref.procedure.includes`, `ref.procedure_provider_type`, six new units, schema `prov` with `listing_price` and `offer` (triggers: only approved services can be priced; a special must be lower than the regular price). API role has no access to `prov`.
- `scripts/catalog_proposal.py` added **184 proposed services** (dental, chiropractic, massage, physical therapy, med spa, IV, weight loss, doctor and urgent care visits, ER levels, shots, labs, imaging, heart and sleep tests, eye and hearing care, surgery, mental health), each with what it includes and who offers it, plus 131 proposed synonyms and 5 proposed provider types (massage therapy, mental health, eye care, hearing care, podiatry). Two proposed dental packages in `bundles.csv`. All unreviewed (rule 10); Cooper's 18 approved services are unchanged.
- `catalog.load_services` reads the optional `includes` and `provider_types` columns.
- `procedurescout_core/offers.py`: rules, exact price with a special, plain wording.
- Website: "List price" is now "Full price" with an explanation; provider results show "Regular price" with a labeled special underneath; units for the new kinds of prices.
- Tests: `tests/test_catalog_offers.py` (5).

`make lint typecheck test`: `286 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `286 passed, 1 warning`. Website `tsc` clean, `npm run build` succeeded, special shown on the sample dentist at 390 px without horizontal scroll.


- API: `GET /v1/places/cities?state=` and `GET /v1/places/city/{state}/{slug}` (cities with active geocoded facilities; center = center of their facilities). Core: `procedurescout_core/places.py`. Test: `test_city_places`.
- Website, rendered on the server for search engines: `/prices` (cities + ZIP box), `/prices/{state}`, `/prices/{state}/{city}` (services), `/prices/{state}/{city}/{service}` and `/prices/zip/{zip}/{service}` (published cash prices within 25 miles, typical range, places with no price, disclaimer, free-care link, FAQ with structured data built only from the published prices, links to other services and nearby cities). `sitemap.xml` lists every city × service page; `robots.txt` and page `noindex` block indexing in preview mode so sample data is never indexed.
- Results page: distance (5/10/25/50/100 miles), provider type and sort (lowest price / nearest; exact decimal comparison, no floats) filters; "search N miles" steps up when nothing is near.

Checks run here: `make lint typecheck test`: `281 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `281 passed, 1 warning`. Website: `tsc` clean; `npm run build` succeeded; Playwright: city page, ZIP box → ZIP page, 5-mile filter (2 places) and nearest-first sort at 390 and 1280 px, no horizontal scroll, no console errors; unknown city or service returns 404.


Cooper answered all three questions in writing ("1- 1, 2- 1, 3- 1"): one-for-all rates labeled, employer and union plans in the picker, high + medium proposals approved. `payers.csv` (159) and `payer_aliases.csv` (431) now carry reviewed_by Cooper, 2026-11-08. Test renamed back to `test_committed_plan_names_load_approved`.

## 2026-11-08 — One-for-all plan rates labeled (D-041); plan names waiting for approval

- Correction: Cooper's "1" answered only the first of three questions (the other two were not shown to him). The plan names were first committed as reviewed by Cooper in error; they are now **unreviewed** and unused until he approves (rules 9, 10).
- `data/reference/payers.csv` (159 card names) and `payer_aliases.csv` (431 hospital spellings) from the high/medium proposals, no reviewer yet.
- `plans.all_plans_spellings` + `search.py`: an insurer's one-for-all rate is used only for its commercial HMO/PPO/EPO/POS/HDHP plans, only where the plan has no rate of its own, and flagged (`FacilityResult.all_plans_rate`; API `plan_rate_is_all_plans`, per price `plan_match`).
- `catalog.load_payer_aliases`: a payer spelling shared by several companies keeps its first payer alias (`payer_spelling_shared`).
- Website: the plan picker groups plans by insurer; a result using a one-for-all rate is labeled "All <insurer> plans" with a note, and the details table tags those rows. Preview data adds "Sample Health EPO" to show it.
- Tests: `test_all_plans_rate_is_used_only_when_the_plan_has_none_and_is_labeled`, `test_api_labels_all_plans_rates`, `test_committed_plan_names_wait_for_review`.

`make lint typecheck test`: `280 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `280 passed, 1 warning`. Website: `tsc` clean, `npm run build` succeeded, no horizontal scroll on 10 pages at 390 px.


Run #14's `payer-plan-names.csv`: 626 payer + plan spellings (344 payer spellings) across 29 hospitals, 40,164,770 prices with a payer. `scripts/draft_plan_names.py` drafted a proposal for every spelling (`data/reference/proposed/plan_names_proposed.csv`; review copy `plan-names-review.xlsx` sent to Cooper): 163 card names (insurer + plan as on a card) covering 83.0% of those prices; the rest are networks, doctor groups, workers' comp, jails, hospice, specialty-only contracts, out-of-state Blue plans and test rows, kept out of the picker. Confidence: high 53.8% of prices, medium ("one rate for all of the insurer's plans") 28.4%, low 1.9% ("Sierra" with no company). **All proposed; nothing loaded into `payers.csv` / `payer_aliases.csv` until Cooper approves** (rules 9, 10).


- API: `GET /v1/facilities/{id}` (details; website only when reviewed) and `GET /v1/facilities/{id}/prices?service=` (every published price at one facility under the service's approved codes; unapproved services refused, nothing guessed when no file). Core: `procedurescout_core/facilities.py`. Test: `test_facility_page_endpoints`.
- Website: `app/facility/[id]/page.tsx` (call, directions, emergency room, Medicare rating where published, help paying here in dollars, prices grouped cash / plans / list with codes, whole-procedure links, how we got these prices, claim link); result names link to it. `app/bundles/page.tsx` (pick a procedure and a place, required pieces locked, optional pieces as checkboxes, each piece's published price or "not published here", running total marked complete or missing pieces). `app/learn/page.tsx` with `lib/learn.ts` (7 short guides, EN/ES; the No Surprises Help Desk number and Good Faith Estimate timing checked against cms.gov). Home links to both; footer and phone menu link Learn.
- Preview data adds sample facility details, sample bundles shaped like `bundles.csv`, and sample estimates (`lib/synthetic_demo.ts`). Live bundles stay empty until the proposed bundles get clinical review.

Checks run here: `make lint typecheck test`: `277 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `277 passed, 1 warning`. `npx tsc --noEmit` clean; `npm run build` succeeded (13 pages). Playwright: results → facility page → colonoscopy bundle → tick biopsy; birth bundle via ZIP and place picker; Learn; at 390 and 1280 px, no console errors.


Cooper asked for a provider login and disclaimers.
- `apps/web/app/providers/page.tsx` (For providers: claim, verification, posting prices, corrections, rules, "free to start") and `app/providers/sign-in/page.tsx` (sign-in screen). **Provider accounts are not built**: the sign-in form is disabled and says accounts are not open yet; nothing is sent. "Provider sign in" is in the header, the phone menu and the footer.
- Disclaimers: `lib/legal.ts` with `app/disclaimer`, `app/terms`, `app/privacy` (English and Spanish), each marked "Draft, pending legal review" (Q25). Short disclaimer in every footer; "Before you go" box under every result list (not a quote, other bills, insurance cost sharing, Good Faith Estimate right); the help-paying results say the check is not an application or decision.
- Header switches to the menu button below 1,200 px so the longer Spanish labels never overflow (checked at 920/1100/1200/1280/1440 px in both languages: no horizontal scroll).

Checks run here: `npx tsc --noEmit` clean; `npm run build` succeeded (11 pages). Playwright screenshots of the new pages at 390, 1000 and 1280 px with no console errors. No Python code changed.


Implemented in `apps/web` (Next.js 15.5.28, React 19.3.1, TypeScript 5.9.3, no other dependencies):
- Pages: home (`app/page.tsx`: search with suggestions, ZIP or "use my location", provider-type choice, popular searches, free-care panel in dollars, "Already got a bill?", trust strip), results (`app/search/page.tsx`: cash / my insurance / list switch, plan picker, typical range, one big price per place, badges, change since last file, details table with codes, places with no published price listed separately), help paying (`app/help-paying/page.tsx`: household size, income, ZIP → each nearby hospital "free care likely / discount likely / ask them", other help), bill help (`app/bill/page.tsx`), how we get prices (`app/how-it-works/page.tsx`).
- Every page: free-care banner, emergency line, English/Español switch (`lib/i18n.ts`; Spanish needs a native-speaker review), footer with sources.
- Money shown with string/BigInt arithmetic only (`lib/money.ts`); income and household size stay in memory, never in a URL or storage; only the language choice is remembered.
- Preview mode: without `API_URL` the site answers from `lib/synthetic_demo.ts` ("Sample …" facilities, made-up prices) with a "Preview: sample data" bar on every page. With `API_URL` it calls the API through `/api` (Next.js rewrite).
- API additions: `GET /v1/places/zip/{zip5}` (ZIP centre from Census ZCTA) and `GET /v1/facilities/near` (nearest facilities, no prices; for the help-paying check); `search.nearby()`.
- Cooper approved the 30 everyday search words (`service_synonyms.csv`, Q23 resolved).

Checks run here: `npx tsc --noEmit` clean; `npm run build` succeeded (all 6 pages, first load 111–124 kB). Playwright walked home → suggestions → results → details → insurance switch, home free-care panel → help-paying check, bill page, Spanish results, at 390 px and 1280 px with no console errors (screenshots sent to Cooper). Python: `make lint typecheck test`: `276 passed, 1 warning` (3.13); `/tmp/v312/bin/python -m pytest -q`: `276 passed, 1 warning` (`test_zip_lookup`, `test_facilities_near`, `test_committed_synonyms_load_approved`).

Not done / not verified: the website has only been run in preview mode; it has not been run against the API with real data, has no automated browser tests in CI, and is not deployed. Still to build: facility page, price details page, bundle builder, service-by-city pages, Learn, compare tray, accessibility audit.

## 2026-11-08 — Build step 1: headline prices, typical ranges, badges, likely-error flags, price history, plans by card name, search suggestions

Implemented and tested (synthetic) per D-040:
- `procedurescout_core/pricing.py`, `plans.py`; `search()` gains `mode` (cash/list/plan) and `plan_id`, per-facility headline, badges and change since the last file, and a typical range.
- `price_parser`: `under_one_dollar`, `over_ten_million` flags. `PublishedPrice.quality_flags` read from Parquet.
- Migration `0014_published_history.py`; `find_prices(previous=True)`.
- `reference/catalog.py`: `load_payers`, `load_payer_aliases`, `collect_unmapped_plans`, `load_synonyms` (run by `catalog`); data files `payers.csv`, `payer_aliases.csv` (headers only until the real spellings are reviewed), `service_synonyms.csv` (30 proposals).
- API: `GET /v1/plans`, `GET /v1/services/suggest`, search `mode`/`plan_id`, headline/badge/typical fields.
- Workflow export `payer-plan-names.csv` (every Nevada payer/plan spelling with price and facility counts) for the plan review.
- Tests: `tests/test_pricing.py` (6), parser flag test, suggestion and synonym tests.

`make lint typecheck test`: `274 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `274 passed, 1 warning`.

## 2026-11-08 — Product review approved (D-039); site design written

Cooper approved everything in `PRODUCT_REVIEW.md` and asked for a look at every aspect. Wrote `docs/SITE_DESIGN.md` (site map, page-by-page layouts, ease of use, better pricing, trust, providers, growth, operations, measurement, build order). New requirements UX-01/02, PRC-01/02, HELP-01; Q21 resolved; Q22 added (Nevada uninsured-discount law to confirm). No code changed.

## 2026-11-08 — Assistance limits in dollars (D-038), 13 hospital policies proposed, product review

- `assistance.plain_message`, `facility_policy`, `site_message`: "You may qualify for free care at X if your household makes under $31,920 (1 person) or $66,000 (family of 4)…", exact from the reviewed percentage × HHS guideline, shown rounded down. API: `GET /v1/assistance/message?state=`, `GET /v1/facilities/{id}/assistance`, and `message` in the check result.
- `data/reference/assistance_policies.csv`: 13 proposed policies with evidence from the hospitals' or systems' own pages (UMC, Sunrise/MountainView/Southern Hills via HCA's company page, the 3 St. Rose campuses, Renown ×2, Carson Tahoe, North Vista, Saint Mary's, Banner Churchill); unreviewed. A Virginia "Valley Health System" policy and a California "St. Rose Hospital" policy turned up in searches and were rejected as the wrong organizations.
- Review page lists proposed assistance policies and bundles.
- `docs/PRODUCT_REVIEW.md`: what is missing and suggested order (Q21).

`make lint typecheck test`: `265 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `265 passed, 1 warning`.

## 2026-11-08 — Auto-publish (D-035), approved catalog, bundles (D-036), financial assistance (D-037), implemented and tested

Cooper: yes to automatic publishing of clean refreshes and to approving all proposed services and provider types; bundles with optional pieces; financial assistance on every page.
- `publish.auto_check` / `auto_publish_pending`, CLI `auto-publish`.
- `data/reference/service_catalog.csv` and `provider_types.csv`: all rows reviewed by Cooper (2026-11-08).
- Migration `0013_bundles_assistance.py`; loaders in `reference/catalog.py` (bundles, poverty guidelines, assistance policies; run by `catalog`).
- `procedurescout_core/bundles.py` (estimate by cash/list/one published plan; missing pieces never $0; complete flag), `data/reference/bundles.csv` (upper endoscopy, colonoscopy, vaginal birth; proposed, need clinical review).
- `procedurescout_core/assistance.py` (site message, guideline lookup, may-qualify check), `data/reference/poverty_guidelines.csv` (HHS 2026, checked against the ASPE detailed-guidelines PDF), `data/reference/assistance_policies.csv` (header only, to be collected).
- API `care_routes.py`: assistance message and check, bundles, facility plans, bundle estimate. `/v1/services` now lists services only (bundles separately).
- Found and fixed: `choose_per_facility` failed when a facility had no CCN (providers outside CMS lists); the nv-all tests now keep the catalog, alias, website, discovery and probe steps offline instead of writing to the test database.
- New docs: `BUNDLED_PRICING_SPEC.md`, `FINANCIAL_ASSISTANCE_SPEC.md`.
- Tests: `tests/test_bundles_assistance.py` (5); catalog tests updated for the approvals.

`make lint typecheck test`: `265 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `265 passed, 1 warning`.

## 2026-11-08 — Service catalog, provider types, search API and review page, implemented and tested

Cooper: yes to all three next steps. Recorded as D-034.
- Migration `0012_service_catalog.py`; `reference/catalog.py` (CLI `catalog`, also in `nv-all`): provider types from `data/reference/provider_types.csv` (5 approved by Cooper's list, 6 proposed), CMS facility types mapped to hospital / surgery center, services from `data/reference/service_catalog.csv` (18 AI-suggested entries, all `proposed`; code numbers only).
- `procedurescout_core/search.py` + `apps/api/procedurescout_api/search_routes.py`: `GET /v1/services`, `GET /v1/provider-types`, `GET /v1/search` (approved service or known code, near a point, optional provider type; exact amounts as strings; nearby facilities without published prices listed as such). `docs/API_CONTRACTS.md` created.
- `apps/api/procedurescout_api/admin_routes.py`: `/admin/reviews` page with approve/reject per hospital, interim name + password sign-in, forged-form protection; proposed services and provider types listed. Off unless configured.
- Tests: `tests/test_search_and_review.py` (12).
- Not yet: hosting (so nothing is live), multi-factor sign-in, the website itself.

`make lint typecheck test`: `260 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `260 passed, 1 warning`.

## 2026-11-08 — D-033 approved; review step and published Parquet files, implemented and tested

Cooper approved D-033 ("Yes").
- Migration `0011_published_files.py`: review fields on `src.dataset_version`; `src.published_file` manifest (exact sums, SHA-256, one current file per facility and price source); `price.published_file` view for the API role.
- `procedurescout_ingest/publish.py`: `pending_reviews`, `approve` (exact Parquet via `parquet_io.write_dataset`, verified against the database, stored without overwrite, previous dataset and file retired, audit event, one transaction), `reject` (reason required).
- `procedurescout_core/object_store.py` (local store; S3-compatible store waits for the hosting decision) and `procedurescout_core/price_store.py` (`find_prices`: validates facilities, code type and code before reading; only current published files; Decimal amounts).
- CLI: `review-list`, `approve --dataset --reviewer [--note]`, `reject --dataset --reviewer --reason`; store folder from `PRICE_STORE_DIR`.
- CLAUDE.md rule 7 updated for published Parquet files.
- Not yet: a persistent database or store (nothing is reviewed or published for real until hosting is chosen and approved); an admin console page for the review; an API endpoint.
- Tests: `tests/test_publish.py` (6).

`make lint typecheck test`: `248 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `248 passed, 1 warning`.

## 2026-11-08 — Run #13: 29 Nevada hospitals, 48,972,607 prices staged, 16 refused; storage comparison

Artifact `reference-nv (12).zip` (read 2026-11-08), plus `prices-home (1).zip` (Carson Valley downloaded on Cooper's computer).

- Price load: 31 files chosen, 30 downloaded (5,880,788,068 bytes), **29 loaded, 48,972,607 prices staged, 16 refused** (run #12: 156,776 refused). The 16 are Banner Churchill's trailing rows without a code. Nothing published.
- Fixes confirmed: Seven Hills 14,069 prices (was 0); Pershing 28,743 (was 15,678 with 13,065 refused); UHS sub-cent rates kept and flagged `more_than_4_decimals` (e.g. Summerlin 24,328); Banner, Mesa View, Mt. Grant recovered; the HCA drug-unit flags are gone (their units had more than 4 decimals).
- New: Spring Valley loaded (3,384,551 prices; its cms-hpt.txt answered this time) and Carson Valley via Cooper's computer (268,097 prices).
- Still without a file: Renown ×2 (429), Incline Village (403), William Bee Ririe, St. Rose North Las Vegas, Reno Behavioral, 2 state hospitals, Harmon, Thrive, 3 federal; Grover C. Dils (dead link); South Lyon (not the CMS template).
- `price.price_nv` 18,899,877,888 bytes with indexes; database 18,922,320,355 bytes.
- **Storage comparison** (`storage-experiment.json`): current 18,899,951,616 bytes; normalized ≈6.8 GB estimated (3,131,046 distinct items, 639 payer/plan pairs); **Parquet per facility 281,912,696 bytes**, `round_trip_exact: true`, lookup of HCPCS C1713 (22 facilities, 7,660,778 rows) 76 ms in Parquet vs 805 ms in PostgreSQL. Parquet export took 1,429 s. Proposal recorded as D-033 (awaiting Cooper).

## 2026-11-07 — Storage experiment for national scale (NAT-02), implemented and tested

- `procedurescout_ingest/storage_experiment.py`: for the loaded prices, measures (A) the current PostgreSQL table, (B) a normalized PostgreSQL layout, estimated from exact distinct item and payer/plan counts and sampled column sizes, and (C) compressed Parquet files per facility written with DuckDB (sorted by code, zstd), with an exact round-trip check of all amounts and percentages and a timed lookup of the most widely listed CPT/HCPCS code in Parquet vs PostgreSQL. Intermediate CSVs are gzip-compressed and deleted; Parquet files live in a temporary folder.
- CLI `storage-experiment`; `nv-all` runs it after the price load when `PRICE_LOAD=1` (a failure is printed, never fails the run). Workflow artifact gains `storage-experiment.json`.
- New dependency `duckdb==1.5.6` (released 2026-09-28; 24 MB wheel). A `pyarrow` wheel (55 MB) was downloaded into the build workspace while checking options, before noticing it exceeded the 50 MB ask-first limit; it was deleted and is not used.
- Workspace run on 848,430 synthetic rows (all identical items, so compression there is not representative): experiment 9.0 s, round trip exact, lookup 6 ms Parquet vs 185 ms PostgreSQL.
- Test: `test_storage_experiment_measures_layouts`.

`make lint typecheck test`: `242 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `242 passed, 1 warning`.

## 2026-11-07 — All provider types and search by service recorded (D-032); D-031 rules confirmed

Cooper: any medical or wellness provider may list (e.g. medical spas, weight-loss clinics); the home search picks a service (e.g. Botox) across everyone nearby, or narrows to a provider type. Recorded as D-032 (provider types, our own service catalog with units, code links where codes exist), PRV-07, SRCH-06, Q18. The D-031 paid-listing rules are confirmed. No code changed.

## 2026-11-07 — Paid provider listings recorded (D-031)

Cooper: provider listings free for a few months, then paid. Recorded as D-031, PRV-06 and an updated Q17 with proposed safeguards (hospital-file prices always shown, own-error corrections free, paid placements labeled and never re-ranked). D-031 also records why prices are stored rather than read live from hospital files, and that the storage redesign will compare low-cost compressed files in object storage with a full PostgreSQL table. No code changed.

## 2026-11-07 — Scope recorded: national, all provider types, provider-entered prices and hospital corrections

Cooper: the launched site covers every US state and all provider types (hospitals, surgery centers, dental offices, others); providers sign up to enter their own prices, hospitals to correct theirs. Recorded as D-030, requirements NAT-01/02 and PRV-01–05, open questions Q14–Q17, architecture "Price sources". No code changed in this entry. Next engineering step: redesign the price layout for national volume (NAT-02) and include a source field (hospital file / provider-submitted / provider correction) from the start.

## 2026-11-07 — Run #12: first real price load (Nevada, throwaway database); fixes; hosting numbers

Artifact `reference-nv (11).zip` (read 2026-11-07). Home runner and `download_price_files` ticked.

**Measured:** 30 files chosen, 28 downloaded (5,634,642,372 bytes), 27 loaded (South Lyon not in the CMS template). **45,162,271 prices staged**, 156,776 refused. `price.price_nv` 17,691,525,120 bytes with indexes (14,604,566,528 table only); whole database 17,713,877,475 bytes. Nothing published. Largest: UMC 15,536,335 prices (1,674 s), Sunrise 5,399,799, MountainView 3,204,221, the four UHS Las Vegas files 3,152,020 each, Southern Hills 2,908,512. Disk guard not triggered.

New this run: Humboldt back (155,547 prices) and Centennial Hills assigned (3,152,020). Not downloaded: Carson Valley (connection reset again → now also downloaded on Cooper's computer as a fallback, `home_runner_price_sites.csv`), Grover C. Dils (dead link). Spring Valley's cms-hpt.txt timed out from Cooper's computer and was refused by GitHub this run.

Refusals investigated (the first 5 examples per rule, plus the header rows of two files read in the in-app browser on Cooper's computer):
- ~120,000 `bad_amount` for more than 4 decimal places (UHS sub-cent rates, Banner "2781.00000", Mesa View and Mt. Grant float artifacts) → amounts now stored exactly (migration 0010, D-029).
- Seven Hills: all 13,141 rows `no_code` because its columns are named "code |1" → column names compared without spaces around "|".
- Pershing: 13,065 `missing_methodology` because its dollar columns say "Hometown Health Plan NV | All" and its methodology columns "hometown health plan nv|all" → one file's payer/plan columns grouped by label ignoring case and spaces.
- Banner Churchill: 16 `no_code` rows at the very end of the file (left as refused).
- HCA files and Carson Tahoe: ~93,700 prices flagged `drug_unit_unreadable` (drug information dropped, price kept) → now split into `drug_unit_amount_unreadable` / `drug_unit_type_unknown` to see which.

**Hosting numbers** (prices checked 2026-11-07 on the providers' pages; nothing bought): free tiers hold 0.5–1 GB, so Nevada (≈17 GB today) needs a paid database.
- Supabase Pro: $25/month including 8 GB disk and a 1 GB-RAM "Micro" server; extra disk $0.125/GB; 2 GB RAM "Small" $15/month (the plan's $10 credit covers Micro). About $31/month for Nevada as stored today.
- Neon Launch: no minimum; storage $0.35/GB-month (≈$6 for 17 GB) plus compute $0.106 per CU-hour, which sleeps when idle.
- DigitalOcean managed PostgreSQL: from $15/month (1 GiB RAM); extra storage $0.215/GiB-month.
The row layout repeats descriptions and long row references on every price; moving them to a per-item table could roughly halve the size before anything is bought.

Tests after the fixes: `test_spaced_column_names_and_payer_labels_in_different_case`, `test_sub_cent_amounts_kept_and_flagged`, `test_sub_cent_values_kept_exactly`; refusal test now uses 16 decimal places.

`make lint typecheck test`: `241 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `241 passed, 1 warning`.

## 2026-11-07 — Price reader (step 2b), implemented and tested; not yet run on real files

- `procedurescout_ingest/price_parser.py`: CMS JSON, CSV tall and CSV wide (v2.x and v3.x) → one `ParsedPrice` per published amount, or a `RejectedRow` with a reason. Exact Decimal amounts via `procedurescout_core.money`; negotiated rates need payer, plan and methodology; primary code by `CODE_PRIORITY`, others kept in `other_codes`; Windows-1252 fallback per CSV cell; drug units and allowed-amount counts validated (D-028, `DATA_NORMALIZATION.md`).
- `procedurescout_ingest/price_load.py`: import run moved through the state machine to `quality_review`, staged dataset version, PostgreSQL COPY into `price.price`. Nothing published.
- `price_files.check_price_files(load=True)`: loads each file in its own savepoint (a broken file is rolled back and reported `load_failed`), stores the load summary in `transparency_file.read_summary.load`, stops loading when free disk falls under 4 GiB, and reports the size of `price.price_nv` and of the database.
- Migration `0009_price_other_codes.py`. `ParsedPrice` gains `drug_unit`, `drug_unit_type`, `other_codes`, `quality_flags`.
- CLI: `PRICE_LOAD=1` turns loading on. Workflow: the same "download_price_files" tick box now also loads; a disk-cleanup step frees space on GitHub's machine first; job limit 300 minutes; new outputs `price-load.csv` (per hospital: prices staged/refused by type and rule, flags) and `price-size.txt` (rows and database size).
- Workspace measurement: 848,430 rows from a 100 MB synthetic JSON loaded in 18.3 s (≈46,000 rows/s), ≈368 bytes per row with indexes (one row per amount; descriptions repeat per row).
- Tests: `tests/test_price_parser.py` (6), `test_load_stages_prices_and_publishes_nothing`, `test_load_skipped_when_disk_is_low`.

`make lint typecheck test`: `238 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `238 passed, 1 warning`.

## 2026-11-07 — Run #11: 27 Nevada price files read; Centennial Hills and Spring Valley decisions; TLS 1.3 at home

Artifact `reference-nv (10).zip` (read 2026-11-07), plus `prices-home.zip` and `hpt-home (3).zip` produced by the run.

- Price-file check: 28 chosen, **27 downloaded and read** (5,500,329,327 bytes). New since run #10: Carson Valley (CSV tall, 153,291 rows, 2026-03-27; the dropped-connection retry or a calmer server), **Boulder City and Desert Parkway downloaded on Cooper's computer** (`fetched_via = home_runner`).
  - Boulder City: CSV tall v2.0.0, 51,548 rows, `last_updated_on` 9/30/2025 (**over a year old**), 87 rows with non-UTF-8 bytes (likely a Windows-1252 file: the price reader must handle it).
  - Desert Parkway: CSV wide v3.0.0, 41 rows, 2026-02-05.
  - Still not downloaded: Grover C. Dils (dead Change Healthcare link).
- **Humboldt dropped out this run**: its cms-hpt.txt answered 403 to GitHub (it worked in runs #8–#10), and Cooper's computer failed with "Could not create SSL/TLS secure channel" (Windows PowerShell 5.1 allowed only TLS 1.2). Both home scripts now also allow TLS 1.3 where Windows supports it (parse-checked and re-run under PowerShell 7.4.6; not yet run on Windows PowerShell 5.1).
- **Spring Valley's and Centennial Hills' cms-hpt.txt were read** this time (both matched), but their files were held back: Centennial Hills' file also lists 2 of its ERs; Spring Valley's lists its ER at Blue Diamond plus Spring Mountain Sahara (294010) and Spring Mountain Treatment Center (294011), separate CMS facilities described as its extensions. Cooper's answer "1" → D-027: 3 more co-listed rows, 2 approved `campus_of` relationships, and discovery now gives a file to the parent when the only other named facilities are its approved campus children (`listed_in_parent_file` for each child). New consumer status `in_parent_file`.

Tests: `test_campus_child_listed_with_parent_gives_file_to_parent`; `test_reviewed_relationships_file_is_well_formed` replaces the header-only check now that the file holds reviewed rows.

`make lint typecheck test`: `230 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `230 passed, 1 warning`.

## 2026-11-07 — Run #10: Nevada price files downloaded, read and deleted; home-computer fallback for price files

Artifact `reference-nv (9).zip` (read 2026-11-07). Home runner job and `download_price_files` both ticked.

Discovery: 49 entries recorded as co-listed (the 31 approved names; some appear in more than one file), **31 price files assigned to one hospital** (22 in run #9). Probe checked only the 32 Nevada files and skipped 104 out-of-area ones.

Price-file check (`price_file_check`): 29 files chosen (one per hospital; the older Sunrise and MountainView hospital-site links skipped as decided), **25 downloaded and read**, 5,448,758,364 bytes in total, about 3.0 million charge items/rows. Formats: 10 JSON, 10 CSV wide, 4 CSV tall, 1 not the CMS template. Versions: 22 × 3.0/3.0.0, 2 × 2.0.0. UMC (2.4 GB JSON) read in 177 s; Sunrise (788 MB) in 37 s.

- Dates written inside the files: 22 dated 2026, Seven Hills 2025-12-31, **Pershing 2024-10-15 (flagged: over a year old)**.
- **South Lyon**: not in the CMS template (no version, no last_updated_on, no payer columns) → status `not_published`.
- Small encoding problems: 1–3 rows each in the UHS files (Valley, Northern Nevada, Summerlin, Henderson, West Henderson) and Seven Hills contain bytes that are not UTF-8; one ragged row at Valley. The price reader must handle these per row.
- Summerlin, Henderson and West Henderson files are different files (different SHA-256) with the same 210,460 rows: the UHS Las Vegas hospitals publish the same chargemaster.
- **Not downloaded (4)**: Carson Valley (connection reset by peer, transient: now retried once), Boulder City and Desert Parkway (HTTP 403 to GitHub: now downloaded on Cooper's computer, D-026), Grover C. Dils / Lincoln County (assets.changehealthcare.com does not exist: dead link, hospital to be told).
- Still no file: Renown ×2 (429), Incline Village (403), William Bee Ririe (no cms-hpt.txt), Spring Valley + its two behavioral units (403 to GitHub; Cooper's computer could not resolve the name this time), St. Rose North Las Vegas, Reno Behavioral, 2 state hospitals, Harmon, Thrive, 3 federal.

Changes after the run:
- `price_files.http_downloader`: one retry after a dropped connection.
- `price_files.load_home_price_files` + `with_home_fallback`; CLI reads `HOME_PRICE_DIR`. `scripts/fetch_prices_home.ps1` (tested with PowerShell 7.4.6 on Linux against a local test server: ok, 503 then 200 retried, 403 recorded, over-limit file removed, duplicate URLs downloaded once, mixed-case `MRF-URL` lines, missing site reported). `data/reference/home_runner_price_sites.csv` (bchcares.org, desertparkway.com).
- Migration `0008_price_file_via.py`; `price-files.csv` export gains `fetched_via`.
- Workflow: the home job also downloads those price files when `download_price_files` is ticked (non-blocking step, artifact `prices-home` kept 1 day); the load job uses them only when GitHub's download fails.
- Tests: `test_downloader_retries_a_dropped_connection`, `test_load_home_price_files`, `test_home_fallback_only_when_github_fails`, `test_check_records_home_download_and_deletes_it`.

`make lint typecheck test`: `229 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `229 passed, 1 warning`.

## 2026-11-06 — Cooper's approvals; price-file download + check (step 2a), implemented and tested

Cooper answered "1, 1, 1" (2026-11-06):
1. Assign the 7 held-back files to their hospitals → `data/reference/hpt_co_listed_locations_reviewed.csv` (31 exact location/hospital pairs from run #9), `match_status = 'co_listed'` (D-023).
2. Use the newer Sunrise/MountainView links → general rule: newest server Last-Modified wins per hospital (D-024).
3. Download the Nevada price files on GitHub's throwaway runner (≈5 GB) → D-025.

Built:
- Migration `0007_price_file_check.py` (co_listed status + `co_listed_with`; `transparency_file.object_store_key` optional and check-result columns; dataset `price_file_check`).
- `discovery.load_co_listed` and the co-listed pass in `discover` (only when the file's matched locations are one hospital and every other name is approved for that hospital; ambiguous names still block). Matched entries from another site's cms-hpt.txt now show their CCN instead of `ccn:?`.
- `procedurescout_ingest/price_files.py`: one file per hospital (newest server date), streamed download with SHA-256 and a 4 GiB limit, format detection, one bounded-memory read (JSON via `ijson` events, numbers as Decimal and only counted; CSV tall/wide), results to `src.transparency_file` + `src.file_facility`, temporary file deleted. Flags: missing/unsupported version, missing/invalid/over-a-year-old `last_updated_on`, ragged CSV rows, non-UTF-8 bytes, Excel, ZIP oddities.
- CLI `price-files`; `nv-all` runs it only when `PRICE_FILE_DOWNLOADS=1`.
- Workflow `reference-nv.yml`: new tick box `download_price_files` (default off), job time limit 150 minutes, new export `price-files.csv`. (Protected file: Cooper copies it.)
- New dependency `ijson==3.6.0` (C backend). Reading a 300 MB synthetic JSON took 9.2 s in the workspace.
- Tests: `tests/test_price_files.py` (10 tests) and 3 co-listed tests in `tests/test_discovery.py`; synthetic fixtures in `tests/fixtures/price_files/`.

`make lint typecheck test`: `225 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `225 passed, 1 warning`.

Status: Implemented and Tested (synthetic). Not yet run against real files.

## 2026-11-06 — Size-check run #9 (headers only, nothing downloaded); probe narrowed

Artifact `reference-nv (8).zip` (read 2026-11-06). Home runner job ran.

- 135 price-file URLs were checked; **113 of them were out-of-area or shared** (CommonSpirit and Banner network cms-hpt.txt files list hospitals in other states). The headline `total_reported: 8654.8 MB` therefore overstates Nevada.
- **Nevada files only** (22 assigned + 7 held back), sizes as the servers report them:
  - Sized, assigned (8): UMC 2438.7 MB, West Henderson 168.4, Carson Valley 57.1, Banner Churchill 25.8, Northeastern Nevada 16.6, Seven Hills 8.1, Battle Mountain 1.3, Pershing 0.9 = 2716.9 MB.
  - Held back, sized (7 hospitals): Sunrise 953.2 (hospital-site link) / 788.1 (sunrisehealthinfo.com link), MountainView 576.6 / 471.9, Southern Hills 433.1, Summerlin 168.4, Henderson 168.4, Northern Nevada Medical Center 71.8, Valley 59.5.
  - Size not reported (9): North Vista, Saint Mary's, the 3 Dignity St. Rose campuses, Mt. Grant, Mesa View, Desert View, South Lyon.
  - Failed (5): Carson Tahoe and Humboldt (Craneware API, HEAD answered 404), Boulder City and Desert Parkway (HTTP 403 to GitHub; both cms-hpt.txt files came from the home runner), Grover C. Dils / Lincoln County (assets.changehealthcare.com does not resolve: the published link looks dead).
  - Known Nevada total ≈ 4.9 GB (using the newer Sunrise/MountainView links) plus 9 files of unknown size.
- **Why 7 hospitals are held back**: each file also lists the hospital's own freestanding ERs or clinics ("ER at Green Valley Ranch, an Extension of Henderson Hospital", "SLS - SUNRISE HOSPITAL AND MC", …), which are not CMS hospitals in `ref.facility`. The rule that a shared file is assigned only when every location matches did its job; these need a reviewer's decision.
- **Server dates worth flagging** (Last-Modified header, a server claim, not the file's own `last_updated_on`): South Lyon 2023-11-30, Pershing 2024-10-14, Sunrise and MountainView hospital-site links 2025-01-03 (the sunrisehealthinfo.com links say 2026-10-21).
- Spring Valley and Centennial Hills cms-hpt.txt timed out from the home computer this time (they worked in run #8); dpbh.nv.gov timed out too.

Changes after the run:
- `discovery.probe_sources` now checks only files assigned to one of our facilities or held back with at least one matched entry; out-of-area files are counted as `probe_skipped_out_of_area`, and held-back rows name the matched CCNs.
- `discovery.http_prober` reads GET headers when HEAD returns 404 (pricing APIs such as Craneware may answer only GET).
- Tests updated: `test_prober_reads_headers_without_downloading`, `test_probe_sources_records_sizes`.

`make lint typecheck test`: `212 passed, 1 warning` (Python 3.13); `/tmp/v312/bin/python -m pytest -q`: `212 passed, 1 warning`.

## 2026-11-06 — Price-file size check (no downloads), implemented and tested

Before any price file is downloaded (CLAUDE.md: ask before downloads over 50 MB), the run now asks each known price-file server for headers only.

- Migration `0006_source_probe.py`: `src.source_probe` (method HEAD or GET-headers, status, final URL, Content-Length, Content-Type, Last-Modified, error).
- `discovery.http_prober` (HEAD; if refused or no size, a GET whose body is never read; one retry on 429/5xx) and `discovery.probe_sources`; CLI `probe`; `nv-all` runs it after discovery. Results appear in the rejects export as `probe_ok` / `probe_failed` with size and last-modified per file.
- Tests: `test_prober_reads_headers_without_downloading` (asserts the exact requests made), `test_probe_sources_records_sizes`.

`make lint typecheck test`: `212 passed, 1 warning` (Python 3.13 and 3.12).

## 2026-11-06 — Discovery run #8: live from GitHub + Cooper's computer (all live, no saved copies)

Artifacts `reference-nv (7).zip` and `hpt-home.zip` (read 2026-11-06). Repository confirmed private (lock icon). Self-hosted runner `DESKTOP-69FBOU0`, labels self-hosted/Windows/X64/procedurescout-home, runner 2.338.2.

- **Home runner job on Windows PowerShell 5.1 succeeded**: 29 of 34 sites fetched. Failures there: dpbh.nv.gov 404, renown.org 429, tfhd.com 403, wbrhely.org 403, hghospital.org "Could not create SSL/TLS secure channel" (GitHub's own fetch of hghospital.org worked, so no effect).
- Discovery: 34 sites; 8 refused GitHub (403) and were read from the home runner's live fetch (Boulder City, Mesa View, Spring Valley, Centennial Hills, Desert Parkway, Henderson, Summerlin, Valley Hospital); 4 failed from both networks.
- **33 hospitals matched to a live price-file entry**; 22 price files assigned to one hospital. Desert Parkway now matches (alias approved) and Banner Churchill matched again.
- Not found, by reason: Renown Regional + Renown South Meadows (HTTP 429 to both networks, opens in a normal browser), Incline Village (HTTP 403 to both networks, opens in a browser), William Bee Ririe (no cms-hpt.txt), St. Rose North Las Vegas (not listed), Reno Behavioral (file lists no Reno location), 2 state hospitals (PDF only), Harmon and Thrive (no website), 3 federal (exempt).
- No saved copies were used (`captured_copies_available: 0`); the manual William Bee Ririe link stayed unapproved.

Status: SRC-01 discovery Implemented, Tested, and run against live sources for Nevada (throwaway database). Not Deployed.

## 2026-11-06 — Home-computer fetches (D-021), implemented and tested; then run as #8

- Migration `0005_home_runner.py`: `src.hpt_txt_fetch.fetched_via`.
- `scripts/fetch_hpt_home.ps1`: fetches approved sites' cms-hpt.txt (redirects followed, 429/502/503/504 retried up to 3 times, other errors recorded), writes files byte-for-byte plus `fetches.json`. Tested with PowerShell 7.4.6 on Linux against a local test server: ok, redirect (final URL recorded), 403 (recorded, no file), 429 then 200 (retried), unreviewed and not-found rows skipped, CRLF bytes preserved. The first run found and fixed a file-naming bug. **Not yet run on Windows PowerShell 5.1** (Cooper's computer). PowerShell 7.4.6 (72 MB) was downloaded into the build workspace only for this test; it is not part of the project.
- `discovery.load_home_fetches` + `discover(..., home=...)`; `HPT_HOME_DIR` read by the CLI. Tests: `test_home_runner_fetch_used_when_github_is_refused`, `test_home_runner_failure_is_reported`, `test_no_home_directory_means_no_home_fetches`.
- `.github/workflows/reference-nv.yml`: new optional `home-fetch` job on `[self-hosted, windows, procedurescout-home]`; the `load` job downloads its output and passes it on. Input `use_home_computer` (default on).
- The repository was found to be **public** (2026-11-06); it must be made private before connecting the runner.

`make lint typecheck test`: `210 passed, 1 warning` (Python 3.13 and 3.12).

## 2026-11-06 — Saved copies switched off (D-020); Desert Parkway alias approved

- Cooper: do not use anything saved. All 20 rows in `data/reference/hpt_captured/manifest.csv` (19 approved copies + the pending Renown copy) are now unapproved; the William Bee Ririe manual link is unapproved. Added `data/reference/hpt_captured/README.md` explaining why the files remain.
- Cooper confirmed "Desert Parkway Behavioral Healthcare Hospital" = 294013 (alias approved 2026-11-06).
- Expected effect on the next run: the sites that refuse GitHub's servers (in run #7: Boulder City, Spring Valley incl. the two Spring Mountain hospitals, Centennial Hills, Henderson, Summerlin, Tahoe Forest/Incline Village, Valley Hospital; plus Renown ×2 if it rate-limits again) will be reported as not reachable instead of matched.

`make lint typecheck test`: `207 passed, 1 warning`.

## 2026-11-06 — Discovery run #7 (GitHub Actions)

Artifact `reference-nv (6).zip` (read 2026-11-06). First push failed with GitHub's server-side "fatal error in commit_refs_rules"; it succeeded on retry.

- 34 sites, 167 cms-hpt.txt blocks; **32 hospitals matched to a price-file entry**; 21 price files assigned to a single hospital; William Bee Ririe's hand-entered link loaded (33 hospitals with a known price-file location).
- 7 sites refused GitHub's servers (HTTP 403) and were read from the approved captured copies (Boulder City, Spring Valley, Centennial Hills, Henderson, Summerlin, Tahoe Forest, Valley Hospital); the other 12 captured copies were not needed because the live fetch worked.
- Not matched: Renown ×2 (HTTP 429 even after waiting), Banner Churchill (Banner answered HTTP 502 this time; matched live in run #6), Desert Parkway (name differs by ", LLC"; alias awaiting confirmation), Reno Behavioral (its file lists no Reno location), St. Rose North Las Vegas (no file listed), William Bee Ririe (no cms-hpt.txt; manual link instead), the two state hospitals (PDF only).
- MountainView and Sunrise also appear in sunrisehealthinfo.com's file with different price-file URLs than in their own sites' files; both are stored.

Changes: temporary server errors (502/503/504) are now retried like 429 (`test_temporary_server_error_is_retried`). A captured copy of Renown's cms-hpt.txt (923 bytes, matches the browser's length) and the Desert Parkway alias were added **unreviewed**, so they are not used until Cooper approves.

`make lint typecheck test`: `207 passed, 1 warning` (Python 3.13 and 3.12).

## 2026-11-05 — Browser-check proposals approved

Cooper replied "approve all" (2026-11-05): 22 website rows, 10 aliases, 19 captured cms-hpt.txt copies and 1 manual price-file link now carry `reviewed_by = Cooper`, `reviewed_at = 2026-11-05`. Offline check in a throwaway database (live fetches disabled, captured copies only): 41 approved websites, 19 sites read from captured copies, 20 hospitals matched, 12 price files assigned to a single hospital, 1 manual source loaded. The other sites need the live run. One more name needs confirmation: "Desert Parkway Behavioral Healthcare Hospital" vs CMS "DESERT PARKWAY BEHAVIORAL HEALTHCARE HOSPITAL, LLC" (not added).

`make lint typecheck test`: `206 passed, 1 warning`.

## 2026-11-05 — Browser check of the remaining hospitals (proposals awaiting approval)

With Cooper's permission ("Allow"), Claude used the browser built into the Claude app on Cooper's computer to read public cms-hpt.txt files that refused automated requests from GitHub's servers, and to find the remaining websites. A search engine's "are you human" challenge appeared after the first browser search; it was not answered and searching switched back to the web-search tool. No price files were downloaded.

Found:
- 19 cms-hpt.txt copies saved exactly in `data/reference/hpt_captured/` with `manifest.csv` (source URL, date, who captured; reviewer empty until approved). Byte lengths match the browser's for every copy checked (e.g. Seven Hills 360, NNMC 1,044, Desert Parkway 342).
- Website corrections: Southern Hills → sunrisehealthinfo.com (its old domain redirects there), Henderson → hendersonhospital.com, West Henderson → westhendersonhospital.com, Spring Mountain Treatment Center and Spring Mountain Sahara → springvalleyhospital.com (listed there as extensions of Spring Valley Hospital), the four St. Rose campuses → commonspirit.org, Seven Hills → sevenhillsbi.com.
- New websites for 12 previously not-found hospitals (nnmc.com, mgghnv.org, wbrhely.org, bmgh.org, pershinghospital.org, carsonvalleyhealth.org, hghospital.org, desertviewhospital.com, gcdmc.org, slmcnv.org, desertparkway.com, renobehavioral.com).
- 10 name aliases to confirm (e.g. "Mt. Grant General Hospital", "Lincoln County Hospital District" for Grover C. Dils, "Rose de Lima/San Martin/Siena Hospital").
- 1 hand-entered price-file link (William Bee Ririe: homepage link to an .xlsx; no cms-hpt.txt).
- Still not found: Harmon Hospital (290042), Thrive Behavioral (294016). Problems to note: no price file listed for the St. Rose North Las Vegas campus; Reno Behavioral's cms-hpt.txt lists only out-of-state sister hospitals and its pricing page returned "Access denied" in a normal browser; South Lyon's file is dated 2023; the state psychiatric hospitals publish a PDF only.

Code (tested, synthetic): migration `0004_captured_hpt.py` (fetch rows record `live` vs `captured` with capture provenance enforced; manual sources must carry a review note); `discovery.load_captured_copies` (only approved copies, used only when the live fetch fails); `discovery.load_manual_sources`; CLI `manual-sources`; `nv-all` uses both. Tests: `test_captured_copy_used_only_when_live_fetch_fails`, `test_captured_copy_requires_provenance`, `test_manual_sources`, `test_committed_captured_manifest_matches_files`. `tests/conftest.py` factory now gives its manual source a review note.

`make lint typecheck test`: ruff clean, `Success: no issues found in 25 source files`, `206 passed, 1 warning`. Python 3.12.3: `206 passed, 1 warning`.

## 2026-11-05 — Reviewed aliases and blocked sites

- Cooper confirmed in chat (2026-11-05, "Yes to all") the three cms-hpt.txt names: "University Medical Center of Southern Nevada" → 290007, "Carson Tahoe Regional Healthcare" → 290019, "Mesa View Regional" → 291307. Recorded in `data/reference/facility_aliases_reviewed.csv`; they take effect on the next run.
- Sites that refused automated access (HTTP 403) or had no cms-hpt.txt: web search found public pricing pages for some (Dignity Health `dignityhealth.org/price-transparency`, Tahoe Forest `tfhd.com/shoppable-services/`, Boulder City `bchcares.org/cost-of-care/`) but no direct price-file links. Southern Hills appears on the Sunrise Health system site (`sunrisehealthinfo.com`), so the approved `southernhillshospital.com` may be the wrong place to look. No price-file URLs were recorded by hand; nothing was guessed.

## 2026-11-05 — Phase 2, step 1: first real discovery run (GitHub Actions, run #6)

Artifact `reference-nv (5).zip` (read 2026-11-05). All steps green; Phase 1 counts unchanged (107 address-level locations, 8,770 HCPCS, 768 MS-DRG).

Discovery on the 21 distinct approved sites:
- **9 sites returned a cms-hpt.txt** (57 location blocks): MountainView, Saint Mary's, Sunrise, Banner Health, Carson Tahoe, Mesa View, Northeastern Nevada Regional, North Vista, UMC.
- **6 hospitals matched exactly** by name: MountainView (290039), Saint Mary's (290009), Sunrise (290003), Banner Churchill (291313), Northeastern Nevada Regional (290008), North Vista (290005).
- **4 price files assigned to a single hospital**: Saint Mary's, Banner Churchill, Northeastern Nevada Regional, North Vista. MountainView's and Sunrise's files stay unassigned because the same file is listed for unmatched locations (freestanding ERs, physician groups, "SLS -" departments of other HCA hospitals). That is the intended rule (D-018); the per-file mapping comes in step 2.
- **3 names that need a person's confirmation** (the hospital's own file uses a different name than CMS): "University Medical Center of Southern Nevada" (umcsn.com → 290007), "Carson Tahoe Regional Healthcare" (carsontahoe.com → 290019), "Mesa View Regional" (mesaviewhospital.com → 291307).
- **12 sites gave no file**: HTTP 403 (refused automated access from GitHub's servers) at bchcares.org, springvalleyhospital.com, centennialhillshospital.com, summerlinhospital.com, tfhd.com, valleyhealthsystemlv.com, valleyhospital.net; HTTP 404 (no file at that domain) at dpbh.nv.gov, acadiahealthcare.com, dignityhealth.org; HTTP 429 (rate limit) at renown.org; southernhillshospital.com returned a web page.
- 33 of Banner's blocks are hospitals in other states; correctly left unmatched.

Fix in this change: a 429 answer is retried after the site's Retry-After (or 15 s, then 45 s); 403 and other refusals are recorded and not retried or worked around. Tests: `test_rate_limited_site_is_retried_after_waiting`, `test_forbidden_site_is_not_retried`.

`make lint typecheck test`: ruff clean, `Success: no issues found in 25 source files`, `202 passed, 1 warning`. Python 3.12.3: `202 passed, 1 warning`.

## 2026-11-05 — Phase 2, step 1: websites and cms-hpt.txt discovery

Implemented and tested on synthetic fixtures; not yet run against real hospital sites.

- `data/reference/facility_websites.csv`: all 46 CMS hospitals. 28 with a proposed website (evidence URL per row), 3 federal hospitals marked exempt (2 VA, 1 DoD), 15 with no website found by search. Researched by Claude with web search on 2026-11-05; for 7 sites a fetch of `/cms-hpt.txt` through the research tool showed the hospital's name (Renown ×2, Sunrise, North Vista, UMC, Northeastern Nevada Regional, Saint Mary's). **Approved by Cooper in chat on 2026-11-05 ("approve all")**, recorded as `reviewed_by = Cooper`, `reviewed_at = 2026-11-05`.
- `data/reference/facility_aliases_reviewed.csv`: header only; for names a person confirms (e.g. names used in cms-hpt.txt).
- Migration `0003_discovery.py`: website provenance on `ref.facility` (a website requires reviewer + date, enforced by CHECK), `hpt_exempt_reason`, `src.hpt_txt_fetch`, `src.hpt_txt_entry`.
- `procedurescout_ingest/discovery.py`: fetches `https://<site>/cms-hpt.txt` (redirects followed, 1 MB cap, web pages refused), parses blocks, stores every fetch and block as published, matches location names exactly through usable aliases, creates `src.transparency_source` per price-file URL (assigned to a facility only when every block listing that URL is matched to the same facility).
- `procedurescout_ingest/reference/websites.py`: loads only approved website/exempt rows and reviewed aliases.
- CLI: `websites`, `aliases`, `discover`; `nv-all` runs them after the reference loads, so the existing manual workflow now also performs discovery. No workflow file change needed.
- Smoke test: the real approved websites file loaded into a throwaway database (46 rows in, 28 websites, 3 exempt, 15 not found, 0 rejects).

Found and fixed while testing: a block whose mrf-url is not a URL was counted as unmatched (now invalid); a price file listed for one matched and one unmatched location was assigned to the matched facility (now unassigned).

`make lint typecheck test`: ruff clean, `Success: no issues found in 25 source files`, `200 passed, 1 warning`. Python 3.12.3: `200 passed, 1 warning`.

Next: run the Nevada workflow; review unmatched cms-hpt.txt names and add reviewed aliases.

## 2026-11-05 — Phase 1, fifth real Nevada run (GitHub Actions, run #5) — green

Artifact `reference-nv (4).zip` (read 2026-11-05). All steps succeeded. Same counts as run #4 for hospitals (46), ASCs (68), census lookups (180 ZCTAs, 17 counties), NPPES (63/65), HCPCS (8,770), MS-DRG (768). Geocoding this time:

- The Census **batch** endpoint answered (the HTTP 502 in runs #3–#4 was an outage, not a blocked request), so the one-address fallback was not needed and remains untested live.
- 107 of 114 facilities have address-level coordinates (90 exact, 17 non-exact matches), all passing the state and county checks (no `geocode_wrong_state` / `geocode_wrong_county` rejects).
- 7 at ZIP centroid: 290041 Summerlin Hospital (geocoder tie, not used), 29C0001131 (no match), and 5 ASCs with no street address (3 shared-NPI ASCs that got no NPI link, 2 NPPES ZIP mismatches).
- County FIPS missing for 1 facility (its ZCTA crosses county lines).

The coordinates themselves were not inspected (the artifact's facility list has no latitude/longitude columns); they are trusted only to the extent of the state/county agreement check.

**Phase 1 status:** loaders Implemented and Tested, and verified against the live official sources in a throwaway CI database. Nothing is Deployed: no persistent database exists yet, so the data is reloaded from source on each run.

Open items for Phase 1:
- AHRQ health systems: not loaded (file URL unconfirmed, Q7).
- Human review: 3 ASC pairs sharing an NPI (29C0001056/1079, 29C0001057/1077, 29C0001006/1084), 1 ASC listed twice by CMS (29C0001057), 5 names shared by more than one facility, Summerlin Hospital geocoder tie; campus relationships (Q8).
- Revenue codes / ICD not loaded (Q10).

## 2026-11-05 — Phase 1, fourth real Nevada run (GitHub Actions, run #4) — first green run

Workflow finished with a green check. Artifact `reference-nv (3).zip` (read 2026-11-05). All eight steps succeeded:

| Step | In | Loaded | Rejected | Notes |
|---|---|---|---|---|
| hospitals (PDC `xubh-q36u`, modified 2026-07-22) | 46 | 46 | 0 | 25 acute care, 13 critical access, 8 psychiatric; 25 carry a star rating |
| ASCs (PDC `4jcv-atw7`, modified 2025-12-16) | 69 | 68 | 1 | duplicate 29C0001057; 3 shared-NPI warnings |
| census lookups | 180 | 180 | 0 | 17 counties, 180 ZCTAs |
| NPPES addresses | 65 | 63 | 0 | 2 ZIP mismatches |
| geocode | 114 | 114 | 0 | **all 114 at ZCTA centroid**: the Census batch geocoder returned HTTP 502 on all 4 attempts (also in run #3), so no address-level coordinates. County FIPS for the 46 hospitals (from CMS county names); none for the 68 ASCs |
| relationships | 0 | 0 | 0 | review file empty, as intended |
| HCPCS Level II, October 2026 file | 8,770 | 8,770 | 0 | 1,322 with a termination date; 579 modifier records skipped; 0 numeric (CPT-like) codes found. Confirms the trimmed-line fix. Descriptor text not spot-checked (not in the artifact) |
| MS-DRG v44, FY2027 Table 5 correction notice | 768 | 768 | 0 | identical to the final-rule sheet |

AHRQ health systems were not loaded (no file URL given; Q7).

Fixes in this change:
- Geocoder: if the batch endpoint fails, the one-address endpoint (`/geocoder/geographies/address`, JSON, numbers read as Decimal) is used per facility; five failures in a row = unavailable → ZIP centroids. The source records `batch` or `single`. Tests: `test_single_response_parsing_uses_decimals`, `test_batch_failure_falls_back_to_single`, `test_single_endpoint_down_raises`.
- ZCTA fallback now sets county FIPS when the facility has none and the ZCTA lies wholly in one county; ZCTAs crossing county lines give no county. Test: `test_zcta_fallback_county_only_when_zcta_in_one_county`.
- An outage no longer adds one "missing result" warning per facility. Test: `test_outage_does_not_add_per_row_noise`.

`make lint typecheck test`: ruff clean, `Success: no issues found in 23 source files`, `191 passed, 1 warning`. Python 3.12.3: `191 passed, 1 warning`.

Next: run #5 to see whether the one-address geocoder works from GitHub Actions.

## 2026-11-05 — Phase 1, third real Nevada run (GitHub Actions, run #3)

Artifact `reference-nv (2).zip` (read 2026-11-05).

| Step | Status | In | Loaded | Rejected | Notes |
|---|---|---|---|---|---|
| hospitals | succeeded | 46 | 46 | 0 | |
| ASCs | succeeded | 69 | 68 | 1 | |
| census lookups | **succeeded** | 180 | 180 | 0 | 17 Nevada counties, 180 ZCTAs |
| NPPES addresses | succeeded | 65 | 63 | 0 | 2 ZIP mismatches (29C0001059, 29C0001125) |
| geocode | **failed** | — | — | — | `Census geocoder returned HTTP 502` (server error at the Census Bureau); the whole step rolled back, so no facility got even a ZIP-level location or county FIPS |
| HCPCS | **failed** | — | — | — | no zip member recognized. Archive holds `HCPC2026_OCT_ANWEB_09232026.txt` (3,208,022 bytes), `.xlsx`, transaction report, corrections, `HCPC2026_recordlayout.txt`, NOC codes, `proc_notes_OCT2026.txt`. Likely cause: the detector required lines of at least 293 characters; the 2026 file probably trims trailing blanks (not confirmed) |
| MS-DRG | **succeeded** | 768 | 768 | 0 | correction-notice sheet "FY 2027 Table 5 CN" used; vs final rule "FY 2027 Table 5 FR": 0 titles changed, 0 codes added, 0 removed |

Fixes in this change:
- Geocoder: server and network errors are retried (waits of 10, 30, 60 s); if the geocoder is still down the step continues with ZIP centroids and records a `geocoder_unavailable` warning. Tests: `test_geocoder_retries_server_errors`, `test_geocoder_gives_up_after_retries`, `test_geocoder_outage_falls_back_to_zcta`.
- HCPCS: the detector no longer requires full-length lines (it checks the code in columns 1–5 and the record id in column 11); a new guard refuses the load if most codes have no added date (the layout would have moved). If detection fails again the error includes line counts, length ranges and the first two lines of each text member. Tests: `test_hcpcs_trimmed_lines_detected_and_parsed`, `test_hcpcs_layout_without_dates_refused`, `test_describe_text_members`.

`make lint typecheck test`: ruff clean, `Success: no issues found in 23 source files`, `186 passed, 1 warning`. Python 3.12.3: `186 passed, 1 warning`.

Next: run #4.

## 2026-11-05 — Phase 1, second real Nevada run (GitHub Actions, run #2)

Artifact `reference-nv (1).zip` (read 2026-11-05). Every step now ran thanks to the continue-on-failure change.

| Step | Status | In | Loaded | Rejected | Notes |
|---|---|---|---|---|---|
| hospitals | succeeded | 46 | 46 | 0 | same as run #1 |
| ASCs | succeeded | 69 | 68 | 1 | same as run #1 |
| census lookups | **failed** | — | — | — | `bad coordinate '+144.751149'`: the 2026 Gazetteer writes signed coordinates |
| NPPES addresses | succeeded | 65 | 63 | 0 | 2 address mismatches (e.g. 29C0001059: NPPES ZIP 89113 vs CMS 89147) left at ZIP level |
| geocode | succeeded (did nothing) | 0 | 0 | 1 | `no_counties` because census lookups failed |
| HCPCS | **failed, unrecorded** | — | — | — | failed before its lineage row was written, so the reason is not in the artifact |
| MS-DRG (FY2027 Table 5) | succeeded | 1538 | 768 | 770 | the workbook holds two tables (final rule + correction notice); the loader read both as one and rejected the second as duplicates, so the 768 codes came from the **final-rule** table, not the correction notice |
| report | — | — | — | — | 5 names shared by more than one facility (ambiguous by design, e.g. two "DIGESTIVE DISEASE CENTER GREEN VALLEY" CCNs) |

Fixes in this change:
- Gazetteer coordinates may carry a `+` sign. Test: `test_gazetteer_signed_coordinates`.
- Table 5: each worksheet is read separately; if there are several, the one marked "Correction" is used and the titles/codes it changed are counted; several unmarked tables are refused. Tests: `test_table5_correction_notice_supersedes_final_rule`, `test_table5_two_unmarked_tables_refused`.
- `nv-all` records a `failed` lineage row (with the error) for a step that fails before loading starts, e.g. during download or unzip. Zip errors list the archive's contents. Tests: `test_nv_all_records_failures_that_happen_before_loading`, `test_unzip_error_lists_archive_contents`.

`make lint typecheck test`: ruff clean, `Success: no issues found in 23 source files`, `180 passed, 1 warning`. Python 3.12.3: `180 passed, 1 warning`.

Next: run #3.

## 2026-11-05 — Phase 1, first real Nevada run (GitHub Actions, run #1)

Cooper ran the manual workflow `Reference data — Nevada (manual)` on commit `5d2f075`. Result: **failed after 36 s**. Artifact `reference-nv.zip` contents (read 2026-11-05):

| Step | Status | Rows in | Loaded | Rejected | Notes |
|---|---|---|---|---|---|
| cms_hospital_general_information (modified 2026-07-22) | succeeded | 46 | 46 | 0 | 25 acute care (incl. 2 VA, 1 DoD), 13 critical access, 8 psychiatric; 33 of 46 rated |
| cms_asc_facility (modified 2025-12-16) | succeeded | 69 | 68 | 1 | 29C0001057 listed twice (first kept). 3 NPI warnings: 29C0001079, 29C0001077, 29C0001084 share an NPI with 29C0001056, 29C0001057, 29C0001006 respectively — left unmerged, need human review |
| census_zcta_county_relationship | **failed** | — | — | — | `ZCTA Gazetteer file lacks columns ('geoid', 'aland', 'intptlat', 'intptlong')` — the 2026 Gazetteer file is not tab-delimited as the loader assumed |

Steps after the failure (NPPES, geocode, HCPCS, MS-DRG) did not run.

Fixes in this change:
- `census.parse_gazetteer` now detects the delimiter from the header (tab, pipe or comma) and error messages list the columns actually found. Tests: `test_gazetteer_other_delimiters`.
- `nv-all` keeps going after a failed step and exits non-zero at the end, so one run shows every problem. Test: `test_nv_all_continues_after_a_failed_step`.

`make lint typecheck test` after the fix: ruff clean, `Success: no issues found in 23 source files`, `175 passed, 1 warning`. Python 3.12.3: `175 passed, 1 warning`.

Next: re-run the workflow.

## 2026-11-04 — Phase 1 (facility and reference data), first pass

Built by Claude (Cowork) in a cloud workspace. **Not yet pushed; CI has not run on this change; no real data has been loaded.** The build workspace's network blocks data.cms.gov, census.gov, cms.gov, ahrq.gov and npiregistry.cms.hhs.gov (proxy policy 403), so every loader was tested only on synthetic fixtures (`tests/fixtures/reference/synthetic_*`). File layouts were checked against the official documentation and live API schema responses (see `DATA_SOURCES.md`), not against downloaded files.

### Implemented and tested (synthetic fixtures)

- Migration `0002_facility_reference.py`: 10-character ASC CCNs; raw CMS facility type and county; geocode precision (`address` / `zcta_centroid`) tied to `geom`; sourced health-system links; health systems keyed by (source, source_system_id) with `UNIQUE(name)` dropped (D-013); facility aliases with normalized key, match basis (ccn/npi/manual) and review state; relationship review state, evidence, one approved campus parent per child, reversed pairs refused by trigger; `ref.county`, `ref.zcta`; `ref.code.descriptor_short` under the CPT licence rule; `src.reference_load` + `src.reference_reject` lineage; API grants on the two new lookup tables.
- `procedurescout_core/facility_repo.py`: exact-only name resolution among usable aliases; shared names return *ambiguous*, never a match.
- `procedurescout_ingest/reference/`: `cms_pdc.py` (PDC datastore API paging with count check, or CSV), `facilities.py` (hospitals + ASCs, upsert by CCN, unknown types rejected), `census.py` (relationship + Gazetteer parsing, Census batch geocoder request/response), `geocode.py` (address match validated against state and county, else ZCTA centroid, else nothing), `nppes.py` (ASC street addresses only when state + ZIP agree), `ahrq.py` (health systems by CCN and AHRQ system id; manual links never overwritten), `relationships.py` (reviewed CSV / proposals), `codes.py` (HCPCS Level II fixed-width, MS-DRG Table 5 .xlsx/.txt), `common.py` (50 MB download cap, SHA-256, header normalization, lineage rows), `cli.py` (one command per source, `nv-all`, `report`).
- `data/reference/facility_relationships_reviewed.csv`: header only. No relationships are seeded; none could be verified from here.
- `.github/workflows/reference-nv.yml`: manual workflow that performs the real Nevada load on a throwaway PostGIS service and uploads the report, lineage, rejects and facility list as an artifact.
- `make reference-nv`, `make reference-report`.

### Verification evidence

Environment: Python 3.13.18 and 3.12.3, PostgreSQL 16 + PostGIS 3.4 (installed in the workspace; database created with `scripts/db_init.sql`).

`make lint typecheck test` (Python 3.13):

```
All checks passed!
58 files already formatted
Success: no issues found in 23 source files
platform linux -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0
collected 172 items
tests/test_access_control.py ....                                        [  2%]
tests/test_api.py ...                                                    [  4%]
tests/test_enums_match_db.py .                                           [  4%]
tests/test_migration.py ..                                               [  5%]
tests/test_money.py .........................................            [ 29%]
tests/test_no_float_money.py .                                           [ 30%]
tests/test_payer_matching.py ........                                    [ 34%]
tests/test_price_constraints.py .............................            [ 51%]
tests/test_reference_codes.py ...........                                [ 58%]
tests/test_reference_common.py .....................                     [ 70%]
tests/test_reference_facilities.py ................                      [ 79%]
tests/test_reference_geo.py .........                                    [ 84%]
tests/test_reference_identity.py ..........                              [ 90%]
tests/test_reference_links.py .....                                      [ 93%]
tests/test_state_machine.py ...........                                  [100%]
======================== 172 passed, 1 warning in 2.33s ========================
```

Same suite on Python 3.12.3 (CI's version): `ruff` clean, `mypy` clean, `172 passed, 1 warning`.

Other checks:

- Migration round trip (base → head → base → head) passes with 0002 (`tests/test_migration.py`).
- CLI smoke run in a throwaway database (`ps_cli_smoke_test`, dropped afterwards) with the synthetic files: hospitals 2 loaded; census 3 counties, 2 ZCTAs, 1 reject; geocode 2 ZCTA centroids; HCPCS 3 codes (1 numeric code and 2 modifier records skipped); MS-DRG 3 codes, 2 rejects; a second MS-DRG run with the default `--min-rows 700` was refused and recorded as `failed` in `src.reference_load`.
- Mutation check 1: made `resolve_facility_by_name` ignore ambiguity → `test_shared_name_is_ambiguous_not_merged` failed. Restored.
- Mutation check 2: removed the geocoder county check → `test_geocode_preference_order` failed. Restored.

### Not done / not verified

- **No real Nevada data loaded.** Run the `Reference data — Nevada (manual)` workflow (Actions tab) or `make reference-nv` on a machine with internet. Expected from the live API on 2026-11-04: 46 Nevada rows in Hospital General Information and 69 in the ASC facility file.
- Unverified against real files: HCPCS zip member name and that the 2026 text layout still matches the CMS record layout; Table 5 zip contents and header text; Census batch output column order for matches (from documentation and memory of the format, not a live response); NPPES rate limits.
- AHRQ: the hospital linkage file URL could not be confirmed (ahrq.gov pages render empty to the fetch tool); the loader needs `--ahrq-file`. Newest year seen: 2023.
- Revenue codes (NUBC, licensed) and ICD were not loaded (out of scope; licensing review for RC).
- ASCs in the CMS file are those in the ASC Quality Reporting program (2024 data year), not every licensed Nevada ASC.
- Phase 0 CI: Cooper reports CI is green on GitHub; not observed from this workspace.

## 2026-11-04 — Phase 0 (foundation)

Built by Claude (Cowork) in a cloud workspace, not yet pushed to GitHub, CI not yet run.

### Implemented and tested

- Repository layout, `pyproject.toml`, pinned `requirements*.txt`, `Makefile`, `.env.example`, `docker-compose.yml`, `scripts/db_init.sql`, CI workflow.
- Migration `0001_initial_schema.py`: schemas `ref`, `src`, `price`, `fixture`; 19 enums; all tables from `DATABASE_DESIGN.md`; price CHECK constraints; LIST(state) partitioning; import-transition triggers; `price.published_price` view; API-role grants.
- `procedurescout_core`: `money.py` (Decimal parsing), `enums.py`, `import_state.py`, `matching.py`, `payer_repo.py`.
- `procedurescout_ingest/base.py`: parser adapter interface only.
- API: `/healthz`, `/v1/meta/version`.
- All 26 documents (CLAUDE.md + 25 in `docs/`, plus `LEGACY_AUDIT.md`).

### Found and fixed during Phase 0

1. Import-run event logging ran before the row existed (FK violation) → split into BEFORE (validate) and AFTER (log) triggers. Caught by tests.
2. Code-system enum had 10 values; CMS v3.0 allows 21 → aligned exactly (D-007).
3. CMS `count` is text ("1 through 10") → stored as validated text (D-005).
4. v2 `estimated_amount` had no home → `estimated_allowed` price type (D-006).
5. Amounts widened to NUMERIC(16,4) to avoid rounding sub-cent drug prices (D-008).

### Verification evidence

Environment: Python 3.13.18 (CI pins 3.12), PostgreSQL 16 + PostGIS 3.4 installed locally (no Docker daemon available in the build workspace).

`make lint typecheck test`:

```
All checks passed!
51 files already formatted
Success: no issues found in 11 source files
============================= test session starts ==============================
platform linux -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0
rootdir: /home/claude/procedurescout
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collected 100 items

tests/test_access_control.py ....                                        [  4%]
tests/test_api.py ...                                                    [  7%]
tests/test_enums_match_db.py .                                           [  8%]
tests/test_migration.py ..                                               [ 10%]
tests/test_money.py .........................................            [ 51%]
tests/test_no_float_money.py .                                           [ 52%]
tests/test_payer_matching.py ........                                    [ 60%]
tests/test_price_constraints.py .............................            [ 89%]
tests/test_state_machine.py ...........                                  [100%]

=============================== warnings summary ===============================

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 100 passed, 1 warning in 1.29s ========================
```

The one warning is a third-party deprecation notice (Starlette TestClient prefers `httpx2`), not a project issue.

Additional checks run:

- `scripts/db_init.sql` executed on a brand-new PostgreSQL 16 cluster, then the full suite: `85 passed` (before the CMS-alignment tests were added; same steps CI runs).
- Mutation check 1: made `parse_dollar` return `Decimal(0)` for missing input → `tests/test_money.py` failed (1 failed, 40 passed). Restored.
- Mutation check 2: granted the API role read access to `fixture.synthetic_price` → confirmed the role could read it (the condition `test_api_role_cannot_read_fixture_schema` asserts against). Revoked; full suite `100 passed`.

### Not done / not verified

- CI has not run (repository not yet on GitHub).
- `docker compose up` not exercised (no Docker daemon here). The MinIO image tag is unverified.
- No deployment exists.

## Next

1. Run the Nevada reference workflow; paste its report here; fix whatever the real files reveal.
2. Review the rejects (unknown hospital types, county-name mismatches, NPPES mismatches) and fill `facility_relationships_reviewed.csv` from evidence.
3. Phase 2: discovery of `cms-hpt.txt` for the loaded facilities.
