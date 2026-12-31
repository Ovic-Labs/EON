"""Transactional, ordered DDL. Version 1 is the initial event schema."""

import sqlite3
from hashlib import sha256

SQL = (
    """
CREATE TABLE policies(
 id INTEGER PRIMARY KEY CHECK(id BETWEEN 1 AND 31536000)
) STRICT;
CREATE TABLE sessions(
 id TEXT PRIMARY KEY, started TEXT, ended TEXT,
 CHECK(ended IS NULL OR started IS NULL OR started<=ended)
) STRICT;
CREATE TABLE events(
 id TEXT PRIMARY KEY CHECK(length(id)=32),
 session TEXT NOT NULL REFERENCES sessions(id),
 scope TEXT NOT NULL, engine TEXT NOT NULL CHECK(engine='ERS'),
 kind TEXT NOT NULL CHECK(kind IN ('UNCERTAIN','OBSERVED','ABSTAINED','MODEL_UNAVAILABLE','MODALITY_UNAVAILABLE','INSUFFICIENT_EVIDENCE','PROCESSING_ERROR')), occurred TEXT NOT NULL, ingested TEXT NOT NULL, processed TEXT NOT NULL,
 created TEXT NOT NULL, updated TEXT NOT NULL, expires TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('ACTIVE','RESTRICTED')),
 policy INTEGER NOT NULL REFERENCES policies(id),
 body BLOB NOT NULL, signature TEXT NOT NULL,
 CHECK(occurred<=ingested AND ingested<=processed AND processed<=created AND created<=updated AND created<expires)
) STRICT;
CREATE TABLE contexts(
 id TEXT PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
 kind TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL, body BLOB NOT NULL
) STRICT;
CREATE TABLE source_refs(
 source TEXT PRIMARY KEY, event TEXT NOT NULL UNIQUE REFERENCES events(id) ON DELETE CASCADE,
 fingerprint TEXT NOT NULL
) STRICT;
CREATE TABLE provenance(
 event TEXT PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
 body BLOB NOT NULL
) STRICT;
CREATE TABLE memories(
 id TEXT PRIMARY KEY, event TEXT NOT NULL UNIQUE REFERENCES events(id) ON DELETE CASCADE,
 category TEXT NOT NULL CHECK(category='REVIEW'), created TEXT NOT NULL, updated TEXT NOT NULL
) STRICT;
CREATE TABLE lifecycle(
 id INTEGER PRIMARY KEY,event TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
 state TEXT NOT NULL CHECK(state IN ('RECEIVED','VALIDATING','ACCEPTED','PENDING_STORAGE','ACTIVE','EXPIRED')),
 at TEXT NOT NULL
) STRICT;
CREATE INDEX by_session ON events(session,occurred,id);
CREATE INDEX by_interaction ON events(scope,occurred,id);
CREATE INDEX by_source ON events(engine,occurred,id);
CREATE INDEX by_occurrence ON events(occurred,id);
CREATE INDEX by_lifecycle ON events(scope,state,occurred,id);
CREATE INDEX by_creation ON events(created,id);
CREATE INDEX by_expiry ON events(expires);
CREATE INDEX lifecycle_event ON lifecycle(event,id);
""",
    """
CREATE TABLE episodes(
 id TEXT PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id), scope TEXT NOT NULL,
 start TEXT NOT NULL, end TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL,
 tag BLOB NOT NULL, CHECK(start<=end AND created<=updated)
) STRICT;
CREATE TABLE episode_events(
 episode TEXT REFERENCES episodes(id) ON DELETE CASCADE,
 event TEXT REFERENCES events(id) ON DELETE CASCADE, PRIMARY KEY(episode,event)
) STRICT;
CREATE INDEX episode_lookup ON episode_events(event,episode);
CREATE TABLE deletions(
 id TEXT PRIMARY KEY, event TEXT UNIQUE REFERENCES events(id) ON DELETE SET NULL,
 scope TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('REQUESTED','SCHEDULED','EXECUTING','COMPLETED','FAILED')),
 requested TEXT NOT NULL, updated TEXT NOT NULL, completed TEXT, purge TEXT NOT NULL,
 CHECK((state='COMPLETED')=(completed IS NOT NULL)),CHECK(event IS NOT NULL OR state='COMPLETED')
) STRICT;
CREATE INDEX deletion_scope ON deletions(scope,id);
CREATE TABLE audit(
 id INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT NOT NULL,action TEXT NOT NULL,
 at TEXT NOT NULL, purge TEXT NOT NULL
) STRICT;
CREATE INDEX audit_scope ON audit(scope,id);
CREATE INDEX audit_expiry ON audit(purge);
CREATE TABLE tombstones(source TEXT PRIMARY KEY, purge TEXT NOT NULL) STRICT;
CREATE INDEX tombstone_expiry ON tombstones(purge);
CREATE INDEX deletion_expiry ON deletions(purge);
CREATE INDEX by_ingested ON events(ingested);
CREATE INDEX by_session_start ON sessions(started);
CREATE INDEX by_session_end ON sessions(ended);
CREATE INDEX by_processed ON events(processed);
CREATE INDEX by_updated ON events(updated);
CREATE INDEX by_episode_start ON episodes(scope,start);
CREATE INDEX by_episode_end ON episodes(scope,end);
CREATE INDEX memory_created ON memories(created);
""",
    """
CREATE TABLE core_records(
 id TEXT PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
 version INTEGER NOT NULL CHECK(version>=1),
 status TEXT NOT NULL CHECK(status IN ('ACTIVE','ARCHIVED')),
 category TEXT NOT NULL, classification TEXT NOT NULL,
 created TEXT NOT NULL, updated TEXT NOT NULL CHECK(updated>=created),
 body BLOB NOT NULL
) STRICT;
CREATE INDEX core_category ON core_records(category,status);
CREATE TABLE core_channels(
 memory TEXT REFERENCES core_records(id) ON DELETE CASCADE,
 channel TEXT CHECK(channel IN ('vision','audio','video')),
 PRIMARY KEY(memory,channel)
) STRICT;
CREATE TABLE core_history(
 memory TEXT REFERENCES core_records(id) ON DELETE CASCADE,
 version INTEGER CHECK(version>=1), entry BLOB NOT NULL,
 PRIMARY KEY(memory,version)
) STRICT;
CREATE TABLE core_links(
 id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES core_records(id) ON DELETE CASCADE,
 target TEXT NOT NULL REFERENCES core_records(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('RELATED','CONTRADICTS','CONTEXT')),
 signature TEXT NOT NULL, UNIQUE(owner,target,kind), CHECK(owner!=target)
) STRICT;
CREATE INDEX links_target ON core_links(target);
CREATE TABLE core_episodes(
 episode TEXT REFERENCES episodes(id) ON DELETE CASCADE,
 version INTEGER CHECK(version>=1), entry BLOB NOT NULL,
 PRIMARY KEY(episode,version)
) STRICT;
CREATE TABLE core_decisions(
 event TEXT PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
 body BLOB NOT NULL
) STRICT;
""",
    """
CREATE TABLE insights(
 id TEXT PRIMARY KEY, partition TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('association','pattern','conflict','consolidation')),
 identity TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
 created TEXT NOT NULL, updated TEXT NOT NULL CHECK(updated>=created),
 UNIQUE(partition,kind,identity)
) STRICT;
CREATE INDEX by_insight_page ON insights(partition,kind,id);
CREATE TABLE insight_versions(
 item TEXT REFERENCES insights(id) ON DELETE CASCADE,
 revision INTEGER CHECK(revision>0), payload BLOB NOT NULL,
 PRIMARY KEY(item,revision)
) STRICT;
CREATE TABLE insight_evidence(
 item TEXT REFERENCES insights(id) ON DELETE CASCADE,
 memory TEXT REFERENCES core_records(id) ON DELETE CASCADE,
 PRIMARY KEY(item,memory)
) STRICT;
CREATE INDEX by_support ON insight_evidence(memory,item);
CREATE INDEX scoped_history ON events(scope,state,occurred,id);
""",
)
VERSION = len(SQL)
APP_ID = 0x454D5302


def schema_hash(c: sqlite3.Connection) -> str:
    text = "\n".join(
        str(r[0])
        for r in c.execute(
            "SELECT sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    )
    return sha256(text.encode()).hexdigest()


def migrate(
    c: sqlite3.Connection, key_id: str, *, fresh: bool = False, target: int = VERSION
) -> None:
    # The caller owns BEGIN IMMEDIATE. Never executescript (which can commit early).
    current = c.execute("PRAGMA user_version").fetchone()[0]
    if current == 0 and fresh:
        if c.execute("SELECT 1 FROM sqlite_master").fetchone():
            raise ValueError
        c.execute(f"PRAGMA application_id={APP_ID}")
        c.execute(
            "CREATE TABLE migrations(version INTEGER PRIMARY KEY, digest TEXT NOT NULL, layout TEXT NOT NULL, key_id TEXT NOT NULL) STRICT"
        )
    if (
        c.execute("PRAGMA application_id").fetchone()[0] != APP_ID
        or not 0 <= current <= target <= VERSION
    ):
        raise ValueError
    rows = c.execute("SELECT * FROM migrations ORDER BY version").fetchall()
    if len(rows) != current or (rows and rows[-1][2] != schema_hash(c)):
        raise ValueError
    for n, ddl in enumerate(SQL[:target], 1):
        digest = sha256(ddl.encode()).hexdigest()
        if n <= current:
            row = rows[n - 1]
            if (row[0], row[1], row[3]) != (n, digest, key_id):
                raise ValueError
            continue
        for statement in ddl.split(";"):
            if statement.strip():
                c.execute(statement)
        c.execute(
            "INSERT INTO migrations VALUES(?,?,?,?)",
            (n, digest, schema_hash(c), key_id),
        )
        c.execute(f"PRAGMA user_version={n}")
    if c.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError
