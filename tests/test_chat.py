import json

import pytest
from fastapi.testclient import TestClient

import app as app_module
import assistant
import db

client = TestClient(app_module.app)


def _signup(email):
    resp = client.post("/auth/signup", json={"email": email, "password": "hunter22"})
    return resp.json()["token"], db.get_user_by_email(email)["id"]


def _ready_reel(user_id, slug, summary, transcript=None):
    reel_id = db.insert_pending(user_id, f"https://www.instagram.com/reel/{slug}/")
    db.mark_done(reel_id, f"caption {slug}", "", "", "creator", json.dumps([]), summary,
                 transcript_text=transcript)
    return reel_id


@pytest.fixture
def fake_llm(monkeypatch):
    """Records prompts; the picker returns `pick`, the answer cites `cite`."""
    state = {"prompts": [], "pick": "none", "cite": "", "repair": "NONE"}

    def fake(prompt):
        state["prompts"].append(prompt)
        if prompt.rstrip().endswith("Relevant reels:"):
            return state["pick"]
        if prompt.rstrip().endswith("Draft with citations:"):
            return state["repair"]
        return f"Here you go {state['cite']}"

    monkeypatch.setattr(assistant, "_generate", fake)
    return state


def test_chat_persists_turns_and_returns_only_cited_sources(fake_llm):
    token, uid = _signup("owner@example.com")
    pasta = _ready_reel(uid, "pasta", "Creamy lemon pasta recipe", "boil pasta, add lemon")
    run = _ready_reel(uid, "run", "Short morning running plan")
    h = {"Authorization": f"Bearer {token}"}

    fake_llm.update(pick=f"R{pasta}, R{run}", cite=f"[R{pasta}]")
    resp = client.post("/chat", json={"message": "that lemony noodle dish?"}, headers=h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [s["id"] for s in body["sources"]] == [pasta]  # R{run} was retrieved but not cited

    # Follow-up: history reaches the prompt and the previously cited reel stays in evidence.
    fake_llm.update(pick="none", cite=f"[R{pasta}]")
    resp = client.post("/chat", json={"message": "how long do I boil it?", "conversation_id": body["conversation_id"]}, headers=h)
    assert resp.status_code == 200
    assert "that lemony noodle dish?" in fake_llm["prompts"][-1]
    assert f"[R{pasta}]" in fake_llm["prompts"][-1]
    assert resp.json()["sources"][0]["id"] == pasta

    convo = client.get(f"/conversations/{body['conversation_id']}", headers=h).json()
    assert [m["role"] for m in convo["messages"]] == ["user", "assistant", "user", "assistant"]
    assert len(client.get("/conversations", headers=h).json()) == 1


def test_chat_never_leaks_other_users_reels_or_conversations(fake_llm):
    token_a, uid_a = _signup("a@example.com")
    token_b, uid_b = _signup("b@example.com")
    secret = _ready_reel(uid_b, "secret", "Private secret recipe", "secret words")
    mine = _ready_reel(uid_a, "mine", "My own reel")

    # Model tries to pick and cite B's reel; it must not reach A's evidence or sources.
    fake_llm.update(pick=f"R{secret}, R{mine}", cite=f"[R{secret}]")
    resp = client.post("/chat", json={"message": "secret recipe"}, headers={"Authorization": f"Bearer {token_a}"})
    assert resp.status_code == 200
    assert resp.json()["sources"] == []
    assert all("Private secret recipe" not in p and "secret words" not in p for p in fake_llm["prompts"])

    hb = {"Authorization": f"Bearer {token_b}"}
    convo_id = resp.json()["conversation_id"]
    assert client.get(f"/conversations/{convo_id}", headers=hb).status_code == 404
    assert client.post("/chat", json={"message": "hi", "conversation_id": convo_id}, headers=hb).status_code == 404


def test_chat_with_empty_library_still_answers(fake_llm):
    token, _ = _signup("empty@example.com")
    resp = client.post("/chat", json={"message": "what should I cook?"}, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["sources"] == []
    assert "(no saved reel matched)" in fake_llm["prompts"][-1]


def test_missing_transcript_is_stated_not_implied(fake_llm):
    token, uid = _signup("caption@example.com")
    reel = _ready_reel(uid, "capt", "Caption-only diagram tool")
    fake_llm.update(pick=f"R{reel}")
    client.post("/chat", json={"message": "diagram tool"}, headers={"Authorization": f"Bearer {token}"})
    assert any("not available: only the caption was captured" in p for p in fake_llm["prompts"])


def test_library_status_counts(fake_llm):
    token, uid = _signup("status@example.com")
    _ready_reel(uid, "s1", "one")
    db.insert_pending(uid, "https://www.instagram.com/reel/s2/")
    assert client.get("/library/status", headers={"Authorization": f"Bearer {token}"}).json() == {"done": 1, "pending": 1}


def test_normalize_citations_only_touches_evidence_ids():
    text = "R6 says x. [R7] 【R5】 R99 R2D2 [R6]"
    assert assistant.normalize_citations(text, {5, 6, 7}) == "[R6] says x. [R7] [R5] R99 R2D2 [R6]"


def test_provider_rate_limit_is_reported_and_nothing_saved(monkeypatch):
    import requests

    def limited(prompt):
        resp = requests.Response()
        resp.status_code = 429
        raise requests.HTTPError(response=resp)

    monkeypatch.setattr(assistant, "_generate", limited)
    token, _ = _signup("limited@example.com")
    h = {"Authorization": f"Bearer {token}"}
    resp = client.post("/chat", json={"message": "hi"}, headers=h)
    assert resp.status_code == 503
    assert client.get("/conversations", headers=h).json() == []


def test_uncited_answer_is_repaired_once(fake_llm):
    token, uid = _signup("repair@example.com")
    reel = _ready_reel(uid, "rep", "Excalidraw diagram tool")
    fake_llm.update(pick=f"R{reel}", cite="", repair=f"It is Excalidraw. R{reel}")
    body = client.post("/chat", json={"message": "diagram tool?"}, headers={"Authorization": f"Bearer {token}"}).json()
    assert [s["id"] for s in body["sources"]] == [reel]
    assert body["answer"] == f"It is Excalidraw. [R{reel}]"
    assert sum(p.rstrip().endswith("Draft with citations:") for p in fake_llm["prompts"]) == 1


def test_repair_that_finds_no_reel_keeps_original(fake_llm):
    token, uid = _signup("norepair@example.com")
    reel = _ready_reel(uid, "guitar", "Figma UI learning")
    fake_llm.update(pick=f"R{reel}", cite="", repair="NONE")
    body = client.post("/chat", json={"message": "guitar tips?"}, headers={"Authorization": f"Bearer {token}"}).json()
    assert body["answer"] == "Here you go" and body["sources"] == []


def test_no_repair_without_evidence_or_when_already_cited(fake_llm):
    token, uid = _signup("norun@example.com")
    h = {"Authorization": f"Bearer {token}"}
    client.post("/chat", json={"message": "anything"}, headers=h)  # empty library
    reel = _ready_reel(uid, "c", "cited reel")
    fake_llm.update(pick=f"R{reel}", cite=f"[R{reel}]")
    client.post("/chat", json={"message": "cited?"}, headers=h)
    assert not any(p.rstrip().endswith("Draft with citations:") for p in fake_llm["prompts"])


def test_repair_provider_error_keeps_original(fake_llm, monkeypatch):
    import requests
    token, uid = _signup("repairfail@example.com")
    reel = _ready_reel(uid, "f", "some reel")
    fake_llm.update(pick=f"R{reel}", cite="")
    inner = assistant._generate

    def flaky(prompt):
        if prompt.rstrip().endswith("Draft with citations:"):
            raise requests.ConnectionError()
        return inner(prompt)

    monkeypatch.setattr(assistant, "_generate", flaky)
    resp = client.post("/chat", json={"message": "q"}, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200 and resp.json()["answer"] == "Here you go"
