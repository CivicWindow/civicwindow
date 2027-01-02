# Where a civic record's text, official link, body and dates can come from

**Status:** a proposal for issue #472 (work item L309); its choices are not agreed unless a line says so. The numbers come from a counting script run over stored replies on 2027-01-02. A second run of the same script on the same files gave the same numbers: that shows the run repeats, and it is not an independent count. In the tables, "9 of 50" means filled in 9 of 50 records. A length is median (the middle value) / 90th percentile (nine in ten are no longer) / largest, in characters, over the filled values only. No request to any source was made for this page. Cited files are named with their section, as read at commit `43984832` of branch `role/data-platform`. This is not a legal review.

## The answer

**Words used here.**
- **Matter** and **event:** in Legistar, the system the four cities publish through, a matter is one item of council business, such as an ordinance or a resolution, and an event is one meeting.
- **Open States:** a service that publishes the bill data of state legislatures (`docs/data/OPENSTATES_SOURCE_NOTES.md`).
- **Bulk session files:** Open States' downloads of the bills of one legislative session, as JSON or CSV, apart from its API.
- **`raw_text`:** the field of Open States' JSON bill files that holds Open States' own copy of a bill's text.
- **Version:** one text of a bill as it stood at one stage; a version link is its address, and a host is the server name in an address.
- **Connector:** the part of the app that fetches one source's records.
- **Step 1:** an earlier look, made before the counting script, at which fields, files and tables the stored replies hold.

| Source | Take the text from | Next best | Does anything stored show the first choice works? |
|---|---|---|---|
| Madison, Seattle, Charlotte, Austin | the matter's text, through Legistar's two text operations | no text: show the title, as a title | no |
| Wisconsin | the bill's version document at the legislature's own address | no text: show the title | no document has been fetched (one fetch of one bill's version link would show it; it has not been made); 5,407 of 5,407 bills in the stored session files have a version link on a `.gov` or `.us` host |
| Washington, Georgia, North Carolina, Texas, Florida | the same | `raw_text` of the bulk session files | no document has been fetched (one fetch of one bill's version link in each state would show it; none has been made); the link and `raw_text` fields exist, how often filled is in the table below |
| Houston | the text layer (the text stored inside the file) of the agenda PDF, once single items can be cut out of it reliably | until then no record text: meeting date and document link | in part: 20 of 20 agendas readable (`docs/data/AGENDA_SOURCE_TERMS.md`, "Runs"); cutting out single items is not shown |

**Who has to agree** (a proposal):
- This page: the Android/Product and AI/ML leads read it (#472).
- The request below, and storing text from a source where permission to reuse was not found: the project owner.
- Storing texts as they were published, and keeping earlier versions: see "Before a text is stored".

**The request that would show the city text. It has not been made.** It is to be a ticket of its own.
- Legistar Web API, client `madison` (the city's name in the API's addresses), operation `GET v1/{Client}/Matters/{MatterId}/Versions` ("Gets Matter Text versions for one Matter record.", on the API's own Help page, as saved).
- One matter: the one with the lowest `MatterId` (the matter's number) among the 50 Madison matters of the run of 2026-12-11 (`docs/data/L323_run/20261211T000520Z/madison/`).
- It would show whether that matter has a text version, not the text. Seeing the text takes a second request, `GET v1/{Client}/Matters/{MatterId}/Texts/{MatterTextId}`, also not made.
- Whether either needs a token is not known (`docs/data/LEGISTAR_SOURCE_TERMS.md`, "Chosen municipalities" and "Usage notes").

## Before a text is stored

- **Two questions are open with the project owner, and the app stores no text before they are answered:** whether texts are stored as they were published, and whether only the newest text of a record is kept. The design today keeps every earlier version (`modules/data/local-storage/STORAGE_DESIGN.md`, "Failure behavior"). Both questions stand on issue #472 (comment 8303594852).
- The script that made the stored city replies never keeps four groups of matter fields, `MatterText*`, `MatterEXText*`, `MatterRequester` and `MatterNotes` (`*` stands for any ending). A comment in the script says they carry staff emails (`connectors/validate_legistar.py`, above `RECENT_FIELDS`; it calls the field names unverified). Other free text (titles, bill text, agenda text) was not read for contact data, so any of it may hold some.
- **Size.** `raw_text` can be over 3 million characters long (the longest counted is 3,135,167, in Washington), so whatever stores it or gives it to a model needs a size rule. This page gives no number for the rule: that is a decision for the leads.
- The storage already has a `text` column (`modules/data/local-storage/STORAGE_DESIGN.md`, "The L327 mapping").

## Four Legistar cities

| Record field | Source field in stored replies | Can hold contact data |
|---|---|---|
| `text` | none. `MatterText*`, `MatterEXText*`, `MatterRequester` and `MatterNotes` are dropped before storing (the same comment) | yes: staff emails, as that comment says |
| `official_page_link` | none found. The record's link is an API address, not a public page (`modules/data/legistar/src/main/kotlin/org/civicwindow/data/legistar/LegistarRecord.kt`) | no |
| `body_name` | `MatterBodyName`; for events `EventBodyName` | no |
| `meeting_date` | events only: `EventDate`, `EventTime`. A matter record has none among the kept fields | no |
| other dates | `MatterIntroDate`, `MatterLastModifiedUtc`, `EventLastModifiedUtc` | no |
| title (not the text) | `MatterTitle`, `MatterName` | free text, may name a person |

| Filled | Madison | Seattle | Charlotte | Austin |
|---|---|---|---|---|
| `MatterTitle` | 50 of 50 | 50 of 50 | 50 of 50 | 50 of 50 |
| its length | 109 / 301 / 585 | 244 / 667 / 995 | 50 / 77 / 165 | 298 / 647 / 1,532 |
| `MatterName` | 9 of 50 | 44 of 50 | 0 of 50 | 0 of 50 |
| `MatterBodyName` | 50 of 50 | 50 of 50 | 50 of 50 | 50 of 50 |
| `MatterIntroDate` | 50 of 50 | 50 of 50 | 50 of 50 | 50 of 50 |
| `EventBodyName` | 50 of 50 | 50 of 50 | 50 of 50 | 50 of 50 |
| `EventDate` | 50 of 50 | 50 of 50 | 50 of 50 | 50 of 50 |
| `EventTime` | 50 of 50 | 50 of 50 | 50 of 50 | 50 of 50 |
| `MatterLastModifiedUtc` | 50 of 50 | 50 of 50 | 50 of 50 | 50 of 50 |
| `EventLastModifiedUtc` | 50 of 50 | 50 of 50 | 50 of 50 | 50 of 50 |

- **Counted in:** 50 matters and 50 events of each city, from the run of 2026-12-14, whose reply files are not committed to the repository. It says what these records hold, not what a city always sends.
- **`MatterName` cannot be relied on.** Charlotte and Austin fill it in none of their 50 counted matters, Madison in 9, and Seattle's 44 are each exactly 9 characters long. `MatterTitle` is filled in all 200.

- **Connector today:** from a reply it reads one field, `MatterId`, and no title (`modules/data/legistar/src/main/kotlin/org/civicwindow/data/legistar/JsonReplyParser.kt`). Its record holds four: the city's name, that id, the API address and the retrieval time (`LegistarRecord.kt`). Issue #258 adds the title.
- **Terms:** no terms of use found, and no permission to reuse or redistribute found (`docs/data/LEGISTAR_SOURCE_TERMS.md`, "Access terms").
- **Not proposed:** the dropped fields of the matter record (no extra request, but by that comment they carry staff emails, and what else they hold is not known), and attachment files ("available for Internet viewing" on the Help page; they would need text extraction).

## State bills (Open States)

| Record field | Bulk session JSON, five states | Bulk CSV, Wisconsin | API reply as stored, Wisconsin | Can hold contact data |
|---|---|---|---|---|
| `text` | `raw_text`; links `raw_text_url`, `versions`, `documents` (none in Georgia) | no text table found at step 1; links in the version and document tables | none found at step 1 | `raw_text`: free text, may |
| `official_page_link` | `sources[].url` | `url` of the bill sources table | none found at step 1: `openstates_url` is Open States' page (`modules/data/state-legislative/CONNECTOR_DESIGN.md`, "Mapping") | no |
| `body_name` | `chamber`, `jurisdiction_name` | `organization_classification` | `from_organization.name` | no |
| `meeting_date` | none found at step 1 | none found at step 1 | none found at step 1 | — |
| other dates | dates of `actions` and `votes` | the same, from their tables | `first_action_date`, `latest_action_date`, `latest_passage_date` | no |

The words "at step 1" mark what the count did not check: the script counts only the fields it is given, and the state files hold more names than those.

The `body_name` fields give a chamber, not a committee. A bill has action dates; step 1 found no meeting date. **The count found no version date in any of the session files.** In the five states' files no version entry has one under the name `date`, which the script assumes; Wisconsin's version table has a `date` column, and it is empty.

| State | `title` | `raw_text` | its length | version link, on `.gov`/`.us` | source link, on `.gov`/`.us` |
|---|---|---|---|---|---|
| Wisconsin | 5,407 of 5,407 | not counted; no such table found at step 1 | — | 5,407 of 5,407; 5,407 | 5,407 of 5,407; 5,407 |
| Washington | 6,741 of 6,741 | 6,718 of 6,741 | 7,722 / 40,084 / 3,135,167 | 6,734 of 6,741; 6,734 | 6,741 of 6,741; 6,741 |
| Georgia | 10,446 of 10,446 | 10,252 of 10,446 | 2,394 / 8,518 / 329,364 | 10,446 of 10,446; 10,446 | 10,446 of 10,446; 10,446 |
| North Carolina | 4,352 of 4,352 | 2,868 of 4,352 | 3,910 / 28,223 / 866,730 | 4,352 of 4,352; 4,352 | 4,352 of 4,352; 4,352 |
| Texas | 27,926 of 27,926 | 26,014 of 27,926 | 5,549 / 20,802 / 2,781,172 | 27,920 of 27,926; 27,920 | 27,926 of 27,926; 27,926 |
| Florida | 7,920 of 7,920 | 7,836 of 7,920 | 5,395 / 35,022 / 770,658 | 7,920 of 7,920; 7,920 | 7,920 of 7,920; 7,920 |

In the two link columns, the number after the semicolon is how many bills have at least one such link on a `.gov` or `.us` host. **Counted in:** every bill of the stored session files, which are kept outside the repository: Open States JSON in zip files for Florida (13 zip files), Georgia (4), North Carolina (3), Texas (9) and Washington (3), and CSV in zip files for Wisconsin (4).

**Abstracts.** `abstracts` is filled on every bill in Florida (7,920 of 7,920; median length 388 characters) and Georgia (10,446 of 10,446; median 182), and on none in North Carolina (0 of 4,352), Texas (0 of 27,926) and Washington (0 of 6,741). Both runs gave these counts. Wisconsin's zip files have no abstract table. What an abstract holds, and who wrote it, was not looked at.

| State | `chamber` | `jurisdiction_name` | action date | version date | vote date |
|---|---|---|---|---|---|
| Wisconsin | 5,407 of 5,407 | 5,407 of 5,407 | 5,407 of 5,407 | 0 of 5,407 | 1,931 of 5,407 |
| Washington | 6,741 of 6,741 | 6,741 of 6,741 | 6,739 of 6,741 | 0 of 6,741 | 2,073 of 6,741 |
| Georgia | 10,446 of 10,446 | 10,446 of 10,446 | 10,446 of 10,446 | 0 of 10,446 | 2,325 of 10,446 |
| North Carolina | 4,352 of 4,352 | 4,352 of 4,352 | 4,352 of 4,352 | 0 of 4,352 | 994 of 4,352 |
| Texas | 27,926 of 27,926 | 27,926 of 27,926 | 27,926 of 27,926 | 0 of 27,926 | 2,345 of 27,926 |
| Florida | 7,920 of 7,920 | 7,920 of 7,920 | 7,920 of 7,920 | 0 of 7,920 | 4,015 of 7,920 |

Every bill that has a vote has at least one vote date.

Wisconsin API reply, 50 bills of the run of 2026-12-09: `from_organization.name` 50 of 50; `jurisdiction.name` 50 of 50; `first_action_date` 50 of 50; `latest_action_date` 50 of 50; `latest_passage_date` 14 of 50. None of the 50 holds a version, a document or a source link.

- **Connector today:** it reads `id`, `identifier` and `title`, and no text, link, body or date (`modules/data/state-legislative/src/main/kotlin/org/civicwindow/data/statelegislative/OpenStatesMapper.kt`). Its record holds an API address that it builds from the id. It is not an official page and must not be shown as one.
- **Why the version document first:** it is the legislature's own, and the connector is meant to contact the official source directly (`docs/design/SOFTWARE_DESIGN_DOCUMENT.md`, use case 2). The same document names the Open States API or its bulk data as the state source (line 159). The choice does not rest on a count, and the count does not speak against it: a version link on a `.gov` or `.us` host is there for every bill in the session files of Wisconsin, Florida, Georgia and North Carolina, for 27,920 of 27,926 in Texas and for 6,734 of 6,741 in Washington. The count shows how a host's name ends, not whose host it is.
- **Against it:** the terms of the six legislature sites have not been read, and the documents' formats are not known.
- **Against `raw_text`:** it is Open States' copy, and how it was made was not found in the sources read. It was counted in session JSON files, while the connector design reads only a CSV bulk file, which is handed to it and not fetched (`modules/data/state-legislative/CONNECTOR_DESIGN.md`, "Bulk" and "Adapter"). For Wisconsin, the state that design is set up for ("Mapping"), it was not counted: no such table was found at step 1.
- **Terms of Open States:** bulk data is a public domain dedication unless otherwise noted; no copyright claim over the data it publishes; it may end access (`docs/data/OPENSTATES_SOURCE_NOTES.md`, "What was read from the saved pages" and "Terms and permission to reuse"). The latter adds: "This is not a finding that the use is permitted".

## Houston

The archive gives **the text of a whole agenda, not of one item**. No connector for the app exists.

**The text of a whole agenda isn't stored as the text of one record. So Houston gives no record text until single items can be cut out reliably.** The Android/Product lead asked on issue #472 (comment 8302366383) that no whole agenda be stored as one record's text, and the Data Integration/Platform lead agrees; that Houston gives no record text meanwhile follows from it.

| Record field | Source | Filled | Can hold contact data |
|---|---|---|---|
| `text` | none yet; the PDF's text layer holds the whole agenda | of the agendas: 20 of 20; length 18,088 / 22,539 / 30,863 | free text, may |
| `official_page_link` | `document_address`: the PDF itself, not a page about one item | 20 of 20, all on a `.gov` or `.us` host | no |
| `body_name` | no field. The source-terms page reports that the text shows the meeting body (`docs/data/AGENDA_SOURCE_TERMS.md`, "Runs") | — | no |
| `meeting_date` | the file name and year folder (the same page, "How the 20 agendas are chosen") | all 20 agenda ids are three letters and four digits, and all 20 document addresses hold a year folder; no date was worked out | no |
| other dates | the retrieval time, set by us | not counted; the source-terms page says a row of the manifest (the run's list of its agendas) holds one ("What is committed") | no |

- By the same section, a manifest row holds no title either.
- **Terms:** no terms page found; permission to reuse or redistribute not found (`docs/data/AGENDA_SOURCE_TERMS.md`, "Access terms").

## What a screen can show with a title alone

- **It can show** the title, labelled as a title; the jurisdiction; the retrieval time; and topic labels worked out from the title only, marked with their uncertainty.
- **It cannot show** an excerpt, or source text beside the model's inference (`docs/design/SOFTWARE_DESIGN_DOCUMENT.md`, screen 5), and an Evidence Pack (a set of records the user selects) would hold no excerpt. A city record has no official link either, and its API address must not be shown as one (`schemas/civic_record/civic_record.schema.json`, `source_link`).
- **An excerpt of a title is not an excerpt of a text.** A title is the source's one-line name for a matter. In the excerpt's place it would read as words from the record's body, and a check that the excerpt matches the record would pass while showing nothing about the content. Leave the place empty and say that no text was retrieved.
- Body and meeting date are not stored today, even where the source gives them (`modules/data/normalization/NORMALIZATION_DESIGN.md`, "Validation"). Nor is the official link. Each needs storage work. `text` has its column; keeping only the newest text would need a change.

## What the stored replies cannot show

- Whether a city matter has a text, how long it is and what it holds: the request above, and the one after it.
- Whether a city has a public page for a matter or an event: none of the stored fields is one. A search of the repository at `43984832` for "InSite" found two lines, both quoting what the API returns ("marked as public and available for view on InSite"), and no address field. The stored replies were cut to a fixed list of fields, none of them an address, so a dropped field could hold such an address.
- Whether the Open States API gives version links when asked: the stored runs asked for no extra parts (`docs/data/OPENSTATES_SOURCE_NOTES.md`, "Retrieval").
- Whether a legislature's version document can be fetched and read.
- Houston's text for one item.

## How the counts are made

One script, kept outside the repository. It reads only stored replies, from the stored runs that it names, and prints counts, lengths and the hash of each input, no value from a record. A second member of the data team ran the same script on the same files, and both runs gave the same numbers. That shows the run repeats and the numbers were copied correctly. It is not an independent count.

Script sha256: `830aac255178168d85ed357241943d060b1d3874c13de305b39f37a15236b721`

It counted, on 2027-01-02: 50 matters and 50 events for each of the four cities (run of 2026-12-14), and the connector's 50 matters of each city (runs of 2026-12-11); 57,385 bills of five states and 5,407 of Wisconsin; 50 Wisconsin API bills; and Houston's 20 agendas, whose 20 text files have the hashes of the stored manifest. None of the files the script takes was left out. It stops at the first file it cannot read, and the run ended without stopping. The 32 zip files of the five states also hold 32 files that are not JSON; they were not read. Of each Wisconsin zip file it reads the bills table and the tables linked to it that it needs; it neither reads nor counts the other files.

The saved Help page is third-party text kept outside the repository; its recorded sha256 is in `docs/data/L323_sources/20261201T033943Z/sources.json`.
