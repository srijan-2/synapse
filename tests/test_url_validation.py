import pytest

from url_validation import InvalidReelUrl, extract_candidate_url, validate_instagram_reel_url


def test_extracts_url_from_share_sheet_caption():
    text = "check this out!! https://www.instagram.com/reel/abc123/ so good"
    assert extract_candidate_url(text) == "https://www.instagram.com/reel/abc123/"


def test_accepts_plain_reel_url():
    url = validate_instagram_reel_url("https://www.instagram.com/reel/abc123/")
    assert url == "https://www.instagram.com/reel/abc123/"


def test_accepts_post_url_without_subdomain():
    assert validate_instagram_reel_url("https://instagram.com/p/xyz/") == "https://instagram.com/p/xyz/"


@pytest.mark.parametrize("url", [
    "http://www.instagram.com/reel/abc123/",          # not https
    "https://evil.com/reel/abc123/",                  # wrong host
    "https://instagram.com.evil.com/reel/abc123/",    # lookalike host
    "https://www.instagram.com/",                     # not a reel/post path
    "https://www.instagram.com/explore/",             # not a reel/post path
    "javascript:alert(1)",                             # not http(s) at all
    "https://user:pass@www.instagram.com/reel/abc/",   # credentials in URL
    "",
])
def test_rejects_unsafe_or_unintended_urls(url):
    with pytest.raises(InvalidReelUrl):
        validate_instagram_reel_url(url)


def test_rejects_overlong_url():
    with pytest.raises(InvalidReelUrl):
        validate_instagram_reel_url("https://www.instagram.com/reel/" + "a" * 600 + "/")
