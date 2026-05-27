"""
FastAPI backend for the website chatbot.

Endpoints:
    POST /scrape  — Crawl a website (multi-page), generate README, and prepare chatbot.
    POST /chat    — Ask a question about the scraped website.
    GET  /readme  — View the generated README.
"""

import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from scraper import scrape_website, generate_readme
from ollama_client import OllamaClient

app = FastAPI(title="Website Chatbot")

# Directory to store generated READMEs
README_DIR = os.path.join(os.path.dirname(__file__), "data")
os.makedirs(README_DIR, exist_ok=True)


def _normalize_url(url: str) -> str:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url.rstrip("/")


def _safe_name_for_url(url: str) -> str:
    parsed = urlparse(url)
    domain = parsed.netloc
    return domain.replace(".", "_").replace(":", "_")


# ---------------------------------------------------------------------------
# In-memory state
# ---------------------------------------------------------------------------
_state: dict = {
    "client": None,      # OllamaClient instance
    "url": None,         # Currently loaded URL
    "readme": None,      # Generated README content
    "pages_count": 0,    # Number of pages crawled
    "char_count": 0,     # Number of characters in README
}


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------
class ScrapeRequest(BaseModel):
    url: str
    model: str = "llama3.1:8b"
    ollama_host: str = "http://localhost:11434"
    max_pages: int = 1


class ScrapeResponse(BaseModel):
    status: str
    url: str
    pages_crawled: int
    chars: int


class ChatRequest(BaseModel):
    question: str


class ChatResponse(BaseModel):
    answer: str
    is_fallback: bool


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------
@app.post("/scrape", response_model=ScrapeResponse)
def scrape_endpoint(req: ScrapeRequest):
    """
    Crawl a website (multiple pages), generate a README knowledge base,
    save it to disk, and prepare the chatbot context.
    """
    normalized_url = _normalize_url(req.url)

    if _state.get("url") == normalized_url and _state.get("readme") and _state.get("client"):
        return ScrapeResponse(
            status="ok",
            url=normalized_url,
            pages_crawled=_state["pages_count"],
            chars=_state["char_count"],
        )

    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(scrape_website, normalized_url, req.max_pages)
            pages = future.result(timeout=45)
    except FutureTimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Website scraping timed out. The target site may be slow or unreachable.",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Scraping failed: {e}")

    # Generate the README knowledge base
    readme_content = generate_readme(normalized_url, pages)

    # Save README to disk
    safe_name = _safe_name_for_url(normalized_url)
    readme_path = os.path.join(README_DIR, f"{safe_name}_README.md")
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(readme_content)

    # Create the Ollama client using the README as context
    client = OllamaClient(
        website_content=readme_content,
        model=req.model,
        host=req.ollama_host,
    )

    _state["client"] = client
    _state["url"] = normalized_url
    _state["readme"] = readme_content
    _state["pages_count"] = len(pages)
    _state["char_count"] = len(readme_content)

    return ScrapeResponse(
        status="ok",
        url=normalized_url,
        pages_crawled=len(pages),
        chars=len(readme_content),
    )


@app.post("/chat", response_model=ChatResponse)
def chat_endpoint(req: ChatRequest):
    """Ask a question about the scraped website."""
    client: OllamaClient | None = _state.get("client")

    if client is None:
        raise HTTPException(
            status_code=400,
            detail="No website loaded. Please scrape a URL first.",
        )

    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    try:
        answer, is_fallback = client.ask(req.question)
    except ConnectionError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))

    return ChatResponse(answer=answer, is_fallback=is_fallback)


@app.get("/readme")
def get_readme():
    """View the generated README knowledge base."""
    readme = _state.get("readme")
    if not readme:
        raise HTTPException(status_code=404, detail="No README generated yet.")
    return PlainTextResponse(readme)


# ---------------------------------------------------------------------------
# Serve the frontend
# ---------------------------------------------------------------------------
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
def serve_frontend():
    """Serve the chat UI."""
    return FileResponse("static/index.html")
