# Legistar sources: terms per client (L112a)

**Status:** Draft (T-025, W3-03). This record is not a legal review, and it grants no permission to reuse or redistribute anything.

**Rule g:** "No terms found" is not permission (`docs/data/LEGISTAR_SOURCE_TERMS.md:58`).

## What was read

- The terms evidence is the Data team's record and, for four counties in `terms.csv`, their own pages. The record is `docs/data/LEGISTAR_SOURCE_TERMS.md` (read in this repository at commit c434c14b):
  - :52: "**Status: no terms of use found.**"
  - :58: "**"No terms found" is not permission.** It does not show that retrieval, reuse or redistribution is allowed."
  - :67: replies are "limited to 1000 responses"; page with `$top` and `$skip`.
  - :68: "Some clients require use of an API Token".
  - :69: reading returns items "marked as public and available for view on InSite".
- The pages it read: the API Help page `https://webapi.legistar.com/Help` (fetched 2026-12-01T03:39:57Z, :96) and the Examples page `https://webapi.legistar.com/Home/Examples` (fetched 2026-12-01T03:39:58Z, :97). These are for the API as a whole, not for one client. At that commit, only the Madison and Seattle site pages had been searched for terms (:56, :98-99). The record has since added a reading of 2026-12-11: the same two API pages again, and a search of the Charlotte and Austin city pages.

## The clients and states

The terms of each source, client and state stand in [`ml/datasets/records/terms.csv`](../../ml/datasets/records/terms.csv).

## Refused client names

These names get an Akamai "Access Denied", not an API error. The code refuses them with a named error.

| Name | Refused |
|---|---|
| `houston` | yes |
| `atlantacityga` | yes |
| `raleighnc` | yes |

## Open

- No client's own token policy was read. A row of `terms.csv` changes only when a page is read and cited there with its URL and date.
- Rate limits: not found in the sources read.
