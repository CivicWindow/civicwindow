# Data and connector decisions

**Status:** No upstream connector or data model is implemented or approved.

- [Legistar source: terms and access](LEGISTAR_SOURCE_TERMS.md): filled from the 2026-12-01 validation run (stamp `20261201T033943Z`).
- [Civic record interface](../api-contracts/civic_record.md): the draft record every connector hands on, with the link rule (ticket L327).
- [State source: Open States API and bulk data](OPENSTATES_SOURCE_NOTES.md): rate limits, update schedule and terms as read from saved pages; two recorded runs on 2026-12-09 succeeded, after two failed runs of an earlier script (ticket L325).
- [Agenda source: terms and access](AGENDA_SOURCE_TERMS.md): Houston's PDF agenda archive; results of two runs on 2026-12-10 are filled in (ticket L324).
- [Record text sources: text, official link, body and dates](RECORD_TEXT_SOURCES.md): a proposal on where each can come from, with counts from stored replies; its choices are not agreed unless a line says so (ticket L309).

Record each source's authority, terms, refresh method, jurisdiction coverage, provenance, error/retry behavior, normalization rules, local retention, and test fixtures. Connector work belongs under `modules/data/` and `connectors/`; shared record structure belongs in reviewed `schemas/` and `contracts/`.
