from ovic_eon.hardware_acceptance import run_simulator_acceptance


def test_simulator_trace_has_repeatable_fault_transitions():
    report = run_simulator_acceptance()
    assert report["physical_acceptance"] == "BLOCKED"
    assert report["mode"] == "simulator"
    assert report["hardware"] is None
    events = {event["event"]: event for event in report["events"]}
    assert events["watchdog_deadline"]["simulated_seconds"] == 0.5
    assert events["watchdog_deadline"]["state"] == "stale"
    assert events["stop_latched"]["state"] == "stopped"
    assert events["new_instance"]["state"] == "offline"
    assert report["events"] == run_simulator_acceptance()["events"]
