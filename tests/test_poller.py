from unittest.mock import patch

import db
import poller
from extractor import ExtractionError


def test_done_status_is_not_overwritten_when_category_assignment_fails(user_id):
    reel_id = db.insert_pending(user_id, "https://instagram.com/reel/r1/")
    meta = {
        "raw_caption": "a real caption", "hashtags": "", "audio_title": "",
        "author": "someone", "thumbnail_url": "",
    }
    result = {"category": "Cooking & Food", "subcategories": [], "tags": [], "summary": "a real summary"}

    with patch("poller.extract", return_value=meta), \
         patch("poller.download_audio", side_effect=ExtractionError("no audio, fine")), \
         patch("poller.categorize", return_value=result), \
         patch("poller.db.set_reel_categories", side_effect=RuntimeError("db hiccup")):
        poller.run_once()

    row, _ = db.list_all(user_id, limit=10)
    row = row[0]
    # The extraction/categorization work that *did* succeed must not be thrown away
    # just because the trailing category-assignment step blew up.
    assert row["status"] != "done", "mark_done must not have run before the failing step committed garbage"
    assert row["raw_caption"] is None, "a real failure should leave no partial write, not a fake 'done'"


def test_successful_run_marks_done_with_real_data(user_id):
    reel_id = db.insert_pending(user_id, "https://instagram.com/reel/r2/")
    meta = {
        "raw_caption": "a real caption", "hashtags": "#x", "audio_title": "",
        "author": "someone", "thumbnail_url": "",
    }
    result = {"category": "Cooking & Food", "subcategories": [], "tags": ["food"], "summary": "yum"}

    with patch("poller.extract", return_value=meta), \
         patch("poller.download_audio", side_effect=ExtractionError("no audio, fine")), \
         patch("poller.categorize", return_value=result):
        poller.run_once()

    row, _ = db.list_all(user_id, limit=10)
    row = row[0]
    assert row["status"] == "done"
    assert row["raw_caption"] == "a real caption"
    assert row["summary"] == "yum"
