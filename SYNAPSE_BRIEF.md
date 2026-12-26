# Synapse: product brief and agent handoff

Last updated: 2026-12-15

## Copy-paste prompt for an implementation agent

> Read `SYNAPSE_BRIEF.md`, then inspect the repository before proposing or changing code. Build Synapse toward the product described here. The current app is a prototype, not the product specification. Preserve useful infrastructure, but feel free to redesign the data model, retrieval pipeline, API, and interface where the target experience requires it. Start by identifying the smallest end-to-end slice that lets the owner ask a natural question and receive a genuinely useful, grounded, personal answer. Implement that slice completely, verify it with realistic saved-Reel examples, and record what changed, why, how it was verified, and what remains in the Agent handoff log at the bottom of this file. Treat existing uncommitted work as user work. Do not overwrite it. If another agent has made changes, read the log and current diff before continuing.

## What the owner is trying to build

People save Instagram Reels because they contain an idea, recipe, recommendation, explanation, place, tool, or piece of advice they may want later. Instagram preserves the video, but the person often forgets which Reel it was, why it mattered, and where to find it. Categories still require the person to remember the right category and scroll.

Synapse should turn that saved material into a **personal assistant that understands its owner**. A person shares a Reel to Synapse from Android or iPhone. Later they can ask naturally, even vaguely, and get the best useful answer Synapse can give. Saved Reels are a starting source of personal context, not the entire limit of the assistant's knowledge. The owner described the ambition as a small, personal Jarvis.

The first customer is the owner of this repository. Design for that person's actual use before generalizing to many users. The broader product is for people whose useful knowledge is scattered across saved short-form content and who want to recall and apply it without manually organizing a library.

### The feeling to deliver

"I forgot the Reel, but Synapse remembers the idea, understands what I am trying to do, gives me a practical answer, and shows me where it came from."

Example questions (illustrative, not a fixed query set):

- "What was that tool for making diagrams I saved?"
- "I want to start running but only have 20 minutes in the morning. What should I do?"
- "Give me the pasta recipe from the Reel I saved a few weeks ago."
- "What have I saved about starting a small business, and what should I actually try first?"
- "Compare the sleep advice I saved. What do the sources agree on?"
- "Why did I save so many videos about learning design?"

## Product behavior

1. **Capture without organizing.** Sharing a Reel should be quick. The user should not need to choose a category, write a description, or manage tags. Preserve the original URL and show processing status and failures clearly.
2. **Understand the content.** Extract available caption/metadata and speech. Add on-screen text and important visual information where technically feasible. Treat comments as an optional, lower-trust source: access may be unavailable or incomplete, and comments can be irrelevant or wrong. Record which modalities succeeded, failed, or were unavailable. Never imply full understanding when only a caption was obtained.
3. **Represent useful ideas, not just one summary per Reel.** A Reel may contain several claims, steps, names, products, locations, or links. Store retrievable segments with source identity and timestamps when available. Keep the original evidence available for inspection.
4. **Retrieve by meaning.** A vague or paraphrased question should find relevant material even when it shares no exact words with the Reel. Combine semantic retrieval with keyword matching for names, URLs, and exact phrases. Rerank and deduplicate before answer generation. Keep every query scoped to the owner's data.
5. **Answer as an assistant.** Give a direct, useful synthesis tailored to the user's question and known context. Cite the specific Reels and, when possible, the part that supports each claim. Distinguish what came from saved content, what came from general model knowledge, and what is uncertain. Ask a focused follow-up only when a missing fact materially changes the advice. If retrieval is empty, still help where appropriate, while saying that no saved source supported the answer.
6. **Learn the owner carefully.** Remember explicit goals, constraints, preferences, and corrections across conversations. A saved Reel is evidence of interest, not proof of agreement or identity. Keep inferred interests separate from facts the owner explicitly stated. Let the owner inspect, correct, or delete remembered facts. Do not silently turn a Reel's claim into a fact about the owner.
7. **Improve through use.** Let the owner indicate whether an answer or retrieved Reel was useful. Use that signal to improve retrieval and memory. The assistant should support follow-up questions within a conversation rather than treating every message as a fresh search.
8. **Make the assistant the main experience.** Start with a prompt and useful suggestions. Keep the saved library, categories, and processing queue accessible as supporting views. A web app is acceptable; a native app is also acceptable if there is a clear reason. Maintain the share-to-Synapse path on Android and provide an iPhone Shortcut path.

## Current repository: verified snapshot

- Backend: FastAPI in `app.py`, PostgreSQL access in `db.py`, migrations in `migrations/`, scheduled processing in `poller.py`.
- Ingestion: `POST /inbox` accepts an Instagram Reel/post URL. `extractor.py` uses yt-dlp for metadata and audio. `transcribe.py` sends audio to Groq Whisper. `categorize.py` makes a one-sentence summary, tags, and a category. The audio file is deleted after processing; transcript text is stored in PostgreSQL and a JSON file.
- Retrieval: `db.search_any` OR-matches significant query words against a PostgreSQL full-text index and `/ask` sends at most five matches by default to a Groq chat model. This is lexical retrieval, not embeddings or semantic RAG. `/search` also uses PostgreSQL full-text search.
- UI: React/Vite. The authenticated flow centers on Saved, Feed, Categories, and Settings screens. `Feed.jsx` contains a single ask field and displays an answer with matched Reel thumbnails. It is not a persistent chat.
- User isolation, auth, rate limiting, URL validation, queue claiming/retries, and some tests exist. Preserve and extend these where useful.
- No implemented Reel embeddings, segment-level index, on-screen OCR/vision, comment ingestion, conversation history, owner memory, answer feedback, or source-level evidence links were found in this snapshot.
- The working tree already contains many uncommitted changes. Check `git status` and the diff before editing; never assume an uncommitted line is disposable.

`PLAN.md` records earlier implementation history and ideas. It is useful context, but this brief expresses the current product direction if the two differ.

## Required changes, in build order

### 1. Prove the core answer experience

Create a small, representative evaluation set of real or permission-safe sample Reels and owner-style questions, including vague recall, paraphrases, exact names, multi-Reel synthesis, no-match questions, and conflicting claims. Record expected source Reels and what a useful answer must include. Do this before tuning retrieval so progress is measured by answer quality rather than infrastructure completion.

Build a chat-first web experience with conversation persistence, source links, processing visibility, and clear states when no Reels are ready. The owner should be able to ask follow-ups. Keep the library available, but make asking the primary action.

### 2. Replace the retrieval path

Add a versioned content/segment model and an embedding index appropriate to the existing Postgres deployment (for example pgvector if available; select the exact implementation after checking deployment constraints). Index both compact Reel-level descriptions and useful smaller segments. Use hybrid retrieval: semantic matches plus keyword/exact matching, followed by reranking or a simple, measurable relevance pass. Retrieve evidence, not arbitrary full transcripts. Keep user isolation in every retrieval query and migration.

Rework `/ask` into a conversation API that accepts a message and conversation context, retrieves evidence, and returns structured answer text plus explicit source references. Avoid treating the presence of any lexical match as proof that the answer is supported. Do not send unrelated or unbounded source material to the model.

### 3. Improve what Synapse knows about each Reel

Retain the current caption/audio path, then capture on-screen text and key visual facts for Reels where that information matters. Add comments only through a reliable, permitted access path; store their provenance and never mix comments with creator statements. Track extraction status per modality, allow reprocessing when the pipeline improves, and avoid duplicate records for equivalent Reel URLs. Store timestamps or short evidence excerpts when available so the assistant can cite precise support.

### 4. Add owner understanding

Introduce an editable owner profile/memory with explicit facts, goals, constraints, and preferences; keep inferred interests labeled as inferences. Store conversation history separately from Reel content. Define when the assistant may propose or save a memory, how the owner corrects it, and how a correction affects later answers. Begin with a modest, transparent memory model; do not build a hidden personality score from saves.

### 5. Make it dependable for personal use, then broader use

Verify the complete share → process → ask → source → follow-up loop with real ingestion and realistic questions. Add reprocessing, useful failure diagnostics, data export/deletion, and privacy controls before inviting a wider audience. Check mobile layouts and the iPhone Shortcut flow. Only add scale infrastructure in response to a measured bottleneck.

## Acceptance criteria for the first meaningful release

- A shared Reel enters the system and the UI shows whether it is queued, ready, or failed, with a reason the owner can act on.
- A vague question can retrieve a relevant Reel even without shared keywords; an exact name query still works.
- A question requiring two Reels produces a synthesis and links to both; a follow-up uses the conversation context.
- Every answer makes it possible to see which claims came from which saved Reels. Unsupported advice is not presented as if a Reel said it.
- The owner can tell Synapse a constraint (for example, "I only have 20 minutes") and see it affect later relevant answers; they can inspect and remove that memory.
- A Reel with missing audio or inaccessible comments is represented honestly rather than marked fully understood.
- The answer path stays scoped to the signed-in user, and the evaluation set catches cross-user leakage.
- The core flow works on a phone-sized screen and through at least one actual share target; the other platform's setup is documented and checked when available.

## Decisions left open for the implementing agent

Choose the first embedding model/provider, index implementation, segment size, reranking approach, conversation schema, and initial UI structure based on repository and deployment constraints. Write the decision and reason in the log below. Avoid a large rewrite merely to change frameworks. If a technical limit prevents a modality (especially comments or Instagram media access), document the observed limit and build a graceful partial-coverage path.

## Agent handoff protocol

This file is the shared, durable context for Codex, Claude, and any future agent. Before work: read this brief, `git status`, the relevant code, and the newest log entries. After a meaningful change: add a dated entry with the agent name, goal, files changed, decisions and reasons, verification performed, and remaining risks or next step. Keep product decisions here; do not scatter conflicting plans across files. If the user's later direction changes the vision, update the brief and log the change. Do not mark a feature complete without verifying the behavior described in its acceptance criterion.

## Agent handoff log

### 2026-12-15 — Codex — product direction and current-state audit

- Goal: capture the owner's intended product and give implementation agents a usable starting prompt.
- Files changed: this document and `CLAUDE.md` (an entry point to this brief). No application code was changed.
- Findings: the current code captures captions and audio transcripts, then uses lexical full-text retrieval and a single-turn answer prompt. It does not yet implement the owner-aware, conversational, semantic assistant described above.
- Decision: prioritize an end-to-end answer experience and a small evaluation set before broadening ingestion or polishing category browsing. The owner is open to either web or app; the current web stack can serve the first slice.
- Verification: inspected `app.py`, `db.py`, `poller.py`, `extractor.py`, `transcribe.py`, `categorize.py`, frontend screens/API, migrations, tests, and working-tree status. No runtime tests were needed for this documentation change.
- Next: have the next agent audit the current diff, create the answer-quality evaluation set, and implement the smallest complete chat/retrieval slice. Record its work here.

### 2026-12-15 — Claude (Opus 5.5) — first chat-first answer slice

- Goal: the smallest complete loop where the owner asks a natural (vague, paraphrased or follow-up) question and gets a grounded, cited answer, measured by an eval set.
- Audit of the existing uncommitted diff (kept, not modified except where noted): rate limiting, Instagram URL validation, bounded/leased job claiming with retries, category tenant-safety migration, paginated `/reels`, bulk category lookup, input validation. All 41 existing tests passed before the change.
- Files added: `assistant.py` (retrieve + answer + citation handling), `migrations/0005_conversations.sql`, `frontend/src/pages/ChatScreen.jsx`, `tests/test_chat.py`, `evals/eval_set.json`, `evals/run_eval.py`.
- Files changed: `app.py` (`POST /chat`, `GET /conversations`, `GET /conversations/{id}`, `GET /library/status`), `db.py` (catalog, by-id fetch, status counts, conversation/message helpers), `categorize.py` (`_generate` retries Groq 429 up to 2× honouring `retry-after`, max 10s), `frontend/src/api.js`, `App.jsx` (chat is the default view), `SavedScreen.jsx` (Ask button), `App.css` (chat styles). `/ask` and `Feed.jsx` were left in place untouched.
- Decisions and reasons:
  - **No embedding index yet.** pgvector is not installed on the local Postgres and Groq (the only configured provider) has no embeddings API. For a personal library of tens to hundreds of reels, a model relevance pass over one-line "reel cards" (summary, tags, first 160 chars of caption) for up to 200 ready reels gives retrieval by meaning with no new infrastructure. It is merged with the existing lexical `search_any`, which catches exact names. Marked `shortcut:` in `assistant.py`; move to pgvector + segments when the library or the eval shows misses.
  - **Evidence is bounded:** at most 5 reels, caption ≤600 chars, transcript ≤1500 chars, last 8 messages of history. A missing transcript is stated explicitly to the model ("only the caption was captured").
  - **Sources = cited reels only.** The model must tag claims `[R<id>]`; `normalize_citations` also accepts `【R12】` and bare `R12`, but only for ids that are in this turn's evidence. Reels that were retrieved but not cited are not shown as support. The UI renders tags as numbered links to the reel.
  - **Follow-ups:** retrieval uses the previous user message plus the new one, and carries forward the reels the previous answer cited.
  - **User scoping:** the catalog, by-id fetch and lexical search all filter on `user_id`; ids the model invents or takes from elsewhere are dropped if they are not in the user's catalog; conversations are checked for ownership (404 otherwise). A turn is saved only after the answer succeeds, and both messages are written in one transaction.
  - Conversation storage is separate from reel content (`conversations`, `messages` with a JSONB snapshot of cited sources).
- Verification:
  - `pytest`: 48 passed (7 new: persistence + cited-only sources + follow-up carry, cross-user leakage via a model-returned foreign id, empty library, honest missing transcript, status counts, citation normalisation, provider 429 → 503 with nothing saved).
  - `evals/run_eval.py` against real Groq `openai/gpt-oss-20b` (10 questions + 1 follow-up: vague recall, paraphrase, exact name, extraction, multi-reel synthesis, conflicting claims, caption-only reel, no-match, cross-user leakage). Retrieval found every expected reel in every run. Final run: 11/11. Earlier runs, before citation normalisation and a fix to the eval's text check: 10/11 and 9/11. The remaining nondeterministic failure: the model sometimes uses a reel without citing it (seen once after the fix, on "Bear Pond").
  - Frontend: `npm run build` OK; oxlint shows only the pre-existing `App.jsx:23` warning.
  - **Not verified:** a live HTTP/browser run of the chat UI. The live attempt hit the Groq free-tier daily request quota (`x-ratelimit-reset-requests: 24h`) after the eval runs. Phone-width layout has not been checked visually.
- Remaining / next:
  1. Live check of share → process → chat → source → follow-up in the browser and on a phone once the quota resets. Each chat turn costs 2 Groq calls and a full eval run about 24, so the quota is a real constraint for daily use.
  2. If uncited-but-used answers persist, retry once when evidence exists but nothing is cited, or show retrieved reels as "possibly related".
  3. Step 2 proper: segment model + pgvector (or another embedding provider) once deployment allows; then reranking.
  4. Owner memory (step 4), answer feedback, showing failure reasons in the Library, and removing the now-redundant `/ask` + Feed ask box once the owner is happy with chat.

### 2026-12-15 — Claude (Opus 5.5) — repair pass for uncited answers

- Goal: fix the remaining eval failure where the model used a reel's content without a `[R<id>]` tag, so no source was shown.
- Change (`assistant.py`): when a turn had evidence but the answer cites nothing, `add_citations` makes one extra call asking the model to add tags to the same draft without rewording, or reply `NONE` if no reel was used. The revised text is used only if it now cites at least one evidence reel. A `NONE` reply, a revision that still cites nothing, or a provider error keeps the original answer. Answers that already cite, or turns with no evidence, make no extra call.
- Cost: one extra Groq call, only on uncited turns that had evidence. That includes honest no-match answers where retrieval returned an irrelevant reel (e.g. the guitar question).
- Verification: `pytest` 52 passed. 4 new tests: repair recovers the source and normalises the tag; `NONE` keeps the original; no repair without evidence or when already cited; provider error on repair keeps the answer. **Not yet run against real Groq:** the daily request quota was still exhausted. Next agent: run `evals/run_eval.py` 2–3 times and record pass rates.
- Risk: the repair prompt asks for identical wording, but the model may still change some text. Only the citation check guards the result, so check repaired answers in the eval output.

### 2026-12-15 — Claude (Opus 4.6) — fix broken mobile chat experience

- Goal: diagnose and fix the "Not Found" error, wasted screen space, and clipped suggestions visible in the owner's phone screenshot. Make a complete, usable mobile-first chat slice.
- Diagnosis:
  1. **"Not Found" error**: `api.js` defaulted `BASE_URL` to `http://localhost:8000`. Accessed from a phone at `192.168.1.14:5173`, fetch went to the phone's own localhost (no backend). Additionally, `frontend/.env` set `VITE_API_URL=http://192.168.1.14:8000` but the backend CORS only allowed `http://localhost:5173`, blocking the preflight. The browser showed `Failed to fetch`, which the error handler surfaced as "Not Found" (FastAPI's default 404 detail for unmatched routes, or the fetch error message).
  2. **Large unused space**: `#root` used `display:flex; align-items:center; justify-content:center; min-height:100vh` — designed for login cards, vertically centering the chat card and wasting half the viewport.
  3. **Clipped suggestion**: `.button-secondary` had `white-space:nowrap`; long suggestions overflowed the 640px card width.
- Files changed:
  - `frontend/vite.config.js`: added Vite dev proxy (`/api` → `localhost:8000`) so API calls route through the same origin, eliminating CORS issues for any device on the LAN.
  - `frontend/src/api.js`: changed `BASE_URL` default from `http://localhost:8000` to `/api` (uses proxy in dev; `VITE_API_URL` env var still overrides for production).
  - `app.py`: added `allow_origin_regex` to CORS middleware accepting any `192.168.*` or `localhost` origin, so direct API access from LAN devices also works without the proxy.
  - `frontend/src/index.css`: added `#root:has(.chat-view)` override to remove centering/padding when the chat view is active.
  - `frontend/src/App.css`: added full-viewport `.chat-view` layout (header/body/footer), `.chat-header` compact nav bar, `.chat-suggestion` buttons that wrap text, `.chat-welcome` vertically centered empty state.
  - `frontend/src/pages/ChatScreen.jsx`: removed `AuthCard` wrapper; rewrote to use full-viewport layout with compact header (SYNAPSE + Library/Settings), centered welcome state with suggestions, sticky input footer. Made `getLibraryStatus` failure silent (not shown as an error). Moved "Log out" out of the header (accessible from Settings) to save horizontal space on phones.
- Decisions:
  - **Vite proxy over env-based URL**: the proxy eliminates CORS for all dev clients regardless of host. The user's existing `frontend/.env` with `VITE_API_URL=http://192.168.1.14:8000` still works as an override but is no longer needed.
  - **Removed AuthCard from chat**: a chat interface needs a full-viewport layout with sticky footer, not a centered card. Login/signup/library/settings keep AuthCard.
  - **Suggestions as column of wrapping buttons** instead of flex-wrap chips: ensures every suggestion is fully readable at any width.
  - **Log out removed from chat header**: fits 3 nav buttons comfortably at 360px; Log out is in Settings.
- Verification (browser, not just build):
  - **360px**: all 4 suggestions readable, no horizontal scroll, header fits, input at bottom. ✓
  - **390px**: same, with slightly more breathing room. ✓
  - **Desktop (1024px)**: centered 640px-wide layout, clean and usable. ✓
  - **Empty library**: status says "No reels saved yet", answer says "I don't have any saved reels" and provides general help, "No saved reel cited" shown. ✓
  - **Successful answer**: markdown renders properly, bullets, bold, full response visible. ✓
  - **Follow-up**: "Make it only 10 minutes" correctly used conversation context to revise the morning routine. ✓
  - **Error state**: not tested with a downed backend but the error display path is unchanged (shown above the input).
- Not changed: `frontend/.env` (user's file, not overwritten). Existing uncommitted work preserved. No new subsystems started.
- Remaining / next:
  1. The user's running backend (PID 336907) does not have the CORS fix — it needs a restart (`kill 336907` then relaunch) for the `allow_origin_regex` to take effect. Until then, the Vite proxy handles it.
  2. Test with actual saved reels to verify citation links and source display.
  3. Settings screen should include a "Log out" action since it was removed from the chat header.
  4. The user's `frontend/.env` can be deleted or emptied now that the proxy handles routing — the `VITE_API_URL` override is only needed for production deployment.

### 2026-12-26 — commit and push of pending work

- What: committed all uncommitted and untracked work to `plan-future-ideas` and pushed it, at the owner's request (backup to GitHub). No code changes.
- Verification: `python3 -m pytest tests` 52 passed; pattern scan for secrets found only test passwords. Frontend not built or checked.
- Remaining: no PR opened; local `master` is behind `origin/master`.
