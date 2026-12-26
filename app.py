import json
import os
import re

import requests
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator

import assistant
import db
import ratelimit
from auth import create_token, get_current_user_id, hash_password, verify_password
from categorize import ask
from poller import run_once
from url_validation import InvalidReelUrl, extract_candidate_url, validate_instagram_reel_url

db.run_migrations()
app = FastAPI()
_default_origins = "http://localhost:5173,http://localhost:5174"
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=os.environ.get("CORS_ORIGIN_REGEX", r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+)(:\d+)?$"),
    allow_origins=os.environ.get("CORS_ORIGINS", _default_origins).split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class InboxItem(BaseModel):
    url: str


class SignupItem(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        v = v.strip().lower()
        if len(v) > 254 or not EMAIL_RE.match(v):
            raise ValueError("Enter a valid email address")
        return v

    @field_validator("password")
    @classmethod
    def password_valid(cls, v: str) -> str:
        if not (6 <= len(v) <= 72):
            raise ValueError("Password must be 6-72 characters")
        return v


class CategoryItem(BaseModel):
    name: str
    parent_id: int | None = None

    @field_validator("name")
    @classmethod
    def name_valid(cls, v: str) -> str:
        v = v.strip()
        if not (1 <= len(v) <= 60):
            raise ValueError("Category name must be 1-60 characters")
        return v


class ChatItem(BaseModel):
    message: str
    conversation_id: int | None = None

    @field_validator("message")
    @classmethod
    def message_valid(cls, v: str) -> str:
        v = v.strip()
        if not (1 <= len(v) <= 1000):
            raise ValueError("Message must be 1-1000 characters")
        return v


class SettingsItem(BaseModel):
    allow_llm_subcategories: bool


def _rows_to_dicts(rows) -> list[dict]:
    categories_by_reel = db.get_reel_categories_bulk([r["id"] for r in rows])
    result = []
    for row in rows:
        d = dict(row)
        try:
            d["tags"] = json.loads(d["tags"]) if d["tags"] else []
        except (TypeError, json.JSONDecodeError):
            pass
        d["categories"] = [
            {"id": c["id"], "name": c["name"], "parent_id": c["parent_id"]}
            for c in categories_by_reel.get(row["id"], [])
        ]
        result.append(d)
    return result


@app.post("/auth/signup")
def signup(item: SignupItem, request: Request):
    ratelimit.check("signup", request.client.host if request.client else "unknown", max_requests=5, window_seconds=60)
    if db.get_user_by_email(item.email):
        raise HTTPException(status_code=400, detail="Email already registered")
    user_id = db.create_user(item.email, hash_password(item.password))
    return {"token": create_token(user_id)}


@app.post("/auth/login")
def login(item: SignupItem, request: Request):
    ratelimit.check("login", request.client.host if request.client else "unknown", max_requests=10, window_seconds=60)
    user = db.get_user_by_email(item.email)
    if not user or not user["password_hash"] or not verify_password(item.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"token": create_token(user["id"])}


@app.post("/inbox")
def inbox(item: InboxItem, background_tasks: BackgroundTasks, user_id: int = Depends(get_current_user_id)):
    ratelimit.check("inbox", str(user_id), max_requests=20, window_seconds=60)
    # Android share sheets often send a caption plus the link in one text blob.
    candidate = extract_candidate_url(item.url)
    try:
        url = validate_instagram_reel_url(candidate)
    except InvalidReelUrl as e:
        raise HTTPException(status_code=400, detail=str(e))
    reel_id = db.insert_pending(user_id, url)
    # Bounded batch, not every user's whole queue, so concurrent /inbox calls can't pile up work.
    background_tasks.add_task(run_once, limit=5)
    return {"id": reel_id, "status": "queued"}


@app.get("/reels")
def reels(
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user_id: int = Depends(get_current_user_id),
):
    rows, total = db.list_all(user_id, limit=limit, offset=offset)
    return {"items": _rows_to_dicts(rows), "total": total, "limit": limit, "offset": offset}


@app.get("/search")
def search(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(10, ge=1, le=50),
    user_id: int = Depends(get_current_user_id),
):
    return _rows_to_dicts(db.search_text(user_id, q, limit))


@app.get("/ask")
def ask_endpoint(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(5, ge=1, le=20),
    user_id: int = Depends(get_current_user_id),
):
    matches = _rows_to_dicts(db.search_any(user_id, q, limit))
    if not matches:
        return {"answer": "No saved reels matched that query.", "matches": []}
    try:
        answer = ask(q, matches)
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="The assistant is temporarily unavailable")
    return {"answer": answer, "matches": matches}


@app.post("/chat")
def chat(item: ChatItem, user_id: int = Depends(get_current_user_id)):
    ratelimit.check("chat", str(user_id), max_requests=20, window_seconds=60)
    if item.conversation_id is None:
        history = []
    else:
        if not db.get_conversation(user_id, item.conversation_id):
            raise HTTPException(status_code=404, detail="Conversation not found")
        history = [dict(m) for m in db.list_messages(item.conversation_id)]
    try:
        text, sources = assistant.chat_turn(user_id, item.message, history)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 429:
            raise HTTPException(status_code=503, detail="The AI provider's usage limit is reached. Try again later.")
        raise HTTPException(status_code=502, detail="The assistant is temporarily unavailable")
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="The assistant is temporarily unavailable")
    conversation_id = item.conversation_id or db.create_conversation(user_id, item.message)
    db.add_messages(conversation_id, [("user", item.message, []), ("assistant", text, sources)])
    return {"conversation_id": conversation_id, "answer": text, "sources": sources}


@app.get("/conversations")
def conversations(user_id: int = Depends(get_current_user_id)):
    return [dict(c) for c in db.list_conversations(user_id)]


@app.get("/conversations/{conversation_id}")
def conversation(conversation_id: int, user_id: int = Depends(get_current_user_id)):
    convo = db.get_conversation(user_id, conversation_id)
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {**dict(convo), "messages": [dict(m) for m in db.list_messages(conversation_id)]}


@app.get("/library/status")
def library_status(user_id: int = Depends(get_current_user_id)):
    return db.status_counts(user_id)


@app.get("/categories")
def list_categories(user_id: int = Depends(get_current_user_id)):
    return [dict(c) for c in db.list_categories(user_id)]


@app.post("/categories")
def create_category(item: CategoryItem, user_id: int = Depends(get_current_user_id)):
    try:
        category_id = db.create_category(user_id, item.name, item.parent_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"id": category_id}


@app.delete("/categories/{category_id}")
def delete_category(category_id: int, user_id: int = Depends(get_current_user_id)):
    db.delete_category(user_id, category_id)
    return {"status": "deleted"}


@app.get("/settings")
def get_settings(user_id: int = Depends(get_current_user_id)):
    settings = db.get_settings(user_id)
    if settings is None:
        # A valid token for a user whose settings row is gone (should not happen in
        # normal operation) — distinct from auth.get_current_user_id's 401s above,
        # which cover an actually invalid/expired token.
        raise HTTPException(status_code=404, detail="Settings not found")
    return dict(settings)


@app.put("/settings")
def update_settings(item: SettingsItem, user_id: int = Depends(get_current_user_id)):
    db.update_settings(user_id, item.allow_llm_subcategories)
    return {"status": "updated"}
