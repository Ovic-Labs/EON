"""Synthetic timestamp variations of prior engineering contract inputs."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from eon_ems.intelligence import Config

from ems.storage_tests.test_storage import A, delivery
from ems.tests.test_ems import CTX

OPT = Config(allow_uncertain=True, stages=("EXPERIMENTAL",))


def value(reply):
    assert reply["status"] == "OK", reply["error"]
    return reply["result"]


def add(core, n=0, a=A, seq=None):
    d = delivery()
    when = (
        (datetime(2020, 1, 2, tzinfo=UTC) + timedelta(seconds=n)).isoformat().encode()
    )
    ctx = {
        **CTX,
        "session_id": a.grant.session_id,
        "interaction_id": a.grant.interaction_id,
        "sequence": n if seq is None else seq,
    }
    reply = core.create_memory(
        a,
        replace(
            d,
            response=d.response.replace(b"2020-01-02T03:00:00+03:00", when),
            context=ctx,
        ),
    )
    assert reply["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY", reply
    return reply["id"]


def category(core, mid):
    return value(core.get_memory(A, mid))["observation_category"]


__all__ = ["A", "OPT", "value", "add", "category"]
