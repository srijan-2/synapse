import json
import os

import requests

GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")


def _generate(prompt: str) -> str:
    resp = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
        json={"model": MODEL, "messages": [{"role": "user", "content": prompt}]},
        timeout=60,
    )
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
    except json.JSONDecodeError:
        return {"category": category_names[0] if category_names else "uncategorized",
                "subcategories": [], "tags": [], "summary": raw[:200]}
    if result.get("category") not in category_names:
        result["category"] = category_names[0] if category_names else "uncategorized"
    result.setdefault("subcategories", [])
    if not allow_subcategories:
        result["subcategories"] = []
    return result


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

Write like a text message to a friend: plain sentences, no markdown (no **bold**, no headers, no numbered
step lists), 2-4 sentences unless the question genuinely needs a short list of steps.

Context:
{context}

Question: {question}
Answer:"""
    return _generate(prompt).strip()
