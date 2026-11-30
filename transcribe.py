import os

import requests

GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
WHISPER_MODEL = os.environ.get("GROQ_WHISPER_MODEL", "whisper-large-v3")


class TranscriptionError(Exception):
    pass


def transcribe(audio_path: str) -> str:
    """Send a local audio file to Groq's Whisper endpoint, return the transcript text."""
    with open(audio_path, "rb") as f:
        resp = requests.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            files={"file": (os.path.basename(audio_path), f, "application/octet-stream")},
            data={"model": WHISPER_MODEL},
            timeout=120,
        )
    if not resp.ok:
        raise TranscriptionError(resp.text[:300])
    return resp.json().get("text", "").strip()
