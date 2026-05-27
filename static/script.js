/**
 * Website Chatbot — Frontend Logic
 *
 * Handles URL loading, chat interaction, and two-tier response display.
 */

// ---------------------------------------------------------------------------
// DOM references
// ---------------------------------------------------------------------------
const urlInput    = document.getElementById("url-input");
const loadBtn     = document.getElementById("load-btn");
const statusBar   = document.getElementById("status-bar");
const statusText  = document.getElementById("status-text");
const chatArea    = document.getElementById("chat-area");
const welcomeState = document.getElementById("welcome-state");
const chatInput   = document.getElementById("chat-input");
const sendBtn     = document.getElementById("send-btn");

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
let isWebsiteLoaded = false;
let isProcessing = false;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Show a temporary error toast */
function showError(message) {
    let toast = document.querySelector(".error-toast");
    if (!toast) {
        toast = document.createElement("div");
        toast.className = "error-toast";
        document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add("show");
    setTimeout(() => toast.classList.remove("show"), 4000);
}

/** Scroll chat area to bottom */
function scrollToBottom() {
    requestAnimationFrame(() => {
        chatArea.scrollTop = chatArea.scrollHeight;
    });
}

/** Create a message bubble */
function addMessage(text, role, isFallback = false) {
    // Remove welcome state if present
    if (welcomeState) {
        welcomeState.style.display = "none";
    }

    const msg = document.createElement("div");
    msg.className = `message ${role}`;

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = role === "user" ? "U" : "AI";

    const content = document.createElement("div");
    content.className = "message-content";

    // Add fallback warning if needed
    if (isFallback && role === "assistant") {
        const warning = document.createElement("div");
        warning.className = "fallback-warning";
        warning.innerHTML = `
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/>
                <line x1="12" y1="9" x2="12" y2="13"/>
                <line x1="12" y1="17" x2="12.01" y2="17"/>
            </svg>
            <span>This answer is based on the model's general knowledge and may be outdated or inaccurate.</span>
        `;
        content.appendChild(warning);
    }

    const textNode = document.createElement("div");
    textNode.textContent = text;
    content.appendChild(textNode);

    msg.appendChild(avatar);
    msg.appendChild(content);
    chatArea.appendChild(msg);
    scrollToBottom();

    return msg;
}

/** Show typing indicator */
function showTyping() {
    const msg = document.createElement("div");
    msg.className = "message assistant";
    msg.id = "typing-msg";

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = "AI";

    const content = document.createElement("div");
    content.className = "message-content";

    const indicator = document.createElement("div");
    indicator.className = "typing-indicator";
    indicator.innerHTML = "<span></span><span></span><span></span>";
    content.appendChild(indicator);

    msg.appendChild(avatar);
    msg.appendChild(content);
    chatArea.appendChild(msg);
    scrollToBottom();
}

/** Remove typing indicator */
function hideTyping() {
    const el = document.getElementById("typing-msg");
    if (el) el.remove();
}

// ---------------------------------------------------------------------------
// Load Website
// ---------------------------------------------------------------------------
async function loadWebsite() {
    const url = urlInput.value.trim();
    if (!url) {
        showError("Please enter a website URL.");
        return;
    }

    loadBtn.disabled = true;
    loadBtn.classList.add("loading");
    loadBtn.querySelector("span").textContent = "Crawling…";

    try {
        const res = await fetch("/scrape", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ url }),
        });

        if (!res.ok) {
            const err = await res.json();
            throw new Error(err.detail || "Failed to scrape website.");
        }

        const data = await res.json();

        // Show status
        statusBar.style.display = "block";
        statusText.innerHTML = `Loaded ${data.url} — ${data.pages_crawled} pages crawled, ${data.chars.toLocaleString()} chars &nbsp;|&nbsp; <a href="/readme" target="_blank" style="color: var(--accent); text-decoration: underline;">View README</a>`;

        // Enable chat
        isWebsiteLoaded = true;
        chatInput.disabled = false;
        sendBtn.disabled = false;
        chatInput.placeholder = "Ask a question about the website…";
        chatInput.focus();

        // Clear previous messages
        const messages = chatArea.querySelectorAll(".message");
        messages.forEach(m => m.remove());
        if (welcomeState) welcomeState.style.display = "none";

        // Add system message
        addMessage(`Website loaded! Crawled ${data.pages_crawled} pages from ${data.url}. A knowledge base README has been generated. Ask me anything!`, "assistant");

    } catch (err) {
        showError(err.message);
    } finally {
        loadBtn.disabled = false;
        loadBtn.classList.remove("loading");
        loadBtn.querySelector("span").textContent = "Load Website";
    }
}

// ---------------------------------------------------------------------------
// Send Chat Message
// ---------------------------------------------------------------------------
async function sendMessage() {
    const question = chatInput.value.trim();
    if (!question || !isWebsiteLoaded || isProcessing) return;

    isProcessing = true;
    sendBtn.disabled = true;
    chatInput.value = "";
    chatInput.style.height = "auto";

    // Show user message
    addMessage(question, "user");
    showTyping();

    try {
        const res = await fetch("/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ question }),
        });

        hideTyping();

        if (!res.ok) {
            const err = await res.json();
            throw new Error(err.detail || "Failed to get response.");
        }

        const data = await res.json();
        addMessage(data.answer, "assistant", data.is_fallback);

    } catch (err) {
        hideTyping();
        showError(err.message);
    } finally {
        isProcessing = false;
        sendBtn.disabled = false;
        chatInput.focus();
    }
}

// ---------------------------------------------------------------------------
// Event Listeners
// ---------------------------------------------------------------------------

// Load button
loadBtn.addEventListener("click", loadWebsite);

// Enter on URL input
urlInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
        e.preventDefault();
        loadWebsite();
    }
});

// Send button
sendBtn.addEventListener("click", sendMessage);

// Enter on chat input (Shift+Enter for newline)
chatInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
});

// Auto-resize textarea
chatInput.addEventListener("input", () => {
    chatInput.style.height = "auto";
    chatInput.style.height = Math.min(chatInput.scrollHeight, 120) + "px";
});
