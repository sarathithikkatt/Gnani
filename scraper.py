"""
Website scraper module with multi-page crawling and README generation.

Fetches a URL, discovers internal links, crawls them,
and compiles all content into a structured README document.
"""

import re
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, urldefrag


# Tags that contain noise rather than content
NOISE_TAGS = [
    "script", "style", "noscript", "iframe",
    "nav", "footer", "header", "aside",
    "form", "button", "svg", "img",
]

# Tags whose text we want to extract
CONTENT_TAGS = [
    "h1", "h2", "h3", "h4", "h5", "h6",
    "p", "li", "td", "th", "span", "a",
    "blockquote", "pre", "code",
]

# Default request headers
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# File extensions to skip when discovering links
_SKIP_EXTENSIONS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp",
    ".mp4", ".mp3", ".zip", ".tar", ".gz", ".exe", ".dmg",
    ".css", ".js", ".woff", ".woff2", ".ttf", ".eot", ".ico",
}


def _fetch_page(url: str, timeout: int = 15) -> str:
    """Fetch raw HTML from a URL."""
    # Use a shorter connect timeout and a bounded read timeout so page loads don't hang indefinitely.
    response = requests.get(url, timeout=(5, timeout), headers=_HEADERS)
    response.raise_for_status()
    content_type = response.headers.get("content-type", "")
    if "text/html" not in content_type and "application/xhtml" not in content_type:
        return ""
    return response.text


def _extract_text(html: str) -> list[str]:
    """Extract meaningful text lines from HTML."""
    soup = BeautifulSoup(html, "html.parser")

    # Remove noise elements
    for tag in soup.find_all(NOISE_TAGS):
        tag.decompose()

    lines = []
    for element in soup.find_all(CONTENT_TAGS):
        text = element.get_text(separator=" ", strip=True)
        if text and len(text) > 2:
            if element.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
                level = int(element.name[1])
                prefix = "#" * level
                text = f"\n{prefix} {text}"
            lines.append(text)

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for line in lines:
        if line not in seen:
            seen.add(line)
            unique.append(line)

    return unique


def _extract_title(html: str) -> str:
    """Extract the page title from HTML."""
    soup = BeautifulSoup(html, "html.parser")
    title_tag = soup.find("title")
    if title_tag:
        return title_tag.get_text(strip=True)
    h1_tag = soup.find("h1")
    if h1_tag:
        return h1_tag.get_text(strip=True)
    return ""


def _discover_links(html: str, base_url: str, base_domain: str) -> list[str]:
    """
    Find internal links on the page (same domain only).

    Returns a list of absolute URLs.
    """
    soup = BeautifulSoup(html, "html.parser")
    links = set()

    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"].strip()

        # Skip anchors, javascript, mailto, tel
        if href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue

        # Resolve relative URLs
        full_url = urljoin(base_url, href)

        # Remove fragment
        full_url, _ = urldefrag(full_url)

        # Remove trailing slash for consistency
        full_url = full_url.rstrip("/")

        # Check same domain
        parsed = urlparse(full_url)
        if parsed.netloc and parsed.netloc != base_domain:
            continue

        # Skip non-HTML file extensions
        path_lower = parsed.path.lower()
        if any(path_lower.endswith(ext) for ext in _SKIP_EXTENSIONS):
            continue

        # Only http(s)
        if parsed.scheme not in ("http", "https"):
            continue

        links.add(full_url)

    return list(links)


def scrape_website(url: str, max_pages: int = 1, timeout: int = 15) -> dict[str, list[str]]:
    """
    Crawl a website starting from the given URL.

    Scrapes only the starting page by default. When max_pages is greater
    than 1, it may follow internal links up to max_pages total pages.
    Returns a dict mapping each page URL to its extracted text lines.

    Args:
        url: The starting URL.
        max_pages: Maximum number of pages to crawl.
        timeout: Request timeout in seconds per page.

    Returns:
        Dict of {url: [text_lines]}.

    Raises:
        ValueError: If the URL is invalid or no content could be extracted.
    """
    # Ensure URL has a scheme
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    parsed = urlparse(url)
    base_domain = parsed.netloc

    visited: set[str] = set()
    to_visit: list[str] = [url.rstrip("/")]
    pages: dict[str, list[str]] = {}

    while to_visit and len(visited) < max_pages:
        current_url = to_visit.pop(0)

        # Normalize
        current_url = current_url.rstrip("/")
        if current_url in visited:
            continue
        visited.add(current_url)

        try:
            html = _fetch_page(current_url, timeout=timeout)
            if not html:
                continue
        except Exception:
            # Skip pages that fail to load
            continue

        text_lines = _extract_text(html)
        if text_lines:
            pages[current_url] = text_lines

        # Discover more internal links
        new_links = _discover_links(html, current_url, base_domain)
        for link in new_links:
            normalized = link.rstrip("/")
            if normalized not in visited and normalized not in to_visit:
                to_visit.append(normalized)

    if not pages:
        raise ValueError(f"No text content could be extracted from {url}")

    return pages


def generate_readme(url: str, pages: dict[str, list[str]]) -> str:
    """
    Generate a structured README document from scraped pages.

    Args:
        url: The original website URL.
        pages: Dict mapping page URLs to their text lines.

    Returns:
        A markdown-formatted README string.
    """
    parsed = urlparse(url if url.startswith("http") else f"https://{url}")
    domain = parsed.netloc or url

    sections = []
    sections.append(f"# {domain} — Website Knowledge Base\n")
    sections.append(f"**Source:** {url}")
    sections.append(f"**Pages scraped:** {len(pages)}")
    total_chars = sum(len("\n".join(lines)) for lines in pages.values())
    sections.append(f"**Total content:** {total_chars:,} characters\n")
    sections.append("---\n")

    for page_url, lines in pages.items():
        # Create a section header from the URL path
        path = urlparse(page_url).path.strip("/")
        section_title = path.replace("/", " > ").replace("-", " ").replace("_", " ").title()
        if not section_title:
            section_title = "Home Page"

        sections.append(f"## 📄 {section_title}")
        sections.append(f"*Source: {page_url}*\n")
        sections.append("\n".join(lines))
        sections.append("\n---\n")

    return "\n".join(sections)
