# legistar

**Owner:** Data Integration/Platform lead. **Status:** Kotlin source present: the ports, the network transport and the JSON reply parser (L362), and the connector (L328). The module is in the Gradle build, and `compileKotlin`, `compileTestKotlin` and `test` of `:modules:data:legistar` ran in job `android-unit-tests` of workflow run `51423178435`.

**Purpose:** Retrieves validated Legistar-compatible source records where supported.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. `src/main/kotlin/` and `src/test/kotlin/` hold L362's transport and parser and L328's connector (see Status); the other `src/` subfolders are reserved locations only. Build boundaries follow the actual dependency graph rather than the number of folders.

## Connector sources

`src/main/kotlin/org/civicwindow/data/legistar/` holds a connector (`LegistarConnector`) that pages through one registry entry's matters and maps each to a record of four fields, its interfaces (`LegistarPorts.kt`), a network transport (`UrlConnectionTransport`) and a JSON reply parser (`JsonReplyParser`). The Gradle build includes this module. In job `android-unit-tests` of workflow run `51423178435`, `compileKotlin`, `compileTestKotlin` and `test` of `:modules:data:legistar` ran, and LegistarConnectorTest's 40 tests passed. Tests added after that run are not counted in it. The code names no source. The connector's choices are in `LEGISTAR_KOTLIN_DESIGN.md`.

## Transport and parser

Ticket L362 adds `UrlConnectionTransport` (HTTPS only, no redirect followed) and `JsonReplyParser` (kotlinx-serialization-json). Their rules and limits are in `TRANSPORT_DESIGN.md`. Compiling them needs the serialization library and plugin, which the version catalog and this module's build file hold.
