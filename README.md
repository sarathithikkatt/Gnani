# Gnani Website Chatbot

This repository contains a small FastAPI application that scrapes a website, generates a knowledge-base-style README from the scraped pages, and exposes a web-based chatbot UI that answers questions about the scraped website content using a local Ollama LLM.

## Repository Structure

- `main.py`
  - FastAPI backend entrypoint.
  - Exposes `/scrape`, `/chat`, and `/readme` endpoints.
  - Serves the frontend from `static/index.html`.
  - Enforces a scrape timeout so slow or stuck websites fail fast.

- `scraper.py`
  - Crawls a website starting from a URL.
  - Extracts internal HTML pages, filters noisy tags, and compiles page content into text.
  - Defaults to scraping only the initial page, with `max_pages` configurable in the `/scrape` request.

- `ollama_client.py`
  - Wrapper for Ollama's REST chat API.
  - Uses a retrieval-style prompt strategy with relevant content chunks instead of always sending the full README.
  - Truncates large website content to fit input limits and falls back to smaller models if memory is insufficient.
  - Uses a two-tier query strategy:
    - Tier 1: answer from scraped website content only.
    - Tier 2: fallback to general LLM knowledge if the answer is not available on the website.

- `requirements.txt`
  - Python dependencies for the project:
    - `fastapi`
    - `uvicorn[standard]`
    - `requests`
    - `beautifulsoup4`

- `static/`
  - Frontend UI assets for the chat interface.
  - Contains:
    - `index.html` — chat app layout and page structure.
    - `script.js` — frontend logic for scraping and chat requests.
    - `style.css` — UI styling.

- `data/`
  - Stores generated README files from scraped websites.
  - Example: `www_gnani_ai_README.md` contains generated content for https://www.gnani.ai.

## How It Works

1. The frontend sends a `POST /scrape` request with a website URL.
2. `main.py` calls `scraper.scrape_website()` to crawl the URL and extract page text.
3. The scraped content is compiled into a README-style document and saved under `data/`.
4. `OllamaClient` is initialized with the generated website content.
5. The frontend can then send `POST /chat` questions, which are answered using Ollama.
6. The `/readme` endpoint returns the generated README text for review.

## Running Locally

1. Create and activate a Python virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Start the app:

```bash
uvicorn main:app --reload
```

4. Open the app in your browser at `http://127.0.0.1:8000/`.

5. Make sure Ollama is running locally and available at `http://localhost:11434`.

6. The `/scrape` endpoint now defaults to a single-page crawl, but you can pass `max_pages` in the request body to expand coverage.

## Notes

- The scraper is limited to internal website links and ignores binary files like images, PDFs, and media.
- Chat responses are first attempted using scraped website content; if that content is unavailable, the app falls back to the LLM's general knowledge.
- The project is designed for rapid prototyping of website-aware chatbot interfaces.
