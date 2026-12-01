import json
import os
import re

import requests
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import db
from auth import create_token, get_current_user_id, hash_password, verify_password
from categorize import ask

db.run_migrations()
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


class InboxItem(BaseModel):
    url: str


class SignupItem(BaseModel):
    email: str
    password: str


class CategoryItem(BaseModel):
    name: str
    parent_id: int | None = None


class SettingsItem(BaseModel):
    allow_llm_subcategories: bool


def _row_to_dict(row) -> dict:
    d = dict(row)
    try:
        d["tags"] = json.loads(d["tags"]) if d["tags"] else []
    except (TypeError, json.JSONDecodeError):
        pass
    d["categories"] = [
        {"id": c["id"], "name": c["name"], "parent_id": c["parent_id"]}
        for c in db.get_reel_categories(d["id"])
    ]
    return d


@app.post("/auth/signup")
def signup(item: SignupItem):
    if db.get_user_by_email(item.email):
        raise HTTPException(status_code=400, detail="Email already registered")
    user_id = db.create_user(item.email, hash_password(item.password))
    return {"token": create_token(user_id)}


@app.post("/auth/login")
def login(item: SignupItem):
    user = db.get_user_by_email(item.email)
    if not user or not user["password_hash"] or not verify_password(item.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"token": create_token(user["id"])}


@app.post("/inbox")
def inbox(item: InboxItem, user_id: int = Depends(get_current_user_id)):
    # Android share sheets often send a caption plus the link in one text blob.
    match = re.search(r"https?://\S+", item.url)
    url = match.group(0) if match else item.url
    reel_id = db.insert_pending(user_id, url)
    return {"id": reel_id, "status": "queued"}


@app.get("/reels")
def reels(user_id: int = Depends(get_current_user_id)):
    return [_row_to_dict(r) for r in db.list_all(user_id)]


@app.get("/search")
def search(q: str, limit: int = 10, user_id: int = Depends(get_current_user_id)):
    return [_row_to_dict(r) for r in db.search_text(user_id, q, limit)]


@app.get("/ask")
def ask_endpoint(q: str, limit: int = 5, user_id: int = Depends(get_current_user_id)):
    matches = [_row_to_dict(r) for r in db.search_any(user_id, q, limit)]
    if not matches:
        return {"answer": "No saved reels matched that query.", "matches": []}
    try:
        answer = ask(q, matches)
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="The assistant is temporarily unavailable")
    return {"answer": answer, "matches": matches}


@app.get("/categories")
def list_categories(user_id: int = Depends(get_current_user_id)):
    return [dict(c) for c in db.list_categories(user_id)]


@app.post("/categories")
def create_category(item: CategoryItem, user_id: int = Depends(get_current_user_id)):
    category_id = db.create_category(user_id, item.name, item.parent_id)
    return {"id": category_id}


@app.delete("/categories/{category_id}")
def delete_category(category_id: int, user_id: int = Depends(get_current_user_id)):
    db.delete_category(user_id, category_id)
    return {"status": "deleted"}


@app.get("/settings")
def get_settings(user_id: int = Depends(get_current_user_id)):
    settings = db.get_settings(user_id)
    if settings is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return dict(settings)


@app.put("/settings")
def update_settings(item: SettingsItem, user_id: int = Depends(get_current_user_id)):
    db.update_settings(user_id, item.allow_llm_subcategories)
    return {"status": "updated"}
