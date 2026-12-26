"""Processes all pending reels once. Run on a schedule (e.g. systemd timer every 2 min)."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import db
from categorize import categorize
from extractor import download_audio, extract, ExtractionError
from transcribe import transcribe, TranscriptionError

TRANSCRIPTS_DIR = Path(__file__).parent / "transcripts"


def _save_transcript(reel_id: int, url: str, text: str) -> str:
    TRANSCRIPTS_DIR.mkdir(exist_ok=True)
    path = TRANSCRIPTS_DIR / f"{reel_id}.json"
    path.write_text(json.dumps({
        "reel_id": reel_id,
        "url": url,
        "text": text,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }))
    return str(path)


def _assign_categories(user_id: int, reel_id: int, result: dict):
    category_id = db.get_or_create_category(user_id, result["category"])
    category_ids = [category_id]
    for subcat in result.get("subcategories", []):
        category_ids.append(db.get_or_create_category(user_id, subcat, parent_id=category_id, is_auto=True))
    db.set_reel_categories(reel_id, category_ids)


def run_once(limit: int = 10):
    pending = db.get_pending(limit=limit)
    for reel in pending:
        audio_path = None
        try:
            meta = extract(reel["url"])

            transcript_text = ""
            try:
                audio_path = download_audio(reel["url"])
                transcript_text = transcribe(audio_path)
            except (ExtractionError, TranscriptionError) as e:
                print(f"transcription skipped for {reel['url']}: {e}")

            transcript_path = None
            if transcript_text:
                transcript_path = _save_transcript(reel["id"], reel["url"], transcript_text)

            settings = db.get_settings(reel["user_id"])
            allow_subcats = bool(settings and settings["allow_llm_subcategories"])
            category_names = [c["name"] for c in db.list_categories(reel["user_id"]) if c["parent_id"] is None]

            result = categorize(
                meta["raw_caption"], meta["hashtags"], meta["audio_title"], transcript_text,
                category_names, allow_subcats,
            )

            # Assign categories before the final mark_done: if this throws, the reel
            # stays 'processing'/'pending' for retry instead of mark_done's success
            # getting overwritten to 'failed' by the except block below, which would
            # lose a done reel's real caption/transcript/summary data.
            _assign_categories(reel["user_id"], reel["id"], result)
            db.mark_done(
                reel["id"],
                meta["raw_caption"],
                meta["hashtags"],
                meta["audio_title"],
                meta["author"],
                json.dumps(result.get("tags", [])),
                result.get("summary", ""),
                transcript_text=transcript_text or None,
                transcript_path=transcript_path,
                thumbnail_url=meta.get("thumbnail_url") or None,
            )
            print(f"done: {reel['url']}")
        except Exception as e:
            db.mark_failed(reel["id"], str(e))
            will_retry = reel["attempts"] < db.MAX_ATTEMPTS
            print(f"{'retrying' if will_retry else 'failed'}: {reel['url']} ({e})")
        finally:
            if audio_path and os.path.exists(audio_path):
                os.remove(audio_path)


if __name__ == "__main__":
    run_once()
