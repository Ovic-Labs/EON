# Robot sensor integration and bench acceptance

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

The simulator rejects malformed JPEG headers, partial or oversized PCM buffers, unsupported sample rates and non-frame updates. An invalid packet cannot postpone the watchdog. These checks bound the input envelope. ERS still owns media decoding. No physical driver, actuator command, sensor timing or interlock was exercised. [ERS CI 46571621089](https://github.com/Ovic-Labs/EON/actions/runs/46571621089).

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

`ovic_eon.hardware.SensorPort` defines a read contract. `SensorFrame` carries optional JPEG and mono signed 16-bit PCM plus sample rate. `SimulatedRobot` accepts frames only while connected and inside its heartbeat timeout. Its monotonic clock is injectable. A reconnect clears stale frames. Emergency stop disconnects and latches until reset, after which the host must explicitly reconnect.

The simulator assumes a single owner and holds at most one frame. The test advances a synthetic clock to the watchdog boundary, verifies refusal of stale reads, checks reconnect clears input, and exercises emergency-stop latching. Run `pytest -q packages/ers/tests/unit/test_qualification_inputs.py -k simulator`.

The simulator has no physical driver. A production adapter must obtain consent, validate format and bounds, bind the sensor to the application session, timestamp captures and forward authorized frames to ERS. Robot motion belongs to a separately authorized OEM controller. Commission and independently verify the physical stop circuit, disconnect and power-loss behavior before enabling actuation. No physical actuator adapter or physical acceptance was performed. Status: BLOCKED for hardware qualification.

Both full suites included the simulated watchdog, latched stop/reset and session playback cancellation tests. No physical sensors or motor controller were attached. Physical cancellation latency, fault containment and independent emergency-stop performance remain OEM acceptance gates.
