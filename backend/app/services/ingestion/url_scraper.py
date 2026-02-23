"""
services/ingestion/url_scraper.py

Three-tier scraping strategy:
1. httpx (fast static fetch) — always tried first
2. Playwright headless Chromium — used when JS detection heuristics fire
3. Broad BeautifulSoup extraction — fallback when readability under-extracts

JS detection heuristics (any match → Playwright):
  • Raw visible text < 800 chars after static fetch
  • Common SPA root markers: <div id="root">, <div id="app">, __NEXT_DATA__, etc.
  • React / Vue / Angular build script tags

Multi-page crawling: scrape_url_crawl() follows same-domain links BFS-style
up to `max_pages` pages; each page goes through the full three-tier pipeline.
"""
import asyncio
import logging
import re
from collections import deque
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from readability import Document  # readability-lxml

logger = logging.getLogger(__name__)

# ── HTTP client config ────────────────────────────────────────────────────────
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Cache-Control": "no-cache",
}
_TIMEOUT = 30  # seconds per httpx request

# Patterns that indicate a JS-rendered SPA — trigger Playwright
_JS_SITE_PATTERNS = re.compile(
    r'<div\s+id=["\'](?:root|app|__next|__nuxt|ng-app)["\']'
    r'|window\.__(?:NEXT_DATA|NUXT|INITIAL_STATE|STATE)__'
    r'|<script[^>]+type=["\']module["\']'
    r'|data-reactroot'
    r'|ng-version='
    r'|__vue',
    re.IGNORECASE,
)


async def scrape_url(url: str) -> str:
    """
    Scrape a single `url` and return clean main-content text.
    Automatically upgrades to Playwright for JS-heavy sites.
    """
    _validate_url(url)
    raw_html = await _fetch_with_httpx(url)

    if _needs_playwright(raw_html):
        logger.info("JS site detected — switching to Playwright for %s", url)
        try:
            raw_html, inner_text = await _fetch_with_playwright(url)
            # inner_text is the rendered visible text from Playwright — use it
            # directly if it's sufficiently large and clean
            if inner_text and len(inner_text.strip()) > 300 and _is_human_readable(inner_text):
                logger.info("Using Playwright inner_text (%d chars) for %s", len(inner_text), url)
                return _collapse_whitespace(inner_text)
        except Exception as exc:
            logger.warning("Playwright failed for %s: %s — using httpx result", url, exc)

    return _html_to_text(raw_html, url)


async def scrape_url_crawl(start_url: str, max_pages: int = 1) -> list[dict]:
    """
    Crawl up to `max_pages` pages starting from `start_url`, following
    same-domain internal links (BFS order).

    Returns a list of dicts: [{"url": str, "text": str}, ...]
    One item per successfully scraped page.
    """
    _validate_url(start_url)

    if max_pages <= 1:
        text = await scrape_url(start_url)
        return [{"url": start_url, "text": text}]

    base = urlparse(start_url)
    base_origin = f"{base.scheme}://{base.netloc}"

    visited: set[str] = set()
    queue: deque[str] = deque([start_url])
    results: list[dict] = []

    # Semaphore limits concurrent fetches to avoid hammering the server
    sem = asyncio.Semaphore(2)

    async def _scrape_page(url: str) -> tuple[str, str, str]:
        """Returns (url, text, raw_html_for_link_extraction). Raises on failure."""
        async with sem:
            # Full three-tier pipeline per page
            raw_html = await _fetch_with_httpx(url)
            inner_text = ""
            if _needs_playwright(raw_html):
                logger.info("JS site detected in crawl — Playwright for %s", url)
                try:
                    raw_html, inner_text = await _fetch_with_playwright(url)
                except Exception as exc:
                    logger.warning("Playwright failed for %s: %s", url, exc)
            if inner_text and len(inner_text.strip()) > 300 and _is_human_readable(inner_text):
                text = _collapse_whitespace(inner_text)
            else:
                text = _html_to_text(raw_html, url)
            return url, text, raw_html

    while queue and len(results) < max_pages:
        # Batch-fetch up to 3 queued URLs at a time
        batch = []
        while queue and len(batch) < 3:
            candidate = queue.popleft()
            norm = _normalise_url(candidate)
            if norm not in visited:
                visited.add(norm)
                batch.append(candidate)

        if not batch:
            break

        fetch_tasks = [_scrape_page(u) for u in batch]
        fetch_results = await asyncio.gather(*fetch_tasks, return_exceptions=True)

        for item in fetch_results:
            if len(results) >= max_pages:
                break
            if isinstance(item, Exception):
                logger.warning("Crawl fetch failed: %s", item)
                continue

            page_url, text, raw_html = item

            if len(text.strip()) > 100:
                results.append({"url": page_url, "text": text})
                logger.info("Crawled [%d/%d]: %s (%d chars)", len(results), max_pages, page_url, len(text))

            # Extract same-domain links and enqueue them
            if len(results) < max_pages:
                soup = BeautifulSoup(raw_html, "lxml")
                for a in soup.find_all("a", href=True):
                    href = a["href"].strip()
                    if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
                        continue
                    abs_url = urljoin(page_url, href)
                    parsed = urlparse(abs_url)
                    if parsed.scheme not in ("http", "https"):
                        continue
                    link_origin = f"{parsed.scheme}://{parsed.netloc}"
                    if link_origin != base_origin:
                        continue
                    norm = _normalise_url(abs_url)
                    if norm not in visited:
                        queue.append(abs_url)

    logger.info("Crawl complete: %d pages scraped from %s (max_pages=%d)", len(results), start_url, max_pages)
    return results


# ── Helpers ───────────────────────────────────────────────────────────────────


def _needs_playwright(html: str) -> bool:
    """
    Return True if the page is likely a JS-rendered SPA that needs a browser.

    Triggers when:
    - Visible text after static fetch is under 800 chars (almost empty body)
    - Visible text is binary/garbage (> 800 chars but not human-readable)
    - Page contains known SPA root div / framework markers
    """
    visible = BeautifulSoup(html, "lxml").get_text()
    stripped = visible.strip()
    if len(stripped) < 800:
        return True
    # Binary/garbled response — even if "long", it's not real content
    if not _is_human_readable(stripped[:3000]):
        logger.info("Static fetch returned unreadable content — triggering Playwright")
        return True
    if _JS_SITE_PATTERNS.search(html):
        return True
    return False


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Only http/https URLs are supported. Got: {url!r}")


def _normalise_url(url: str) -> str:
    """Strip fragment and trailing slash for deduplication."""
    p = urlparse(url)
    path = p.path.rstrip("/") or "/"
    return f"{p.scheme}://{p.netloc}{path}"
    # query params intentionally kept so ?page=2 != ?page=3


async def _fetch_with_httpx(url: str) -> str:
    """Fast static fetch."""
    async with httpx.AsyncClient(
        headers=_HEADERS,
        timeout=_TIMEOUT,
        follow_redirects=True,
        verify=True,
    ) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.text


async def _fetch_with_playwright(url: str) -> tuple[str, str]:
    """
    Full browser scrape for JS-heavy sites (React, Vue, Angular SPAs).

    Returns (html, inner_text) where:
    - html: full DOM HTML (for fallback processing)
    - inner_text: the actual visible text rendered on screen (clean, no JS/CSS noise)

    Strategy:
    1. Launch headless Chromium with realistic viewport + headers
    2. Wait for networkidle to ensure XHR/fetch data is loaded
    3. Scroll to the bottom to trigger lazy-loaded content
    4. Capture both HTML and inner_text
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run: playwright install chromium"
        ) from exc

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            extra_http_headers=_HEADERS,
            user_agent=_HEADERS["User-Agent"],
        )
        page = await context.new_page()

        # Block images/fonts/media to speed up loading
        await page.route(
            "**/*.{png,jpg,jpeg,gif,svg,ico,woff,woff2,mp4,webm,ogg}",
            lambda route: route.abort(),
        )

        try:
            # networkidle ensures XHR/fetch data is loaded (critical for SPAs)
            await page.goto(url, wait_until="networkidle", timeout=60_000)
        except Exception:
            try:
                # networkidle timed out — fall back to domcontentloaded + extra wait
                await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            except Exception:
                await page.goto(url, wait_until="commit", timeout=45_000)

        # Let late JS hydration / lazy components finish
        await page.wait_for_timeout(4000)

        # Scroll to bottom to trigger lazy-loaded content
        await page.evaluate("""
            () => new Promise(resolve => {
                let last = 0;
                const timer = setInterval(() => {
                    window.scrollBy(0, 800);
                    if (document.body.scrollHeight === last) {
                        clearInterval(timer);
                        resolve();
                    }
                    last = document.body.scrollHeight;
                }, 300);
                setTimeout(() => { clearInterval(timer); resolve(); }, 5000);
            })
        """)
        await page.wait_for_timeout(1000)

        html = await page.content()

        # Extract the actual visible text — much cleaner than parsing HTML for SPAs
        try:
            inner_text = await page.inner_text("body")
        except Exception:
            inner_text = ""

        await browser.close()
        logger.info("Playwright fetched html=%d chars, inner_text=%d chars from %s",
                    len(html), len(inner_text), url)
        return html, inner_text


def _is_human_readable(text: str, threshold: float = 0.85) -> bool:
    """
    Return True if at least `threshold` fraction of the NON-WHITESPACE
    characters are printable human-readable glyphs.

    Evaluates only non-whitespace characters so that text with many
    newlines (e.g. lists from inner_text) isn't incorrectly rejected.
    Explicitly excludes U+FFFD (replacement char = binary garbage decoded
    as UTF-8) which Python's isprintable() incorrectly marks as printable.
    """
    if not text:
        return False
    non_ws = [c for c in text if not c.isspace()]
    if not non_ws:
        return False
    readable = sum(1 for c in non_ws if c != '\ufffd' and c.isprintable())
    return (readable / len(non_ws)) >= threshold


def _flatten_json(obj, *, max_depth: int = 8, _depth: int = 0) -> list[str]:
    """
    Recursively walk a JSON object and collect all non-empty string leaf values.
    Skips internal-looking keys (URLs, base64, hashes, numeric ids).
    """
    if _depth > max_depth:
        return []
    _SKIP_PATTERN = re.compile(r'^(https?://|data:|[0-9a-f]{32,}|__)', re.IGNORECASE)
    parts: list[str] = []
    if isinstance(obj, str):
        v = obj.strip()
        if len(v) > 15 and not _SKIP_PATTERN.match(v) and _is_human_readable(v):
            parts.append(v)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            parts.extend(_flatten_json(item, max_depth=max_depth, _depth=_depth + 1))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            # Skip keys that are likely metadata noise
            if isinstance(k, str) and k.lower() in (
                "id", "uuid", "href", "src", "url", "path",
                "backgroundimage", "imageurl", "icon", "thumbnail",
                "color", "classname", "style",
            ):
                continue
            parts.extend(_flatten_json(v, max_depth=max_depth, _depth=_depth + 1))
    return parts


def _extract_embedded_json(html: str, title: str = "") -> str:
    """
    Extract structured text from JSON payloads embedded in HTML:
    - <script id="__NEXT_DATA__"> (Next.js page props)
    - <script type="application/json"> (generic embedded state)
    - <script type="application/ld+json"> (JSON-LD structured data)

    Returns flattened text, or empty string if nothing useful found.
    """
    soup = BeautifulSoup(html, "lxml")
    candidates: list[str] = []

    # 1. Next.js page data
    next_script = soup.find("script", id="__NEXT_DATA__")
    if next_script and next_script.string:
        try:
            data = json.loads(next_script.string)
            # Page props live under props.pageProps
            page_props = data.get("props", {}).get("pageProps", data)
            parts = _flatten_json(page_props)
            if parts:
                candidates.append("\n".join(parts))
                logger.info("__NEXT_DATA__ extracted %d text fragments", len(parts))
        except (json.JSONDecodeError, AttributeError):
            pass

    # 2. JSON-LD structured data (rich SEO data — often has descriptions, names, etc.)
    for script in soup.find_all("script", type="application/ld+json"):
        if script.string:
            try:
                data = json.loads(script.string)
                parts = _flatten_json(data)
                if parts:
                    candidates.append("\n".join(parts))
            except (json.JSONDecodeError, AttributeError):
                pass

    # 3. Generic embedded JSON blobs (React app state, Nuxt payload, etc.)
    for script in soup.find_all("script", type="application/json"):
        if script.string and len(script.string) > 200:
            try:
                data = json.loads(script.string)
                parts = _flatten_json(data)
                if parts:
                    candidates.append("\n".join(parts))
            except (json.JSONDecodeError, AttributeError):
                pass

    if not candidates:
        return ""

    combined = (f"{title}\n\n" if title else "") + "\n\n".join(candidates)
    # Deduplicate consecutive repeated lines
    seen: set[str] = set()
    deduped: list[str] = []
    for line in combined.splitlines():
        l = line.strip()
        if l and l not in seen:
            seen.add(l)
            deduped.append(l)
    return "\n".join(deduped)


def _html_to_text(html: str, url: str) -> str:
    """
    Convert raw HTML to clean prose text.

    Pipeline
    --------
    1. Try extracting embedded JSON (__NEXT_DATA__, JSON-LD) — best for SPAs
    2. readability-lxml extracts main article / content div
    3. BeautifulSoup strips remaining tags
    4. If readability gives thin content (<1500 chars), supplement with a
       broader extraction covering card/grid layouts common on game/portal sites
    5. Collapse whitespace and deduplicate
    """
    doc = Document(html)
    title = doc.title() or ""

    # Step 1: Try embedded JSON (Next.js / JSON-LD) — gives clean structured data
    json_text = _extract_embedded_json(html, title)
    if len(json_text.strip()) > 500:
        logger.info("Using embedded JSON extraction (%d chars) for %s", len(json_text), url)
        return _collapse_whitespace(json_text)

    # Step 2: Pre-strip scripts/styles so readability doesn't pick up binary blobs
    pre_soup = BeautifulSoup(html, "lxml")
    for tag in pre_soup(["script", "style", "noscript", "iframe"]):
        tag.decompose()
    clean_html = str(pre_soup)

    # Step 3: Reader-mode extraction on clean HTML
    doc_clean = Document(clean_html)
    content_html = doc_clean.summary()

    # Step 4: Tag stripping + readability quality check
    soup = BeautifulSoup(content_html, "lxml")
    for tag in soup(["script", "style", "nav", "header", "footer",
                     "aside", "form", "button", "input", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator="\n")

    # Reject if readability result looks like binary noise
    if not _is_human_readable(text, threshold=0.85):
        logger.info("readability returned binary/noise content — clearing for %s", url)
        text = ""

    # Step 5: Fallback for card/grid/portal pages where readability under-extracts
    if len(text.strip()) < 1500:
        logger.info("readability gave thin content (%d chars) — using broad extraction for %s", len(text.strip()), url)
        full_soup = BeautifulSoup(html, "lxml")
        for tag in full_soup(["script", "style", "nav", "header", "footer",
                              "aside", "form", "button", "input", "noscript"]):
            tag.decompose()

        parts: list[str] = []
        # Standard text elements
        for el in full_soup.find_all(["h1", "h2", "h3", "h4", "p", "li",
                                      "td", "th", "blockquote", "figcaption"]):
            t = el.get_text(separator=" ").strip()
            if t and len(t) > 20 and _is_human_readable(t):
                parts.append(t)

        # Card/tile content: spans and divs that carry standalone text
        # (common in game sites, e-commerce, galleries)
        for el in full_soup.find_all(["span", "div"]):
            # Only leaf-ish nodes (not containers with many children)
            children_text = [c for c in el.children
                             if hasattr(c, 'get_text') or (isinstance(c, str) and c.strip())]
            if len(children_text) <= 3:
                t = el.get_text(separator=" ").strip()
                if 25 < len(t) < 500 and _is_human_readable(t):
                    parts.append(t)

        # Aria / data attributes often contain the real human-readable content
        for el in full_soup.find_all(True):
            for attr in ("aria-label", "data-name", "data-title", "alt", "title"):
                val = el.get(attr, "").strip()
                if val and len(val) > 20 and _is_human_readable(val):
                    parts.append(val)

        broad_text = "\n".join(parts)
        if len(broad_text) > len(text):
            text = broad_text
            logger.info("Broad extraction produced %d chars for %s", len(text), url)

    # Merge with any JSON-LD we found (even if small)
    if json_text and len(json_text) > 100:
        text = json_text + "\n\n" + text
    elif title:
        text = f"{title}\n\n{text}"

    return _collapse_whitespace(text)


def _collapse_whitespace(text: str) -> str:
    """Normalise blank lines and strip leading/trailing whitespace."""
    # Collapse 3+ blank lines into 2
    text = re.sub(r'\n{3,}', '\n\n', text)
    # Collapse sequences of spaces/tabs on a single line
    text = re.sub(r'[ \t]{2,}', ' ', text)
    return text.strip()
