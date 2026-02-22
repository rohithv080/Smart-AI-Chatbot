"""
utils/text_cleaner.py — Deterministic text normalization applied to ALL ingested content.

Goal: remove noise before chunking so embeddings carry only
semantic signal, not navigation / formatting junk.
"""
import re
import unicodedata


# ── Patterns to strip ────────────────────────────────────────────────────────
_MULTIPLE_NEWLINES = re.compile(r"\n{3,}")
_MULTIPLE_SPACES   = re.compile(r" {2,}")
_BULLET_GARBAGE    = re.compile(r"^[\s\u2022\u2023\u25E6\u2043\u2219•‣⁃–—]+", re.MULTILINE)
_URL_PATTERN       = re.compile(r"https?://\S+|www\.\S+")
_PAGE_NUMBERS      = re.compile(r"^\s*(?:page|pg\.?)\s*\d+\s*$", re.IGNORECASE | re.MULTILINE)
_HEADER_FOOTER     = re.compile(
    r"^(?:copyright|all rights reserved|confidential|"
    r"terms of use|privacy policy|cookie policy).*$",
    re.IGNORECASE | re.MULTILINE,
)

# Common HTML navigation phrases that slip through scrapers
_NAV_PHRASES = re.compile(
    r"\b(skip to content|main menu|mobile menu|search results|"
    r"breadcrumb|back to top|subscribe now|click here|read more|"
    r"share this|follow us|tweet|facebook|instagram|linkedin)\b",
    re.IGNORECASE,
)


def clean_text(raw: str, remove_urls: bool = True) -> str:
    """
    Full cleaning pipeline.

    Steps
    -----
    1. Unicode normalise (NFKC)
    2. Strip HTML entities that sneak through scrapers
    3. Remove navigation / header / footer boilerplate
    4. Optionally strip URLs (keep for URL sources, remove for PDFs)
    5. Collapse excess whitespace
    6. Final strip
    """
    # 1. Unicode normalise
    text = unicodedata.normalize("NFKC", raw)

    # 2. Minimal HTML entity decode (real HTML is handled upstream by BS4)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&nbsp;", " ").replace("&quot;", '"').replace("&#39;", "'")

    # 3. Remove boilerplate
    text = _HEADER_FOOTER.sub("", text)
    text = _PAGE_NUMBERS.sub("", text)
    text = _NAV_PHRASES.sub("", text)

    # 4. URLs
    if remove_urls:
        text = _URL_PATTERN.sub("", text)

    # 5. Collapse whitespace
    text = _MULTIPLE_NEWLINES.sub("\n\n", text)
    text = _MULTIPLE_SPACES.sub(" ", text)

    # 6. Strip each line and rejoin
    lines = [line.strip() for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)

    return text.strip()


def truncate_for_display(text: str, max_chars: int = 200) -> str:
    """Return a short preview of text for logging / UI."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "…"
