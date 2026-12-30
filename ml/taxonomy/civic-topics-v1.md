# Civic topic taxonomy v1

The topic labels a civic record can carry, with a stable id and a definition for each. The topic classifier assigns these labels, and users choose them in their interest profiles ([design document, terms](../../docs/design/SOFTWARE_DESIGN_DOCUMENT.md)).

| field | value |
|---|---|
| Version | v1 |
| Status | Proposed. Not approved. The owner has agreed to the thirteen topics and reviews this file before it leaves draft. |
| Owner role | AI/ML lead (taxonomy is that role's primary responsibility in [Ownership and coverage](../../docs/operations/OWNERSHIP_AND_COVERAGE.md)) |
| Related ticket | L111, issue #28 |
| Source of the topics | The nine topics named in the design document's goal section, and four that real records require (change C-002). No topic is added from general knowledge alone. |
| Source and terms of the examples | Public legislative records of eleven local governments, read through the Legistar web API, in [examples and source categories for taxonomy v1](civic-topics-v1-examples.md). The records themselves are not part of this repository. No terms of use were found for the API, which is not permission to reuse ([Legistar source terms](../../docs/data/LEGISTAR_SOURCE_TERMS.md)). |
| Retrieval date | 2026-12-11 |

## How to read the labels

- A record may carry more than one topic label. A rezoning that allows new housing, for instance, can be both `zoning` and `housing`.
- An item about one service belongs to that service's topic. It gets `government_elections` as well only if it is also about how the public body is run.
- A license that a business needs is both `business_work` and `local_services`. It is the one exception to "no other topic here covers" in the definition of `local_services`.
- **A source category is a weak label.** A topic taken from a source's own category stays provisional until a reviewer confirms or corrects it (design document, "Weak label").
- **Examples are paraphrases, not titles.** Examples are written in the team's own words. Each one carries a link to its source record and the record's ID. No record title is quoted word for word.
- An id never changes and is never reused. A name or definition may be reworded under the migration rules below.

## Topics

| id | name | definition | source categories |
|---|---|---|---|
| `housing` | Housing | Decisions about the homes people live in: their supply, cost and condition, and the rules for renting or owning them. It covers affordable housing programs, tenant protections, shelters and housing code enforcement. Rules on land use alone belong to `zoning`. | none in the rules |
| `zoning` | Zoning | Rules on what land may be used for and what may be built where, and changes to those rules. It covers zoning maps, rezonings, variances, permitted uses, and height and density limits. The approval of one specific project also belongs to `development`. | `Zoning Ordinance`, `Zoning and Neighborhood Plan Amendments`, `Conditional Use` |
| `transportation` | Transportation | How people and goods move: streets, sidewalks, transit, cycling, parking and traffic safety. It covers road and transit projects, service changes, speed limits and parking rules. | none in the rules |
| `utilities` | Utilities | Services delivered through networks, such as water, sewer, stormwater, electricity, gas, waste collection and broadband. It covers their rates, service changes and the infrastructure that carries them. | none in the rules |
| `taxes` | Taxes | Taxes, fees and other charges a local government levies, and how it sets and collects them. It covers tax rates, property assessments, special levies and bond measures put to voters. | none in the rules |
| `schools` | Schools | Public education from early childhood through secondary school. It covers school board decisions, school budgets, buildings, attendance boundaries, calendars and programs. | none in the rules |
| `public_space` | Public space | Places open to everyone that the public owns or manages, such as parks, plazas, libraries, community centers and public art. It covers their creation, upkeep, opening hours and the rules for using them. | none in the rules |
| `development` | Development | Proposals to build on, redevelop or demolish specific sites, and the public approvals they need. It covers site plans, subdivisions, development agreements, large projects and the incentives tied to them. | `Demolition Permit` |
| `local_services` | Local services | Day-to-day services a local government provides to residents that no other topic here covers. It covers public safety, emergency services, permits and licenses, animal services and resident help lines. | `License` |
| `government_elections` | Government and elections | Elections and voting, and how public bodies are set up and run. It covers candidates, ballots and voting rules, appointments to offices and boards, ethics and public records, charters and procedures, a public body's own staff, its budget and audits, and purchasing that serves no other topic here. How the money is raised belongs to `taxes`; approving minutes or holding a ceremony carries no topic by itself. | none in the rules |
| `courts_justice` | Courts and justice | Courts, crime and the legal process. It covers criminal and civil law, judges and juries, jails and prisons, police powers and conduct, and lawsuits that a public body brings, defends or settles. Police and other safety work as a service to residents belongs to `local_services`. | none in the rules |
| `health` | Health | Public health, health care and how people pay for it. It covers disease prevention, food safety, clinics and hospitals, mental health and addiction care, medicines, health insurance and the rules for health professions. Ambulances and other emergency response belong to `local_services`. | none in the rules |
| `business_work` | Business and work | Businesses, jobs and working life. It covers rules for trades and occupations, wages and working conditions, job training, consumer protection and programs for local businesses. A license that a business needs belongs here and also to `local_services`; incentives tied to one site belong to `development`. | none in the rules |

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
| C-002 | add | - | `government_elections`, `courts_justice`, `health`, `business_work` | v1 | Real records require them. Government and elections: Seattle, WA 17508; Orange County, FL 19831; Seminole County, FL 7359. Courts and justice: Miami-Dade County, FL 1132; Seattle, WA 17777; Harris County, TX 49896. Health: Seminole County, FL 7298; Harris County, TX 49443; Miami-Dade County, FL 1200. Business and work: Miami-Dade County, FL 1255; Orange County, FL 19779; Austin, TX 29594. |
