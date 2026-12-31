"""Translate scoped public operations to the existing engines."""

from base64 import b64decode
from dataclasses import asdict
from time import time

from .. import __version__
from ..intelligence import Config, Intelligence
from ..memory import MemoryEngine
from ..storage import Delivery, StorageError
from ..storage.database import DB
from ..storage.ports import require
from ..validation import strict_json
from .auth import Principal
from .contract import VERSION, Data
from .events import Feed


def unpack(reply: Data) -> Data:
    if reply["error"]:
        raise StorageError(reply["error"])
    data = reply["result"]
    if isinstance(data, list):
        return dict(items=data)
    require(type(data) is dict, "EMS_INTERNAL_ERROR")
    return dict(data)


DEFAULT = Config()


class Service:
    def __init__(self, core: MemoryEngine, config: Config = DEFAULT):
        self.core = core
        self.config = config
        self.feed = Feed(core)

    def _episodes(
        self, p: Principal, cursor: str | None = None, limit: int = 25
    ) -> Data:
        db = self.core.store
        scope = db._scope(p.access, "read")

        def read(c: DB, t: str) -> Data:
            rows = c.execute(
                """SELECT id FROM episodes e WHERE scope=? AND id>?
        AND EXISTS (SELECT 1 FROM core_episodes WHERE episode=e.id)
        AND NOT EXISTS (SELECT 1 FROM episode_events x JOIN events v ON v.id=x.event WHERE x.episode=e.id AND v.state!='ACTIVE')
        ORDER BY id LIMIT ?""",
                (scope, cursor or "", limit + 1),
            ).fetchall()
            db._log(c, t, scope, "LIST_EPISODES")
            return dict(
                items=[self.core.repo._group(c, scope, x[0]) for x in rows[:limit]],
                next_cursor=rows[limit - 1][0] if len(rows) > limit else None,
            )

        return db._run(read)

    def dispatch(self, p: Principal, op: str, args: Data, rid: str) -> Data:
        data = self.execute(p, op, args)
        self.feed.publish(p, op, args, data, rid)
        return data

    def execute(self, p: Principal, op: str, args: Data) -> Data:
        require(p.expires > time() and op in p.permissions(), "EMS_PERMISSION_DENIED")
        a = p.access
        core = self.core
        db = core.store
        intel = Intelligence(core, a, self.config)
        q = args.copy()
        versions = dict(
            engine=__version__,
            api="v1",
            schema=VERSION,
            event=VERSION,
            intelligence="intelligence-1",
        )
        if op == "version":
            return versions
        if op == "health/live":
            return dict(live=True, engine=__version__)
        if op in ("health", "health/ready", "diagnostics"):
            result = unpack(core.health())
            if op == "diagnostics":
                result.update(storage_usage=db.usage(), core=core.metrics())
            return result
        if op == "capabilities":
            return dict(
                versions=versions,
                operations=p.permissions(),
                max_page=100,
                delivery="BEST_EFFORT",
            )
        if op == "identity":
            return dict(
                identity=p.identity,
                role=p.role,
                expires=p.expires,
                operations=p.permissions(),
            )
        if op == "session":
            return dict(session_id=p.scope[0], interaction_id=p.scope[1])
        if op == "ranking_config":
            return dict(policy=asdict(self.config), algorithm_version="intelligence-1")
        if op == "events":
            return self.feed.page(p, **q)
        if op == "create_memory":
            raw = b64decode(q["response_b64"], validate=True)
            require(
                strict_json(raw).get("id") == q["source_event_id"], "EMS_EVENT_REJECTED"
            )
            reply = core.process_event(a, Delivery(raw, q["context"], q["ers_version"]))
            return dict(unpack(reply), status=reply["status"])
        if op == "list_memories":
            return unpack(core.list_memories(a, **q))
        if op == "get_memory":
            return unpack(core.get_memory(a, q["memory_id"]))
        if op == "update_memory":
            return unpack(core.update_memory(a, q.pop("memory_id"), **q))
        if op == "memory_history":
            return unpack(core.get_memory_history(a, q.pop("memory_id"), **q))
        if op == "provenance":
            return dict(
                unpack(core.get_memory(a, q["memory_id"]))["evidence"]["provenance"]
            )
        if op == "request_deletion":
            key = core.repo.request_deletion(a, q["memory_id"])
            return dict(deletion_id=key, status=db.deletion_status(a, key))
        if op in ("execute_deletion", "deletion_status"):
            deletion = q["deletion_id"]
            fn = db.execute_deletion if op == "execute_deletion" else db.deletion_status
            return dict(deletion_id=deletion, status=fn(a, deletion))
        if op == "create_episode":
            return unpack(core.create_episode(a, **q))
        if op == "list_episodes":
            return self._episodes(p, **q)
        if op == "update_episode":
            return unpack(core.update_episode(a, **q))
        if op == "episode_memories":
            return unpack(core.list_memories(a, **q))
        if op == "episode_timeline":
            return unpack(intel.reconstruct_context(**q))
        if op in ("get_episode", "episode_history"):
            group = unpack(core.get_episode(a, q["episode_id"]))
            return group if op == "get_episode" else dict(items=group["history"])
        if op == "get_context":
            return unpack(core.get_context(a, q["memory_id"]))
        if op == "associate_context":
            return unpack(core.associate_context(a, q.pop("memory_id"), **q))
        return unpack(intel.call(op, **q))
