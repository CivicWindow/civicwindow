# Event bodies in the L361 run of stamp 20261211T050047Z

Every row is from the run of stamp 20261211T050047Z ([run report](run_report.json)). The run asked each of the 11 Legistar feeds for its 50 events with the latest event dates. This file holds body names and counts only.

| Feed | Event body | Events |
| --- | --- | --- |
| madison | COMMON COUNCIL | 2 |
| madison | COMMON COUNCIL EXECUTIVE COMMITTEE | 2 |
| madison | COMMUNITY DEVELOPMENT AUTHORITY | 2 |
| madison | ETHICS BOARD | 2 |
| madison | MONONA TERRACE COMMUNITY AND CONVENTION CENTER BOARD | 2 |
| madison | PLAN COMMISSION | 2 |
| madison | POLICE AND FIRE COMMISSION | 2 |
| madison | PRESIDENT'S WORKGROUP ON MPD USE OF DEADLY FORCE, DE-ESCALATION & BODY-WORN CAMERAS POLICIES & PROCEDURES | 2 |
| madison | URBAN DESIGN COMMISSION | 2 |
| madison | AFFIRMATIVE ACTION COMMISSION | 1 |
| madison | BOARD OF HEALTH FOR MADISON AND DANE COUNTY | 1 |
| madison | BOARD OF PARK COMMISSIONERS | 1 |
| madison | BOARD OF PUBLIC WORKS | 1 |
| madison | BUILDING CODE, FIRE CODE, CONVEYANCE CODE AND LICENSING APPEALS BOARD | 1 |
| madison | BUSINESS AND ECONOMIC RESOURCES COMMITTEE | 1 |
| madison | CITY-COUNTY HOMELESS ISSUES COMMITTEE | 1 |
| madison | CITY-COUNTY LIAISON COMMITTEE | 1 |
| madison | COMMITTEE ON EMPLOYEE RELATIONS | 1 |
| madison | COMMUNITY DEVELOPMENT BLOCK GRANT COMMITTEE | 1 |
| madison | ECONOMIC DEVELOPMENT COMMITTEE (ended 3/2026) | 1 |
| madison | EQUAL OPPORTUNITIES COMMISSION | 1 |
| madison | FINANCE COMMITTEE | 1 |
| madison | HOUSING POLICY COMMITTEE | 1 |
| madison | JOINT CAMPUS AREA COMMITTEE | 1 |
| madison | LANDMARKS COMMISSION | 1 |
| madison | MADISON ARTS COMMISSION | 1 |
| madison | MADISON FOOD POLICY COUNCIL | 1 |
| madison | MADISON LAKEWAY PUBLIC ART SELECTION AD HOC COMMITTEE | 1 |
| madison | MADISON PUBLIC LIBRARY BOARD | 1 |
| madison | MONONA TERRACE BOOKING EVENT ASSISTANCE ADVISORY COMMITTEE | 1 |
| madison | PARKS LONG RANGE PLANNING SUBCOMMITTEE | 1 |
| madison | PERSONNEL BOARD | 1 |
| madison | PUBLIC SAFETY REVIEW COMMITTEE | 1 |
| madison | ROOM TAX COMMISSION | 1 |
| madison | SISTER CITY COLLABORATION COMMITTEE | 1 |
| madison | TRANSPORTATION COMMISSION | 1 |
| madison | WATER UTILITY BOARD | 1 |
| madison | ZONING BOARD OF APPEALS | 1 |
| seattle | City Council | 12 |
| seattle | Select Budget Committee | 9 |
| seattle | Council Briefing | 8 |
| seattle | Housing, Arts, and Civil Rights Committee | 4 |
| seattle | Finance, Native Communities, and Tribal Governments Committee | 2 |
| seattle | Land Use and Sustainability Committee | 2 |
| seattle | Libraries, Education, and Neighborhoods Committee | 2 |
| seattle | Notice of Possible Quorum of Seattle City Council or Committee Members | 2 |
| seattle | Parks and City Light Committee | 2 |
| seattle | Public Safety Committee | 2 |
| seattle | Transportation, Waterfront, and Seattle Center Committee | 2 |
| seattle | Governance and Utilities Committee | 1 |
| seattle | Human Services, Labor, and Economic Development Committee | 1 |
| seattle | Select Committee on Federal Administration and Policy Changes | 1 |
| atlantaga | Atlanta City Council | 25 |
| atlantaga | Zoning Committee | 2 |
| atlantaga | Committee on Council | 1 |
| atlantaga | Community Development/Human Services Committee | 1 |
| charlottenc | City Council Business Meeting | 8 |
| charlottenc | Budget, Governance, and Intergovernmental Relations Council Committee | 7 |
| charlottenc | Economic Development and Workforce Council Committee | 6 |
| charlottenc | Housing Council Committee | 6 |
| charlottenc | Safety Council Committee | 5 |
| charlottenc | Transportation, Planning, and Development Council Committee | 5 |
| charlottenc | Zoning Committee Work Session | 5 |
| charlottenc | City Council Special Meeting | 4 |
| charlottenc | City Council Zoning Meeting | 4 |
| wake | Board of Commissioners | 50 |
| austintexas | City Council | 10 |
| austintexas | City Council Work Session | 6 |
| austintexas | Audit and Finance Committee | 5 |
| austintexas | Climate, Water, Environment, and Parks Committee | 5 |
| austintexas | Economic Opportunity Committee | 5 |
| austintexas | Austin Housing Finance Corporation | 4 |
| austintexas | Mobility Committee | 4 |
| austintexas | Public Health Committee | 4 |
| austintexas | Austin Energy Utility Oversight Committee | 2 |
| austintexas | Housing and Planning Committee | 2 |
| austintexas | Public Safety Committee | 2 |
| occompt | Board of County Commissioners | 34 |
| occompt | Transportation Mobility Advisory Commission | 13 |
| occompt | Value Adjustment Board | 3 |
| harriscountytx | Commissioners Court | 50 |
| houstonisd | School Board | 50 |
| miamidade | BOARD OF COUNTY COMMISSIONERS | 7 |
| seminolecountyfl | Board of County Commissioners | 15 |
| seminolecountyfl | Development Review Committee | 13 |
| seminolecountyfl | Code Enforcement Special Magistrate | 7 |
| seminolecountyfl | Board of Adjustment | 6 |
| seminolecountyfl | Planning and Zoning Commission | 6 |
| seminolecountyfl | Animal Control Board | 2 |
| seminolecountyfl | Building Code Board of Appeals | 1 |

## Bodies left out

- madison: two bodies named after a person, three events. The madison rows above add up to 47 of 50.
- austintexas: one body, one event, left out as a precaution because its name may come from a person's name. The austintexas rows above add up to 49 of 50.

The rows of every other feed add up to its events count in the [run report](run_report.json), lines 81, 109, 137, 193, 221, 249, 277 and 305, and line 53 for seattle. The madison and austintexas counts before the omissions are at lines 25 and 165.

## How the file was made

1. The run is `validate_legistar.py --recent --top 50` ([ADR-0010](../../../adr/0010-supported-jurisdiction-set.md), "More information"). It writes each client's raw event records to `<run folder>/<client>/events.jsonl`, one record to a line. Raw records are never committed (`docs/data/L361_recent/.gitignore`).
2. For each client, the value of `EventBodyName` was read from that file and counted, name by name. Trailing spaces in a name are dropped.
3. To repeat it on a new run, in that client's folder: `grep -ohE 'EventBodyName"[^"]*"[^"]*"' events.jsonl | sort | uniq -c`, then leave out any body named after a person.
