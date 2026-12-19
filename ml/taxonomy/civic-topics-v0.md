# Civic topic taxonomy v0

The topic labels a civic record can carry, with a stable id and a definition for each. The topic classifier assigns these labels, and users choose them in their interest profiles ([design document, terms](../../docs/design/SOFTWARE_DESIGN_DOCUMENT.md)).

| field | value |
|---|---|
| Version | v0 |
| Status | Proposed. Not approved, and nothing depends on it yet. The owner reviews it before it leaves draft. |
| Owner role | AI/ML lead (taxonomy is that role's primary responsibility in [Ownership and coverage](../../docs/operations/OWNERSHIP_AND_COVERAGE.md)) |
| Related ticket | L111, issue #28 |
| Source of the topics | The nine topics named in the design document's goal section. No topic is added from general knowledge. |
| Source and terms of the examples | None yet. This version holds no examples and uses no records. The record source, its access terms and the examples come in the next part of L111. |
| Retrieval date | None. Nothing was retrieved for this version. |

## How to read the labels

- A record may carry more than one topic label. A rezoning that allows new housing, for instance, can be both `zoning` and `housing`.
- **A source category is a weak label.** A topic taken from a source's own category stays provisional until a reviewer confirms or corrects it (design document, "Weak label").
- **Examples are paraphrases, not titles.** Examples added in later versions are written in the team's own words. Each one carries a link to its source record and the record's ID. No record title is quoted word for word.
- An id never changes and is never reused. A name or definition may be reworded under the migration rules below.

## Topics

| id | name | definition | source categories |
|---|---|---|---|
| `housing` | Housing | Decisions about the homes people live in: their supply, cost and condition, and the rules for renting or owning them. It covers affordable housing programs, tenant protections, shelters and housing code enforcement. Rules on land use alone belong to `zoning`. | No records yet, so no category mapping. Set from the records' category fields in the next part of L111. |
| `zoning` | Zoning | Rules on what land may be used for and what may be built where, and changes to those rules. It covers zoning maps, rezonings, variances, permitted uses, and height and density limits. The approval of one specific project also belongs to `development`. | No records yet, so no category mapping. Set from the records' category fields in the next part of L111. |
| `transportation` | Transportation | How people and goods move: streets, sidewalks, transit, cycling, parking and traffic safety. It covers road and transit projects, service changes, speed limits and parking rules. | No records yet, so no category mapping. Set from the records' category fields in the next part of L111. |
| `utilities` | Utilities | Services delivered through networks, such as water, sewer, stormwater, electricity, gas, waste collection and broadband. It covers their rates, service changes and the infrastructure that carries them. | No records yet, so no category mapping. Set from the records' category fields in the next part of L111. |
| `taxes` | Taxes | Taxes, fees and other charges a local government levies, and how it sets and collects them. It covers tax rates, property assessments, special levies and bond measures put to voters. | No records yet, so no category mapping. Set from the records' category fields in the next part of L111. |
| `schools` | Schools | Public education from early childhood through secondary school. It covers school board decisions, school budgets, buildings, attendance boundaries, calendars and programs. | No records yet, so no category mapping. Set from the records' category fields in the next part of L111. |
| `public_space` | Public space | Places open to everyone that the public owns or manages, such as parks, plazas, libraries, community centers and public art. It covers their creation, upkeep, opening hours and the rules for using them. | No records yet, so no category mapping. Set from the records' category fields in the next part of L111. |
| `development` | Development | Proposals to build on, redevelop or demolish specific sites, and the public approvals they need. It covers site plans, subdivisions, development agreements, large projects and the incentives tied to them. | No records yet, so no category mapping. Set from the records' category fields in the next part of L111. |
| `local_services` | Local services | Day-to-day services a local government provides to residents that no other topic here covers. It covers public safety, emergency services, permits and licenses, animal services and resident help lines. | No records yet, so no category mapping. Set from the records' category fields in the next part of L111. |

## Migration rules

Every change to the topic set is one row in the change log below, and each change makes a new version (v1, v2 and so on).

- **Kinds of change:** `add`, `split`, `merge`, `retire` and `reword`. Nothing else is a valid change.
- **Known ids only:** every id in a row's `from` column must be in the topic table of the version before the change. A row naming any other id is refused and not applied. An `add` row has `-` in `from`.
- **New ids only:** every id in a row's `to` column must be new. An id that exists now or existed before, even if retired, is refused. A `retire` row has `-` in `to`, and a `reword` row repeats its `from` id.
- **Add:** a topic beyond the nine is added only when real records require it, and the row names those records. It is never added from general knowledge alone.
- **Split:** old labels stay on their records and are marked for review. A reviewer moves each one to one or more of the new ids. No label is moved automatically.
- **Merge:** old labels are mapped to the new id automatically. The old ids are kept in the log, so the history can still be read.
- **Retire:** old labels stay on their records and are marked as retired. A retired id is never given to a new record.
- **Reword:** only the name or the definition changes. The id and every label that uses it stay as they are.

### Change log

| change | kind | from | to | version | reason |
|---|---|---|---|---|---|
| C-001 | add | - | `housing`, `zoning`, `transportation`, `utilities`, `taxes`, `schools`, `public_space`, `development`, `local_services` | v0 | The first topic set: the nine topics of the design document's goal section. |
