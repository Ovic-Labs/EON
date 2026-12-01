"""Repeatable software acceptance scenarios for the robot sensor boundary."""

import json
from datetime import UTC, datetime

from ovic_eon.hardware import LinkState, SensorFrame, SimulatedRobot


def run_simulator_acceptance() -> dict:
    """Exercise replay, timeout, stop and recovery using a deterministic clock."""
    now = 0.0
    timeout = 0.5
    robot = SimulatedRobot(timeout, clock=lambda: now)
    events = []

    def observe(event: str, expected: LinkState) -> None:
        actual = robot.state
        events.append({"event": event, "simulated_seconds": now, "state": actual.value})
        if actual != expected:
            raise RuntimeError(f"{event}: expected {expected}, observed {actual}")

    observe("process_start", LinkState.OFFLINE)
    robot.connect()
    frame = SensorFrame(pcm=b"\0\0")
    robot.update(frame)
    if robot.read() != frame:
        raise RuntimeError("Recorded sample was not replayed")
    observe("replay", LinkState.READY)
    now = 0.25
    observe("before_deadline", LinkState.READY)
    now = timeout
    observe("watchdog_deadline", LinkState.STALE)
    robot.disconnect()
    observe("disconnect", LinkState.OFFLINE)
    robot.connect()
    if robot.read() != SensorFrame():
        raise RuntimeError("Reconnect exposed a previous recording")
    observe("reconnect", LinkState.READY)
    robot.emergency_stop()
    observe("software_stop", LinkState.STOPPED)
    try:
        robot.connect()
    except RuntimeError:
        observe("stop_latched", LinkState.STOPPED)
    else:
        raise RuntimeError("Reconnect was permitted while stopped")
    robot.reset()
    observe("reset", LinkState.OFFLINE)
    robot = SimulatedRobot(timeout, clock=lambda: now)
    observe("new_instance", LinkState.OFFLINE)
    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "mode": "simulator",
        "hardware": None,
        "firmware": None,
        "physical_acceptance": "BLOCKED",
        "software_scenarios_passed": True,
        "watchdog_timeout_seconds": timeout,
        "events": events,
    }


if __name__ == "__main__":
    print(json.dumps(run_simulator_acceptance(), indent=2))
