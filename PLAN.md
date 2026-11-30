# REELs — multi-user backend plan & design notes

This file records the thinking, decisions, and current state behind the multi-user /
categories / transcript-RAG work, so we don't re-litigate it before building further.

## Context / why

REELs started as a single-tenant tool: share a reel -> yt-dlp pulls caption metadata only
(no video/audio ever downloaded) -> Groq assigns one free-text `category` string ->
stored in a flat SQLite table, searchable via FTS5. No auth, no real categories table,
no settings, no transcript, nothing ever downloaded or cleaned up.

Goal: turn it into a personal multi-user tool where each user has their own
category/subcategory taxonomy (a reel can sit in many categories/subcategories),
an optional per-user flag to let the LLM invent subcategories automatically,
full transcript extraction (download audio -> transcribe -> save transcript JSON for
RAG/search -> delete the downloaded media), all behind login. Backend only.

## Decisions made (and why)

- **Auth**: self-hosted email/password now (bcrypt hash + JWT session). Chosen over
  OAuth-first because the user wants to add Google/Instagram login *later* — schema
  (`users.password_hash` nullable) is deliberately shaped so that doesn't require a
  rewrite later, just adding an `oauth_provider`/`oauth_id` column and making
  `password_hash` optional (already is).
- **LLM + transcription provider**: Groq for both, reusing the existing `GROQ_API_KEY`
  and HTTP pattern already in `categorize.py`. Groq's free tier includes
  `whisper-large-v3` transcription on the same key — avoids adding a second provider
  (DeepSeek/HF don't have an equivalent free audio transcription endpoint).
- **Database**: moved from SQLite to Postgres. Reasoning: multi-user means concurrent
  writes (API + poller + multiple users) and several new relational tables (users,
  categories w/ self-referential subcategories, settings, many-to-many reel_categories)
  — SQLite's per-call open/close connections and lack of migration tooling would get
  painful fast. Used hand-written numbered SQL migration files (no SQLAlchemy/Alembic)
  to match the project's existing raw-SQL style and keep the diff small.
- **Media handling**: download **audio only** (`yt-dlp -x --audio-format mp3`), not the
  full video — transcription only needs audio, and the user explicitly wants nothing
  persisted. Transcribe immediately, delete the file in a `finally` block right after
  (success or failure), independent of whether downstream categorization succeeds.
- **Category taxonomy**: no hardcoded global list — each user gets their own writable
  copy of a default taxonomy on signup (seeded via `DEFAULT_CATEGORIES` in `db.py`),
  so a user can freely rename/delete entries without affecting other users' copies.
  Default seed list: Cooking & Food, Fitness & Health, Travel, Technology & Coding,
  Finance & Business, Comedy, Fashion & Beauty, Education & Learning,
  Motivation & Self-improvement, Gaming, Music, Sports, DIY & Crafts,
  Parenting & Family, Pets & Animals, Art & Design, News & Current Events.
- **Many-to-many categorization**: a `reel_categories` join table, not a single FK —
  one reel can land in multiple categories/subcategories at once (explicit user
  requirement: "same reel can fall in multiple category/subcategory").
- **LLM-generated subcategories are opt-in per user**: a `settings.allow_llm_subcategories`
  boolean, off by default. When on, categorize() makes a second ask inside the same
  call for 1–3 subcategory names under the chosen top-level category; new ones get
  created with `is_auto = true` so they're distinguishable from user-created ones.

## Schema (Postgres) — `migrations/0001_init.sql`

- `users(id, email UNIQUE, password_hash NULLABLE, created_at)`
- `settings(user_id PK -> users, allow_llm_subcategories BOOL DEFAULT false)`
- `categories(id, user_id -> users, name, parent_id -> categories NULL, is_auto BOOL,
  UNIQUE(user_id, parent_id, name))` — `parent_id IS NULL` = top-level category.
- `reels(id, user_id -> users, url, raw_caption, hashtags, audio_title, author, tags,
  summary, transcript_text, transcript_path, status, error, created_at,
  UNIQUE(user_id, url), search_vector tsvector GENERATED ALWAYS AS (...) STORED)`
  — `search_vector` combines caption/hashtags/summary/tags/transcript text, GIN-indexed.
- `reel_categories(reel_id -> reels, category_id -> categories, PK(reel_id, category_id))`
  — the many-to-many link.
- `schema_migrations(filename PK, applied_at)` — tracks which `.sql` files have run;
  `db.run_migrations()` applies any new ones on API startup, idempotent.

## Pipeline (per pending reel, in `poller.py: run_once`)

1. `extract(url)` — unchanged yt-dlp metadata pull (caption, hashtags, audio title, author).
2. `download_audio(url)` (`extractor.py`) — audio-only yt-dlp download to a temp file.
3. `transcribe(audio_path)` (`transcribe.py`) — Groq Whisper call, returns transcript text.
4. **Always** delete the downloaded audio file in a `finally`, even on transcription failure.
5. Save `transcripts/<reel_id>.json` (`{reel_id, url, text, created_at}`) if transcription
   succeeded; path stored on the reel row. Transcript text also goes into the
   `search_vector` column so `/search` and `/ask` can match on spoken content, not just
   caption text.
6. `categorize(caption, hashtags, audio_title, transcript, category_names, allow_subcats)`
   — picks one of that user's existing top-level categories (validated against the list,
   falls back to the first one if the LLM returns something off-list), optionally proposes
   subcategory names if the user's flag is on.
7. `db.get_or_create_category` + `db.set_reel_categories` — writes the many-to-many rows;
   auto-created subcategories get `is_auto = true`.
8. `db.mark_done(...)` / `db.mark_failed(...)` as before.

Note: the poller still processes **all users' pending reels in one global loop** — fine
at this scale (personal tool), worth revisiting only if load grows meaningfully.

## API surface (`app.py`)

- `POST /auth/signup {email, password} -> {token}` — creates user, seeds settings row
  and default categories.
- `POST /auth/login {email, password} -> {token}`.
- `get_current_user_id` — JWT bearer dependency, applied to every other route.
- `POST /inbox {url}` — now requires auth, writes `user_id`.
- `GET /reels`, `GET /search?q=`, `GET /ask?q=` — scoped to the authenticated user;
  `/ask` context now includes transcript text.
- `GET /categories`, `POST /categories {name, parent_id?}`, `DELETE /categories/{id}`.
- `GET /settings`, `PUT /settings {allow_llm_subcategories}`.

## Files touched / added

| File | Change |
|---|---|
| `migrations/0001_init.sql` | new — full schema |
| `db.py` | rewritten for Postgres, per-user scoping, category/settings CRUD, migration runner |
| `auth.py` | new — password hashing + JWT |
| `transcribe.py` | new — Groq Whisper call |
| `extractor.py` | added `download_audio()` |
| `categorize.py` | transcript-aware prompt, taxonomy-constrained category, optional subcategory proposals |
| `poller.py` | extended orchestration: download → transcribe → cleanup → transcript JSON → category assignment |
| `app.py` | auth routes, JWT dependency on all routes, `/categories`, `/settings` |
| `requirements.txt` | + `psycopg2-binary`, `passlib[bcrypt]`, `python-jose` |
| `README.md` | setup/deploy docs updated for Postgres + auth |

## End-to-end test (2026-11-29) — done, found and fixed 2 real bugs

Set up a local Postgres role/db (`reels_app` / `reels` — role+db created once via a
`sudo -u postgres psql` command the user ran; app connects with
`postgresql://reels_app:reels_local_dev@localhost/reels`), ran migrations, started the
API, and drove it through signup → login → categories/settings → inbox → poller →
search, using real yt-dlp calls against a public YouTube video (Groq key wasn't
available in this sandbox, so transcription/categorization LLM calls were stood in for
with the same `db.py` calls `poller.py` makes — everything *except* the two Groq HTTP
calls was exercised for real). Found and fixed:

1. **`extractor.download_audio` required ffmpeg** (`yt-dlp -x --audio-format mp3`), which
   isn't installed on this machine and may not be on the deploy VM either. Fixed by
   downloading the best audio-only stream natively (`-f bestaudio`, no `-x` conversion)
   and keeping whatever extension yt-dlp gives it — Groq's Whisper endpoint accepts
   m4a/webm/ogg/etc. directly, so no ffmpeg dependency needed at all now.
2. **`db.get_or_create_category` had a SQL syntax bug**: `parent_id IS %s` is invalid
   when the parameter is a non-NULL integer (`IS` only works with NULL/boolean
   literals in Postgres) — it only "worked" for top-level categories (`parent_id IS NULL`)
   and broke immediately on any subcategory lookup. Fixed by branching on `parent_id is
   None` and using `= %s` for the non-NULL case.

Verified via both direct `db.py` calls and the live HTTP API:
- Migrations apply cleanly, `schema_migrations` tracks `0001_init.sql`.
- Signup seeds exactly the 17 default categories + a `settings` row; login round-trips;
  wrong password correctly 401s; `/inbox` correctly 401s with no token.
- Real `extract()` and `download_audio()` work against a real public video; the
  downloaded audio file is confirmed deleted immediately after use.
- `db.mark_done` + `get_or_create_category` + `set_reel_categories` correctly write a
  many-to-many link for both a top-level category and an `is_auto=true` subcategory;
  calling `get_or_create_category` again for the same name reuses the row instead of
  duplicating it.
- `/search?q=exposure` (a word that exists **only** in the transcript, not in caption,
  summary, or tags) correctly returns the reel over the live HTTP API — confirms
  transcript text is actually indexed and searchable, not just stored.
- `poller.run_once()` run against a real bad URL correctly hit `ExtractionError` and
  wrote `status='failed'` with the real yt-dlp error message, visible via `/reels`.
- Test rows were truncated and the test transcript file removed afterward — the `reels`
  Postgres DB is back to a clean, empty, migrated state.

**Still not exercised with a real key**: the two actual Groq HTTP calls
(`transcribe()` and `categorize()`) — `GROQ_API_KEY` wasn't available in this sandbox.
Everything downstream of what they *return* (saving the transcript, assigning
categories, searching) was verified with a stand-in value, so the remaining risk is
narrow: whether Groq's response shapes match what the code expects (e.g.
`resp.json()["text"]` for Whisper, `choices[0].message.content` for chat) and ordinary
network/auth error handling.

## Known gaps / not done yet

- No OAuth (Google/Instagram) yet — deliberately deferred, schema left open for it.
- No rate limiting, email verification, or password-reset flow.
- No automated test suite (verification above was manual/exploratory).
- Poller is still a single global loop over all users' pending reels, not per-user sharded.
- `/search`'s free-text query goes through `websearch_to_tsquery` (handles plain
  multi-word input); `/ask`'s internal OR-query still uses `to_tsquery` with an explicit
  `word1 | word2` string built in `db.search_any`.

## Real-key end-to-end run (2026-11-29, later same day) — done, found 1 more bug

Ran `poller.py` with a real `GROQ_API_KEY` against a real public YouTube video
(`https://www.youtube.com/watch?v=jNQXAC9IVRw`, "Me at the zoo"). Found and fixed:

- **Default chat model was stale**: `categorize.py`'s default `GROQ_MODEL`
  (`llama-3.1-8b-instant`) has been retired by Groq — every chat-completion call 404'd
  with `model_not_found`. Checked `GET /v1/models` with the live key, confirmed
  `whisper-large-v3` (used for transcription) is still live, and swapped the chat
  default to `openai/gpt-oss-20b`, a currently-available free-tier model. Still
  overridable via the `GROQ_MODEL` env var if Groq's lineup changes again.

After the fix, the full real pipeline ran clean, no stand-ins:
- Real Whisper transcription of the actual audio: correctly transcribed "Alright, so
  here we are in front of the elephants... really, really, really long trunks...".
- Real chat-completion categorization picked a sensible top-level category
  (Education & Learning) and 3 real auto-generated subcategories (Health, Environment,
  Science) — reasonably matching the video's actual (odd, clickbait-injected) YouTube
  description text plus the transcript.
- `transcripts/1.json` written with the real transcript.
- `search_text(user_id, 'trunks')` — a word that exists only in the transcript —
  correctly returned the reel over real DB data.
- A real `/ask`-equivalent LLM call, given only transcript+caption context, correctly
  answered "Elephant" and cited the exact transcript line, when asked "what animal has
  a long trunk in my saved reels?" — confirms the full RAG-ish ask flow works against
  real transcript content end to end.
- Test data truncated afterward; DB left clean.

The Groq API key used for this test was provided by the user in chat for this one run,
exported as an env var only, never written to any file or committed.

## Frontend v1: login/signup web app (2026-11-30) — built and verified

Built a `frontend/` React + Vite web app scoped deliberately to just signup/login (per
the user's explicit v1 scope — reels/search/categories UI is a later pass). Reel-sharing
stays on OS-native Shortcuts (Android HTTP Shortcuts, already documented; iOS Shortcuts
to be documented later) rather than being built into this frontend.

- `frontend/src/api.js` — thin fetch wrapper (`VITE_API_URL`, attaches
  `Authorization: Bearer <token>`, throws on non-2xx with the backend's `detail`).
- `frontend/src/auth.js` — localStorage get/set/clear for the JWT.
- `frontend/src/pages/{Login,Signup,Home}.jsx` + `App.jsx` conditionally renders
  between them based on whether a token is present; no router needed yet for 3 screens.
- **Backend change**: added `CORSMiddleware` to `app.py` (`CORS_ORIGINS` env var,
  defaults to `http://localhost:5173`) — browser JS on a different origin/port
  couldn't call the API at all without this.

**Verified for real** in the built-in browser pane against a live backend + live Vite
dev server (not just unit-level): signed up a new user end to end (saw the real
`POST /auth/signup` 200 + CORS preflight `OPTIONS` 200 in network logs), landed on the
authenticated Home screen, refreshed the page and stayed logged in (confirms token
read from `localStorage` on load), logged out and landed back on Login, tried a wrong
password and saw "Invalid email or password" rendered inline (no crash), then logged
in with the correct password and reached Home again. Every item in the plan's
verification checklist passed. Test user truncated from the DB afterward; `npm run
build` also confirmed to compile cleanly for production.

## Apple HIG design pass on the frontend (2026-11-30)

Ran the `apple-design` skill against `frontend/` (React + Vite, so reviewed against the
foundations plus `cross-platform.md`'s translation table, not native iOS/macOS
component conventions). Loaded `accessibility.md`, `typography.md`, `color.md`,
`layout.md`, `dark-mode.md`, `text-fields.md`, `buttons.md`, `entering-data.md`,
`writing.md`, `cross-platform.md`.

### Design review: REELs auth screens (before rewrite)

**Summary**: Needs work. The screens were a generic dark-only centered card with no
design system, no point of view — the kind of "near-black with one accent color"
template the skill explicitly calls out as a default rather than a choice.

**Critical**
- White button-label text on `#4c7cf0` measured **3.86:1** — below the 4.5:1 minimum
  `accessibility.md › Vision` requires for text under 18pt/non-bold (`"Up to 17 pts,
  All weights → 4.5:1"`).
- No `<label>` elements, only `placeholder` — `text-fields.md › Best practices`:
  "include a separate label describing the field" since placeholder text disappears
  once typing starts.
- Dark-only color scheme regardless of system preference —
  `dark-mode.md › Best practices`: "Avoid offering an app-specific appearance
  setting" / "Ensure your app looks good in both appearance modes."

**High**
- No visible, deliberate keyboard focus style (relied entirely on inconsistent
  browser UA defaults) — `accessibility.md › Mobility` (Full Keyboard Access/Switch
  Control support implies a dependable focus indicator).
- Error text conveyed only by red color, no icon/shape — `color.md › Inclusive
  color`: "Avoid relying solely on color... to communicate essential information."
- Control height ~40px, under the 44pt default touch target —
  `accessibility.md › Mobility` table.

**Craft notes**
- No signature element, no typographic hierarchy, flat SaaS-blue accent — matched
  the skill's named template pattern almost exactly. Nothing tied the design to
  "REELs" as a product.

### Rewrite

Kept it a plain React/Vite web app (per cross-platform.md translation, not SwiftUI):

- **Tokens** (`index.css`): light + dark color pairs for surface/content/accent/danger,
  each contrast-checked by hand (shown below), a type scale modeled on Apple's
  Title 1 / Body / Footnote sizes (28/17/13 px), an 8px-based spacing scale, and
  `--control-height: 44px` applied to every input and button.
- **Contrast, computed from the actual hex values** (WCAG relative-luminance formula):
  - Light button `#6E56CF` bg / white label → **5.39:1**
  - Dark button `#9B8AFB` bg / `#17151A` label → **6.41:1** (flipped to a dark label
    because white-on-`#9B8AFB` only hits 2.83:1 — this is why the token set has a
    separate `--color-accent-content` per mode rather than reusing white everywhere)
  - Body text vs. surface: **15.9:1** (light), **15.9:1** (dark)
  - Secondary/footnote text vs. surface: **5.2:1** (light), **6.8:1** (dark)
  - Danger text vs. surface: **5.0:1** (light), **6.5:1** (dark)
  - All comfortably clear the 4.5:1 minimum for this text size.
- **Labels**: every field now has a real `<label htmlFor>`, placeholder demoted to a
  format hint (`name@example.com`) per `writing.md › "Show hints in text fields"`.
- **Errors**: `role="alert" aria-live="polite"` so screen readers announce it, plus a
  `⚠` glyph so it's never color-only.
- **Focus**: explicit `:focus-visible` ring using the accent color, verified visually
  in the browser (shows a clear outline on Tab, not just a default UA style).
- **Motion**: a single, restrained fade-in on view change, wrapped in
  `prefers-reduced-motion: no-preference` per `accessibility.md › Cognitive`; button
  press gets a brief scale, both disabled when reduced motion is on.
- **Craft/signature element**: a small "REELS" wordmark with three accent-colored dots
  (a film-perforation nod, tied to the product) — the one deliberately bold touch;
  everything else (inputs, buttons, spacing) stays quiet, per the skill's "boldness
  spent in one place" rule. Button labels switched to title-style capitalization
  ("Log In", "Sign Up", "Log Out") per `buttons.md › Content`.
- Extracted a shared `AuthCard` + `ErrorMessage` component so the wordmark/card chrome
  and the accessible error pattern aren't duplicated between Login and Signup.

**Verified in the browser pane**, both appearances: emulated `light` and `dark`
`prefers-color-scheme`, confirmed the token swap renders correctly in both (warm
off-white surface / white card in light; near-black surface / elevated card in dark,
with the button's label color correctly flipping too). Re-ran the full functional
flow after the rewrite — signup → Home, wrong-password error with icon+role=alert,
and keyboard Tab focus showing a visible accent ring — all still work; `npm run build`
compiles clean. Test data truncated afterward.

**Known gaps not addressed** (out of scope for this pass): no `prefers-contrast: more`
variant (Increase Contrast), no VoiceOver testing (no macOS/iOS device in this
sandbox — only manual contrast math and keyboard-focus checks were possible), and
the stale-token bug noticed in passing (an invalid/expired JWT in `localStorage` still
routes to Home until an API call 401s) — pre-existing, not introduced or fixed here.

## Reels feed screen (2026-11-30)

Replaced the `Home` placeholder with `frontend/src/pages/Feed.jsx`: fetches
`GET /reels` on load, renders each reel as a card (status badge — Processing/Ready/
Failed, text-labeled not color-only — url, summary, error text when failed, and its
categories/subcategories as pills), with loading/empty/error states using the same
tokens and `ErrorMessage` component as the auth screens. `AuthCard` got a `wide` prop
for the roomier feed layout.

Verified live with seeded real DB rows covering all three statuses plus a reel with
both a category and an auto subcategory attached — confirmed correct rendering in
light and dark emulated mode, the empty state, and that Log Out still returns to
Login. Test data wiped afterward. Still deferred: search, ask, and categories/settings
screens.

## Feed redesign: Instagram-Saved style with thumbnails (2026-11-30)

User feedback: the list-style feed was "too techy" (URLs, status badges, error text).
Rebuilt as grouped-by-category thumbnail grids, matching Instagram's own Saved tab.

- Added `thumbnail_url` capture: `extractor.py` now pulls `data["thumbnail"]` from
  yt-dlp's metadata JSON (already fetched, no extra request); `migrations/0002_thumbnail.sql`
  adds the column; threaded through `db.mark_done` → `poller.py` → stored.
- `app.py`'s `/reels` response now includes each category's `parent_id`, not just its
  name, so the frontend can group by top-level category correctly (subcategories don't
  become their own section).
- `Feed.jsx` groups reels by top-level category into sections, each a 3-column thumbnail
  grid (`object-fit: cover`, 9:16 aspect ratio). No URL, status text, or error text
  shown — a failed reel just gets a small warning badge over its placeholder tile, a
  reel without a category yet lands in "Processing". Tapping a thumbnail opens the
  original reel URL.

Verified live with seeded real thumbnail images (picsum placeholders standing in for
real Instagram thumbnails) across two top-level categories plus a subcategory and one
failed reel — grouping, grid layout, and the failed-state badge all rendered correctly
in dark mode. Test data wiped afterward.

## Future ideas (2026-11-30) — not implemented, discuss before building

User's rough ideas, as given:

- **User-supplied Groq API key**: let each user bring their own key instead of sharing
  the app's one, stored encrypted on the server.
- **Encrypt all data sent to the server** (not just the API key).
- **NSFW category**: a category (or filter) for adult/sensitive content.
- **Google Drive storage**: maybe store transcripts/data in the user's own Drive
  instead of the server, server just reads the JSON back. Rough idea, needs more
  thought before scoping.
- **CI/CD pipeline**, since this runs on a server — easier to ship new features safely.

### My additions — security/safety

- **Transport**: HTTPS/TLS in front of the API (reverse proxy — nginx/Caddy) with
  HSTS; today the Oracle VM deploy is plain HTTP per the README. This is the actual
  "encrypt data sent to the server" mechanism (TLS in transit) — probably what's
  meant, distinct from encrypting data at rest.
- **API key encryption at rest**: if users bring their own Groq key, never store it
  plaintext — envelope-encrypt it (e.g. Fernet with a server-side master key from an
  env var / secrets manager), never log it, never return it in any API response once
  saved (write-only field).
- **SSRF guard on `/inbox`**: today any URL is passed straight to yt-dlp server-side.
  Before accepting user-controlled URLs for real, allowlist the domain (instagram.com,
  youtube.com, etc.) so the server can't be used to fetch arbitrary internal/external
  URLs.
- **Rate limiting**: on `/auth/login` and `/auth/signup` (brute force / signup abuse),
  and on `/inbox` per user (cost control — each reel costs real Groq API usage).
- **Account/data deletion**: a real "delete my account" flow that cascades (already
  possible via `ON DELETE CASCADE` in the schema) but needs an actual endpoint + UI,
  plus deleting the user's `transcripts/*.json` files on disk.
- **Backups**: automated `pg_dump` on a schedule once this holds real user data, not
  just test rows.
- **Audit trail**: a lightweight log of auth events (signup, login, failed login,
  settings changes) — useful both for abuse detection and for the user themselves.

### My additions — features

- **NSFW handling**: could be done cheaply by asking the same categorization LLM call
  to also return a boolean flag from the caption/transcript, then a default-hidden
  "Sensitive" category + a settings toggle to show it — no separate image classifier
  needed initially.
- **Cross-platform ingestion** (ties into the "all social media" vision from the
  Synapse naming): Pinterest/Reddit/LinkedIn links would reuse the same
  extract→transcribe→categorize pipeline since yt-dlp already supports many of these
  sites for video; Pinterest/Reddit image-only posts would need an OCR or
  image-captioning step instead of Whisper.
- **Data export**: a "download everything" endpoint (all reels + transcripts as a zip)
  — good practice regardless of the Google Drive idea, and a stepping stone toward it.
- **Category merge/rename**: currently create/delete only; merging two categories (and
  reassigning their reels) will matter once auto-created subcategories pile up.
- **Per-user usage visibility**: a simple "reels processed this month" counter, since
  Groq's free tier has caps and users should see if they're near them.

## Suggested next steps

1. Decide if/when to add Google/Instagram OAuth.
2. Decide if/when categories need a rename/merge endpoint (currently create/delete only).
3. Periodically re-check `GET https://api.groq.com/openai/v1/models` — Groq retires chat
   models without much notice (this is the second stale-model issue found); consider
   catching `model_not_found` in `categorize.py` with a clearer error message.
4. Next frontend iteration: reels list/feed, search, ask, categories & settings screens
   — explicitly deferred from v1 by the user's own scoping, not forgotten.
5. Document iOS Shortcuts setup for sharing reels (equivalent to the existing Android
   HTTP Shortcuts instructions in `README.md`), per the user's stated sharing plan.
