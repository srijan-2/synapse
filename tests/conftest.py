import os
import subprocess

TEST_DB = "reels_test"

os.environ["JWT_SECRET"] = "test-secret"
os.environ["DATABASE_URL"] = f"postgresql:///{TEST_DB}"
os.environ.setdefault("GROQ_API_KEY", "test-key")

import pytest  # noqa: E402

subprocess.run(["dropdb", "--if-exists", TEST_DB], check=False)
subprocess.run(["createdb", TEST_DB], check=True)

import db  # noqa: E402
import ratelimit  # noqa: E402

db.run_migrations()


@pytest.fixture(autouse=True)
def clean_tables():
    conn = db.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE reels, reel_categories, categories, settings, users RESTART IDENTITY CASCADE")
        conn.commit()
    finally:
        conn.close()
    ratelimit._hits.clear()
    yield


@pytest.fixture
def user_id():
    return db.create_user("person@example.com", "not-a-real-hash")
