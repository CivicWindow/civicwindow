# Legistar sources: terms per client (L112a)

**Status:** Draft (T-025, W3-03). This record is not a legal review, and it grants no permission to reuse or redistribute anything.

**Rule g:** "No terms found" is not permission (`docs/data/LEGISTAR_SOURCE_TERMS.md:58`). Each row below that has no terms says so in those words.

## What was read

- The terms evidence is the Data team's record `docs/data/LEGISTAR_SOURCE_TERMS.md` (read in this repository at commit c434c14b):
  - :52: "**Status: no terms of use found.**"
  - :58: "**"No terms found" is not permission.** It does not show that retrieval, reuse or redistribution is allowed."
  - :67: replies are "limited to 1000 responses"; page with `$top` and `$skip`.
  - :68: "Some clients require use of an API Token".
  - :69: reading returns items "marked as public and available for view on InSite".
- The pages it read: the API Help page `https://webapi.legistar.com/Help` (fetched 2026-12-01T03:39:57Z, :96) and the Examples page `https://webapi.legistar.com/Home/Examples` (fetched 2026-12-01T03:39:58Z, :97). These are for the API as a whole, not for one client. Only the Madison and Seattle site pages were searched for terms (:56, :98-99).
- The client list has 10 clients: `madison`, `seattle`, `atlantaga`, `charlottenc`, `wake`, `austintexas`, `harriscountytx`, `houstonisd`, `miamidade` and `nyc`.
- No page was fetched for this record. It adds no new reading.

## Source texts quoted in the rows

- Every quote in the rows is from `docs/data/LEGISTAR_SOURCE_TERMS.md`, cited by its line at commit c434c14b.
- The quote at :52 holds for every client, because it is about the API as a whole.

## One row per client

| Client | City | Token | Terms | Source text quoted (LEGISTAR_SOURCE_TERMS.md) |
|---|---|---|---|---|
| `madison` | Madison | none | No terms found. This is not permission (rule g). API Help page 2026-12-01; Madison site page searched, no terms (LEGISTAR_SOURCE_TERMS.md:56) | :52: "Status: no terms of use found." |
| `seattle` | Seattle | none | No terms found. This is not permission (rule g). API Help page 2026-12-01; Seattle site page searched, no terms (LEGISTAR_SOURCE_TERMS.md:56) | :52: "Status: no terms of use found." |
| `atlantaga` | Atlanta | none | No terms found. This is not permission (rule g). API Help page 2026-12-01 only; the client's own pages were not read | :52: "Status: no terms of use found." |
| `charlottenc` | Charlotte | none | No terms found. This is not permission (rule g). API Help page 2026-12-01 only; the client's own pages were not read | :52: "Status: no terms of use found." |
| `wake` | Raleigh (Wake County) | none | No terms found. This is not permission (rule g). API Help page 2026-12-01 only; the client's own pages were not read | :52: "Status: no terms of use found." |
| `austintexas` | Austin | none | No terms found. This is not permission (rule g). API Help page 2026-12-01 only; the client's own pages were not read | :52: "Status: no terms of use found." |
| `harriscountytx` | Houston (Harris County) | none | No terms found. This is not permission (rule g). API Help page 2026-12-01 only; the client's own pages were not read | :52: "Status: no terms of use found." |
| `houstonisd` | Houston ISD | none | No terms found. This is not permission (rule g). API Help page 2026-12-01 only; the client's own pages were not read | :52: "Status: no terms of use found." |
| `miamidade` | Miami (Miami-Dade County) | none | No terms found. This is not permission (rule g). API Help page 2026-12-01 only; the client's own pages were not read | :52: "Status: no terms of use found." |
| `nyc` | New York City | the token is read from the environment | No terms found. This is not permission (rule g). API Help page 2026-12-01 only; the client's token policy was not read | :68: "Some clients require use of an API Token". :52: "Status: no terms of use found." |

## Refused client names

These names get an Akamai "Access Denied", not an API error. The code refuses them with a named error.

| Name | Refused |
|---|---|
| `houston` | yes |
| `atlantacityga` | yes |
| `raleighnc` | yes |

## Open

- No client's own terms or token policy was read. A row changes only when a page is read and cited here with its URL and date.
- Rate limits: not found in the sources read.
