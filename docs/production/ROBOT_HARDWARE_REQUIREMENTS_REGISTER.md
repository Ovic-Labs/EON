# Robot hardware requirements register

No target robot, controller, firmware, camera, microphone or authorized actuator interface was identified at baseline eb5828595987bd434caf8a16c88676931b697ead.

| Requirement | Physical status | Required OEM input |
|---|---|---|
| Identity and configuration | BLOCKED | Model, serial or bench ID, firmware and wiring configuration |
| Camera and microphone lifecycle, malformed inputs and stale frames | BLOCKED | Sensor formats, clock domain, sequence and freshness rules, consent and disconnect signals |
| Controller authentication and actuator boundaries | BLOCKED | Documented protocol, credentials, command allowlist and authorization scope |
| Duplicate, delayed and conflicting commands | BLOCKED | Command identity, acknowledgement and arbitration semantics |
| Cancellation, watchdog and link loss | BLOCKED | OEM-defined deadlines, observable acknowledgements and independent stop path |
| Recovery and reconnection | BLOCKED | Reset authority, restart and operator re-arm procedure |
| Emergency stop, crash and power loss | BLOCKED | Independent controller specification, instrumentation, safe test facility and OEM authorization |
| End-to-end timing | BLOCKED | Synchronized clock or hardware instrumentation and OEM acceptance limits |
