const state = {
  history: [],
  isLoading: false,
  lastFailedQuery: null,
};

const els = {
  sidebar: document.getElementById("sidebar"),
  mobileMenuBtn: document.getElementById("mobileMenuBtn"),
  statusDot: document.getElementById("statusDot"),
  statusText: document.getElementById("statusText"),
  statusMeta: document.getElementById("statusMeta"),
  modelBadge: document.getElementById("modelBadge"),
  docList: document.getElementById("docList"),
  docUploadInput: document.getElementById("docUploadInput"),
  topKSelect: document.getElementById("topKSelect"),
  clearChatBtn: document.getElementById("clearChatBtn"),
  errorBanner: document.getElementById("errorBanner"),
  errorMessage: document.getElementById("errorMessage"),
  retryBtn: document.getElementById("retryBtn"),
  dismissErrorBtn: document.getElementById("dismissErrorBtn"),
  messages: document.getElementById("messages"),
  chatForm: document.getElementById("chatForm"),
  chatInput: document.getElementById("chatInput"),
  sendBtn: document.getElementById("sendBtn"),
  sendBtnText: document.getElementById("sendBtnText"),
  docModal: document.getElementById("docModal"),
  modalBackdrop: document.getElementById("modalBackdrop"),
  closeModalBtn: document.getElementById("closeModalBtn"),
  modalTitle: document.getElementById("modalTitle"),
  modalBody: document.getElementById("modalBody"),
};

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderMarkdownLite(raw) {
  const escaped = escapeHtml(raw);

  // Extract fenced code blocks first so inline formatting doesn't touch them
  const codeBlocks = [];
  let text = escaped.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_, _lang, code) => {
    const idx = codeBlocks.length;
    codeBlocks.push(`<pre><code>${code.trimEnd()}</code></pre>`);
    return `@@CODEBLOCK_${idx}@@`;
  });

  // Inline code & bold
  text = text.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  text = text.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");

  // Simple paragraphs & bullet lists
  const lines = text.split("\n");
  const htmlParts = [];
  let inList = false;

  for (const line of lines) {
    const bulletMatch = line.match(/^\s*[-*]\s+(.+)$/);
    if (bulletMatch) {
      if (!inList) {
        htmlParts.push("<ul>");
        inList = true;
      }
      htmlParts.push(`<li>${bulletMatch[1]}</li>`);
    } else {
      if (inList) {
        htmlParts.push("</ul>");
        inList = false;
      }
      if (line.trim() === "") {
        continue;
      }
      if (line.startsWith("@@CODEBLOCK_")) {
        htmlParts.push(line);
      } else {
        htmlParts.push(`<p>${line}</p>`);
      }
    }
  }
  if (inList) {
    htmlParts.push("</ul>");
  }

  let out = htmlParts.join("\n");
  codeBlocks.forEach((block, idx) => {
    out = out.replace(`@@CODEBLOCK_${idx}@@`, block);
  });
  return out;
}

function showError(message, canRetry = false) {
  els.errorMessage.textContent = message;
  els.errorBanner.classList.remove("hidden");
  els.retryBtn.classList.toggle("hidden", !canRetry);
}

function hideError() {
  els.errorBanner.classList.add("hidden");
  els.errorMessage.textContent = "";
}

function setLoading(loading) {
  state.isLoading = loading;
  els.sendBtn.disabled = loading;
  els.chatInput.disabled = loading;
  els.sendBtnText.textContent = loading ? "Thinking..." : "Send";
}

function scrollToBottom() {
  els.messages.scrollTop = els.messages.scrollHeight;
}

function removeWelcomeIfPresent() {
  const welcome = els.messages.querySelector(".welcome-card");
  if (welcome) welcome.remove();
}

function appendUserMessage(text) {
  removeWelcomeIfPresent();
  const wrapper = document.createElement("div");
  wrapper.className = "msg msg-user";
  wrapper.innerHTML = `<div class="msg-bubble">${escapeHtml(text).replaceAll("\n", "<br/>")}</div>`;
  els.messages.appendChild(wrapper);
  scrollToBottom();
}

function appendLoadingMessage() {
  const wrapper = document.createElement("div");
  wrapper.className = "msg msg-assistant";
  wrapper.id = "loadingMessage";
  wrapper.innerHTML = `
    <div class="msg-bubble">
      <div class="loading-row">
        <span class="spinner"></span>
        <span>Searching FAISS index &amp; generating grounded answer...</span>
      </div>
    </div>
  `;
  els.messages.appendChild(wrapper);
  scrollToBottom();
}

function removeLoadingMessage() {
  const el = document.getElementById("loadingMessage");
  if (el) el.remove();
}

function appendAssistantMessage(data) {
  const wrapper = document.createElement("div");
  wrapper.className = "msg msg-assistant";

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  bubble.innerHTML = renderMarkdownLite(data.answer || "");

  const meta = document.createElement("div");
  meta.className = "msg-meta";

  const statusPill = document.createElement("span");
  statusPill.className = `pill ${data.refused ? "pill-refused" : "pill-grounded"}`;
  statusPill.textContent = data.refused ? "Graceful Refusal (Out of Scope)" : "Grounded in Docs";
  meta.appendChild(statusPill);

  if (typeof data.latency_ms === "number") {
    const lat = document.createElement("span");
    lat.textContent = `${data.latency_ms} ms`;
    meta.appendChild(lat);
  }

  const seenDocs = new Set();
  for (const cit of data.citations || []) {
    if (seenDocs.has(cit.source)) continue;
    seenDocs.add(cit.source);
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "citation-chip";
    chip.textContent = `📄 ${cit.source}`;
    chip.title = `Preview ${cit.source}`;
    chip.addEventListener("click", () => openDocPreview(cit.source));
    meta.appendChild(chip);
  }

  bubble.appendChild(meta);

  if (data.retrieved_chunks && data.retrieved_chunks.length > 0) {
    const details = document.createElement("details");
    details.className = "sources-details";
    const summary = document.createElement("summary");
    summary.textContent = `Inspect ${data.retrieved_chunks.length} Retrieved Chunks (FAISS + BM25)`;
    details.appendChild(summary);

    for (const chunk of data.retrieved_chunks) {
      const card = document.createElement("div");
      card.className = "chunk-card";
      card.innerHTML = `
        <div class="chunk-head">
          <span><strong>${escapeHtml(chunk.source)}</strong> · ${escapeHtml(chunk.section)}</span>
          <span>hybrid: ${chunk.score} (dense: ${chunk.dense_score}, bm25: ${chunk.bm25_score})</span>
        </div>
        <pre class="chunk-text">${escapeHtml(chunk.text)}</pre>
      `;
      details.appendChild(card);
    }
    bubble.appendChild(details);
  }

  wrapper.appendChild(bubble);
  els.messages.appendChild(wrapper);
  scrollToBottom();
}

async function fetchHealthAndDocs() {
  try {
    const [healthRes, docsRes] = await Promise.all([
      fetch("/api/health"),
      fetch("/api/docs"),
    ]);
    if (!healthRes.ok) throw new Error("Health check failed");
    const health = await healthRes.json();

    els.modelBadge.textContent = `Model: ${health.llm_model}`;
    els.statusMeta.textContent = `${health.index.document_count} docs · ${health.index.chunk_count} chunks · ${health.index.embedding_model}`;

    if (health.llm_configured) {
      els.statusDot.className = "dot dot-ok";
      els.statusText.textContent = "RAG Pipeline & LLM Ready";
    } else {
      els.statusDot.className = "dot dot-warn";
      els.statusText.textContent = "Index Ready · Set LLM_API_KEY";
    }

    if (docsRes.ok) {
      const docsData = await docsRes.json();
      renderDocList(docsData.documents || []);
    }
  } catch (err) {
    els.statusDot.className = "dot dot-err";
    els.statusText.textContent = "Backend unreachable";
    showError(`Could not reach backend health endpoint: ${err.message}`);
  }
}

function renderDocList(docs) {
  els.docList.innerHTML = "";
  if (!docs.length) {
    els.docList.innerHTML = `<li class="doc-empty">No documents indexed yet.</li>`;
    return;
  }
  for (const doc of docs) {
    const li = document.createElement("li");
    li.className = "doc-item";
    li.innerHTML = `
      <span class="doc-name" title="${escapeHtml(doc.name)}">📄 ${escapeHtml(doc.name)}</span>
      <span class="doc-chunks">${doc.chunks} chunks</span>
    `;
    li.addEventListener("click", () => openDocPreview(doc.name));
    els.docList.appendChild(li);
  }
}

async function openDocPreview(filename) {
  try {
    const res = await fetch(`/api/docs/${encodeURIComponent(filename)}`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    const data = await res.json();
    els.modalTitle.textContent = data.name;
    els.modalBody.textContent = data.content;
    els.docModal.classList.remove("hidden");
  } catch (err) {
    showError(`Failed to open ${filename}: ${err.message}`);
  }
}

function closeModal() {
  els.docModal.classList.add("hidden");
}

async function sendQuery(queryText) {
  const trimmed = queryText.trim();
  if (!trimmed || state.isLoading) return;

  hideError();
  state.lastFailedQuery = null;
  appendUserMessage(trimmed);
  appendLoadingMessage();
  setLoading(true);

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: trimmed,
        history: state.history.slice(-6),
        top_k: Number(els.topKSelect.value || 4),
      }),
    });

    const data = await response.json().catch(() => ({}));
    removeLoadingMessage();

    if (!response.ok) {
      state.lastFailedQuery = trimmed;
      const msg = data.detail || `API call failed with HTTP ${response.status}`;
      showError(msg, true);
      return;
    }

    appendAssistantMessage(data);
    state.history.push({ role: "user", content: trimmed });
    state.history.push({ role: "assistant", content: data.answer });
  } catch (err) {
    removeLoadingMessage();
    state.lastFailedQuery = trimmed;
    showError(`Network error: ${err.message}`, true);
  } finally {
    setLoading(false);
    els.chatInput.focus();
  }
}

// Event Listeners
els.chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = els.chatInput.value;
  if (!text.trim()) return;
  els.chatInput.value = "";
  els.chatInput.style.height = "auto";
  sendQuery(text);
});

els.chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    els.chatForm.requestSubmit();
  }
});

els.chatInput.addEventListener("input", () => {
  els.chatInput.style.height = "auto";
  els.chatInput.style.height = `${Math.min(els.chatInput.scrollHeight, 150)}px`;
});

document.querySelectorAll(".prompt-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const query = btn.getAttribute("data-query");
    if (query) {
      els.sidebar.classList.remove("open");
      sendQuery(query);
    }
  });
});

els.clearChatBtn.addEventListener("click", () => {
  state.history = [];
  hideError();
  els.messages.innerHTML = `
    <div class="welcome-card">
      <h2>Conversation cleared</h2>
      <p class="welcome-hint">Ask another question grounded in the Vespera Cloud knowledge base.</p>
    </div>
  `;
});

els.retryBtn.addEventListener("click", () => {
  if (state.lastFailedQuery) {
    sendQuery(state.lastFailedQuery);
  }
});

els.dismissErrorBtn.addEventListener("click", hideError);
els.closeModalBtn.addEventListener("click", closeModal);
els.modalBackdrop.addEventListener("click", closeModal);
els.mobileMenuBtn.addEventListener("click", () => {
  els.sidebar.classList.toggle("open");
});

els.docUploadInput.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  e.target.value = "";
  if (!file) return;

  hideError();
  const formData = new FormData();
  formData.append("file", file);

  els.statusDot.className = "dot dot-loading";
  els.statusText.textContent = `Indexing ${file.name}...`;

  try {
    const res = await fetch("/api/docs/upload", {
      method: "POST",
      body: formData,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Upload failed (HTTP ${res.status})`);
    }
    await fetchHealthAndDocs();
  } catch (err) {
    showError(`Upload failed: ${err.message}`);
    await fetchHealthAndDocs();
  }
});

fetchHealthAndDocs();
