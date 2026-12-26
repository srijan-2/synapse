import glob
import json
import os
import re
import subprocess
import tempfile
import uuid

# Browser to pull Instagram login cookies from (yt-dlp --cookies-from-browser).
# Only works on a machine where that browser is logged into Instagram; set to ""
# to disable. On a headless VM, set COOKIES_FILE to a cookies.txt path instead.
COOKIES_FROM_BROWSER = os.environ.get("COOKIES_FROM_BROWSER", "chrome")
COOKIES_FILE = os.environ.get("COOKIES_FILE", "")


class ExtractionError(Exception):
    pass


def extract(url: str) -> dict:
    """Pull caption/metadata for a reel without downloading the video."""
    cmd = ["yt-dlp", "--skip-download", "-J", url]
    if COOKIES_FILE:
        cmd += ["--cookies", COOKIES_FILE]
    elif COOKIES_FROM_BROWSER:
        cmd += ["--cookies-from-browser", COOKIES_FROM_BROWSER]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True, text=True, timeout=60, check=True,
        )
    except subprocess.CalledProcessError as e:
        raise ExtractionError(e.stderr.strip() or "yt-dlp failed") from e
    except subprocess.TimeoutExpired as e:
        raise ExtractionError("yt-dlp timed out") from e

    data = json.loads(result.stdout)
    description = data.get("description") or ""
    hashtags = sorted(set(re.findall(r"#(\w+)", description)))
    return {
        "raw_caption": description,
        "hashtags": ", ".join(hashtags),
        "audio_title": data.get("track") or data.get("alt_title") or "",
        "author": data.get("uploader") or data.get("channel") or "",
        "thumbnail_url": data.get("thumbnail") or "",
    }


def download_audio(url: str) -> str:
    """Download just the best audio-only stream to a temp file, return its local path.
    Deliberately skips yt-dlp's -x/--audio-format conversion (which needs ffmpeg) since
    Groq's Whisper endpoint accepts native container formats (m4a, webm, ogg, etc.) directly.
    Caller must delete the returned file.
    """
    out_template = os.path.join(tempfile.gettempdir(), f"reel-audio-{uuid.uuid4().hex}.%(ext)s")
    glob_pattern = out_template.replace("%(ext)s", "*")
    cmd = ["yt-dlp", "-f", "bestaudio", "--max-filesize", "100M", "-o", out_template, url]
    if COOKIES_FILE:
        cmd += ["--cookies", COOKIES_FILE]
    elif COOKIES_FROM_BROWSER:
        cmd += ["--cookies-from-browser", COOKIES_FROM_BROWSER]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=True)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        # yt-dlp can leave a partial file behind on failure/timeout (e.g. hitting --max-filesize).
        for partial in glob.glob(glob_pattern):
            os.remove(partial)
        if isinstance(e, subprocess.TimeoutExpired):
            raise ExtractionError("yt-dlp audio download timed out") from e
        raise ExtractionError(e.stderr.strip() or "yt-dlp audio download failed") from e
    matches = glob.glob(glob_pattern)
    if not matches:
        raise ExtractionError("yt-dlp did not produce an audio file")
    return matches[0]
