from fastapi.testclient import TestClient

import app as app_module

client = TestClient(app_module.app)


def _signup(email="person@example.com", password="hunter22"):
    resp = client.post("/auth/signup", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def test_signup_rejects_invalid_email():
    resp = client.post("/auth/signup", json={"email": "not-an-email", "password": "hunter22"})
    assert resp.status_code == 422


def test_signup_rejects_short_password():
    resp = client.post("/auth/signup", json={"email": "a@example.com", "password": "ab"})
    assert resp.status_code == 422


def test_signup_then_login_roundtrip():
    _signup("roundtrip@example.com", "hunter22")
    resp = client.post("/auth/login", json={"email": "roundtrip@example.com", "password": "hunter22"})
    assert resp.status_code == 200
    assert "token" in resp.json()


def test_inbox_rejects_non_instagram_url():
    token = _signup("inboxer@example.com", "hunter22")
    resp = client.post(
        "/inbox", json={"url": "https://evil.example.com/reel/x/"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400


def test_inbox_accepts_instagram_reel_url():
    token = _signup("inboxer2@example.com", "hunter22")
    resp = client.post(
        "/inbox", json={"url": "share this! https://www.instagram.com/reel/abc123/ nice"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "queued"


def test_reels_endpoint_is_paginated():
    token = _signup("pager@example.com", "hunter22")
    headers = {"Authorization": f"Bearer {token}"}
    for i in range(3):
        client.post(
            "/inbox", json={"url": f"https://www.instagram.com/reel/page{i}/"}, headers=headers
        )
    resp = client.get("/reels?limit=2&offset=0", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["items"]) == 2
    assert data["total"] == 3


def test_reels_limit_is_bounded():
    token = _signup("bounder@example.com", "hunter22")
    resp = client.get("/reels?limit=1000", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 422


def test_search_rejects_overlong_query():
    token = _signup("searcher@example.com", "hunter22")
    resp = client.get(f"/search?q={'a' * 300}", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 422


def test_settings_requires_auth():
    resp = client.get("/settings")
    assert resp.status_code in (401, 403)  # no bearer header at all


def test_settings_rejects_garbage_token():
    resp = client.get("/settings", headers={"Authorization": "Bearer not-a-real-token"})
    assert resp.status_code == 401


def test_category_rejects_parent_from_another_user():
    token_a = _signup("tenant-a@example.com", "hunter22")
    token_b = _signup("tenant-b@example.com", "hunter22")
    other_cats = client.get("/categories", headers={"Authorization": f"Bearer {token_b}"}).json()
    other_parent_id = other_cats[0]["id"]

    resp = client.post(
        "/categories", json={"name": "Sneaky", "parent_id": other_parent_id},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp.status_code == 400
