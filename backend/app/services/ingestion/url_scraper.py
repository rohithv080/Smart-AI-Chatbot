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
            raw_html = await _fetch_with_playwright(url)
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
            if _needs_playwright(raw_html):
                logger.info("JS site detected in crawl — Playwright for %s", url)
                try:
                    raw_html = await _fetch_with_playwright(url)
                except Exception as exc:
                    logger.warning("Playwright failed for %s: %s", url, exc)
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
    - Page contains known SPA root div / framework markers
    """
    visible = BeautifulSoup(html, "lxml").get_text()
    if len(visible.strip()) < 800:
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


async def _fetch_with_playwright(url: str) -> str:
    """
    Full browser scrape for JS-heavy sites (React, Vue, Angular SPAs).

    Strategy:
    1. Launch headless Chromium with realistic viewport + headers
    2. Wait for DOM content + an extra 2 s for late JS hydration
    3. Scroll to the bottom to trigger lazy-loaded content
    4. Wait briefly, then capture final HTML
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
            await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
        except Exception:
            # Some sites trigger timeout on networkidle — try a simpler wait
            await page.goto(url, wait_until="commit", timeout=45_000)

        # Let late JS hydration finish
        await page.wait_for_timeout(2500)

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
        await browser.close()
        logger.info("Playwright fetched %d chars from %s", len(html), url)
        return html


def _html_to_text(html: str, url: str) -> str:
    """
    Convert raw HTML to clean prose text.

    Pipeline
    --------
    1. readability-lxml extracts main article / content div
    2. BeautifulSoup strips remaining tags
    3. If readability gives thin content (<1500 chars), supplement with a
       broader extraction of all <p>, <li>, <h2>/<h3>/<h4> tags from the
       original HTML (handles portal/hub pages like Wikipedia's main page).
    4. Collapse whitespace
    """
    # Step 1: Reader-mode extraction
    doc = Document(html)
    content_html = doc.summary()  # returns simplified HTML of main content
    title = doc.title() or ""

    # Step 2: Tag stripping
    soup = BeautifulSoup(content_html, "lxml")

    # Remove elements that sneak through readability
    for tag in soup(["script", "style", "nav", "header", "footer",
                     "aside", "form", "button", "input", "noscript"]):
        tag.decompose()

    text = soup.get_text(separator="\n")

    # Step 3: Fallback for portal / hub pages where readability under-extracts
    if len(text.strip()) < 1500:
        logger.info("readability gave thin content (%d chars) — using broad extraction for %s", len(text.strip()), url)
        full_soup = BeautifulSoup(html, "lxml")
        for tag in full_soup(["script", "style", "nav", "header", "footer",
                              "aside", "form", "button", "input", "noscript",
                              "[class*='menu']", "[class*='sidebar']"]):
            tag.decompose()
        # Extract all meaningful text-bearing elements
        parts = []
        for el in full_soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "th", "blockquote", "figcaption"]):
            t = el.get_text(separator=" ").strip()
            if t and len(t) > 20:  # skip tiny fragments
                parts.append(t)
        broad_text = "\n".join(parts)
        if len(broad_text) > len(text):
            text = broad_text
            logger.info("Broad extraction produced %d chars for %s", len(text), url)

    # Prepend title for context
    if title:
        text = f"{title}\n\n{text}"

    logger.info("Scraped %d chars from %s", len(text), url)
    return text
