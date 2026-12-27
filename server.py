from pathlib import Path
import re
import sqlite3
from mcp.server.fastmcp import FastMCP

MAX_SUMMARY_CHARS = 200
MAX_FACTS_PER_PROJECT = 100

DB_PATH = Path(__file__).resolve().parent / "memory.db"

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project TEXT NOT NULL,
    category TEXT NOT NULL,
    tags TEXT NOT NULL,
    content TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_memories_project ON memories(project);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    project,
    category,
    tags,
    content,
    content='memories',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, project, category, tags, content)
    VALUES (new.id, new.project, new.category, new.tags, new.content);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, project, category, tags, content)
    VALUES ('delete', old.id, old.project, old.category, old.tags, old.content);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, project, category, tags, content)
    VALUES ('delete', old.id, old.project, old.category, old.tags, old.content);
    INSERT INTO memories_fts(rowid, project, category, tags, content)
    VALUES (new.id, new.project, new.category, new.tags, new.content);
END;
"""

mcp = FastMCP("mcp-memory")


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(SCHEMA_SQL)


def sanitize_fts_query(query: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", query, flags=re.UNICODE)
    tokens = [token.strip() for token in cleaned.split() if token.strip()]
    if not tokens:
        return ""
    return " OR ".join(f'"{token}"' for token in tokens)


def _normalize_tags(tags: str | list[str]) -> str:
    raw = tags if isinstance(tags, str) else " ".join(tags)
    cleaned = [t.strip().lower() for t in raw.replace(",", " ").split() if t.strip()]
    return " ".join(dict.fromkeys(cleaned))


@mcp.tool()
def save_fact(
    project: str,
    category: str,
    tags: str,
    summary: str,
    replaces_id: int | None = None,
) -> str:
    clean_summary = summary.strip()
    if not clean_summary:
        return "Erreur : summary ne peut pas être vide."
    if len(clean_summary) > MAX_SUMMARY_CHARS:
        return f"Erreur : summary dépasse {MAX_SUMMARY_CHARS} caractères ({len(clean_summary)})."

    clean_tags = _normalize_tags(tags)
    if len(clean_tags.split()) < 3:
        return "Erreur : fournissez au moins 3 tags (synonymes) séparés par des espaces ou virgules."

    clean_project = project.strip()
    clean_category = category.strip()

    with get_connection() as conn:
        if replaces_id is not None:
            cur = conn.execute(
                """
                UPDATE memories
                SET project = ?, category = ?, tags = ?, content = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                WHERE id = ?
                """,
                (clean_project, clean_category, clean_tags, clean_summary, replaces_id),
            )
            if cur.rowcount == 0:
                return f"Erreur : aucun fait avec id={replaces_id}."
            return f"Mis à jour : id={replaces_id} [{clean_project}/{clean_category}]"

        count = conn.execute(
            "SELECT COUNT(*) FROM memories WHERE project = ?",
            (clean_project,),
        ).fetchone()[0]
        if count >= MAX_FACTS_PER_PROJECT:
            return f"Erreur : limite de {MAX_FACTS_PER_PROJECT} faits atteinte pour '{clean_project}'."

        cur = conn.execute(
            """
            INSERT INTO memories (project, category, tags, content)
            VALUES (?, ?, ?, ?)
            """,
            (clean_project, clean_category, clean_tags, clean_summary),
        )
        return f"Enregistré : id={cur.lastrowid} [{clean_project}/{clean_category}]"


@mcp.tool()
def search_memory(query: str, project: str | None = None) -> str:
    fts_query = sanitize_fts_query(query)
    rows: list[sqlite3.Row] = []

    with get_connection() as conn:
        if fts_query:
            sql = """
                SELECT m.id, m.project, m.category, m.content
                FROM memories_fts f
                JOIN memories m ON m.id = f.rowid
                WHERE memories_fts MATCH ?
            """
            params: list[object] = [fts_query]
            if project:
                sql += " AND m.project = ?"
                params.append(project.strip())
            sql += " ORDER BY bm25(memories_fts) LIMIT 10"
            try:
                rows = conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                rows = []

        if not rows:
            pattern = f"%{query.strip()}%"
            sql = """
                SELECT id, project, category, content
                FROM memories
                WHERE (content LIKE ? OR tags LIKE ? OR category LIKE ?)
            """
            like_params: list[object] = [pattern, pattern, pattern]
            if project:
                sql += " AND project = ?"
                like_params.append(project.strip())
            sql += " ORDER BY id DESC LIMIT 10"
            rows = conn.execute(sql, like_params).fetchall()

    if not rows:
        return "Aucun souvenir trouvé."
    return "\n".join(f"#{r['id']} [{r['project']}/{r['category']}] {r['content']}" for r in rows)


@mcp.tool()
def get_project_index(project: str) -> str:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, category, content
            FROM memories
            WHERE project = ?
            ORDER BY category, id DESC
            LIMIT 100
            """,
            (project.strip(),),
        ).fetchall()
    if not rows:
        return f"Index vide pour '{project}'."
    return "\n".join(f"#{r['id']} [{r['category']}] {r['content']}" for r in rows)


@mcp.tool()
def delete_fact(fact_id: int) -> str:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM memories WHERE id = ?", (fact_id,))
        if cur.rowcount == 0:
            return f"Aucun fait avec id={fact_id}."
        return f"Supprimé : id={fact_id}."


init_db()

if __name__ == "__main__":
    mcp.run()
