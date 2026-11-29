"""Run independently scoped SDK sessions concurrently through all seven engines."""

import asyncio

from ovic_eon.check import check


async def test_concurrent_installed_contracts():
    def session():
        return asyncio.run(check())

    results = await asyncio.wait_for(
        asyncio.gather(*(asyncio.to_thread(session) for _ in range(8))), timeout=30
    )
    for result in results:
        assert set(result) == {"ERS", "EMS", "ERE", "PSE", "SIE", "ERG", "HBU"}
        assert result["ERS"] == "model_unvalidated"
        assert result["EMS"] == "available"
        assert result["HBU"] == result["ERE"] == "explain"
        assert result["SIE"] == "completed"
        assert result["PSE"] == "professional"
        assert "Open the setup screen." in result["ERG"]
