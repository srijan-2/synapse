import os
import re
from pathlib import Path

import psycopg2
import psycopg2.extras

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://localhost/reels")
MIGRATIONS_DIR = Path(__file__).parent / "migrations"

MAX_ATTEMPTS = 3
STALE_LEASE_MINUTES = 10

DEFAULT_CATEGORIES = [
    "Cooking & Food", "Fitness & Health", "Travel", "Technology & Coding",
    "Finance & Business", "Comedy", "Fashion & Beauty", "Education & Learning",
    "Motivation & Self-improvement", "Gaming", "Music", "Sports", "DIY & Crafts",
    "Parenting & Family", "Pets & Animals", "Art & Design", "News & Current Events",
]


def get_conn():
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
    return conn


def run_migrations():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (filename TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            cur.execute("SELECT filename FROM schema_migrations")
            applied = {row["filename"] for row in cur.fetchall()}
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                if path.name in applied:
                    continue
                cur.execute(path.read_text())
                cur.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (path.name,))
        conn.commit()
    finally:
        conn.close()


def create_user(email: str, password_hash: str) -> int:
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING id",
                (email, password_hash),
            )
            user_id = cur.fetchone()["id"]
            cur.execute("INSERT INTO settings (user_id) VALUES (%s)", (user_id,))
            for name in DEFAULT_CATEGORIES:
                cur.execute(
                    "INSERT INTO categories (user_id, name) VALUES (%s, %s)",
                    (user_id, name),
                )
        conn.commit()
        return user_id
    finally:
        conn.close()


def get_user_by_email(email: str):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE email = %s", (email,))
            return cur.fetchone()
    finally:
        conn.close()


def get_settings(user_id: int):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM settings WHERE user_id = %s", (user_id,))
            return cur.fetchone()
    finally:
        conn.close()


def update_settings(user_id: int, allow_llm_subcategories: bool):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE settings SET allow_llm_subcategories = %s WHERE user_id = %s",
                (allow_llm_subcategories, user_id),
            )
        conn.commit()
    finally:
        conn.close()


def list_categories(user_id: int):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM categories WHERE user_id = %s ORDER BY parent_id NULLS FIRST, name",
                (user_id,),
            )
            return cur.fetchall()
    finally:
        conn.close()


def get_or_create_category(user_id: int, name: str, parent_id: int = None, is_auto: bool = False) -> int:
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if parent_id is None:
                cur.execute(
                    "SELECT id FROM categories WHERE user_id = %s AND name = %s AND parent_id IS NULL",
                    (user_id, name),
                )
            else:
                cur.execute(
                    "SELECT id FROM categories WHERE user_id = %s AND name = %s AND parent_id = %s",
                    (user_id, name, parent_id),
                )
            row = cur.fetchone()
            if row:
                return row["id"]
            cur.execute(
                "INSERT INTO categories (user_id, name, parent_id, is_auto) VALUES (%s, %s, %s, %s) RETURNING id",
                (user_id, name, parent_id, is_auto),
            )
            category_id = cur.fetchone()["id"]
        conn.commit()
        return category_id
    finally:
        conn.close()


def create_category(user_id: int, name: str, parent_id: int = None) -> int:
    if parent_id is not None:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM categories WHERE id = %s AND user_id = %s", (parent_id, user_id)
                )
                if cur.fetchone() is None:
                    raise ValueError("parent category does not belong to this user")
        finally:
            conn.close()
    return get_or_create_category(user_id, name, parent_id, is_auto=False)


def delete_category(user_id: int, category_id: int):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM categories WHERE id = %s AND user_id = %s", (category_id, user_id)
            )
        conn.commit()
    finally:
        conn.close()


def set_reel_categories(reel_id: int, category_ids: list[int]):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM reel_categories WHERE reel_id = %s", (reel_id,))
            for category_id in category_ids:
                cur.execute(
                    "INSERT INTO reel_categories (reel_id, category_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (reel_id, category_id),
                )
        conn.commit()
    finally:
        conn.close()


def get_reel_categories(reel_id: int):
    return get_reel_categories_bulk([reel_id]).get(reel_id, [])


def get_reel_categories_bulk(reel_ids: list[int]) -> dict[int, list]:
    """One query for many reels, instead of one query per reel."""
    if not reel_ids:
        return {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT reel_categories.reel_id AS reel_id, categories.* FROM categories
                   JOIN reel_categories ON reel_categories.category_id = categories.id
                   WHERE reel_categories.reel_id = ANY(%s)""",
                (reel_ids,),
            )
            rows = cur.fetchall()
        result: dict[int, list] = {reel_id: [] for reel_id in reel_ids}
        for row in rows:
            result[row["reel_id"]].append(row)
        return result
    finally:
        conn.close()


def insert_pending(user_id: int, url: str) -> int:
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO reels (user_id, url, status) VALUES (%s, %s, 'pending') ON CONFLICT (user_id, url) DO NOTHING",
                (user_id, url),
            )
            cur.execute(
                "SELECT id FROM reels WHERE user_id = %s AND url = %s", (user_id, url)
            )
            reel_id = cur.fetchone()["id"]
        conn.commit()
        return reel_id
    finally:
        conn.close()


def get_pending(limit: int = 10):
    """Recover stale claims, then atomically claim up to `limit` jobs.

    Bounding the claim keeps one /inbox request (or one timer tick) from locking a
    whole user base's queue, and the lease timestamp lets a crashed run's rows be
    picked back up instead of sitting in 'processing' forever.
    """
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE reels SET status = 'pending'
                   WHERE status = 'processing'
                     AND claimed_at < now() - make_interval(mins => %s)""",
                (STALE_LEASE_MINUTES,),
            )
            # Claim rows atomically so the API trigger and the timer never process the same reel twice.
            cur.execute(
                """
                UPDATE reels SET status = 'processing', claimed_at = now(), attempts = attempts + 1
                WHERE id IN (
                    SELECT id FROM reels WHERE status = 'pending'
                    ORDER BY id FOR UPDATE SKIP LOCKED LIMIT %s
                )
                RETURNING *
                """,
                (limit,),
            )
            rows = cur.fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()


def mark_done(reel_id: int, raw_caption, hashtags, audio_title, author, tags, summary,
               transcript_text=None, transcript_path=None, thumbnail_url=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE reels SET raw_caption=%s, hashtags=%s, audio_title=%s, author=%s,
                   tags=%s, summary=%s, transcript_text=%s, transcript_path=%s,
                   thumbnail_url=%s, status='done', error=NULL
                   WHERE id=%s""",
                (raw_caption, hashtags, audio_title, author, tags, summary,
                 transcript_text, transcript_path, thumbnail_url, reel_id),
            )
        conn.commit()
    finally:
        conn.close()


def mark_failed(reel_id: int, error: str):
    """Requeue for another attempt while under MAX_ATTEMPTS, else fail it permanently."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE reels SET
                   status = CASE WHEN attempts >= %s THEN 'failed' ELSE 'pending' END,
                   error = %s
                   WHERE id = %s""",
                (MAX_ATTEMPTS, error, reel_id),
            )
        conn.commit()
    finally:
        conn.close()


_STOPWORDS = {
    "a", "about", "an", "and", "any", "are", "as", "at", "be", "did", "do",
    "for", "from", "had", "has", "have", "how", "i", "in", "is", "it", "of",
    "on", "or", "reel", "saved", "that", "the", "to", "was", "were", "what",
    "where", "which", "who", "with",
}


def search_any(user_id: int, query: str, limit: int = 10):
    """Natural-language lookup: OR-matches significant words (for /ask)."""
    words = [w for w in re.findall(r"\w+", query.lower()) if w not in _STOPWORDS]
    if not words:
        return []
    ts_query = " | ".join(words)
    return search(user_id, ts_query, limit)


def search(user_id: int, query: str, limit: int = 10):
    """query is a pre-built tsquery expression (e.g. 'word1 | word2' from search_any)."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT * FROM reels
                   WHERE user_id = %s AND search_vector @@ to_tsquery('english', %s)
                   ORDER BY ts_rank(search_vector, to_tsquery('english', %s)) DESC
                   LIMIT %s""",
                (user_id, query, query, limit),
            )
            return cur.fetchall()
    finally:
        conn.close()


def search_text(user_id: int, query: str, limit: int = 10):
    """query is arbitrary free text typed by a user, e.g. the /search endpoint's ?q=."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT * FROM reels
                   WHERE user_id = %s AND search_vector @@ websearch_to_tsquery('english', %s)
                   ORDER BY ts_rank(search_vector, websearch_to_tsquery('english', %s)) DESC
                   LIMIT %s""",
                (user_id, query, query, limit),
            )
            return cur.fetchall()
    finally:
        conn.close()


def list_all(user_id: int, limit: int = 30, offset: int = 0):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM reels WHERE user_id = %s ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
                (user_id, limit, offset),
            )
            rows = cur.fetchall()
            cur.execute("SELECT count(*) AS total FROM reels WHERE user_id = %s", (user_id,))
            total = cur.fetchone()["total"]
        return rows, total
    finally:
        conn.close()


def list_ready_catalog(user_id: int, limit: int = 200):
    """Compact view of the user's processed reels, newest first, for meaning-based selection."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, summary, tags, left(raw_caption, 160) AS caption FROM reels
                   WHERE user_id = %s AND status = 'done'
                   ORDER BY created_at DESC, id DESC LIMIT %s""",
                (user_id, limit),
            )
            return cur.fetchall()
    finally:
        conn.close()


def get_reels_by_ids(user_id: int, reel_ids: list[int]):
    if not reel_ids:
        return []
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM reels WHERE user_id = %s AND id = ANY(%s) AND status = 'done'",
                (user_id, reel_ids),
            )
            by_id = {r["id"]: r for r in cur.fetchall()}
        return [by_id[i] for i in reel_ids if i in by_id]
    finally:
        conn.close()


def status_counts(user_id: int) -> dict:
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT status, count(*) AS n FROM reels WHERE user_id = %s GROUP BY status", (user_id,))
            return {r["status"]: r["n"] for r in cur.fetchall()}
    finally:
        conn.close()


def create_conversation(user_id: int, title: str) -> int:
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO conversations (user_id, title) VALUES (%s, %s) RETURNING id", (user_id, title[:80])
            )
            conversation_id = cur.fetchone()["id"]
        conn.commit()
        return conversation_id
    finally:
        conn.close()


def get_conversation(user_id: int, conversation_id: int):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM conversations WHERE id = %s AND user_id = %s", (conversation_id, user_id)
            )
            return cur.fetchone()
    finally:
        conn.close()


def list_conversations(user_id: int, limit: int = 30):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, title, created_at FROM conversations WHERE user_id = %s ORDER BY id DESC LIMIT %s",
                (user_id, limit),
            )
            return cur.fetchall()
    finally:
        conn.close()


def list_messages(conversation_id: int):
    """Caller must have checked ownership with get_conversation."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, role, content, sources, created_at FROM messages WHERE conversation_id = %s ORDER BY id",
                (conversation_id,),
            )
            return cur.fetchall()
    finally:
        conn.close()


def add_messages(conversation_id: int, messages: list[tuple[str, str, list]]):
    """Insert (role, content, sources) rows in one transaction so a turn is never half-saved."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for role, content, sources in messages:
                cur.execute(
                    "INSERT INTO messages (conversation_id, role, content, sources) VALUES (%s, %s, %s, %s)",
                    (conversation_id, role, content, psycopg2.extras.Json(sources)),
                )
        conn.commit()
    finally:
        conn.close()
