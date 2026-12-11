# Agenda source: terms and access (Houston, houstontx.gov PDF archive)

**Status: Phase B results filled (ticket L324).** The script ran twice on 2026-12-10 (stamps `20261210T030008Z` and `20261210T030049Z`), and the lead read the 20 counted texts beside their originals: 20 of 20 readable. The "Runs (Phase B)" table holds the results. This is not a legal review and it grants no permission to reuse anything.

A fact with no source reads "not found in the sources read", never "none" or "no limit". Saved pages are summarized and cited, and only the short wording a fact depends on is quoted. Public access is recorded apart from permission to reuse or redistribute. Saved-file lines below are lines of the files under `handoff/L324_sources/supplied/` (the owner's save of 2026-12-02), which are kept outside this repository.

## Source choice (AC-12)

- **Choice:** Houston, with the houstontx.gov PDF agenda archive at `https://houstontx.gov/citysec/agenda/agendaindex`. The PM's ruling: "keep Houston, with the houstontx.gov PDF agenda archive" (`PM_RULINGS_L324_source.md` row 1, line 8).
- **Pool citation:** `docs/design/SOFTWARE_DESIGN_DOCUMENT.md` line 159 lists Houston in the pitch's research pool: "These are integration candidates, not confirmed supported jurisdictions." The same line says the supported set "should cover at least two publishing patterns, such as Legistar plus a PDF, RSS or HTML source".
- **Why a PDF source:** L323 is a Legistar API source, so a PDF archive is the second publishing pattern (`PM_RULINGS_L324_source.md` line 8).
- **Why PrimeGov is not used:** its `robots.txt` has `User-agent: *` (`primegov_robots.txt:1`) and `Disallow: /` (`primegov_robots.txt:2`). Houston's portal on PrimeGov (`https://houstontx.primegov.com/public/portal`) is not requested.
- **Format handled:** PDF only. The index page says "The links below are in "pdf" format." (`houston_agendaindex.html:206`). No feed link and no HTML agenda was seen on the index; Phase B states the count read.

## Access terms

**Status: no terms page found; privacy policy saved.** This is L323's wording for the same case (`docs/data/LEGISTAR_SOURCE_TERMS.md` line 52) and the PM's ruling for L324 (`PM_RULINGS_L324_source.md` row 2).

- The saved page is the site's privacy page, `https://www.houstontx.gov/privacy` (`houston_privacy.html`). It mentions the Texas Public Information Act (`houston_privacy.html:208`). Its footer links "Policies and Procedures" (`houston_privacy.html:230`; that page was not saved) and an Accessibility Statement (`houston_privacy.html:410`). The sources read do not say what either covers.
- **"No terms found" is not permission.** It does not show that retrieval, reuse or redistribution is allowed (L323: `LEGISTAR_SOURCE_TERMS.md` line 58). Permission to reuse or redistribute: not found in the sources read. Nothing is redistributed: raw PDFs and extracted text stay outside the repository.
- The script records the status, and the privacy page's address, in each `run_report.json` (`terms_status`, `terms_pages_checked`). A missing terms page does not stop a run.

## robots.txt, apart from the terms

| Host | What the saved file says | Source |
|---|---|---|
| `www.houstontx.gov` | `User-agent: *`; `Disallow` for `/core/`, `/profiles/`, listed README files, `/admin/`, `/comment/reply/`, `/filter/tips`, `/node/add/`, `/search/`, `/search?`, `/user/register`, `/user/password`, `/user/login`, `/user/logout`, `/media/oembed` and their `/index.php/` forms. No `Crawl-delay`, no `Sitemap`. No line names `/citysec/agenda/` or `/sites/default/files/migrated/citysec/agenda/` | `houston_robots.txt:16`, `:41-78` |
| `houstontx.gov` (no `www`) | The index and agenda addresses are on this host (`saved_addresses.txt:4`, `:6`, `:7`), but only the `www` file was saved. `houstontx.gov/robots.txt` is not found in the sources read. The script fetches it live in Phase B, with one parser for each host, and checks each address against its own host's file. If the bare host's robots.txt redirects to the www address, the saved file is named for the bare host but holds the www rules; sources.json records both addresses | `saved_addresses.txt:1-7` |
| `houstontx.primegov.com` | `Disallow: /` | `primegov_robots.txt:1-2` |

## Rate limit, authentication and access

- **Rate limit:** not found in the sources read. The script keeps L323's limits: one request at a time, at least 1 second apart, at most 2 retries, a 30 second timeout, at most 20 MB per response.
- **Retried:** a timeout, a network error, an incomplete response, HTTP 429 and any status of 500 or more. Never HTTP 401 or 403. The rule is that of `connectors/validate_legistar.py` (`is_retryable`).
- **Authentication:** none seen on the index page. Phase B states what each request showed. If the archive needs a login, account, key, token or accepted agreement, the run stops and the lead asks the conductor.

## How the 20 agendas are chosen

- **Rule:** `SELECTION_RULE` in `connectors/validate_agenda_source.py`: the agenda links of the archive index, newest meeting date first on or before the cutoff date, ties by address, taken until 20 are counted. The cutoff date is a constant of the script. Both runs use the same rule and cutoff.
- **Meeting date:** read from the file name, a month, a day and a year, in the folder of that year, such as `Oct2026.pdf` in `2026/` [P] (`houston_agendaindex.html:214`, `:226`).
- **Scanned agendas:** a PDF with no extractable text is listed `needs_ocr` and not counted, and the next is taken. OCR is not built here (ticket L339). A source that needs OCR does not count as a working core connector (`docs/architecture/APPLICATION_BUILD_PLAN.md:58`).
- **Failed extraction:** a PDF that cannot be read stays among the 20 as `extraction_failed`.

## Text extraction

- **Library:** `pypdf`, imported only inside the extraction function of `connectors/validate_agenda_source.py`. It comes in through L141 (#164, the AI/ML ticket that was BL-PRJ-026), in the `connectors` extra of `ml/pyproject.toml`, and L324 edits nothing under `ml/`.
- **Version:** `pypdf==7.2.0`, BSD-3-Clause, `requires_python` >=3.10 (`handoff/pm_rulings/PM_RULINGS_AI_T-014_pypdf_r2.md:9`). The PM chose 7.2.0 over 7.1.1 because three advisories (GHSA-q8xc-gmv4-62h9, GHSA-8228-3pmm-p2wh, GHSA-vxwm-8m4v-3m2w) affect 7.1.1 and are fixed only in 7.2.0 (same file, line 9). L324's pull request cites the AI ticket's pull request for the source, licence, exact version and role.
- **Limits** [P]: at most 500 pages and 120 seconds for one PDF. A PDF over either is `extraction_failed`.
- **Encrypted PDFs:** `/Encrypt` counts 0 in both saved agendas, so no crypto extra is needed (`PM_RULINGS_AI_T-014_pypdf_r2.md:12`: "Data's count, relayed by the PM").

## Runs (Phase B)

| Item | Value |
|---|---|
| Script sha256 | `511cfe87b54e8103a8880b5d0a1a5d778189fc24e606bd30c7b2631b6aae0dbd` in both run reports (`run_report.json:2`) |
| Run 1: stamp, time, result | `20261210T030008Z`, 2026-12-10T03:00:08Z to 03:00:48Z, `success` (`20261210T030008Z/run_report.json:4-7`) |
| Run 2: stamp, time, result | `20261210T030049Z`, 2026-12-10T03:00:49Z to 03:01:25Z, `success` (`20261210T030049Z/run_report.json:4-7`) |
| Comparison: same agenda IDs and document hashes | Yes: 20 and 20 documents, `ids_equal` true, `hashes_equal` true, `differing_ids` empty (`compare_20261210T030008Z_20261210T030049Z.json:4-8`) |
| Counted agendas, `needs_ocr` agendas, `extraction_failed` agendas | 20, 0, 0 in each run (`run_report.json:29-31`). The index listed 271 links; 270 were selected, 1 was after the cutoff date 2026-11-30 (`:9`, `:26-27`, `:34`) |
| Readable agendas (at least 18 of 20) with a verdict and reason for each | 20 of 20 "yes". The reason is the same for each: the text shows the meeting body and date where the original shows them, and the item headings in the original's order, with no garbling that stops a person reading an item. Verdicts: Nov1726, Nov1026, Nov0426, Oct2726, Oct2026, Oct1326, Oct0726, Sep2926, Sep2226, Sep1526, Sep0926, Sep0126, Aug2526, Aug1826, Aug1126, Jul2826, Jul2126, Jul1426, Jul0726, Jun2326: yes. Notes, none counted against: struck-through words show as plain text (Oct2726, Sep2926, Sep2226, Aug1826); in Jun2326 the amendment table at the end interleaves two columns where a cell wraps, and each amendment can still be read. Read by the lead on 2026-12-10, each text beside its original |
| Failures | None: `failures` and `notes` are empty in both run reports (`run_report.json:36-37`), and every step is `success` (`:18-24`) |

## What is committed

A manifest row holds only: agenda ID, document address, retrieval time, document sha256, byte count, format, class and extracted-text sha256. No agenda text, title or other content is committed. The whole saved pages, the raw PDFs and the text files stay outside the repository. Every committed address meets E-0013's conditions: only the portal's document addresses and no query string, user-info or fragment.

## Sources

| Key | File | sha256 |
|---|---|---|
| S1 | `houston_robots.txt` (`https://www.houstontx.gov/robots.txt`) | `8e8cb58d810473a52cce903be5ffb73d948eef981bbd101cffbf8dc2c02fcf4e` |
| S2 | `primegov_robots.txt` (`https://houstontx.primegov.com/robots.txt`) | `133e4db054e73a10017a1f429c80c35cd5bfa9c3a1aba581b364ecc459c48a4b` |
| S3 | `houston_privacy.html` (`https://www.houstontx.gov/privacy`) | `444947ecda2ffc012e56fd64da98e6e88c2722bdfff52c3387d6610403d8958d` |
| S4 | `houston_agendaindex.html` (`https://houstontx.gov/citysec/agenda/agendaindex`) | `60b4eec2009ae170888f9565c9a7e324a6d9ce5e7934ba9d60f16a426b13ab3b` |
| S5 | `primegov_portal.html` (`https://houstontx.primegov.com/public/portal`) | `5909d446faad37a4f1161b67f75ff9e234b807c8c9c3ad1173aca03da10f9ca8` |

The hashes are the ticket's (T-002r8 I-14); Phase B recomputes them. The fetch time of each saved page is not recorded in the files; Phase B's `sources.json` records the time of each fetch the script makes.
