# Robot hardware test report

Baseline eb5828595987bd434caf8a16c88676931b697ead. Physical model and firmware unavailable. Physical acceptance and all hardware timing measurements are BLOCKED.

Run the software harness from an installed checkout with `python -m ovic_eon.hardware_acceptance`. The JSON captures a UTC timestamp, event state and simulated time with an explicit physical status. The fixed clock observed a READY link at 0.25 seconds and STALE at the configured 0.5-second deadline. Recorded PCM replay, disconnection, reconnect clearing buffered media, stop latching, reset, and a fresh offline instance succeeded. Those clock values are simulator inputs.

See the [requirements register](ROBOT_HARDWARE_REQUIREMENTS_REGISTER.md) and [safety qualification](ROBOT_SAFETY_QUALIFICATION.md) for the physical acceptance matrix. Release v0.2.2 remains on hold.
