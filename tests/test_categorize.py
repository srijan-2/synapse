from unittest.mock import patch

import categorize


CATEGORY_NAMES = ["Cooking & Food", "Travel"]


def test_malformed_json_does_not_leak_raw_text_as_summary():
    with patch.object(categorize, "_generate", return_value="not even json {broken"):
        result = categorize.categorize("caption", "", "", "", CATEGORY_NAMES)
    assert result["summary"] == ""
    assert result["category"] == "Cooking & Food"
    assert result["tags"] == []
    assert result["subcategories"] == []


def test_non_object_json_is_treated_as_malformed():
    with patch.object(categorize, "_generate", return_value='"just a string"'):
        result = categorize.categorize("caption", "", "", "", CATEGORY_NAMES)
    assert result["summary"] == ""
    assert result["category"] == "Cooking & Food"


def test_category_outside_allowed_list_falls_back():
    raw = '{"category": "Not A Real Category", "subcategories": [], "tags": [], "summary": "ok"}'
    with patch.object(categorize, "_generate", return_value=raw):
        result = categorize.categorize("caption", "", "", "", CATEGORY_NAMES)
    assert result["category"] == "Cooking & Food"
    assert result["summary"] == "ok"


def test_subcategories_and_tags_are_bounded():
    many_subcats = [f"sub{i}" for i in range(20)]
    many_tags = [f"tag{i}" for i in range(50)]
    raw_result = {
        "category": "Travel", "subcategories": many_subcats, "tags": many_tags,
        "summary": "x" * 1000,
    }
    import json
    with patch.object(categorize, "_generate", return_value=json.dumps(raw_result)):
        result = categorize.categorize("caption", "", "", "", CATEGORY_NAMES, allow_subcategories=True)
    assert len(result["subcategories"]) <= 5
    assert len(result["tags"]) <= 10
    assert len(result["summary"]) <= 500


def test_subcategories_dropped_when_not_allowed():
    raw = '{"category": "Travel", "subcategories": ["beach"], "tags": [], "summary": "ok"}'
    with patch.object(categorize, "_generate", return_value=raw):
        result = categorize.categorize("caption", "", "", "", CATEGORY_NAMES, allow_subcategories=False)
    assert result["subcategories"] == []


def test_non_string_list_items_are_dropped():
    raw = '{"category": "Travel", "subcategories": [1, null, "ok"], "tags": [], "summary": "ok"}'
    with patch.object(categorize, "_generate", return_value=raw):
        result = categorize.categorize("caption", "", "", "", CATEGORY_NAMES, allow_subcategories=True)
    assert result["subcategories"] == ["ok"]
