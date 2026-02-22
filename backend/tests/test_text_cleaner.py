"""
tests/test_text_cleaner.py — Unit tests for text cleaning.
"""
import pytest
from app.utils.text_cleaner import clean_text


def test_removes_multiple_newlines():
    text = "Line one\n\n\n\n\nLine two"
    result = clean_text(text)
    assert "\n\n\n" not in result


def test_removes_multiple_spaces():
    text = "Hello   world    here"
    result = clean_text(text)
    assert "  " not in result


def test_removes_header_footer_boilerplate():
    text = "Real content here\nCopyright 2025 All rights reserved\nMore real content"
    result = clean_text(text)
    assert "Copyright" not in result
    assert "Real content here" in result


def test_removes_urls_when_requested():
    text = "Visit https://example.com for more info"
    result = clean_text(text, remove_urls=True)
    assert "https://" not in result


def test_keeps_urls_when_not_requested():
    text = "Visit https://example.com for more info"
    result = clean_text(text, remove_urls=False)
    assert "https://example.com" in result


def test_normalizes_unicode():
    text = "café naïve résumé"  # NFKC normalization
    result = clean_text(text)
    assert result  # should not crash


def test_empty_input():
    assert clean_text("") == ""
    assert clean_text("   \n\n  ") == ""


def test_strips_nav_phrases():
    text = "Click here to read more about cookies. Real text follows."
    result = clean_text(text)
    assert "Click here" not in result
    assert "Real text follows" in result
