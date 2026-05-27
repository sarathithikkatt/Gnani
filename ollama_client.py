"""
Ollama REST API wrapper with two-tier querying.

Tier 1: Answer strictly from scraped website content.
Tier 2: Fallback to general LLM knowledge (flagged as potentially outdated).
"""

import re
import requests

# Sentinel string the model returns when website data doesn't have the answer
_NO_DATA_SENTINEL = "NO_DATA_AVAILABLE"

# Chunk the website knowledge base so queries only include relevant excerpts.
_CHUNK_SIZE_CHARS = 2800
_CHUNK_OVERLAP_CHARS = 400

_TIER1_SYSTEM_PROMPT = """You are a helpful assistant for a company. You have access to a curated \
knowledge base document compiled from the company's website. You must ONLY answer questions \
based on the information in this knowledge base. If the answer is not found in the \
provided data, respond with EXACTLY the text: NO_DATA_AVAILABLE

Do NOT make up information. Do NOT use external knowledge.
Do NOT add any explanation if you cannot find the answer — just respond with NO_DATA_AVAILABLE.

=== COMPANY KNOWLEDGE BASE ===
{website_content}
=== END KNOWLEDGE BASE ==="""

_TIER2_SYSTEM_PROMPT = """You are a helpful assistant. Answer the following question using your \
general knowledge. Be concise and accurate. The user originally asked this question \
about a specific company website, but the data was not available on the site. \
Provide a helpful answer from your general knowledge."""

# Limit the amount of website text included in the system prompt to avoid hitting
# Ollama memory and input-size limits.
_MAX_WEBSITE_CONTENT_CHARS = 12000

# If the configured model cannot be loaded due to memory, try smaller models.
_FALLBACK_MODELS = ["llama3.1:4b", "llama3.1:2b", "llama2-mini"]


class OllamaClient:
    """Wrapper around Ollama's chat API with two-tier querying."""

    def __init__(
        self,
        website_content: str,
        model: str = "llama3.1:8b",
        host: str = "http://localhost:11434",
        max_content_chars: int = _MAX_WEBSITE_CONTENT_CHARS,
        fallback_models: list[str] | None = None,
    ):
        """
        Initialize the Ollama client.

        Args:
            website_content: Scraped text from the target website.
            model: Ollama model name.
            host: Ollama server base URL.
            max_content_chars: Maximum chars of the website content to include.
            fallback_models: Smaller models to try if the initial model runs out of memory.
        """
        self.model = model
        self.host = host.rstrip("/")
        self.api_url = f"{self.host}/api/chat"
        self.max_content_chars = max_content_chars
        self.fallback_models = fallback_models or _FALLBACK_MODELS
        self.conversation_history: list[dict] = []

        self.website_content = self._truncate_website_content(website_content)
        self.website_chunks = self._split_into_chunks(self.website_content)

        # Build a default Tier 1 prompt for fallback use
        self._tier1_system = _TIER1_SYSTEM_PROMPT.format(
            website_content=self.website_content
        )

    def _truncate_website_content(self, website_content: str) -> str:
        if len(website_content) <= self.max_content_chars:
            return website_content

        trimmed = website_content[: self.max_content_chars].rsplit("\n", 1)[0].strip()
        return (
            f"{trimmed}\n\n"
            "[NOTE: The website knowledge base has been truncated to fit Ollama input limits.]"
        )

    def _split_into_chunks(self, text: str) -> list[str]:
        if not text:
            return []

        chunks = []
        start = 0
        length = len(text)

        while start < length:
            end = min(start + _CHUNK_SIZE_CHARS, length)
            chunk = text[start:end]

            if end < length:
                boundary = chunk.rfind("\n")
                if boundary > _CHUNK_SIZE_CHARS // 2:
                    chunk = chunk[:boundary]
                    end = start + boundary

            chunks.append(chunk.strip())
            start = end - _CHUNK_OVERLAP_CHARS
            if start < 0:
                start = 0

        return chunks

    def _tokenize(self, text: str) -> list[str]:
        return re.findall(r"\w+", text.lower())

    def _find_relevant_chunks(self, question: str) -> list[str]:
        question_tokens = set(self._tokenize(question))
        if not question_tokens or not self.website_chunks:
            return [self.website_chunks[0]] if self.website_chunks else []

        scores = []
        for chunk in self.website_chunks:
            chunk_tokens = set(self._tokenize(chunk))
            scores.append((len(question_tokens & chunk_tokens), chunk))

        scores.sort(reverse=True, key=lambda item: item[0])
        best_matches = [chunk for score, chunk in scores if score > 0]

        if not best_matches:
            return [self.website_chunks[0]] if self.website_chunks else []

        return best_matches[:2]

    def _build_tier1_prompt(self, question: str) -> str:
        relevant_chunks = self._find_relevant_chunks(question)
        content = "\n\n---\n\n".join(relevant_chunks).strip()
        if len(content) > self.max_content_chars:
            content = self._truncate_website_content(content)

        return _TIER1_SYSTEM_PROMPT.format(website_content=content)

    def _call_ollama(self, system_prompt: str, user_message: str, model_name: str | None = None) -> str:
        """
        Send a chat request to Ollama.

        Args:
            system_prompt: The system prompt to use.
            user_message: The user's question.
            model_name: Optional model override.

        Returns:
            The assistant's response text.

        Raises:
            ConnectionError: If Ollama is unreachable.
            RuntimeError: If Ollama returns an error.
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]

        try:
            response = requests.post(
                self.api_url,
                json={
                    "model": model_name or self.model,
                    "messages": messages,
                    "stream": False,
                },
                timeout=120,
            )
            response.raise_for_status()
        except requests.exceptions.ConnectionError:
            raise ConnectionError(
                f"Cannot connect to Ollama at {self.host}. "
                "Is the Ollama server running?"
            )
        except requests.exceptions.HTTPError:
            body = response.text.strip() if response is not None else ""
            detail = f": {body}" if body else ""
            raise RuntimeError(f"Ollama returned an error {response.status_code}{detail}")

        try:
            data = response.json()
        except ValueError:
            raise RuntimeError("Ollama returned invalid JSON")

        return data.get("message", {}).get("content", "").strip()

    def _is_memory_error(self, message: str) -> bool:
        return "requires more system memory" in message.lower()

    def _try_smaller_models(self, system_prompt: str, user_message: str) -> str:
        last_error = None
        for candidate in self.fallback_models:
            if candidate == self.model:
                continue
            try:
                return self._call_ollama(system_prompt, user_message, model_name=candidate)
            except RuntimeError as e:
                last_error = e
                if not self._is_memory_error(str(e)):
                    raise
        raise RuntimeError(
            "Ollama could not load any available model due to memory limits. "
            "Try a smaller model or reduce the website content size."
        )

    def ask(self, question: str) -> tuple[str, bool]:
        """
        Ask a question with two-tier fallback.

        Tier 1: Try answering from website data.
        Tier 2: If not found, fallback to general LLM knowledge.

        Args:
            question: The user's question.

        Returns:
            Tuple of (answer_text, is_fallback).
            is_fallback is True when Tier 2 was used.
        """
        # Tier 1: Website-context query using only relevant excerpts.
        tier1_system = self._build_tier1_prompt(question)
        try:
            tier1_response = self._call_ollama(tier1_system, question)
        except RuntimeError as err:
            if self._is_memory_error(str(err)):
                tier1_response = self._try_smaller_models(tier1_system, question)
            else:
                raise

        if _NO_DATA_SENTINEL in tier1_response:
            # If relevant chunking failed to answer, retry once with the full truncated content.
            if tier1_system != self._tier1_system:
                try:
                    tier1_response = self._call_ollama(self._tier1_system, question)
                except RuntimeError as err:
                    if self._is_memory_error(str(err)):
                        tier1_response = self._try_smaller_models(self._tier1_system, question)
                    else:
                        raise

        if _NO_DATA_SENTINEL in tier1_response:
            # Tier 2: General knowledge fallback
            tier2_response = self._call_ollama(_TIER2_SYSTEM_PROMPT, question)
            return tier2_response, True

        return tier1_response, False
