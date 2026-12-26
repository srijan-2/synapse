from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import db


def _insert_reels(user_id, n):
    return [db.insert_pending(user_id, f"https://instagram.com/reel/r{i}/") for i in range(n)]


def test_get_pending_claims_at_most_the_limit(user_id):
    _insert_reels(user_id, 5)
    claimed = db.get_pending(limit=2)
    assert len(claimed) == 2
    assert all(r["status"] == "processing" for r in claimed)

    remaining = db.list_all(user_id, limit=100)[0]
    pending_left = [r for r in remaining if r["status"] == "pending"]
    assert len(pending_left) == 3


def test_concurrent_claims_never_overlap(user_id):
    reel_ids = set(_insert_reels(user_id, 20))

    def claim():
        return [r["id"] for r in db.get_pending(limit=5)]

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: claim(), range(4)))

    all_claimed = [rid for batch in results for rid in batch]
    assert len(all_claimed) == len(set(all_claimed)), "the same reel was claimed twice"
    assert set(all_claimed) <= reel_ids


def test_stale_processing_row_is_reclaimed(user_id):
    [reel_id] = _insert_reels(user_id, 1)
    conn = db.get_conn()
    try:
        with conn.cursor() as cur:
            stale_time = datetime.now(timezone.utc) - timedelta(minutes=db.STALE_LEASE_MINUTES + 1)
            cur.execute(
                "UPDATE reels SET status = 'processing', claimed_at = %s WHERE id = %s",
                (stale_time, reel_id),
            )
        conn.commit()
    finally:
        conn.close()

    claimed = db.get_pending(limit=10)
    assert reel_id in [r["id"] for r in claimed]


def test_recent_processing_row_is_not_reclaimed(user_id):
    [reel_id] = _insert_reels(user_id, 1)
    conn = db.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE reels SET status = 'processing', claimed_at = now() WHERE id = %s", (reel_id,)
            )
        conn.commit()
    finally:
        conn.close()

    claimed = db.get_pending(limit=10)
    assert reel_id not in [r["id"] for r in claimed]


def test_failed_job_retries_up_to_the_limit_then_fails_permanently(user_id):
    [reel_id] = _insert_reels(user_id, 1)

    for attempt in range(1, db.MAX_ATTEMPTS):
        claimed = db.get_pending(limit=10)
        assert claimed and claimed[0]["id"] == reel_id
        assert claimed[0]["attempts"] == attempt
        db.mark_failed(reel_id, f"boom {attempt}")
        row = db.list_all(user_id, limit=10)[0][0]
        assert row["status"] == "pending", f"should still retry after attempt {attempt}"

    claimed = db.get_pending(limit=10)
    assert claimed[0]["attempts"] == db.MAX_ATTEMPTS
    db.mark_failed(reel_id, "final failure")
    row = db.list_all(user_id, limit=10)[0][0]
    assert row["status"] == "failed"
