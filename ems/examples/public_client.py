"""An authorized ERE consumer and a separate trusted ERS connector."""

import os

from eon_ems import Context
from eon_ems.public import EMSClient, ERSConnector


def inspect() -> int:
    with EMSClient(os.environ["EMS_URL"], os.environ["EMS_TOKEN"]) as client:
        page = client.call("rank_relevant_memories", limit=10, active_only=True)
        return len(page["items"])


def forward(response: bytes, context: Context, version: str) -> str:
    with EMSClient(
        os.environ["EMS_URL"], os.environ["EMS_ERS_TOKEN"], retries=1
    ) as client:
        ack = ERSConnector(client).ingest(response, context, version)
        return str(ack["data"]["status"])


if __name__ == "__main__":
    print("Ranked items", inspect())
