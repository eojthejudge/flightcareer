# Functionality examples and implementation status

Status reflects the current repository implementation. “Partial” means the basic flow exists but
does not yet enforce all the stated career or simulator rules.

| Functionality example | Status | Current behavior or remaining work |
| --- | --- | --- |
| A pilot registers, signs in, and creates a pilot profile. | Implemented | The web dashboard uses the authenticated API. |
| A pilot stays signed in throughout the same web session without having to reauthenticate during a flight. | Planned | The web app currently uses a short-lived access token and requires signing in again when it expires. |
| An operator adds airports and publishes passenger or cargo offers. | Implemented | Airports and missions are added through operator commands; offers appear in the dashboard. |
| A pilot accepts an offer using an eligible aircraft at the departure airport. | Implemented | The API checks the reservation, ownership or company membership, availability, and recorded airport. |
| A pilot sees the distance from the aircraft's location to a contract's departure airport and from departure to destination. | Planned | These distances are not currently displayed when browsing contracts. |
| A pilot sorts open contracts by distance from a selected airport. | Planned | Contract sorting by a selected airport is not currently available. |
| A pilot browses open contracts on a separate page. | Planned | Open contracts currently appear on the dashboard and can make it lengthy. |
| A pilot creates a session for an accepted assignment, then starts the flight only after fresh telemetry confirms the assigned aircraft, on-ground state, and departure-airport vicinity. | Implemented | The first telemetry sample must be no more than 30 seconds old, report the reserved aircraft registration, show the aircraft on the ground, and be within 3 NM of departure. Until it passes, the session remains `created` and the aircraft remains reserved. |
| A pilot sees the current flight at the top of the dashboard and can easily submit it. | Implemented | Current assignments appear above open contracts, with telemetry progress and a submit action for in-progress flights. |
| The SimConnect client streams timestamped telemetry to the selected session. | Partial | Authenticated upload and session ownership are implemented. The client sends the simulator's ATC ID and mapped payload station weights. The backend still cannot treat client-supplied telemetry as tamper-proof. |
| A pilot starts a new flight session without restarting the telemetry client. | Planned | The client currently locks the selected flight session after monitoring starts; switching sessions requires restarting it. |
| A pilot can use the telemetry client with MSFS 2020 as well as MSFS 2024. | Partial | One MSFS 2020 flight worked after adjusting passenger and cargo station mappings for a different Cessna 172 variant. Broader aircraft, SDK/client combinations, and reconnect behavior still need verification. |
| A pilot can easily update the telemetry client when a new version is available. | Partial | A portable ZIP can be built for manual distribution, but recipients must supply matching SimConnect SDK DLLs. Version notifications and an automated update process are not implemented. |
| A pilot completes a flight by landing near the destination and submitting it. | Implemented | The API checks the latest sample is on the ground within 3 NM of the arrival airport. |
| A pilot sees a list of all completed flights in the web app. | Partial | The dashboard shows a completed-flight count and the API provides flight records, but the web app does not list them. |
| A pilot sees total flight hours and distance across all completed flights. | Planned | The dashboard does not currently display cumulative flight time or distance. |
| Suspicious telemetry is flagged for operator review. | Implemented | Departure distance, missing/incomplete evidence, gaps, position jumps, and implausible speeds can trigger review. |
| An operator reviews a flagged flight and accepts or rejects it. | Implemented | Review is available through the operator CLI and records reviewer and reason. |
| A completed, accepted flight updates records, aircraft location, and rewards exactly once. | Implemented | Settlement writes flight records and ledger entries; company-aircraft rewards are split between pilot and company. |
| Starting a flight is allowed only when current telemetry confirms the aircraft is on the ground, at the assignment’s departure airport, and is the assigned aircraft. | Implemented (telemetry trust is limited) | The first telemetry sample is checked for freshness, on-ground state, a position within 3 NM of departure, and a registration match before moving the session to `in_progress`. This relies on client-supplied SimConnect observations, not a tamper-proof identity channel. |
| Starting a passenger or cargo flight is allowed only when telemetry confirms the required passenger or cargo load. | Implemented (requires aircraft mapping) | Configure passenger-seat and cargo-hold station indexes on the aircraft while it is available or reserved. The first sample must report all mapped station weights; occupied passenger seats must equal the mission count, or cargo weight must be within 1 kg of the mission amount. |
| An operator imports airport and runway data and generates passenger or cargo offers suitable for an aircraft. | Partial | A bundled Swiss OurAirports snapshot can be imported, and deterministic offers use configured payload, range, and runway-length limits. Demand is a fixed operator input; runway surface and detailed aircraft performance are not modeled. |
| An operator has missions generated fully automatically based on all known airports and aircraft. | Implemented | A periodic worker randomly replenishes bounded passenger and cargo offers at suitable airports using aircraft performance profiles and configurable rewards. |
| Shared-company fleet operations in the web UI and internet-ready deployment. | Planned / partial | Private Linux deployment and recovery guidance is available in [`deployment.md`](deployment.md); public deployment and shared-company fleet operations remain follow-up work. |

## Proposed preflight acceptance criteria

1. **Departure readiness:** implemented for the current client-supplied telemetry contract; stronger simulator-authoritative identity verification remains future work.
2. **Required load:** implemented using aircraft-specific payload station mappings. Passenger station maps exclude pilot/crew stations; cargo weight must match the mission amount within 1 kg. Aircraft capacity limits are not yet modeled.

These checks use client-supplied simulator observations, not a tamper-proof identity channel. Aircraft capacity limits and independent server verification of payload are future work.
