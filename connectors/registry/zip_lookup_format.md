# ZIP lookup file format (draft, ticket L376)

**Status:** Draft, version v0.1 of the lookup format (`civicwindow-zip-lookup`) and of the supported-set input format (`civicwindow-zip-supported-set`). Not approved. Every value in the examples below is made up: no real Census row and no real place is copied here. The real lookup file, `zip_lookup.json`, and its input, `zip_lookup_supported.json`, now sit beside this note. They were built from two Census relationship files kept outside this repository, and the Census files are not in it. They name the eleven supported places (five cities and six states) of the decision record `docs/adr/0010-supported-jurisdiction-set.md`. The record is Accepted, and `supported_set` in both files names that version of it. The Kotlin function that this note describes is `ZipLookup` in `modules/data/local-storage`. `readZipLookup`, in the same module, reads the file for the app. **[P]** marks the drafter's proposal.

**What it is for.** A person types a ZIP code. The app finds the supported places that may cover that ZIP code and shows them as a list. The person picks the ones to follow. The match runs on the device, from the file that ships in the app: it makes no network call and writes no log.

## What the file can and cannot say

The file is built from the Census Bureau's ZIP Code Tabulation Areas (ZCTAs). A ZCTA is not a ZIP code, so every result is approximate. The file carries this text, word for word, and the screen that shows a result must do so too:

> A ZCTA approximates a ZIP code's area and is not the ZIP code. The match is approximate: for some addresses it can miss or add a jurisdiction. The manual list is always offered.

A match never carries the source or the limits. The file does (`source`, below), and the screen shows them once.

## The lookup file

One JSON object, written as ASCII with newline line ends, so two builds of the same inputs give the same bytes. It holds exactly these keys:

| Key | Type | What it holds |
|---|---|---|
| `format` | text | `civicwindow-zip-lookup` |
| `version` | text | `v0.1` |
| `supported_set` | object | `record`, `blob` and `status`: the decision record that lists the supported places, the blob it was read at, and its status at that time. All three are non-empty text |
| `source` | object | `limits`, `notice` and `files`, below |
| `jurisdictions` | list | One object for each supported place, sorted by `key` |
| `zips` | object | A five-digit ZIP code for each key, sorted. Its value is a list of items, below |

### `source`

| Key | What it holds |
|---|---|
| `limits` | The sentence in the quote above, word for word |
| `notice` | `Filtered to CivicWindow's supported jurisdictions; not produced or endorsed by the U.S. Census Bureau.` |
| `files` | One entry for each Census file the build read. A build with a state entry reads the place file and the county file. A build with only cities reads the place file, and the county file is neither opened nor recorded |

Each entry of `files` holds exactly these keys: `author`, `title`, `file`, `product`, `vintage`, `url`, `accessed` (a date, `YYYY-MM-DD`), `sha256` (64 lowercase hex digits, computed by the builder from the local file it read), `layout_url` and `credit`.

**The credit line is built, never typed.** The builder writes it from the entry's own fields, in this form:

`Source: <author>, "<title> (<file>)," <product>, <vintage>, <url>, accessed <accessed>.`

The builder refuses to write a file in which an entry has an empty field, or a `credit` that is not what these fields give. The error names the field and no value.

### `jurisdictions`

Each item holds exactly `key`, `name`, `kind` and `state`:

- `key` is a lowercase slug (letters, digits and single hyphens).
- `name` is the name shown to a person.
- `kind` is `city` or `state`. An entry is one or the other. A state source is a `state` entry, and a county is never an entry.
- `state` is two capital letters.

Two rules hold for every entry:

- A name never changes while its place is supported, and no two places share one.
- An unreadable or empty file never means that a place was dropped.

The second rule is the reason the reading side separates three outcomes. A lookup that has places and ZIP codes is read. An empty or inconsistent lookup is `lookup unavailable`, which the app reports as such, and never as an empty list. A ZIP code that is not in a readable file gives an empty list. The Python reader (`connectors/zip_lookup_match.py`) raises `lookup_unavailable` for the first case. The Kotlin reader, `readZipLookup` in `modules/data/local-storage`, is to report `lookup unavailable` the same way. It throws an `IllegalArgumentException` with the text `lookup_unavailable`.

### `zips`

The key is a five-digit ZIP code. The value is a non-empty list of items, each exactly `{"j": <key of a jurisdiction>, "share": <number>}`. A key appears at most once in one list.

- A **city** item comes from the Census ZCTA-to-place file. The match is by the place's Census code, never by name.
- A **state** item comes from the ZCTA-to-county file, by the state of each county. A county is never an item. A state's share is the sum of the parts of its counties, divided once and rounded once.
- `share` is the overlapping land area divided by the ZCTA's land area (`AREALAND_PART` over `AREALAND_ZCTA5_20`), rounded half up to three places.
- A pair whose overlap is zero, or whose share rounds to 0.000, is not written.
- A pair with a share from 0.001 up to but not including 0.01 **stays in the file**. The match drops it (below). The builder prints every pair whose share is below 0.01 (ZIP code, key, share), including a pair that rounds to 0.000 and is not written, so that a person can review them.

## The match rule

The function takes the typed text and the lookup. It returns a list of matches or the fixed code `input_invalid`. It throws nothing for bad input. Each match holds `key`, `name`, `kind`, `state`, `share` and `partial`, and no field is ever null.

1. Accept exactly five ASCII digits, or five digits, a hyphen and four digits (a ZIP+4). Anything else gives `input_invalid`. The code holds no part of the input, and the input is never logged or repeated. Unicode digits, spaces and a trailing newline are refused.
2. A ZIP code that is not a key of the file gives the empty list.
3. Keep each item whose share is **0.01** or more. The value is a judgement: no source we read gives a number. The share is of land area, not of people. A person who lives in a dropped overlap isn't offered that place and picks it from the manual list.
4. Mark a match `partial` when its share is below **0.99**. At 0.99 and above the place is treated as covering the whole ZIP code. This value is a judgement too.
5. Order the cities first, by share from high to low and then by name, and then the states, by name. The order is the same on every run.

The two cuts are fixed, and the list has no cap: a ZIP code with many places shows them all, and the person picks the ones to follow.

The Python twin (`connectors/zip_lookup_match.py`) follows this rule now and reads the shared cases, `contracts/src/test/resources/zip_lookup_cases.tsv`. The Kotlin function, `ZipLookup` in `modules/data/local-storage`, follows the same rule, and its tests read the same cases, so the two cannot drift apart.

## How the file gets into the app

The repository holds the file once, beside this note. The build of `modules/data/local-storage` packs it as the Java resource `civicwindow/zip_lookup.json`, and `readZipLookup` reads it from there. The packed file has the bytes that git stores, with newline line ends, also when the build runs on Windows. So a build with that module needs the folder `connectors/registry`. Without `zip_lookup.json` the build fails, and its message names the file.

## What an entry never holds

- A token, a key, an address or any part of what a person typed.
- A Census code, a Census row or a Census name. The names in the file are the names of the supported set.
- A county as a result.
- A real place in the examples in this note.

## The supported-set input file

`connectors/registry/zip_lookup_supported.json` is the builder's input that names the supported places. It is JSON in UTF-8. This note defines its format and the builder checks it. **The file now holds real content**: the eleven supported places of the decision record's table (five cities and six states), the Census place code of each city as found in the stored place file, the two-digit code of each state, and the source fields of the two Census files. The tests of the builder pass their own made-up file in the same format, and the tests of the real files (`connectors/tests/test_zip_lookup_real_file.py`) open only files of this repository.

It holds exactly these keys:

| Key | What it holds |
|---|---|
| `format` | `civicwindow-zip-supported-set` |
| `version` | `v0.1` |
| `supported_set` | `record`, `blob` and `status`, copied into the lookup file |
| `census_files` | `place` (always) and `county` (when there is a state entry): the source fields of each Census file, below [P] |
| `entries` | A non-empty list of the supported places |

Each item of `entries` holds exactly: `key`, `name`, `kind`, `state`, `geoid` and `source_line`.

- `geoid` is the Census place code (seven digits) for a city, or the two-digit state code for a `state` entry.
- `source_line` says where the place comes from: the record's path and the first cell of the place's row, as `<path>, row: <cell>`. It holds no line number, because lines move when the record changes.
- Keys are unique. Names are unique when compared without regard to case. Codes are unique. A state has at most one `state` entry.

Each of `census_files.place` and `census_files.county` holds `author`, `title`, `file`, `product`, `vintage`, `url`, `accessed` and `layout_url`, and may hold `credit` if it equals the built credit line. It holds no `sha256`: the builder computes that.

**Why the Census source fields are in this file [P].** The builder takes exactly four options, and none of them names a build record. So the source fields of each Census file travel in the supported-set file, and the builder adds the `sha256` of the local file it read.

## The builder

`connectors/build_zip_lookup.py` takes exactly these four options. Each is required, and there are no defaults and no other options:

- `--place-file`: the Census ZCTA-to-place relationship file.
- `--county-file`: the Census ZCTA-to-county relationship file.
- `--supported-file`: the supported-set input file above.
- `--out`: the lookup file to write.

The command, with made-up names (the real build ran it with the stored Census files, twice, and both runs wrote the same bytes):

```
python connectors/build_zip_lookup.py --place-file <place file> --county-file <county file> --supported-file connectors/registry/zip_lookup_supported.json --out <lookup file>
```

**Exit codes.** 0: the file was written. 1: `bad_data`, or the file could not be written; nothing is written. 2: the command line is not exactly the four options.

**What stops a build with `bad_data`.** A header that lacks an expected column, or holds one twice. A row with the wrong number of columns. A number that is not a whole number of ASCII digits. A ZCTA of zero land area, or a part larger than its ZCTA, or parts of one place that add up to more than the ZCTA. A total that differs between rows of one ZCTA. A supported-set file that breaks the format. A result with no ZIP code at all. Each message names a column, a field, an option or a line number. **It never holds a row value, and it never holds the found header line**, because a file with no header would show a data row there.

**What it skips.** A row with an empty `GEOID_ZCTA5_20` names no ZIP code, so the builder skips it, counts it, and prints the count for each file. A row for a place that is not supported is skipped before any number in it is read.

**Confirmed against the real files.** Line 1 of each stored Census file was read. The delimiter is `|`, and each header splits into exactly the 18 column names that the Census record-layout page lists, in its order. The builder looks up `GEOID_ZCTA5_20`, `AREALAND_ZCTA5_20`, `GEOID_PLACE_20` or `GEOID_COUNTY_20`, and `AREALAND_PART` by name, and all are there. A place code is seven digits and a county code five, of which the first two are the state: each of the five city codes found in the stored place file has seven digits, and a Dane County row of the stored county file shows the state code that Wisconsin's entry holds. Both stored files begin with a byte-order mark (their first three bytes print as no visible text), which the builder ignores.

## The example

Both blocks are synthetic. The hosts are `example.invalid`, the places are "Synthetic City A", "Synthetic City B" and "Synthetic State SA", the codes begin with `91`, and the hashes are zeros. The tests parse both blocks and check them with the builder's and the reader's own checks.

A supported-set input file:

```json
{
  "format": "civicwindow-zip-supported-set",
  "version": "v0.1",
  "supported_set": {
    "record": "docs/adr/synthetic-record.md",
    "blob": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "status": "Proposed"
  },
  "census_files": {
    "place": {
      "author": "U.S. Census Bureau",
      "title": "2020 ZCTA to Place Relationship File",
      "file": "tab20_zcta520_place20_natl.txt",
      "product": "2020 Census ZIP Code Tabulation Area Relationship Files",
      "vintage": "2020",
      "url": "https://example.invalid/place",
      "accessed": "2030-01-01",
      "layout_url": "https://example.invalid/layout"
    },
    "county": {
      "author": "U.S. Census Bureau",
      "title": "2020 ZCTA to County Relationship File",
      "file": "tab20_zcta520_county20_natl.txt",
      "product": "2020 Census ZIP Code Tabulation Area Relationship Files",
      "vintage": "2020",
      "url": "https://example.invalid/county",
      "accessed": "2030-01-01",
      "layout_url": "https://example.invalid/layout"
    }
  },
  "entries": [
    {
      "key": "synthetic-city-a",
      "name": "Synthetic City A",
      "kind": "city",
      "state": "SA",
      "geoid": "9101001",
      "source_line": "docs/adr/synthetic-record.md, row: Synthetic City A"
    },
    {
      "key": "synthetic-city-b",
      "name": "Synthetic City B",
      "kind": "city",
      "state": "SA",
      "geoid": "9101002",
      "source_line": "docs/adr/synthetic-record.md, row: Synthetic City B"
    },
    {
      "key": "synthetic-state-sa",
      "name": "Synthetic State SA",
      "kind": "state",
      "state": "SA",
      "geoid": "91",
      "source_line": "docs/adr/synthetic-record.md, row: Synthetic State SA"
    }
  ]
}
```

The lookup file that a build of the made-up Census files would write. ZIP code 00001 lies wholly in City A and in the state. ZIP code 00002 is shared: City A holds 0.667 of it and City B 0.333, so both matches are `partial`.

```json
{
  "format": "civicwindow-zip-lookup",
  "version": "v0.1",
  "supported_set": {
    "record": "docs/adr/synthetic-record.md",
    "blob": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "status": "Proposed"
  },
  "source": {
    "limits": "A ZCTA approximates a ZIP code's area and is not the ZIP code. The match is approximate: for some addresses it can miss or add a jurisdiction. The manual list is always offered.",
    "notice": "Filtered to CivicWindow's supported jurisdictions; not produced or endorsed by the U.S. Census Bureau.",
    "files": [
      {
        "author": "U.S. Census Bureau",
        "title": "2020 ZCTA to Place Relationship File",
        "file": "tab20_zcta520_place20_natl.txt",
        "product": "2020 Census ZIP Code Tabulation Area Relationship Files",
        "vintage": "2020",
        "url": "https://example.invalid/place",
        "accessed": "2030-01-01",
        "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
        "layout_url": "https://example.invalid/layout",
        "credit": "Source: U.S. Census Bureau, \"2020 ZCTA to Place Relationship File (tab20_zcta520_place20_natl.txt),\" 2020 Census ZIP Code Tabulation Area Relationship Files, 2020, https://example.invalid/place, accessed 2030-01-01."
      },
      {
        "author": "U.S. Census Bureau",
        "title": "2020 ZCTA to County Relationship File",
        "file": "tab20_zcta520_county20_natl.txt",
        "product": "2020 Census ZIP Code Tabulation Area Relationship Files",
        "vintage": "2020",
        "url": "https://example.invalid/county",
        "accessed": "2030-01-01",
        "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
        "layout_url": "https://example.invalid/layout",
        "credit": "Source: U.S. Census Bureau, \"2020 ZCTA to County Relationship File (tab20_zcta520_county20_natl.txt),\" 2020 Census ZIP Code Tabulation Area Relationship Files, 2020, https://example.invalid/county, accessed 2030-01-01."
      }
    ]
  },
  "jurisdictions": [
    {
      "key": "synthetic-city-a",
      "name": "Synthetic City A",
      "kind": "city",
      "state": "SA"
    },
    {
      "key": "synthetic-city-b",
      "name": "Synthetic City B",
      "kind": "city",
      "state": "SA"
    },
    {
      "key": "synthetic-state-sa",
      "name": "Synthetic State SA",
      "kind": "state",
      "state": "SA"
    }
  ],
  "zips": {
    "00001": [
      {
        "j": "synthetic-city-a",
        "share": 1.0
      },
      {
        "j": "synthetic-state-sa",
        "share": 1.0
      }
    ],
    "00002": [
      {
        "j": "synthetic-city-a",
        "share": 0.667
      },
      {
        "j": "synthetic-city-b",
        "share": 0.333
      }
    ]
  }
}
```
