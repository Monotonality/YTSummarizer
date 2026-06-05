/* ---------------------------------------------------------------------------
   YTSummarizer frontend logic
   ---------------------------------------------------------------------------
   Plain, dependency-free JavaScript. Responsibilities:
     1. On load, check /api/health and show whether the local model is ready.
     2. On submit, POST the URL to /api/summarize and render the result.
     3. Convert the Markdown summary the model returns into safe HTML.
   ------------------------------------------------------------------------- */

// Cache the DOM nodes we touch repeatedly.
const els = {
  form: document.getElementById("form"),
  url: document.getElementById("url"),
  submit: document.getElementById("submit"),
  loading: document.getElementById("loading"),
  loadingText: document.getElementById("loading-text"),
  error: document.getElementById("error"),
  result: document.getElementById("result"),
  resultMeta: document.getElementById("result-meta"),
  summary: document.getElementById("summary"),
  status: document.getElementById("status"),
  statusText: document.getElementById("status-text"),
};

/* --- Health check ---------------------------------------------------------
   Tells the user up front whether Ollama is running and the model is pulled,
   so a failed summary later isn't a mystery. */
async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    if (data.available) {
      setStatus("ok", data.description);
    } else {
      // For the local backend this usually means the model isn't pulled.
      setStatus("bad", data.description || "Backend not ready.");
    }
  } catch {
    setStatus("bad", "Cannot reach the server.");
  }
}

// Swap the status pill's colour + text. `state` is "ok" | "bad" | "unknown".
function setStatus(state, text) {
  els.status.className = `status status--${state}`;
  els.statusText.textContent = text;
}

/* --- Form submission ------------------------------------------------------ */
els.form.addEventListener("submit", async (event) => {
  event.preventDefault(); // don't reload the page
  const url = els.url.value.trim();
  if (!url) return;

  startLoading();

  try {
    const res = await fetch("/api/summarize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });

    const data = await res.json();

    if (!res.ok) {
      // FastAPI puts our error message in `detail`.
      throw new Error(data.detail || "Something went wrong.");
    }

    renderResult(data);
  } catch (err) {
    showError(err.message);
  } finally {
    stopLoading();
  }
});

// Put the UI into the "working" state and disable the button.
function startLoading() {
  hide(els.error);
  hide(els.result);
  show(els.loading);
  els.submit.disabled = true;
  els.loadingText.textContent =
    "Fetching transcript and summarizing (long videos take longer)…";
}

function stopLoading() {
  hide(els.loading);
  els.submit.disabled = false;
}

function showError(message) {
  els.error.textContent = message;
  show(els.error);
}

/* --- Rendering the result ------------------------------------------------- */
function renderResult(data) {
  // Build the little metadata chips.
  const chips = [
    `Video: ${data.video_id}`,
    `Language: ${data.language}`,
    data.is_generated ? "Auto-captions" : "Manual captions",
    `${data.chunk_count} chunk(s)`,
    `${data.transcript_chars.toLocaleString()} chars`,
  ];
  els.resultMeta.innerHTML = chips.map((c) => `<span>${escapeHtml(c)}</span>`).join("");

  // Render the Markdown summary into HTML.
  els.summary.innerHTML = markdownToHtml(data.summary);
  show(els.result);
}

/* --- Tiny Markdown renderer ----------------------------------------------
   The model returns lightweight Markdown (headings, bold, bullets). Rather
   than pull in a library, we handle just those cases. Everything is HTML-
   escaped first so model output can never inject markup. */
function markdownToHtml(md) {
  const escaped = escapeHtml(md);
  const lines = escaped.split("\n");
  let html = "";
  let inList = false;

  const closeList = () => {
    if (inList) {
      html += "</ul>";
      inList = false;
    }
  };

  for (let line of lines) {
    const trimmed = line.trim();

    if (trimmed === "") {
      closeList();
      continue;
    }

    // Headings: ###, ##, #
    const heading = trimmed.match(/^(#{1,3})\s+(.*)$/);
    if (heading) {
      closeList();
      const level = heading[1].length;
      html += `<h${level}>${inline(heading[2])}</h${level}>`;
      continue;
    }

    // Bullet list items: "- ", "* "
    const bullet = trimmed.match(/^[-*]\s+(.*)$/);
    if (bullet) {
      if (!inList) {
        html += "<ul>";
        inList = true;
      }
      html += `<li>${inline(bullet[1])}</li>`;
      continue;
    }

    // Plain paragraph.
    closeList();
    html += `<p>${inline(trimmed)}</p>`;
  }
  closeList();
  return html;
}

// Inline formatting: **bold** and `code`.
function inline(text) {
  return text
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`(.+?)`/g, "<code>$1</code>");
}

/* --- Small helpers -------------------------------------------------------- */
function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}
function show(el) { el.classList.remove("hidden"); }
function hide(el) { el.classList.add("hidden"); }

// Kick off the health check as soon as the script loads.
checkHealth();
