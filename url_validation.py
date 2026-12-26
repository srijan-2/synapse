import re
from urllib.parse import urlsplit

# Share-sheet text is "caption + link" in one blob; pull out the first URL-looking token.
_URL_IN_TEXT = re.compile(r"https?://\S+")
_REEL_PATH = re.compile(r"^/(reel|reels|p)/[^/]+/?$")
MAX_URL_LENGTH = 500


class InvalidReelUrl(ValueError):
    pass


def extract_candidate_url(text: str) -> str:
    text = (text or "").strip()[:MAX_URL_LENGTH]
    match = _URL_IN_TEXT.search(text)
    return match.group(0) if match else text


def validate_instagram_reel_url(url: str) -> str:
    """Reject anything that isn't a plain https Instagram reel/post link.

    Remaining SSRF exposure: yt-dlp itself (run server-side) resolves DNS and follows
    redirects for whatever instagram.com returns, so a compromised/malicious CDN
    response could still point it at an unexpected target. The host allowlist here
    stops arbitrary user-supplied targets; it does not sandbox yt-dlp's own network
    access. Run the poller with egress restricted to Instagram's ranges (or in a
    container with no route to internal services) for defense in depth.
    """
    url = (url or "").strip()
    if not url or len(url) > MAX_URL_LENGTH:
        raise InvalidReelUrl("URL is missing or too long")

    parts = urlsplit(url)
    if parts.scheme != "https":
        raise InvalidReelUrl("Only https URLs are accepted")
    if parts.username or parts.password:
        raise InvalidReelUrl("URL must not contain credentials")

    host = (parts.hostname or "").lower()
    if not (host == "instagram.com" or host.endswith(".instagram.com")):
        raise InvalidReelUrl("Only instagram.com links are accepted")

    if not _REEL_PATH.match(parts.path):
        raise InvalidReelUrl("URL does not look like a reel or post link")

    return f"https://{host}{parts.path}"
