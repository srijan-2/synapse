"""Answer-quality eval against the real LLM. Needs GROQ_API_KEY; uses its own database.

    set -a; . ./.env; set +a; python3 evals/run_eval.py
Prints per-question source hits, citations, leakage and the answer for a human read.
"""
import json
import re
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
EVAL_DB = "reels_eval"
os.environ["DATABASE_URL"] = f"postgresql:///{EVAL_DB}"
subprocess.run(["dropdb", "--if-exists", EVAL_DB], check=False)
subprocess.run(["createdb", EVAL_DB], check=True)

import assistant  # noqa: E402
import db  # noqa: E402

db.run_migrations()
data = json.loads((Path(__file__).parent / "eval_set.json").read_text())


def seed(email, reels):
    uid = db.create_user(email, "x")
    ids = {}
    for r in reels:
        rid = db.insert_pending(uid, f"https://www.instagram.com/reel/{r['slug']}/")
        db.mark_done(rid, r["caption"], "", "", "creator", "[]", r["summary"], transcript_text=r["transcript"] or None)
        ids[r["slug"]] = rid
    return uid, ids


owner, ids = seed("owner@eval", data["reels"])
_, other_ids = seed("other@eval", data["other_reels"])
ids.update(other_ids)
slug_of = {v: k for k, v in ids.items()}

failures = 0
_retrieve = assistant.retrieve
last_evidence = []


def recording_retrieve(*args):
    last_evidence[:] = _retrieve(*args)
    return last_evidence


assistant.retrieve = recording_retrieve


def check(label, question, history, expect, forbid=(), must_include=None):
    global failures
    text, sources = assistant.chat_turn(owner, question, history)
    cited = [slug_of[s["id"]] for s in sources]
    missing = [e for e in expect if e not in cited]
    leaked = [f for f in forbid if f in cited] + [c for c in cited if c in other_ids]
    extra = [c for c in cited if c not in expect]
    text_ok = must_include is None or re.search(must_include, text, re.I) is not None
    ok = not missing and not leaked and text_ok and (expect or not cited)
    failures += not ok
    retrieved = [slug_of[r["id"]] for r in last_evidence]
    print(f"\n{'PASS' if ok else 'FAIL'} [{label}] {question}\n  retrieved={retrieved} cited={cited} missing={missing} extra={extra} leaked={leaked} text_ok={text_ok}")
    print("  " + text.replace("\n", "\n  "))
    return text, sources


for item in data["questions"]:
    check(item["kind"], item["q"], [], item["expect"], item.get("forbid", ()), item.get("must_include"))

for f in data["followups"]:
    history = []
    for turn in f["turns"][:-1]:
        text, sources = assistant.chat_turn(owner, turn, history)
        history += [{"role": "user", "content": turn, "sources": []},
                    {"role": "assistant", "content": text, "sources": sources}]
    check("follow-up", f["turns"][-1], history, f["expect_last"], must_include=f.get("must_include"))

total = len(data["questions"]) + len(data["followups"])
print(f"\n{total - failures}/{total} passed")
sys.exit(1 if failures else 0)
