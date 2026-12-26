import psycopg2
import pytest

import db


@pytest.fixture
def other_user_id():
    return db.create_user("other@example.com", "not-a-real-hash")


def test_create_category_rejects_parent_from_another_user(user_id, other_user_id):
    other_parent = db.get_or_create_category(other_user_id, "Other's Category")
    with pytest.raises(ValueError):
        db.create_category(user_id, "My Subcategory", parent_id=other_parent)


def test_db_trigger_rejects_cross_user_parent_even_bypassing_the_app_check(user_id, other_user_id):
    other_parent = db.get_or_create_category(other_user_id, "Other's Category")
    conn = db.get_conn()
    try:
        with conn.cursor() as cur, pytest.raises(psycopg2.errors.RaiseException):
            cur.execute(
                "INSERT INTO categories (user_id, name, parent_id) VALUES (%s, %s, %s)",
                (user_id, "Sneaky", other_parent),
            )
        conn.rollback()
    finally:
        conn.close()


def test_db_trigger_rejects_cross_user_reel_category_link(user_id, other_user_id):
    reel_id = db.insert_pending(user_id, "https://instagram.com/reel/r1/")
    other_category_id = db.get_or_create_category(other_user_id, "Other's Category")
    conn = db.get_conn()
    try:
        with conn.cursor() as cur, pytest.raises(psycopg2.errors.RaiseException):
            cur.execute(
                "INSERT INTO reel_categories (reel_id, category_id) VALUES (%s, %s)",
                (reel_id, other_category_id),
            )
        conn.rollback()
    finally:
        conn.close()


def test_top_level_category_name_unique_per_user(user_id):
    first_id = db.get_or_create_category(user_id, "Cooking & Food")
    second_id = db.get_or_create_category(user_id, "Cooking & Food")
    assert first_id == second_id, "get_or_create must not create a duplicate top-level category"


def test_duplicate_top_level_insert_is_rejected_by_the_db(user_id):
    """Simulates the losing side of a get_or_create_category race: both callers miss the
    SELECT (row doesn't exist yet) and both try to INSERT. The first commits; the second's
    INSERT must be rejected by the partial unique index instead of creating a duplicate."""
    conn1 = db.get_conn()
    try:
        with conn1.cursor() as cur1:
            cur1.execute(
                "INSERT INTO categories (user_id, name) VALUES (%s, %s) RETURNING id",
                (user_id, "Race Category"),
            )
        conn1.commit()
    finally:
        conn1.close()

    conn2 = db.get_conn()
    try:
        with conn2.cursor() as cur2, pytest.raises(psycopg2.errors.UniqueViolation):
            cur2.execute(
                "INSERT INTO categories (user_id, name) VALUES (%s, %s) RETURNING id",
                (user_id, "Race Category"),
            )
        conn2.rollback()
    finally:
        conn2.close()
