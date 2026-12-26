import json
import os
import time

import requests

GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")


def _generate(prompt: str) -> str:
    for attempt in range(3):
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            json={"model": MODEL, "messages": [{"role": "user", "content": prompt}]},
            timeout=60,
        )
        # A chat turn makes two calls; a short per-minute rate limit shouldn't fail the turn.
        if resp.status_code != 429 or attempt == 2:
            break
        try:
            wait = float(resp.headers.get("retry-after", 2))
        except ValueError:
            wait = 2.0
        time.sleep(min(wait, 10))
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def categorize(caption: str, hashtags: str, audio_title: str, transcript: str,
                category_names: list[str], allow_subcategories: bool = False) -> dict:
    subcat_instruction = (
        'Also propose 1-3 short, specific subcategories for this reel under your chosen category '
        '(new ones are fine if none fit), as a "subcategories" list of strings.'
        if allow_subcategories else
        'Omit subcategories: always return an empty "subcategories" list.'
    )
    prompt = f"""You categorize saved Instagram reels. Given the caption, hashtags, audio title and
spoken transcript below, pick the single best-fitting category from this exact list (respond with
one of these strings verbatim): {category_names}

{subcat_instruction}

Respond with ONLY valid JSON (no markdown fences) in this exact shape:
{{"category": "<one of the listed categories>", "subcategories": ["<subcat1>"], "tags": ["<tag1>", "<tag2>"], "summary": "<one sentence summary of what the reel is about>"}}

Caption: {caption}
Hashtags: {hashtags}
Audio title: {audio_title}
Transcript: {transcript}
"""
    raw = _generate(prompt).strip()
    try:
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("not a JSON object")
    except (json.JSONDecodeError, ValueError):
        # Malformed output: never surface the LLM's raw text as if it were a real summary.
        return {"category": category_names[0] if category_names else "uncategorized",
                "subcategories": [], "tags": [], "summary": ""}
    return _validate_result(result, category_names, allow_subcategories)


def _bounded_strings(value, max_items: int, max_len: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [v[:max_len] for v in value if isinstance(v, str) and v.strip()][:max_items]


def _validate_result(result: dict, category_names: list[str], allow_subcategories: bool) -> dict:
    category = result.get("category")
    if not isinstance(category, str) or category not in category_names:
        category = category_names[0] if category_names else "uncategorized"

    subcategories = _bounded_strings(result.get("subcategories"), max_items=5, max_len=60) \
        if allow_subcategories else []
    tags = _bounded_strings(result.get("tags"), max_items=10, max_len=40)

    summary = result.get("summary")
    summary = summary[:500] if isinstance(summary, str) else ""

    return {"category": category, "subcategories": subcategories, "tags": tags, "summary": summary}


def github_search(name: str, limit: int = 3) -> list[dict]:
    try:
        resp = requests.get(
            "https://api.github.com/search/repositories",
            params={"q": name, "per_page": limit},
            headers={"Accept": "application/vnd.github+json"},
            timeout=10,
        )
        resp.raise_for_status()
        return [
            {"name": item["full_name"], "url": item["html_url"], "description": item["description"]}
            for item in resp.json().get("items", [])
        ]
    except requests.RequestException:
        return []


def ask(question: str, reels: list[dict]) -> str:
    context = "\n\n".join(
        f"- URL: {r['url']}\n  Categories: {r.get('categories')}\n  Summary: {r['summary']}\n  "
        f"Tags: {r['tags']}\n  Caption: {r['raw_caption']}\n  Transcript: {r.get('transcript_text') or ''}"
        for r in reels
    )

    name_prompt = f"""Below are captions of saved Instagram reels and a question about them.
If the question needs a GitHub repo/tool link that is NOT already a github.com URL in the captions,
reply with ONLY the repo or tool name to search GitHub for. Otherwise reply with exactly: none

Context:
{context}

Question: {question}
Repo name:"""
    candidate = _generate(name_prompt).strip().strip('"')
    if candidate and candidate.lower() != "none":
        results = github_search(candidate)
        if results:
            context += "\n\nGitHub search results for '{}':\n".format(candidate) + "\n".join(
                f"- {r['name']}: {r['url']} — {r['description']}" for r in results
            )

    prompt = f"""You answer questions about the user's saved Instagram reels using only the context below.
Extract and state the actual details asked for (links, names, steps) directly in your answer — do not just
tell the user to open the reel. If GitHub search results are included, use the best-matching one as the link.
If nothing matches, say so plainly. Mention which reel URL(s) you're referencing.

Format the answer in Markdown like a polished chat assistant reply:
- Open with a one or two sentence direct answer.
- Use a numbered list for steps and bullets for several items; skip lists when one sentence is enough.
- **Bold** key names, put commands/code in `backticks`, and write links as [readable name](url).
- No headings, no tables, no filler. Keep it short.

Context:
{context}

Question: {question}
Answer:"""
    return _generate(prompt).strip()
