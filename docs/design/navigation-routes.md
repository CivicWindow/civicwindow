# Navigation Routes (CW-60 / L224)

**Status:** Draft — matches `feature/L224-navigation` scaffold (`CivicWindowRoute` / `CivicWindowNavHost`)  
**Trace:** SDD 4.3.10 (screen map), stories A1–A12, ADR-0007

## Route Map

| Section | Screen # | Enum | Route | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **FIRST RUN** | 1 | `Welcome` | `welcome` | Welcome & privacy notice (no account needed) |
| **FIRST RUN** | 2 | `ChooseJurisdictions` | `choose_jurisdictions` | ZIP/address entry or one-time location; manual fallback; validated supported list |
| **FIRST RUN** | 3 | `YourInterests` | `your_interests` | Select civic topics/interests to follow |
| **MAIN** | 4 | `Discovery` | `discovery` | Primary discovery feed (`DiscoveryHome`) and hub to other screens |
| **MAIN** | 5 | `RecordAndEvidence` | `record_and_evidence` | Record detail & source evidence view |
| **MAIN** | 6 | `RefreshStatus` | `refresh_status` | Refresh status screen (5 distinct states) |
| **MAIN** | 7 | `EvidencePack` | `evidence_pack` | Evidence pack view |
| **SETTINGS** | 8 | `Notifications` | `notifications` | Notification settings and preferences |
| **SETTINGS** | 9 | `LocalData` | `local_data` | Local data management with delete-all |

## Flow Rules (Current Scaffold)

- **Cold start (first run):** `welcome` → `choose_jurisdictions` → `your_interests` → `discovery` (clears back stack up to `welcome` inclusive).
- **Main chain:** `record_and_evidence` → `evidence_pack` → `refresh_status` → `discovery`.
- **Settings toggle:** `notifications` ↔ `local_data`.
- **Back navigation:** Standard `popBackStack()` on all placeholder screens except `welcome` and `discovery`.

## Remaining Gap for CW-60 Completion Criteria

- **Hub navigation from `Discovery`:** `DiscoveryHome` currently doesn't expose direct links to the other 8 routes yet. Once those links are wired in (or a temporary dev menu is added on `discovery`), the scaffold will satisfy *"from welcome to discovery and from discovery to each of the other screens (nine placeholders in all)."*