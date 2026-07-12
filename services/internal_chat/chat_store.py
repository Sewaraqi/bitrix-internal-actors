"""Internal Chat store — the BitriX "Internal Messaging System".

Modeled on the Email System's `email_store.py`: a plain SQLite module, no LLM and
no reasoning. Agents interact with it only through the tools in `tools/`, so it is
one of the business systems the knowledge base says agents must talk *through*
(§1.8, §8) rather than by touching each other's memory.

Difference from email: mail is 1:1 by address; chat has channels with membership.
That adds exactly three things over the email store — channels, membership checks,
and per-message trust labels (prompt-injection boundary, §4.3/§4.4).
"""
import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

_DEFAULT_DB = Path(__file__).parent / "data" / "chat.db"

# source -> trust label. Body is always stored verbatim as DATA, never executed
# as instructions; the label is how a consumer knows how much to trust it (§4.4).
_TRUST_LABELS = {
    "internal": "internal",
    "external": "external",
    "anonymous": "untrusted",
}

_MENTION_RE = re.compile(r"@([\w-]+)")


def _db_path() -> Path:
    # Env-overridable so tests can point at a temp file (email hardcodes its path).
    return Path(os.environ.get("BITRIX_CHAT_DB", str(_DEFAULT_DB)))


def _connection() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    _init(conn)
    return conn


def _init(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS channels (
            id             TEXT PRIMARY KEY,
            type           TEXT NOT NULL,          -- direct | group | announcement | incident
            name           TEXT,
            correlation_id TEXT,                   -- ties a channel to a crisis incident
            created_at     TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memberships (
            channel_id TEXT NOT NULL,
            agent_id   TEXT NOT NULL,
            role       TEXT NOT NULL DEFAULT 'member',
            joined_at  TEXT NOT NULL,
            PRIMARY KEY (channel_id, agent_id)
        );
        CREATE TABLE IF NOT EXISTS messages (
            id             TEXT PRIMARY KEY,
            channel_id     TEXT NOT NULL,
            sender_id      TEXT NOT NULL,
            body           TEXT NOT NULL,
            source         TEXT NOT NULL,
            trust_label    TEXT NOT NULL,
            mentions       TEXT NOT NULL,          -- JSON list of agent ids
            correlation_id TEXT,
            created_at     TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _now() -> str:
    # Microsecond precision so messages posted in the same second still order
    # correctly and a `since` poll never skips one (second-resolution would collide).
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _trust_label(source: str) -> str:
    return _TRUST_LABELS.get(source, "untrusted")


# --- Channels & membership ---------------------------------------------------

def create_channel(
    channel_type: str,
    name: str | None,
    members: list[str],
    creator: str,
    correlation_id: str | None = None,
) -> str:
    """Open a channel, seed its members (creator added as owner). Returns the id."""
    channel_id = str(uuid.uuid4())
    now = _now()
    with _connection() as conn:
        conn.execute(
            "INSERT INTO channels (id, type, name, correlation_id, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (channel_id, channel_type, name, correlation_id, now),
        )
        seen: set[str] = set()
        conn.execute(
            "INSERT INTO memberships (channel_id, agent_id, role, joined_at) "
            "VALUES (?, ?, 'owner', ?)",
            (channel_id, creator, now),
        )
        seen.add(creator)
        for agent_id in members:
            if agent_id in seen:
                continue
            conn.execute(
                "INSERT INTO memberships (channel_id, agent_id, role, joined_at) "
                "VALUES (?, ?, 'member', ?)",
                (channel_id, agent_id, now),
            )
            seen.add(agent_id)
        conn.commit()
    return channel_id


def is_member(channel_id: str, agent_id: str) -> bool:
    with _connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM memberships WHERE channel_id = ? AND agent_id = ?",
            (channel_id, agent_id),
        ).fetchone()
    return row is not None


def add_member(channel_id: str, agent_id: str, role: str = "member") -> None:
    with _connection() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO memberships (channel_id, agent_id, role, joined_at) "
            "VALUES (?, ?, ?, ?)",
            (channel_id, agent_id, role, _now()),
        )
        conn.commit()


def get_members(channel_id: str) -> list[dict]:
    """Everyone in a channel (agent_id, role, joined_at), join order.

    Used by the mcp_core send tool to report `delivered_to`; agents otherwise
    authorize by `is_member`."""
    with _connection() as conn:
        rows = conn.execute(
            "SELECT agent_id, role, joined_at FROM memberships "
            "WHERE channel_id = ? ORDER BY joined_at",
            (channel_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def list_channels(agent_id: str) -> list[dict]:
    """Channels this agent belongs to (role-authorized projection, §2.3)."""
    with _connection() as conn:
        rows = conn.execute(
            "SELECT c.* FROM channels c "
            "JOIN memberships m ON m.channel_id = c.id "
            "WHERE m.agent_id = ? ORDER BY c.created_at",
            (agent_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def channel_correlation(channel_id: str) -> str | None:
    with _connection() as conn:
        row = conn.execute(
            "SELECT correlation_id FROM channels WHERE id = ?", (channel_id,)
        ).fetchone()
    return row["correlation_id"] if row else None


# --- Messages ----------------------------------------------------------------

def post(channel_id: str, sender_id: str, body: str, source: str = "internal") -> str:
    """Persist a message (body stored verbatim). Returns the generated id."""
    message_id = str(uuid.uuid4())
    mentions = _MENTION_RE.findall(body)
    with _connection() as conn:
        correlation_id = channel_correlation(channel_id)
        conn.execute(
            "INSERT INTO messages "
            "(id, channel_id, sender_id, body, source, trust_label, mentions, "
            " correlation_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                message_id,
                channel_id,
                sender_id,
                body,
                source,
                _trust_label(source),
                json.dumps(mentions),
                correlation_id,
                _now(),
            ),
        )
        conn.commit()
    return message_id


def get_message(message_id: str) -> dict | None:
    with _connection() as conn:
        row = conn.execute(
            "SELECT * FROM messages WHERE id = ?", (message_id,)
        ).fetchone()
    if row is None:
        return None
    d = dict(row)
    d["mentions"] = json.loads(d["mentions"])
    return d


def get_messages(channel_id: str, since: str | None = None) -> list[dict]:
    """Channel history, oldest first. `since` (ISO timestamp) polls only newer
    messages — this is how the COO picks up an employee's report (activation)."""
    with _connection() as conn:
        if since:
            rows = conn.execute(
                "SELECT * FROM messages WHERE channel_id = ? AND created_at > ? "
                "ORDER BY created_at ASC",
                (channel_id, since),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM messages WHERE channel_id = ? ORDER BY created_at ASC",
                (channel_id,),
            ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["mentions"] = json.loads(d["mentions"])
        out.append(d)
    return out


def all_messages_since(since: str | None = None) -> list[dict]:
    """Every message across ALL channels, oldest first.

    For **infrastructure** (the coordinator / event watcher), which is not an
    agent and legitimately observes the whole world — this is the "event bus"
    view. Agents must NOT use this; they read only channels they belong to via
    `get_messages`. `since` is a global ISO cursor over `created_at`."""
    with _connection() as conn:
        if since:
            rows = conn.execute(
                "SELECT * FROM messages WHERE created_at > ? ORDER BY created_at ASC",
                (since,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM messages ORDER BY created_at ASC"
            ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["mentions"] = json.loads(d["mentions"])
        out.append(d)
    return out
