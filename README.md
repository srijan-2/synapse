# Synapse

Share a reel from Android -> it gets downloaded, transcribed, categorized and stored -> search/ask it later in natural language. Multi-user: each account has its own categories/subcategories and reels.

## 1. Local setup & test

```bash
pip install -r requirements.txt
createdb reels                                          # local Postgres database
export DATABASE_URL=postgresql://localhost/reels
export JWT_SECRET=<any random string>
export GROQ_API_KEY=<your key from console.groq.com>    # free tier; used for categorization AND transcription
uvicorn app:app --reload
```

In another terminal:

```bash
TOKEN=$(curl -s -X POST localhost:8000/auth/signup -H "Content-Type: application/json" \
  -d '{"email": "me@example.com", "password": "hunter2"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')

curl -X POST localhost:8000/inbox -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" -d '{"url": "<public reel url>"}'
python poller.py                      # processes pending reels once (all users)
curl "localhost:8000/search?q=cooking" -H "Authorization: Bearer $TOKEN"
curl "localhost:8000/ask?q=what+reel+had+that+pasta+recipe" -H "Authorization: Bearer $TOKEN"
curl "localhost:8000/categories" -H "Authorization: Bearer $TOKEN"
curl -X PUT localhost:8000/settings -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" -d '{"allow_llm_subcategories": true}'
```

Each reel's downloaded audio is deleted right after transcription; the transcript itself is kept as `transcripts/<reel_id>.json` and indexed for search.

## 1b. Frontend (web, v1: login/signup only)

```bash
cd frontend
cp .env.example .env     # defaults to http://localhost:8000, matches the API above
npm install
npm run dev              # http://localhost:5173
```

The backend allows this origin via CORS by default (`CORS_ORIGINS` env var, comma-separated,
defaults to `http://localhost:5173`) — set it to match wherever you run the frontend.

## 2. Deploy to your Oracle free-tier VM

1. Copy this folder to the VM, e.g. `/home/<vm-user>/REELs` (scp, git, or rsync).
2. SSH in and install dependencies:
   ```bash
   cd ~/REELs
   python3 -m pip install -r requirements.txt
   ```
3. The VM is headless, so `--cookies-from-browser` won't work. Export your Instagram
   cookies to a `cookies.txt` (Netscape format — e.g. the "Get cookies.txt" browser
   extension) and copy it to the VM, then set `COOKIES_FILE` to its path (see the
   service files below). Cookies expire periodically — re-export when extraction
   starts failing with auth errors.
4. **Put the API behind HTTPS before using it for real** — the JWT bearer token is a
   bearer credential, and anything sent over plain HTTP (including the Android
   Shortcut below) can be read by anyone on the same network path. Put a reverse
   proxy in front of uvicorn, e.g. [Caddy](https://caddyhub.io) (automatic TLS cert,
   zero config beyond a domain name):
   ```bash
   sudo apt install caddy
   echo "yourdomain.example.com {
       reverse_proxy localhost:8000
   }" | sudo tee /etc/caddy/Caddyfile
   sudo systemctl reload caddy
   ```
   or nginx + certbot if you prefer. Only open port 443 (and 80 for the ACME
   challenge) in the VM's Security List / firewall — do not expose 8000 directly.
5. Install the systemd units from `systemd/` (replace `<vm-user>` with your actual
   username — the `@<user>` suffix is systemd's template-instance syntax, it reads
   `/home/<user>/REELs` and runs as that user):
   ```bash
   sudo cp systemd/reels-api@.service systemd/reels-poller@.service systemd/reels-poller@.timer /etc/systemd/system/
   sudo systemctl daemon-reload

   # set COOKIES_FILE for the poller (edit the unit or drop an override):
   sudo systemctl edit reels-poller@<vm-user>.service
   # add under [Service]:
   #   Environment=COOKIES_FILE=/home/<vm-user>/REELs/cookies.txt
   #   Environment=COOKIES_FROM_BROWSER=
   #   Environment=GROQ_API_KEY=<your key>
   #   Environment=DATABASE_URL=postgresql://localhost/reels

   # the API needs the key, JWT secret and DB url too:
   sudo systemctl edit reels-api@<vm-user>.service
   # add under [Service]:
   #   Environment=GROQ_API_KEY=<your key>
   #   Environment=JWT_SECRET=<any random string>
   #   Environment=DATABASE_URL=postgresql://localhost/reels

   sudo systemctl enable --now reels-api@<vm-user>.service
   sudo systemctl enable --now reels-poller@<vm-user>.timer
   ```
6. Check status/logs any time with `systemctl status reels-api@<vm-user>` and
   `journalctl -u reels-poller@<vm-user> -f`.

## 3. Android share shortcut

1. Install **HTTP Shortcuts** from the Play Store.
2. Tap `+` to create a new shortcut:
   - **Method**: `POST`
   - **URL**: `https://yourdomain.example.com/inbox` (use `https://`, not a raw
     `http://<ip>:8000` URL — see the HTTPS step in the deploy section above; the
     bearer token below is sent in plain text over whatever transport you pick)
   - **Request headers**: add `Authorization: Bearer <your token from /auth/login>`
   - **Request body**: choose "Custom text", content type `application/json`, body:
     ```json
     {"url": "{{text1}}"}
     ```
     (`{{text1}}` is inserted automatically when you tap the variable icon and pick
     the shared text — HTTP Shortcuts calls it a placeholder/variable.)
3. Save the shortcut, then open its three-dot menu → **Trigger shortcut** settings
   (or the app's main Settings → "Shortcuts as Share targets") and enable it as a
   **Share target** for plain text.
4. From Instagram, tap the paper-plane Share icon on a reel → **Share to...** →
   pick your HTTP Shortcuts shortcut (may show as "REELs inbox" or whatever you
   named it) → it posts automatically, no extra taps.

## Notes
- `/inbox` only accepts `https://instagram.com/...` (or a subdomain) reel/post links; anything
  else is rejected with 400 before yt-dlp ever runs. yt-dlp itself still resolves DNS and follows
  redirects server-side for whatever Instagram returns, so for real SSRF hardening run the API/poller
  with egress restricted to Instagram's IP ranges (e.g. an egress firewall or network policy) —
  the URL allowlist alone doesn't sandbox yt-dlp's own requests.
- `/reels` is paginated (`?limit=&offset=`, max 100 per page); `/search` and `/ask` cap `limit` and
  the length of `q`.
- `/auth/signup`, `/auth/login` and `/inbox` are rate-limited per IP/user (in-process, so this
  resets if you run more than one API worker — fine for a single-instance deploy, not for a
  horizontally scaled one).
- A reel that fails processing is retried up to `db.MAX_ATTEMPTS` (3) times before being marked
  `failed` for good; a crashed run's claimed-but-never-finished rows are reclaimed after
  `db.STALE_LEASE_MINUTES` (10).
- Only public reels can be extracted (yt-dlp has no access to private/friends-only "Saved" posts) — you still need to manually share each one you want indexed.
- The app now uses Postgres (`DATABASE_URL`) instead of SQLite; migrations in `migrations/*.sql` run automatically on API startup (`db.run_migrations()`), tracked in a `schema_migrations` table. The API and the poller must point at the same database.
- Every account gets its own copy of a default category list on signup and can add/delete categories and subcategories freely; turn on `allow_llm_subcategories` in `/settings` to let the LLM invent new subcategories automatically while processing reels.
- `/ask` and categorization now call the Groq API (free tier) instead of a local model — fast, but rate-limited; if you hit 429s under real traffic, you've exceeded the free tier's requests/min or requests/day cap. Transcription also goes through Groq's free `whisper-large-v3` endpoint.
