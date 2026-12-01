# Robot hardware acceptance

Capture the bench identity, firmware, EON revision, sensor modes, controller protocol, clock calibration and authorized operator before a physical run. Apply the [requirements register](ROBOT_HARDWARE_REQUIREMENTS_REGISTER.md) and the [safety qualification](ROBOT_SAFETY_QUALIFICATION.md).

Record event IDs, timestamps, commands or stimuli, controller acknowledgements, externally observed outcomes and recovery. Preserve command-to-controller, cancellation, watchdog, sensor-to-EON, EON-to-actuator and recovery timing as separate observations. Compare each against the OEM's approved threshold. Record repetitions, timer resolution and failed attempts.

The SDK exposes the existing read-only SensorPort protocol. A physical adapter requires an OEM-specific implementation and instrumented bench. The simulator evidence runner produces a repeatable event trace for the existing simulated sensor link.
