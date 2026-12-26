"""Chat turn: retrieve evidence from the user's own reels, then answer with citations.

Retrieval is hybrid without an embedding index: lexical full-text matches (exact names,
phrases) plus an LLM relevance pass over a compact catalog of every ready reel (meaning).
shortcut: the catalog pass sends up to CATALOG_LIMIT one-line reel cards per question;
move to pgvector/segment embeddings once a library outgrows that or the eval shows misses.
"""
import json
import re

import requests

import db
from categorize import _generate

CATALOG_LIMIT = 200
MAX_EVIDENCE = 5
HISTORY_TURNS = 8
CAPTION_CHARS = 600
TRANSCRIPT_CHARS = 1500

_CITE_RE = re.compile(r"\[R(\d+)\]")


def _tags(raw) -> str:
    try:
        return ", ".join(json.loads(raw or "[]"))
    except (TypeError, json.JSONDecodeError):
        return raw or ""


def pick_relevant(question: str, catalog: list[dict]) -> list[int]:
    if not catalog:
        return []
    cards = "\n".join(
        f"R{r['id']}: {r['summary'] or ''} | tags: {_tags(r['tags'])} | caption: {(r['caption'] or '').replace(chr(10), ' ')}"
        for r in catalog
    )
    prompt = f"""Below is a list of Instagram reels a person saved, one per line, then their question.
Pick the reels whose content would actually help answer the question, judging by meaning, not shared words.
Reply with ONLY the matching ids, most relevant first, comma separated (e.g. R12, R4), at most {MAX_EVIDENCE}.
If none would help, reply with exactly: none

Reels:
{cards}

Question: {question}
Relevant reels:"""
    allowed = {r["id"] for r in catalog}
    picked = []
    for match in re.findall(r"R?(\d+)", _generate(prompt)):
        reel_id = int(match)
        # Only ids from this user's catalog: the model can't widen the user's scope.
        if reel_id in allowed and reel_id not in picked:
            picked.append(reel_id)
    return picked[:MAX_EVIDENCE]


def retrieve(user_id: int, question: str, carry_ids: list[int] = ()) -> list[dict]:
    picked = pick_relevant(question, db.list_ready_catalog(user_id, CATALOG_LIMIT))
    lexical = [r["id"] for r in db.search_any(user_id, question, MAX_EVIDENCE) if r["status"] == "done"]
    ids = list(dict.fromkeys(picked + list(carry_ids) + lexical))[:MAX_EVIDENCE]
    return db.get_reels_by_ids(user_id, ids)


def _evidence_block(reel: dict) -> str:
    transcript = (reel.get("transcript_text") or "").strip()
    return (
        f"[R{reel['id']}] {reel['url']} (by {reel.get('author') or 'unknown'})\n"
        f"Summary: {reel.get('summary') or ''}\n"
        f"Caption: {(reel.get('raw_caption') or '')[:CAPTION_CHARS]}\n"
        # Say so explicitly, so the model never implies it heard what was said.
        f"Spoken transcript: {transcript[:TRANSCRIPT_CHARS] if transcript else '(not available: only the caption was captured)'}"
    )


def answer(question: str, history: list[dict], evidence: list[dict]) -> str:
    convo = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history[-HISTORY_TURNS:])
    sources = "\n\n".join(_evidence_block(r) for r in evidence) or "(no saved reel matched)"
    prompt = f"""You are Synapse, a personal assistant for someone who saves Instagram reels they want to use later.
Answer their latest message directly and practically, like a knowledgeable friend, tailored to what they asked.

Rules:
- Saved reels below are your evidence. Every sentence or bullet that uses a reel must end with its tag in
  square brackets, e.g. [R12]. Uncited reel content is a mistake. Ignore reels irrelevant to the question.
- You may add general knowledge when it helps, but mark it plainly (e.g. "Generally, ..."), never cite a reel for it.
- If no saved reel covers the question, say that first in one sentence, then still help where you can.
- If reels disagree, say where they agree and where they differ.
- Ask one short follow-up question only if a missing fact would materially change the advice.
- Markdown: a direct opening sentence, then short lists for steps or options. No headings, no tables.

Saved reels:
{sources}

Conversation so far:
{convo or '(new conversation)'}

USER: {question}
ASSISTANT:"""
    return _generate(prompt).strip()


def normalize_citations(text: str, evidence_ids: set[int]) -> str:
    """Models also write 【R12】 or a bare R12; turn those into [R12] for evidence ids only."""
    def fix(m):
        reel_id = int(m.group(1) or m.group(2))
        return f"[R{reel_id}]" if reel_id in evidence_ids else m.group(0)
    return re.sub(r"【\s*R(\d+)\s*】|(?<![\[\w])R(\d+)\b(?!\])", fix, text)


def cited_sources(text: str, evidence: list[dict]) -> list[dict]:
    """Sources are only reels the answer actually cites, so the UI never implies unused support."""
    by_id = {r["id"]: r for r in evidence}
    cited = dict.fromkeys(int(i) for i in _CITE_RE.findall(text) if int(i) in by_id)
    return [
        {"id": i, "url": by_id[i]["url"], "summary": by_id[i].get("summary") or "",
         "thumbnail_url": by_id[i].get("thumbnail_url")}
        for i in cited
    ]


def add_citations(draft: str, evidence: list[dict]) -> str | None:
    """One repair pass for a draft that used reels without tagging them. None = keep the draft."""
    sources = "\n\n".join(_evidence_block(r) for r in evidence)
    prompt = f"""Below are saved reels and a draft answer that forgot to cite them.
Return the draft with the same wording, adding the reel's tag (e.g. [R12]) at the end of each sentence or
bullet whose information came from that reel. Do not add, remove or reword anything else.
If no sentence uses information from any reel, reply with exactly: NONE

Saved reels:
{sources}

Draft:
{draft}

Draft with citations:"""
    try:
        revised = _generate(prompt).strip()
    except requests.RequestException:
        return None  # The repair is optional; a provider error must not lose the answer.
    return None if revised == "NONE" else revised


def chat_turn(user_id: int, question: str, history: list[dict]) -> tuple[str, list[dict]]:
    # Follow-ups like "what about the second one?" need the previous question to retrieve well.
    last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    # ...and the reels the previous answer cited stay in play for "tell me more".
    last_sources = next((m.get("sources") or [] for m in reversed(history) if m["role"] == "assistant"), [])
    evidence = retrieve(user_id, f"{last_user}\n{question}".strip(), [s["id"] for s in last_sources])
    ids = {r["id"] for r in evidence}
    text = normalize_citations(answer(question, history, evidence), ids)
    sources = cited_sources(text, evidence)
    if evidence and not sources:
        # The model sometimes uses a reel without tagging it; retry once to recover the citation.
        revised = add_citations(text, evidence)
        revised_sources = cited_sources(normalize_citations(revised, ids), evidence) if revised else []
        if revised_sources:
            text, sources = normalize_citations(revised, ids), revised_sources
    return text, sources
