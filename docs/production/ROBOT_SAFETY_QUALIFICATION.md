# Robot safety qualification

**Physical status BLOCKED.** The independent OEM safety controller and hardware emergency stop retain authority. EON supplies an interaction result and cannot establish that physical motion has stopped.

| Fault case | Physical status | Acceptance evidence |
|---|---|---|
| Emergency stop | BLOCKED | Independently observed safe state with stop latched until OEM-authorized reset |
| Network or sensor loss | BLOCKED | Controller enters its approved safe state within the OEM deadline |
| Malformed, delayed or stale input | BLOCKED | Invalid input rejected without refreshing supervision |
| Invalid, repeated or conflicting commands | BLOCKED | OEM authorization, replay handling and arbitration confirmed with controller logs |
| Watchdog expiration | BLOCKED | Independent stop signal and externally measured detection time |
| Process termination or power loss | BLOCKED | Safe state persists and restart requires the prescribed re-arm sequence |
| Response cancellation | BLOCKED | Externally observed playback stop and acknowledgement latency |
