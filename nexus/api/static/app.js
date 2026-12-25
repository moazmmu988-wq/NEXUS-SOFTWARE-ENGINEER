// NEXUS dashboard - plain JavaScript, no build step, no framework.
// Every value shown comes from /api/*; nothing is fabricated here.

const I18N = {
  ar: {
    new_chat: "محادثة جديدة",
    activity_done: "تم",
    activity_failed: "فشل",
    model_none: "لا يوجد نموذج مدرَّب بعد — اضغط هنا لتدريب واحد",
    open_failed: "تعذر فتح المحادثة",
    nav_chat: "المحادثة",
    nav_status: "الحالة",
    nav_research: "اللي اتعلمه من البحث",
    nav_stats: "الإحصاءات",
    nav_dictionaries: "القواميس",
    nav_errors: "الأخطاء",
    copy: "نسخ", copied: "اتنسخ",
    regenerate: "إعادة توليد",
    edit: "تعديل السؤال",
    from_research: "من البحث",
    from_memory: "من معرفتي",
    from_dictionary: "من القاموس",
    delete_row: "حذف",
    train_now: "درّب دلوقتي",
    running: "شغال",
    never_trained: "لسه ما اتدربش ولا مرة",
    model_ready: "النموذج الحالي", conversations: "المحادثات", workspace: "مساحة العمل",
    nav_memory: "الذاكرة", nav_sources: "المصادر", nav_learning: "التعلّم",
    nav_training: "التدريب", nav_models: "النماذج", nav_projects: "المشاريع",
    nav_lab: "المختبر", nav_settings: "الإعدادات", status: "الحالة",
    ask_placeholder: "اسأل NEXUS: ما هي القائمة في بايثون؟", send: "إرسال",
    attach: "إرفاق ملف", search_memory: "ابحث في الذاكرة", search: "بحث",
    rebuild: "إعادة بناء الفهرس", research_placeholder: "موضوع للبحث في المصادر الرسمية",
    research: "بحث وتعلّم", registered_sources: "المصادر المسجّلة",
    run_cycle: "تشغيل دورة تعلّم الآن", recent_cycles: "آخر الدورات",
    resume: "استكمال من آخر نقطة", start_training: "ابدأ التدريب",
    training_note: "التدريب يقرأ الطبقة المخزّنة فقط. قراءة الملفات ليست تدريباً.",
    runs: "سجل التجارب", teacher: "المعلّم المحلي", curriculum: "المنهج (عشرون قاموساً)", project_name: "اسم المشروع",
    project_request: "اطلب مشروعاً: أريد API لإدارة المهام مع إضافة وعرض وبحث",
    create_run: "إنشاء وتشغيل", run: "تشغيل", inbox: "مجلد الاستلام",
    ingest_now: "استلام الملفات الآن", backup: "النسخ الاحتياطي",
    export: "تصدير قاعدة المعرفة", import: "استيراد",
    empty_title: "اسأل عن أي شيء في المنهج", sources: "المصادر",
    copy: "نسخ", copied: "تم النسخ", download: "تنزيل", you: "أنت", nexus: "NEXUS",
    thinking: "جارٍ البحث في المخزن…", toggle: "English",
    no_answer: "لا أعرف", delete: "حذف", download_project: "تنزيل المشروع",
    open_file: "عرض الملف", trace: "مسار الإجابة", tier: "الطبقة", binary_file: "ملف ثنائي لا يُعرض كنص",
    uploaded: "رُفع إلى مجلد الاستلام", suggestions: ["ما هي القائمة في بايثون؟",
      "اشرح git branch", "ماذا تعرف؟", "ماذا تعلمت ومن أي مصدر؟"],
  },
  en: {
    new_chat: "New chat",
    activity_done: "done",
    activity_failed: "failed",
    model_none: "No trained model yet — click to train one",
    open_failed: "Could not open the conversation",
    nav_chat: "Chat",
    nav_status: "Status",
    nav_research: "Learned from research",
    nav_stats: "Stats",
    nav_dictionaries: "Dictionaries",
    nav_errors: "Errors",
    copy: "Copy", copied: "Copied",
    regenerate: "Regenerate",
    edit: "Edit question",
    from_research: "from research",
    from_memory: "from my memory",
    from_dictionary: "from the dictionaries",
    delete_row: "Delete",
    train_now: "Train now",
    running: "running",
    never_trained: "never trained yet",
    model_ready: "Current model", conversations: "Conversations", workspace: "Workspace",
    nav_memory: "Memory", nav_sources: "Sources", nav_learning: "Learning",
    nav_training: "Training", nav_models: "Models", nav_projects: "Projects",
    nav_lab: "Lab", nav_settings: "Settings", status: "Status",
    ask_placeholder: "Ask NEXUS: what is a list in Python?", send: "Send",
    attach: "Attach file", search_memory: "Search memory", search: "Search",
    rebuild: "Rebuild index", research_placeholder: "Topic to research in official sources",
    research: "Research and learn", registered_sources: "Registered sources",
    run_cycle: "Run a learning cycle now", recent_cycles: "Recent cycles",
    resume: "Resume from checkpoint", start_training: "Start training",
    training_note: "Training reads the stored tier only. Reading files is not training.",
    runs: "Training runs", teacher: "Local teacher", curriculum: "Curriculum (twenty dictionaries)", project_name: "Project name",
    project_request: "Ask for a project: an API for tasks with add, list and search",
    create_run: "Create and run", run: "Run", inbox: "Inbox folder",
    ingest_now: "Ingest files now", backup: "Backup",
    export: "Export knowledge database", import: "Import",
    empty_title: "Ask anything in the curriculum", sources: "Sources",
    copy: "Copy", copied: "Copied", download: "Download", you: "You", nexus: "NEXUS",
    thinking: "Searching the store…", toggle: "العربية",
    no_answer: "I don't know", delete: "Delete", download_project: "Download project",
    open_file: "Open file", trace: "Answer path", tier: "tier", binary_file: "binary file, not shown as text",
    uploaded: "uploaded to the inbox", suggestions: ["What is a list in Python?",
      "Explain git branch", "What do you know?", "What did you learn, and from where?"],
  },
};

const $ = (id) => document.getElementById(id);
const state = { lang: localStorage.getItem("nexus-lang") || "ar", ui: {}, conversations: [],
                currentId: null, pendingFiles: [] };

function t(key) { return (I18N[state.lang] || I18N.ar)[key] || key; }

async function api(path, options) {
  const response = await fetch(path, Object.assign({headers: {"Content-Type": "application/json"}}, options));
  if (!response.ok) {
    let detail = response.statusText;
    try { detail = (await response.json()).detail || detail; } catch (e) {}
    throw new Error(detail);
  }
  return response.json();
}

// ---------------------------------------------------------------- i18n
function _themeBackground(theme) {
  const probe = document.createElement("div");
  probe.setAttribute("data-theme", theme);
  probe.style.cssText = "position:fixed;left:-9999px;top:0;width:1px;height:1px;background:var(--bg)";
  document.body.appendChild(probe);
  const colour = getComputedStyle(probe).backgroundColor;
  probe.remove();
  return colour;
}

function _reducedMotion() {
  return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

// The switch sweeps the whole screen: the incoming theme opens from the bottom
// edge as a growing circle, so header, sidebar and composer change together with
// no flash of the old theme. View Transitions where supported, a wipe otherwise.
function applyTheme(theme, options) {
  const forced = new URLSearchParams(location.search).get("theme");
  const next = theme || forced || localStorage.getItem("nexus-theme") ||
    (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const animate = !(options && options.instant) && !_reducedMotion();
  const commit = () => {
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("nexus-theme", next);
    const button = $("theme-toggle");
    if (button) button.textContent = next === "dark" ? "☀" : "◐";
  };
  if (!animate) { commit(); return; }

  if (document.startViewTransition) {
    const transition = document.startViewTransition(commit);
    transition.ready.then(() => {
      const x = window.innerWidth * 0.82;          // starts from the lower corner
      const y = window.innerHeight;
      const radius = Math.hypot(Math.max(x, window.innerWidth - x), y) + 80;
      document.documentElement.animate(
        { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
        { duration: 900, easing: "cubic-bezier(.22,.61,.36,1)",
          pseudoElement: "::view-transition-new(root)" });
    }).catch(() => {});
    return;
  }

  // Fallback: a sheet of the incoming background colour wipes up over everything.
  const sheet = document.createElement("div");
  sheet.className = "theme-sweep";
  sheet.style.background = _themeBackground(next);
  document.body.appendChild(sheet);
  const animation = sheet.animate(
    [{ transform: "translateY(100%)" }, { transform: "translateY(0)" }],
    { duration: 340, easing: "cubic-bezier(.3,.7,.2,1)", fill: "forwards" });
  animation.onfinish = () => {
    commit();
    const fade = sheet.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 220, fill: "forwards" });
    fade.onfinish = () => sheet.remove();
  };
}

function applyLang() {
  const dict = I18N[state.lang];
  document.documentElement.lang = state.lang;
  document.documentElement.dir = state.lang === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    if (dict[el.dataset.i18n]) el.textContent = dict[el.dataset.i18n];
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    if (dict[el.dataset.i18nPlaceholder]) el.placeholder = dict[el.dataset.i18nPlaceholder];
  });
  $("lang-toggle").textContent = dict.toggle;
  renderMessages();
}

$("lang-toggle").addEventListener("click", () => {
  state.lang = state.lang === "ar" ? "en" : "ar";
  localStorage.setItem("nexus-lang", state.lang);
  applyLang();
});

// ---------------------------------------------------------------- markdown-lite
function escapeHtml(text) {
  return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function renderMarkdown(text) {
  const parts = String(text).split(/```/);
  let html = "";
  parts.forEach((chunk, index) => {
    if (index % 2 === 1) {
      const lines = chunk.replace(/^\n/, "").split("\n");
      let lang = "";
      if (lines[0] && !lines[0].includes(" ") && lines[0].length < 20) lang = lines.shift();
      const code = lines.join("\n").replace(/\n$/, "");
      html += codeBlock(code, lang || "text");
    } else {
      html += textBlock(chunk);
    }
  });
  return html;
}

function textBlock(chunk) {
  const lines = chunk.split("\n");
  let html = "", list = null, paragraph = [];
  const flushParagraph = () => {
    if (paragraph.length) {
      html += `<p>${inline(paragraph.join(" "))}</p>`;
      paragraph = [];
    }
  };
  const flushList = () => {
    if (list) { html += `</${list}>`; list = null; }
  };
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) { flushParagraph(); flushList(); continue; }
    const bullet = line.match(/^[-*•]\s+(.*)$/);
    const numbered = line.match(/^\d+[.)]\s+(.*)$/);
    if (bullet || numbered) {
      flushParagraph();
      const kind = bullet ? "ul" : "ol";
      if (list !== kind) { flushList(); html += `<${kind}>`; list = kind; }
      html += `<li>${inline((bullet || numbered)[1])}</li>`;
      continue;
    }
    if (line.startsWith(">")) { flushParagraph(); flushList(); html += `<blockquote>${inline(line.slice(1))}</blockquote>`; continue; }
    if (line.startsWith("###")) { flushParagraph(); flushList(); html += `<h4>${inline(line.replace(/^#+\s*/, ""))}</h4>`; continue; }
    paragraph.push(line);
  }
  flushParagraph(); flushList();
  return html;
}

function isolatePaths(html) {
  return html.replace(/(^|[\s(])(\/[\w./-]+|[\w-]+\.(?:py|js|c|cpp|go|rb|php|sh|html|css|java))\b/g,
    (all, lead, token) => `${lead}<bdi dir="ltr">${token}</bdi>`);
}

function inline(text) {
  let out = escapeHtml(text);
  out = out.replace(/`([^`]+)`/g, '<code class="inline">$1</code>');
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/\[(\d+)\]/g, "<sup>[$1]</sup>");
  return out;
}

function codeBlock(code, lang) {
  const id = "code-" + Math.random().toString(36).slice(2, 9);
  setTimeout(() => {
    const el = document.getElementById(id);
    if (!el) return;
    el.querySelector(".copy").addEventListener("click", async () => {
      await navigator.clipboard.writeText(code);
      el.querySelector(".copy").textContent = t("copied");
    });
    el.querySelector(".dl").addEventListener("click", () => downloadText(code, `nexus-${lang}.txt`));
  }, 0);
  return `<div class="code-block" id="${id}">
    <div class="code-head"><span>${escapeHtml(lang)}</span>
      <span class="actions">
        <button class="copy small">${t("copy")}</button>
        <button class="dl small">${t("download")}</button>
      </span></div>
    <pre><code>${escapeHtml(code)}</code></pre></div>`;
}

function downloadText(text, filename) {
  const blob = new Blob([text], {type: "text/plain;charset=utf-8"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

// ---------------------------------------------------------------- chat
function renderMessages() {
  const box = $("messages");
  if (!box) return;
  if (!state.messages || !state.messages.length) {
    box.innerHTML = `<div class="empty-state"><h2>${escapeHtml(t("empty_title"))}</h2>
      <p class="muted">${escapeHtml(t("training_note"))}</p>
      <div class="suggestions">${t("suggestions").map((s) =>
        `<button class="ghost small" data-suggest="${escapeHtml(s)}">${escapeHtml(s)}</button>`).join("")}</div></div>`;
    box.querySelectorAll("[data-suggest]").forEach((btn) => {
      btn.addEventListener("click", () => { $("input").value = btn.dataset.suggest; sendMessage(); });
    });
    return;
  }
  box.innerHTML = "";
  for (const message of state.messages) {
    const turn = document.createElement("div");
    turn.className = "turn " + (message.role === "user" ? "user" : "assistant");
    const who = document.createElement("div");
    who.className = "who";
    who.textContent = message.role === "user" ? t("you") : t("nexus");
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = message.role === "user"
      ? isolatePaths(escapeHtml(message.content || ""))
      : renderMarkdown(message.content || "");
    turn.append(who, bubble);
    if (message.role !== "user") {
      const actions = document.createElement("div");
      actions.className = "msg-actions";
      const copyBtn = document.createElement("button");
      copyBtn.className = "ghost small";
      copyBtn.textContent = t("copy");
      copyBtn.addEventListener("click", async () => {
        await navigator.clipboard.writeText(message.content || "");
        copyBtn.textContent = t("copied");
        setTimeout(() => { copyBtn.textContent = t("copy"); }, 1500);
      });
      const regenBtn = document.createElement("button");
      regenBtn.className = "ghost small";
      regenBtn.textContent = t("regenerate");
      regenBtn.addEventListener("click", () => regenerateAnswer(regenBtn));
      actions.append(copyBtn, regenBtn);
      turn.appendChild(actions);
    } else {
      const actions = document.createElement("div");
      actions.className = "msg-actions";
      const editBtn = document.createElement("button");
      editBtn.className = "ghost small";
      editBtn.textContent = t("edit");
      editBtn.addEventListener("click", () => editQuestion(message));
      actions.appendChild(editBtn);
      turn.appendChild(actions);
    }
    if (message.role !== "user" && message.route) {
      const badge = document.createElement("span");
      badge.className = "route-badge";
      badge.textContent = message.route === "research-web" ? t("from_research")
        : message.route === "conversation" ? ""
        : (message.route === "corpus-entry" || message.route === "lexicon-only")
          ? t("from_dictionary") : t("from_memory");
      if (badge.textContent) turn.appendChild(badge);
    }
    if (message.run) {
      bubble.innerHTML = runCard(message.run);
      turn.append(bubble);
    }
    if (state.ui.show_sources && message.sources && message.sources.length) {
      const sources = document.createElement("div");
      sources.className = "sources";
      sources.innerHTML = message.sources.map((s) => {
        const label = `[${s.n}] ${s.title || ""} · ${s.source || ""} · ${s.tier || ""}` +
          (s.license ? ` · ${s.license}` : "");
        if (s.file) {
          return `<a class="source-card" href="#" data-view="${escapeHtml(s.file)}">
                    <span class="src-n">${s.n}</span>
                    <span class="src-title">${escapeHtml(s.title || "")}</span>
                    <span class="src-meta">${escapeHtml(s.source || "")}${s.license ? " · " + escapeHtml(s.license) : ""}</span>
                  </a>`;
        }
        return s.url
          ? `<a class="source-card" href="${escapeHtml(s.url)}" target="_blank" rel="noopener">
               <span class="src-n">${s.n}</span>
               <span class="src-title">${escapeHtml(s.title || "")}</span>
               <span class="src-meta">${escapeHtml(s.source || "")}${s.license ? " · " + escapeHtml(s.license) : ""}</span>
             </a>`
          : `<div class="source-card plain"><span class="src-n">${s.n}</span>
               <span class="src-title">${escapeHtml(s.title || "")}</span></div>`;
      }).join("");
      sources.querySelectorAll("[data-view]").forEach((link) => {
        link.addEventListener("click", (event) => { event.preventDefault(); openViewer(link.dataset.view); });
      });
      turn.appendChild(sources);
    }
    if (state.ui.show_retrieval_trace && message.role !== "user" && (message.route || message.sources)) {
      const trace = document.createElement("div");
      trace.className = "trace";
      const tiers = [...new Set((message.sources || []).map((s) => s.tier).filter(Boolean))];
      const meter = message.metrics ? ` · ${message.metrics.seconds}s · ${message.metrics.peak_kb}KB` : "";
      const retrieved = (message.retrieval || []).slice(0, 3)
        .map((item) => `${escapeHtml(item.title)} (${item.score})`).join(" · ");
      trace.innerHTML = `${escapeHtml(t("trace"))}: ${escapeHtml(message.trace || message.route || "-")}` +
        (tiers.length ? ` · ${escapeHtml(t("tier"))}: <span class="tier">${escapeHtml(tiers.join(", "))}</span>` : "") +
        escapeHtml(meter) + (retrieved ? `<br>${retrieved}` : "");
      turn.appendChild(trace);
    }
    if (message.attachments && message.attachments.length) {
      const chips = document.createElement("div");
      chips.className = "chips";
      chips.innerHTML = message.attachments.map((a) =>
        `<button class="chip" data-view="${escapeHtml(a.path || "")}">
           📄 ${escapeHtml(a.name || a.title || "file")}</button>`).join("");
      chips.querySelectorAll("[data-view]").forEach((btn) => {
        btn.addEventListener("click", () => openViewer(btn.dataset.view));
      });
      turn.appendChild(chips);
    }
    box.appendChild(turn);
  }
  box.scrollTop = box.scrollHeight;
}

async function loadConversations() {
  if (!state.ui.persist_conversations) return;
  const data = await api("/api/conversations");
  state.conversations = data.conversations || [];
  const list = $("conversation-list");
  list.innerHTML = "";
  for (const conversation of state.conversations) {
    const row = document.createElement("div");
    row.className = "conv-item" + (conversation.id === state.currentId ? " active" : "");
    row.setAttribute("role", "button");
    row.setAttribute("tabindex", "0");
    row.dataset.conversation = String(conversation.id);
    row.innerHTML = `<span class="conv-title">${escapeHtml(conversation.title)}</span>
                     <button type="button" class="del" title="${t("delete")}"
                             aria-label="${t("delete")}">✕</button>`;
    const open = () => { openConversation(conversation.id).catch((error) => showOpenError(error)); };
    row.addEventListener("click", (event) => {
      if (event.target.closest(".del")) {
        event.stopPropagation();
        removeConversation(conversation.id).catch((error) => showOpenError(error));
        return;
      }
      open();
    });
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(); }
    });
    list.appendChild(row);
  }
}

async function newConversation() {
  state.messages = [];
  state.currentId = null;
  $("messages").innerHTML = "";
  renderMessages();
  if (state.ui.persist_conversations) {
    const created = await api("/api/conversations", {method: "POST", body: JSON.stringify({})});
    state.currentId = created.id;
    await loadConversations();
  }
}

async function openConversation(id) {
  const data = await api(`/api/conversations/${id}`);
  state.currentId = id;
  state.messages = data.messages || [];
  closeSidebar();
  renderMessages();
  loadConversations();
  restoreDraft();
}

// On a phone the sidebar is a drawer; leaving it open after a tap hides the chat
// he just asked for, which reads as "the tap did nothing".
function closeSidebar() {
  const sidebar = $("sidebar");
  if (sidebar) sidebar.classList.remove("open");
  const scrim = $("sidebar-scrim");
  if (scrim) scrim.hidden = true;
}

function showOpenError(error) {
  state.messages = [{role: "assistant",
    content: `${t("open_failed")}: ${error && error.message ? error.message : error}`}];
  renderMessages();
}

async function removeConversation(id) {
  await api(`/api/conversations/${id}`, {method: "DELETE"});
  if (state.currentId === id) { state.currentId = null; state.messages = []; renderMessages(); }
  loadConversations();
}

function runCard(result) {
  const ok = !!result.ok;
  const kind = ok ? "ok" : "fail";
  const code = result.exit_code === undefined ? "" : ` · exit ${result.exit_code}`;
  const duration = result.duration_ms === undefined ? "" : ` · ${(result.duration_ms / 1000).toFixed(2)}s`;
  const stdout = (result.stdout || "").trim();
  const stderr = (result.stderr || "").trim();
  const preview = result.url
    ? `<div class="label">${escapeHtml(result.note_ar || "")}</div>
       <div class="label">${escapeHtml(result.url)}</div>
       <iframe src="${escapeHtml(result.url)}" sandbox="allow-scripts" title="preview"></iframe>`
    : "";
  return `<details class="run-card"${ok ? "" : " open"}>
    <summary><span class="badge ${kind}">${ok ? "نجح" : "فشل"}</span>
      <span>${escapeHtml(result.language || result.runtime || "")}${escapeHtml(code)}${escapeHtml(duration)}</span></summary>
    ${result.command_used ? `<div><span class="label">command:</span> ${escapeHtml(result.command_used)}</div>` : ""}
    ${result.reason_ar ? `<div class="label">${escapeHtml(result.reason_ar)}</div>` : ""}
    ${stdout ? `<pre><span class="label">stdout</span>\n${escapeHtml(stdout)}</pre>` : ""}
    ${stderr ? `<pre><span class="label">stderr</span>\n${escapeHtml(stderr)}</pre>` : ""}
    ${preview}
  </details>`;
}

async function runRequestedFile(text) {
  const match = text.match(/^(?:\/run|شغّل|شغل)\s+(.+)$/i);
  if (!match) return false;
  const path = match[1].trim();
  const result = await api("/api/run", {method: "POST", body: JSON.stringify({file: path})});
  state.messages.push({role: "assistant", content: "", run: result});
  showActivityResult(result);
  renderMessages();
  return true;
}

let activityTimer = null;
async function pollActivity() {
  const strip = $("activity-strip");
  if (!strip) return;
  let snapshot = null;
  try {
    snapshot = await api(`/api/activity?lang=${state.lang}`);
  } catch (error) {
    strip.hidden = false;
    strip.className = "activity-strip error";
    $("activity-text").textContent = `${t("activity_failed")}: ${error.message || error}`;
    return;
  }
  if (snapshot && snapshot.busy) {
    strip.hidden = false;
    strip.className = "activity-strip";
    $("activity-text").textContent = snapshot.activities
      .map((item) => `${item.label}${item.detail ? ` · ${item.detail}` : ""} · ${item.seconds}s`).join("   |   ");
    state.wasBusy = true;
    return;
  }
  if (state.wasBusy) {
    state.wasBusy = false;
    strip.hidden = false;
    strip.className = "activity-strip done";
    $("activity-text").textContent = t("activity_done");
    setTimeout(() => { if (!state.wasBusy) strip.hidden = true; }, 4000);
    return;
  }
  if (!strip.classList.contains("error")) strip.hidden = true;
}

function showActivityResult(result) {
  const strip = $("activity-strip");
  if (!strip || !result) return;
  strip.hidden = false;
  if (result.ok) {
    strip.className = "activity-strip done";
    $("activity-text").textContent = `${t("activity_done")} · ${result.language || ""}`;
  } else {
    strip.className = "activity-strip error";
    $("activity-text").textContent = result.reason_ar || result.stderr || t("activity_failed");
  }
}

async function sendMessage() {
  const input = $("input");
  let text = input.value.trim();
  if (!text) {
    // an image or file alone is still a message; the answer says plainly what I can read
    const files = state.pendingFiles || [];
    if (!files.length) return;
    text = files.join(" ");
  }
  input.value = "";
  input.style.height = "auto";
  state.messages = state.messages || [];
  state.messages.push({role: "user", content: text});
  if (await runRequestedFile(text)) return;
  const placeholder = {role: "assistant", content: t("thinking")};
  state.messages.push(placeholder);
  renderMessages();

  if (!state.ui.persist_conversations) {
    const result = await api("/api/chat", {method: "POST", body: JSON.stringify({question: text, lang: state.lang})});
    placeholder.sources = result.sources;
    placeholder.route = result.route;
    await revealInto(placeholder, result.answer);
    renderMessages();
    return;
  }

  if (!state.currentId) {
    const created = await api("/api/conversations", {method: "POST", body: JSON.stringify({})});
    state.currentId = created.id;
  }
  if (state.ui.stream_answers) {
    await streamAnswer(text, placeholder);
  } else {
    const data = await api(`/api/conversations/${state.currentId}/messages`, {
      method: "POST", body: JSON.stringify({content: text, lang: state.lang})});
    placeholder.sources = data.message.sources;
    placeholder.attachments = data.message.attachments;
    placeholder.route = data.message.route;
    placeholder.trace = data.message.trace || (data.result ? data.result.trace : null);
    placeholder.metrics = data.result ? data.result.metrics : null;
    placeholder.retrieval = data.result ? data.result.retrieval : null;
    await revealInto(placeholder, data.message.content);
    renderMessages();
  }
  loadConversations();
}

function streamAnswer(text, placeholder) {
  return new Promise((resolve) => {
    placeholder.content = "";
    const url = `/api/chat/stream?question=${encodeURIComponent(text)}&lang=${state.lang}` +
                (state.currentId ? `&conversation_id=${state.currentId}` : "");
    const source = new EventSource(url);
    source.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      if (payload.delta) { placeholder.content += payload.delta; renderMessages(); }
      if (payload.done) {
        placeholder.sources = payload.sources || [];
        source.close();
        renderMessages();
        resolve();
      }
    };
    source.onerror = () => { source.close(); resolve(); };
  });
}

// ---------------------------------------------------------------- files
$("file-input").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  const buffer = await file.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  try {
    const uploaded = await api("/api/upload", {method: "POST",
      body: JSON.stringify({filename: file.name, content_base64: btoa(binary)})});
    state.pendingFiles.push(file.name);
    const row = $("attach-row");
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = uploaded && uploaded.kind === "image"
      ? `${file.name} · ${state.lang === "en" ? "image (not readable yet)" : "صورة (مش بقراها لسه)"}`
      : `${file.name} · ${t("uploaded")}`;
    row.appendChild(chip);
  } catch (error) {
    alert(error.message);
  }
  event.target.value = "";
});

$("send").addEventListener("click", sendMessage);
if ($("train-btn")) $("train-btn").addEventListener("click", startTraining);
if ($("train-stop")) $("train-stop").addEventListener("click", async () => {
  await api("/api/train/stop", {method: "POST", body: JSON.stringify({})});
  $("train-result").textContent = "طلب إيقاف التدريب اتسجل — هيقف بعد الخطوة الحالية.";
});
if ($("train-progress")) pollTraining();
const convSearch = $("conversation-search");
if (convSearch) convSearch.addEventListener("input", (event) => searchConversations(event.target.value));
const exportChat = $("export-chat");
if (exportChat) exportChat.addEventListener("click", () => {
  if (!state.currentId) return;
  window.location = `/api/conversations/${state.currentId}/export`;
});
const ingestStart = $("ingest-start");
if (ingestStart) ingestStart.addEventListener("click", async () => {
  const result = await api("/api/ingest/start", {method: "POST", body: JSON.stringify({})});
  const msg = $("ingest-msg");
  if (msg) {
    msg.hidden = false;
    msg.className = "ingest-msg " + (result.started ? "ok" : "bad");
    msg.textContent = result.started ? "بدأ الاستيراد في السيرفر — هيكمل حتى لو قفلت الصفحة."
                                     : (result.reason_ar || "مفيش مساحة كفاية");
  }
  loadIngest();
});
const ingestStep = $("ingest-step");
if (ingestStep) ingestStep.addEventListener("click", async () => {
  const msg = $("ingest-msg");
  const result = await api("/api/ingest/step", {method: "POST", body: JSON.stringify({rows: 40})});
  if (msg) {
    msg.hidden = false;
    msg.className = "ingest-msg " + (result.pulled ? "ok" : "bad");
    msg.textContent = result.pulled ? `اتسحب ${result.pulled} صف واتخزن ${result.chunks} مقاطع.`
                                    : (result.reason_ar || "مفيش نتيجة");
  }
  loadIngest();
});
const ingestAmount = $("ingest-amount");
if (ingestAmount) ingestAmount.addEventListener("click", async () => {
  const rows = Number(($("ingest-rows") || {}).value) || 200;
  const msg = $("ingest-msg");
  const result = await api("/api/ingest/step", {method: "POST", body: JSON.stringify({rows})});
  if (msg) {
    msg.hidden = false;
    msg.className = "ingest-msg " + (result.pulled ? "ok" : "bad");
    msg.textContent = result.pulled
      ? `اتسحب ${result.pulled} صف واتخزن ${result.chunks} مقاطع.`
      : (result.reason_ar || "مفيش نتيجة");
  }
  loadIngest();
});
const ingestStop = $("ingest-stop");
if (ingestStop) ingestStop.addEventListener("click", async () => {
  await api("/api/ingest/stop", {method: "POST", body: JSON.stringify({})});
  loadIngest();
});
const zipBtn = $("zip-btn");
if (zipBtn) zipBtn.addEventListener("click", () => { window.location = "/api/backup/export"; });
const dictBtn = $("dict-search-btn");
if (dictBtn) dictBtn.addEventListener("click", loadDictionaries);
const dictInput = $("dict-search");
if (dictInput) dictInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") loadDictionaries();
});
const fontSize = $("font-size");
if (fontSize) {
  const saved = localStorage.getItem("nexus-font") || "15";
  fontSize.value = saved;
  document.documentElement.style.setProperty("--font-size", saved + "px");
  $("font-size-value").textContent = saved;
  fontSize.addEventListener("input", (event) => {
    const value = event.target.value;
    localStorage.setItem("nexus-font", value);
    document.documentElement.style.setProperty("--font-size", value + "px");
    $("font-size-value").textContent = value;
  });
}
$("input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); sendMessage(); }
});
$("input").addEventListener("input", (event) => {
  scheduleDraftSave();
  event.target.style.height = "auto";
  event.target.style.height = Math.min(event.target.scrollHeight, window.innerHeight * 0.4) + "px";
});
$("new-chat").addEventListener("click", newConversation);
$("sidebar-toggle").addEventListener("click", () => {
  const sidebar = $("sidebar");
  sidebar.classList.toggle("open");
  const scrim = $("sidebar-scrim");
  if (scrim) scrim.hidden = !sidebar.classList.contains("open");
});
const scrimEl = $("sidebar-scrim");
if (scrimEl) scrimEl.addEventListener("click", closeSidebar);


// ---------------------------------------------------------------- pages
async function loadResearch() {
  const box = $("research-list");
  if (!box) return;
  const data = await api("/api/research/items");
  box.innerHTML = "";
  if (!data.items.length) {
    box.innerHTML = `<p class="muted">لسه مفيش حاجة جاية من البحث.</p>`;
    return;
  }
  for (const item of data.items) {
    const el = document.createElement("div");
    el.className = "card";
    el.innerHTML = `<h4>${escapeHtml(item.title)}</h4>
      <div class="meta">${escapeHtml(item.source_name || "")} · ${escapeHtml(item.license || "")}</div>
      <div class="body">${escapeHtml(item.preview || "")}…</div>
      <div class="row"><a class="chip" href="${escapeHtml(item.url || "#")}" target="_blank" rel="noopener">المصدر</a></div>`;
    const del = document.createElement("button");
    del.className = "ghost small danger";
    del.textContent = t("delete_row");
    del.addEventListener("click", async () => {
      if (!confirm("تحذف المادة دي من اللي هيتدرب عليه؟")) return;
      await api(`/api/research/items/${item.id}`, {method: "DELETE"});
      loadResearch();
    });
    el.querySelector(".row").appendChild(del);
    box.appendChild(el);
  }
}

async function loadStats() {
  const box = $("stats-body");
  if (!box) return;
  const stats = await api("/api/stats");
  const tiers = stats.tiers || {};
  const rows = [
    ["الأسئلة", stats.questions], ["الإجابات", stats.answers],
    ["إجابات من البحث", stats.answered_from_research],
    ["مواد من البحث", stats.research_items],
    ["المخزّن", tiers.stored || 0], ["المفهوم", tiers.understood || 0],
    ["المقروء", tiers.learned || 0],
    ["جلسات التدريب", stats.training_runs], ["المحادثات", stats.conversations],
  ];
  box.innerHTML = rows.map(([label, value]) =>
    `<div class="stat"><span class="stat-value">${value || 0}</span>
       <span class="stat-label">${escapeHtml(label)}</span></div>`).join("");
}

async function loadDictionaries() {
  const box = $("dict-results");
  if (!box) return;
  const q = ($("dict-search") || {}).value || "";
  const data = await api(`/api/curriculum/search?q=${encodeURIComponent(q)}&limit=30`);
  box.innerHTML = data.results.length ? "" : `<p class="muted">مفيش نتائج.</p>`;
  for (const item of data.results) {
    const el = document.createElement("div");
    el.className = "card";
    el.innerHTML = `<h4>${escapeHtml(item.term_ar)} / ${escapeHtml(item.term_en)}</h4>
      <div class="meta">${escapeHtml(item.dictionary || "")}</div>
      <div class="body">${escapeHtml(item.definition_short || "")}</div>`;
    box.appendChild(el);
  }
}

async function loadErrors() {
  const box = $("errors-body");
  if (!box) return;
  const data = await api("/api/errors");
  const parts = [];
  if (data.app_errors && data.app_errors.length) {
    parts.push(`<h4>أخطاء التطبيق</h4>` + data.app_errors.map((e) =>
      `<div class="card"><div class="meta">${escapeHtml(e.at || "")}</div>
        <div class="body">${escapeHtml(e.message || "")}</div></div>`).join(""));
  }
  if (data.failed_commands && data.failed_commands.length) {
    parts.push(`<h4>أوامر فشلت في المختبر</h4>` + data.failed_commands.map((e) =>
      `<div class="card"><div class="meta">${escapeHtml(e.started_at || "")} · exit ${e.exit_code}</div>
        <div class="body">${escapeHtml((e.command || "").slice(0, 200))}<br>${escapeHtml((e.stderr || "").slice(0, 300))}</div></div>`).join(""));
  }
  if (data.rejected_items && data.rejected_items.length) {
    parts.push(`<h4>مواد اترفضت</h4>` + data.rejected_items.map((e) =>
      `<div class="card"><div class="meta">#${e.item_id} · ${escapeHtml(e.at || "")}</div>
        <div class="body">${escapeHtml(e.reason || "")}</div></div>`).join(""));
  }
  box.innerHTML = parts.length ? parts.join("") : `<p class="muted">مفيش أخطاء مسجّلة.</p>`;
}

let ingestTimer = null;
async function loadIngest() {
  const box = $("ingest-status");
  if (!box) return;
  const data = await api("/api/ingest/status").catch(() => null);
  if (!data) return;
  const budget = data.budget || {};
  const totals = data.totals || {mb: 0, rows: 0, chunks: 0};
  const cap = budget.budget_mb || 4096;
  const percent = Math.min(100, Math.round((totals.mb / cap) * 100));
  if ($("ingest-fill")) {
    // 8 MB against 4 GB is 0.2% and looks broken; keep a visible sliver, the
    // numbers underneath stay exact.
    const shown = totals.mb > 0 ? Math.max(2, percent) : 0;
    $("ingest-fill").style.width = `${shown}%`;
  }
  const gb = (mb) => (mb / 1024).toFixed(2) + " GB";
  if ($("ingest-numbers")) {
    $("ingest-numbers").textContent =
      `اتسحب ${totals.mb} MB (${gb(totals.mb)}) من ${cap} MB (${gb(cap)}) · ` +
      `فاضل ${Math.max(0, cap - totals.mb).toFixed(1)} MB (${gb(Math.max(0, cap - totals.mb))}) · ` +
      `على الجهاز ${gb(budget.free_mb || 0)}` +
      (budget.df_free_mb != null ? ` (df: ${gb(budget.df_free_mb)})` : "") +
      ` · ${totals.rows} صف · ${totals.chunks} مقاطع`;
  }
  if ($("ingest-phase")) {
    const phase = data.phase || {};
    const session = data.session || {};
    const worker = data.worker_alive
      ? "العامل شغال دلوقتي"
      : (data.running ? "العامل مش شغال" : "مفيش استيراد شغال");
    $("ingest-phase").textContent =
      `${phase.phase || "متوقف"}${phase.detail ? " · " + phase.detail : ""} · ${worker}` +
      (session.started_at ? ` · الجلسة دي: ${session.mb || 0} من ${session.cap_mb || 25} ميجا` : "");
    $("ingest-phase").className = "ingest-phase" + (data.worker_alive ? " live" : "");
  }
  if ($("ingest-fetch")) {
    const fetchInfo = data.last_fetch || {};
    $("ingest-fetch").textContent = fetchInfo.url
      ? `آخر طلب لـ Hugging Face: ${fetchInfo.status} · ${(fetchInfo.bytes / 1024).toFixed(1)} KB · ${fetchInfo.ms} ms · ${fetchInfo.at}\n${fetchInfo.url}`
      : "لسه مفيش طلب اتبعت لـ Hugging Face.";
  }
  const jobs = (data.jobs || []).map((job) =>
    `${job.source_key}: ${job.rows_done} صف · ${job.chunks_done} مقاطع · ${(job.bytes_done / 1024 / 1024).toFixed(1)} MB · ${
      job.status === "waiting" ? "مستني المصدر (تحديد سرعة)" : job.status}` +
    (job.last_error ? ` · ${job.last_error.slice(0, 60)}` : "")).join("<br>");
  box.innerHTML = (budget.within_budget ? "" :
      `<strong>وصل للحد ${gb(cap)} — وقف لحد ما تفضى مساحة.</strong><br>`) +
    (jobs || "لسه مبدأش.") + (data.worker_alive ? "<br>العامل شغال في السيرفر — مش في الصفحة." : "");
  clearTimeout(ingestTimer);
  if (data.worker_alive) ingestTimer = setTimeout(loadIngest, 2000);
}

async function loadDisk() {
  const box = $("disk-report");
  if (!box) return;
  const data = await api("/api/disk");
  const mb = (bytes) => `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  box.innerHTML = `المساحة المستخدمة: ${data.total_mb} MB · قاعدة المعرفة ${mb(data.databases.knowledge || 0)}
    · التدريب ${mb(data.databases.training || 0)} · التطبيق ${mb(data.databases.app || 0)}
    · ملفات معرفة: ${data.knowledge_files} · المتاح على الجهاز: ${data.disk.free_human}`;
}

async function regenerateAnswer(button) {
  if (!state.currentId) return;
  button.disabled = true;
  try {
    const data = await api(`/api/conversations/${state.currentId}/regenerate`, {method: "POST"});
    await openConversation(state.currentId);
  } catch (error) {
    showOpenError(error);
  } finally {
    button.disabled = false;
  }
}

async function editQuestion(message) {
  const next = prompt(t("edit"), message.content || "");
  if (next === null || !next.trim()) return;
  if (message.id) {
    await api(`/api/messages/${message.id}`, {method: "PATCH", body: JSON.stringify({content: next})});
  }
  const input = $("input");
  input.value = next;
  await sendMessage();
}

// draft autosave: the box survives closing the page
let draftTimer = null;
function scheduleDraftSave() {
  if (!state.ui.persist_conversations) return;
  clearTimeout(draftTimer);
  draftTimer = setTimeout(async () => {
    const input = $("input");
    if (!input) return;
    if (!state.currentId) return;
    try { await api(`/api/drafts/${state.currentId}`, {method: "PUT",
      body: JSON.stringify({text: input.value})}); } catch (error) { /* offline: keep typing */ }
  }, 600);
}

async function restoreDraft() {
  const input = $("input");
  if (!input || !state.currentId || input.value.trim()) return;
  try {
    const draft = await api(`/api/drafts/${state.currentId}`);
    if (draft.text) input.value = draft.text;
  } catch (error) { /* no draft yet */ }
}

// training: start from the UI and watch the real registry, not a fake timer
async function startTraining() {
  const steps = Number(($("train-steps") || {}).value) || 200;
  const resume = !!($("train-resume") || {}).checked;
  $("train-result").textContent = t("running") + "…";
  try {
    const result = await api("/api/train", {method: "POST",
      body: JSON.stringify({steps, resume})});
    $("train-result").textContent = JSON.stringify(result).slice(0, 400);
    loadRuns();
  } catch (error) {
    $("train-result").textContent = error.message;
  }
  pollTraining();
}

async function pollTraining() {
  const wrap = $("train-progress");
  if (!wrap) return;
  const data = await api("/api/training/progress").catch(() => null);
  if (!data) return;
  if (data.running) {
    wrap.hidden = false;
    const seconds = data.activity[0] ? data.activity[0].seconds : 0;
    $("train-bar-fill").style.width = `${Math.min(95, 8 + seconds * 2)}%`;
    $("train-progress-text").textContent = `التدريب شغال · ${seconds}s`;
    setTimeout(pollTraining, 1500);
  } else {
    $("train-bar-fill").style.width = "100%";
    $("train-progress-text").textContent = data.last_run
      ? `آخر جلسة: ${data.last_run.finished_at || data.last_run.started_at} · ${data.last_run.status || ""}`
      : t("never_trained");
    setTimeout(() => { wrap.hidden = true; $("train-bar-fill").style.width = "0"; }, 2500);
  }
}

// conversation search in the sidebar
async function searchConversations(value) {
  const results = $("conversation-search-results");
  if (!results) return;
  const needle = (value || "").trim();
  if (needle.length < 2) { results.hidden = true; results.innerHTML = ""; return; }
  const data = await api(`/api/conversations/search?q=${encodeURIComponent(needle)}`);
  results.hidden = false;
  results.innerHTML = data.results.length
    ? data.results.map((item) =>
        `<button class="conv-item" data-open="${item.conversation_id}">
           <span class="conv-title">${escapeHtml(item.title)}</span></button>`).join("")
    : `<div class="muted small" style="padding:6px 10px">مفيش نتائج</div>`;
  results.querySelectorAll("[data-open]").forEach((button) => {
    button.addEventListener("click", () => {
      openConversation(Number(button.dataset.open));
      results.hidden = true;
      $("conversation-search").value = "";
    });
  });
}

// ---------------------------------------------------------------- typewriter
// The server returns the complete answer; the reveal is presentation only.
function revealInto(message, fullText) {
  return new Promise((resolve) => {
    if (!state.ui.typewriter || !fullText) { message.content = fullText || ""; renderMessages(); resolve(); return; }
    const cps = Number(state.ui.typewriter_cps) || 120;
    const stepMs = Math.max(8, Math.round(1000 / cps));
    let index = 0;
    message.content = "";
    renderMessages();
    const timer = setInterval(() => {
      index = Math.min(fullText.length, index + Math.max(2, Math.round(cps / 40)));
      message.content = fullText.slice(0, index);
      renderMessages();
      if (index >= fullText.length) { clearInterval(timer); resolve(); }
    }, stepMs);
  });
}

// ---------------------------------------------------------------- viewer
async function openViewer(path) {
  if (!path) return;
  const viewer = $("viewer");
  $("viewer-name").textContent = path.split("/").pop();
  $("viewer-body").textContent = "…";
  $("viewer-download").setAttribute("href", `/api/files?path=${encodeURIComponent(path)}`);
  viewer.hidden = false;
  try {
    const data = await api(`/api/file-content?path=${encodeURIComponent(path)}`);
    $("viewer-name").textContent = `${data.name} · ${data.size} bytes`;
    $("viewer-body").textContent = data.binary ? t("binary_file") : data.text +
      (data.truncated ? "\n…" : "");
    $("viewer-copy").onclick = async () => {
      if (!data.binary) { await navigator.clipboard.writeText(data.text); $("viewer-copy").textContent = t("copied"); }
    };
  } catch (error) {
    $("viewer-body").textContent = "error: " + error.message;
  }
}
$("viewer-close").addEventListener("click", () => { $("viewer").hidden = true; });
$("viewer").addEventListener("click", (event) => {
  if (event.target.id === "viewer") $("viewer").hidden = true;
});

// ---------------------------------------------------------------- pages
const VIEWS = ["chat", "memory", "sources", "learning", "training", "models",
               "research", "stats", "dictionaries", "errors",
               "projects", "lab", "settings", "status"];

function route() {
  const hash = (location.hash || "#/chat").replace("#/", "");
  const view = VIEWS.includes(hash) ? hash : "chat";
  document.querySelectorAll(".view").forEach((el) => el.classList.remove("active"));
  const target = $(`view-${view}`);
  if (target) target.classList.add("active");
  document.querySelectorAll("[data-nav]").forEach((link) => {
    link.classList.toggle("active", link.dataset.nav === view);
  });
  $("view-title").textContent = view === "chat" ? "NEXUS SOFTWARE ENGINEER" : t(`nav_${view}`);
  $("sidebar").classList.remove("open");
  if (view === "memory") loadMemory();
  if (view === "sources") loadSources();
  if (view === "learning") loadCycles();
  if (view === "training") loadRuns();
  if (view === "models") loadModels();
  if (view === "projects") loadProjects();
  if (view === "lab") loadLab();
  if (view === "settings") { loadSettings(); loadDisk(); loadIngest(); }
  if (view === "research") loadResearch();
  if (view === "stats") loadStats();
  if (view === "dictionaries") loadDictionaries();
  if (view === "errors") loadErrors();
  if (view === "status") loadStatus();
}
window.addEventListener("hashchange", route);

function card(title, meta, body, extra) {
  const div = document.createElement("div");
  div.className = "card";
  div.innerHTML = `<h4>${escapeHtml(title || "")}</h4>
    <div class="meta">${escapeHtml(meta || "")}</div>
    ${body ? `<div class="body">${escapeHtml(body)}</div>` : ""}`;
  if (extra) div.appendChild(extra);
  return div;
}

async function loadMemory() {
  const query = $("memory-search").value.trim();
  const tier = $("memory-tier").value;
  const params = new URLSearchParams({limit: "30"});
  if (query) params.set("q", query);
  if (tier) params.set("tier", tier);
  const data = await api(`/api/knowledge?${params.toString()}`);
  const list = $("memory-list");
  list.innerHTML = "";
  $("memory-path").textContent = "";
  for (const item of data.items) {
    list.appendChild(card(`${item.title}  [${item.tier}]`,
      `${item.source || "-"} · ${item.license || "-"} · ${item.chars} chars · ${item.kind}`,
      item.file || item.url || ""));
  }
  if (!data.items.length) list.appendChild(card("لا يوجد عناصر", "", "أضف ملفاً في inbox أو شغّل بحثاً"));
}

$("memory-search-btn").addEventListener("click", loadMemory);
$("memory-tier").addEventListener("change", loadMemory);
$("rebuild-btn").addEventListener("click", async () => {
  const data = await api("/api/knowledge/rebuild-index", {method: "POST"});
  alert(`أُضيف ${data.added} · تُخطّي ${data.skipped}`);
  loadMemory();
});

async function loadCurriculum() {
  const data = await api("/api/curriculum");
  const list = $("curriculum-list");
  if (!list) return;
  list.innerHTML = "";
  for (const dictionary of data.dictionaries || []) {
    const name = state.lang === "ar" ? dictionary.name_ar : dictionary.name_en;
    list.appendChild(card(`${name} · ${dictionary.entries}`,
      `${dictionary.id} · levels ${(dictionary.levels || []).join(", ") || "-"}` +
      (dictionary.thin ? " · رقيق" : ""), ""));
  }
  list.appendChild(card(`الإجمالي: ${data.dictionary_entries} مدخلاً في ${(data.dictionaries || []).length} قاموساً`,
    `${data.bytes} bytes · ${data.lessons} دروس`, ""));
}

async function loadSources() {
  loadCurriculum();
  const data = await api("/api/sources");
  const list = $("sources-list");
  list.innerHTML = "";
  for (const source of data.sources) {
    const toggle = document.createElement("button");
    toggle.className = "ghost small";
    toggle.textContent = source.enabled ? "إيقاف" : "تشغيل";
    toggle.addEventListener("click", async () => {
      await api(`/api/sources/${encodeURIComponent(source.name)}/toggle?enabled=${!source.enabled}`,
                {method: "POST"});
      loadSources();
    });
    list.appendChild(card(`${source.name} ${source.enabled ? "✓" : "—"}`,
      `${source.base_url} · ${source.license}`, source.notes || "", toggle));
  }
}

$("research-btn").addEventListener("click", async () => {
  const query = $("research-input").value.trim();
  if (!query) return;
  $("research-result").textContent = "جارٍ البحث…";
  const data = await api("/api/research", {method: "POST", body: JSON.stringify({query})});
  $("research-result").textContent =
    `تخزين ${data.stored} · مكرر ${data.duplicates} · أخطاء ${data.errors.length} (طبقة learned)`;
});

async function loadCycles() {
  const data = await api("/api/learn/cycles");
  const list = $("cycles-list");
  list.innerHTML = "";
  for (const cycle of data.cycles) {
    list.appendChild(card(`دورة #${cycle.id} · ${cycle.trigger}`,
      `${cycle.started_at} · تعلّم ${cycle.learned} · فشل ${cycle.failed} · ${cycle.status}`,
      cycle.report_path || ""));
  }
}

$("learn-btn").addEventListener("click", async () => {
  $("learn-result").textContent = "دورة قيد التشغيل…";
  const data = await api("/api/learn", {method: "POST"});
  $("learn-result").textContent = `تعلّم ${data.learned} · فشل ${data.failed} · ${data.report_path}`;
  loadCycles();
});

$("train-btn").addEventListener("click", async () => {
  $("train-result").textContent = "التدريب قيد التشغيل…";
  try {
    const data = await api("/api/train", {method: "POST", body: JSON.stringify({
      steps: Number($("train-steps").value) || null, resume: $("train-resume").checked})});
    $("train-result").textContent =
      `${data.version}: train ${data.train_loss} · val ${data.val_loss} · ppl ${data.eval.perplexity}` +
      ` · next-token ${data.eval.next_token_accuracy} · ${data.promoted ? "معتمد" : "غير معتمد"}`;
    loadRuns();
  } catch (error) {
    $("train-result").textContent = "فشل: " + error.message;
  }
});

async function loadRuns() {
  const data = await api("/api/training/runs");
  const list = $("runs-list");
  list.innerHTML = "";
  for (const run of data.runs) {
    list.appendChild(card(`تجربة #${run.id} · ${run.status}`,
      `${run.started_at} · ${run.steps} خطوة · train ${run.train_loss} · val ${run.val_loss} · ${run.corpus_chars} حرف`,
      run.notes || ""));
  }
}

async function loadModels() {
  const data = await api("/api/models");
  const list = $("models-list");
  list.innerHTML = "";
  list.appendChild(card(data.active ? `النشط: ${data.active.name}` : "لا يوجد إصدار نشط",
    data.active ? `val ${data.active.val_loss} · خطوة ${data.active.step}` : "شغّل التدريب",
    data.active ? data.active.path : ""));
  for (const version of data.versions) {
    const activate = document.createElement("button");
    activate.className = "ghost small";
    activate.textContent = "تنشيط";
    activate.addEventListener("click", async () => {
      try { await api(`/api/models/${encodeURIComponent(version.name)}/activate`, {method: "POST"}); loadModels(); }
      catch (error) { alert(error.message); }
    });
    list.appendChild(card(version.name, `val ${version.val_loss} · ${version.created_at}`,
      version.notes || "", version.is_active ? null : activate));
  }
  const status = await api("/api/status");
  $("teacher-status").textContent = JSON.stringify(status.teacher, null, 2);
}

$("project-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  $("project-result").textContent = "جارٍ التخطيط والتنفيذ…";
  try {
    const created = await api("/api/projects", {method: "POST", body: JSON.stringify({
      name: form.get("name"), request: form.get("request")})});
    const result = await api(`/api/projects/${created.project_id}/run`, {method: "POST"});
    $("project-result").textContent =
      `${result.project}: ${result.status} · review ${result.review_verdict} · ${result.root}`;
    loadProjects();
  } catch (error) {
    $("project-result").textContent = "فشل: " + error.message;
  }
});

async function loadProjects() {
  const data = await api("/api/projects");
  const list = $("projects-list");
  list.innerHTML = "";
  for (const project of data.projects) {
    const link = document.createElement("a");
    link.className = "chip";
    link.href = `/api/projects/${project.id}/download`;
    link.textContent = `⬇ ${t("download_project")}`;
    list.appendChild(card(`${project.name} · ${project.status}`,
      `${project.created_at} · ${project.root_path}`, project.request, link));
  }
}

async function loadLab() {
  const data = await api("/api/lab");
  $("lab-mode").textContent =
    `${data.status.mode} · proot: ${data.status.proot_installed} · RAM ${data.status.memory_limit_mb}MB` +
    ` · ${data.status.timeout_seconds}s`;
  const list = $("lab-runs");
  list.innerHTML = "";
  for (const run of data.runs) {
    list.appendChild(card(`$ ${run.command}`,
      `exit ${run.exit_code} · ${run.duration_ms}ms · ${run.allowed ? "مسموح" : "مرفوض"}`,
      (run.stdout || run.stderr || "").slice(0, 240)));
  }
}

$("lab-run-btn").addEventListener("click", async () => {
  const command = $("lab-command").value.trim();
  if (!command) return;
  const data = await api("/api/lab/run", {method: "POST", body: JSON.stringify({command})});
  $("lab-output").textContent = `exit=${data.exit_code} mode=${data.mode}\n${data.stdout}\n${data.stderr}`;
  loadLab();
});

async function loadSettings() {
  const inbox = await api("/api/inbox");
  $("inbox-path").textContent = inbox.path;
  $("inbox-files").textContent = inbox.files.length ? inbox.files.join(", ") : "المجلد فارغ";
}

$("inbox-btn").addEventListener("click", async () => {
  const data = await api("/api/inbox/ingest", {method: "POST"});
  $("inbox-result").textContent =
    `مقبول ${data.accepted.length} · مكرر ${data.duplicates.length} · مرفوض ${data.rejected.length}`;
  loadSettings();
});
$("export-btn").addEventListener("click", () => { window.location = "/api/backup/export"; });
$("import-btn").addEventListener("click", async () => {
  try {
    const data = await api("/api/backup/import", {method: "POST",
      body: JSON.stringify({path: $("import-path").value.trim()})});
    $("backup-result").textContent = JSON.stringify(data);
  } catch (error) { $("backup-result").textContent = "فشل: " + error.message; }
});

let processTimer = null;
async function loadStatus() {
  const status = await api("/api/status");
  const runtime = await api("/api/runtime");
  renderStatusCards(status, runtime);
  const raw = $("status-json");
  if (raw) raw.textContent = JSON.stringify({status, runtime}, null, 2);
  await loadProcess();
}

function renderStatusCards(status, runtime) {
  const box = $("status-cards");
  if (!box) return;
  const tiers = (status.knowledge && status.knowledge.tiers) || {};
  const nucleus = status.nucleus || null;
  const boot = (runtime && runtime.startup) || {};
  const rows = [
    ["النسخة", status.version || "-"],
    ["عناصر المعرفة", status.knowledge ? status.knowledge.total : 0],
    ["المخزّن", tiers.stored || 0],
    ["المفهوم", tiers.understood || 0],
    ["المقروء", tiers.learned || 0],
    ["نموذج مدرَّب", nucleus ? nucleus.name : "لا يوجد بعد"],
    ["آخر خسارة تحقق", nucleus && nucleus.val_loss != null ? nucleus.val_loss : "-"],
    ["المصادر المسجّلة", status.sources || 0],
    ["وضع المختبر", status.lab ? (String(status.lab.mode).startsWith("proot")
      ? "proot · " + String(status.lab.mode).split(":")[1] : "تنفيذ محلي (مش proot)") : "-"],
    ["proot مثبت", status.lab ? (status.lab.proot_installed ? "نعم" : "لا") : "-"],
    ["بدء التشغيل", boot.duration_ms != null ? boot.duration_ms + " مللي ثانية" : "-"],
    ["فحص القاعدة", boot.quick_check || "-"],
  ];
  box.innerHTML = rows.map(([label, value]) =>
    `<div class="stat"><span class="stat-value">${escapeHtml(String(value))}</span>
       <span class="stat-label">${escapeHtml(label)}</span></div>`).join("");
  const warnings = (boot.warnings || []).concat(status.warnings || []);
  if (warnings.length) {
    box.innerHTML += `<div class="card"><h4>تنبيهات</h4><div class="body">${
      warnings.map(escapeHtml).join("<br>")}</div></div>`;
  }
}

async function loadProcess() {
  const numbers = $("process-numbers");
  if (!numbers) return;
  const data = await api("/api/process").catch(() => null);
  if (!data) return;
  const p = data.process || {};
  numbers.innerHTML =
    `<span><strong>${p.cpu_percent}%</strong> معالج</span>` +
    `<span><strong>${p.rss_mb} MB</strong> ذاكرة</span>` +
    `<span><strong>${p.threads}</strong> خيوط</span>` +
    `<span>${data.busy ? "شغال" : "مستني"}</span>`;
  const lines = [];
  for (const item of data.activities || []) {
    lines.push(`${item.label}${item.detail ? " · " + item.detail : ""} · ${item.seconds}s`);
  }
  if (data.ingest && data.ingest.worker_alive) {
    lines.push(`الاستيراد: ${data.ingest.phase.phase}${data.ingest.phase.detail ? " · " + data.ingest.phase.detail : ""}`);
  }
  if (data.training_runs_running) lines.push("تدريب شغال دلوقتي");
  $("process-activity").innerHTML = lines.length ? lines.map(escapeHtml).join("<br>")
    : escapeHtml(data.idle_note_ar);
  clearTimeout(processTimer);
  processTimer = setTimeout(() => {
    if ($("view-status") && $("view-status").classList.contains("active")) loadProcess();
  }, 3000);
}

// ---------------------------------------------------------------- boot
async function boot() {
  try {
    const config = await api("/api/ui-config");
    state.ui = config.ui || {};
  } catch (error) { state.ui = {}; }
  applyLang();
  applyTheme();
  const themeButton = $("theme-toggle");
  if (themeButton) themeButton.addEventListener("click", () => {
    applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
  });
  const status = await api("/api/status").catch(() => null);
  if (!status) {
    // never leave an empty pill in the header
    if ($("runtime-badge")) $("runtime-badge").textContent = "غير متصل";
    if ($("build-badge")) $("build-badge").textContent = "";
  }
  if (status) {
    const tiers = status.knowledge.tiers || {};
    $("runtime-badge").textContent = `stored ${tiers.stored || 0} · learned ${tiers.learned || 0}`;
    const buildBadge = $("build-badge");
    if (buildBadge) buildBadge.textContent = `بناء ${status.build || "dev"}`;
    const badge = $("model-state");
    if (badge) {
      badge.textContent = status.nucleus
        ? `${t("model_ready")}: ${status.nucleus.name}`
        : t("model_none");
    }
  }
  if (state.ui.persist_conversations) {
    await loadConversations();
    if (state.conversations.length) { await openConversation(state.conversations[0].id); }
  }
  state.messages = state.messages || [];
  renderMessages();
  route();
  pollActivity();
  activityTimer = setInterval(pollActivity, 2000);
  playIntro();
}
// The word NEXUS, once per session. A refresh must not replay it, and if the
// browser blocks autoplay it plays on the first interaction instead of twice.
function playIntro() {
  const audio = $("intro-sound");
  if (!audio) return;
  if (sessionStorage.getItem("nexus-intro-played")) return;
  const mark = () => sessionStorage.setItem("nexus-intro-played", "1");
  audio.currentTime = 0;
  const attempt = audio.play();
  if (attempt && typeof attempt.then === "function") {
    attempt.then(mark).catch(() => {
      const onFirstTouch = () => {
        audio.play().then(mark).catch(() => {});
        window.removeEventListener("pointerdown", onFirstTouch);
        window.removeEventListener("keydown", onFirstTouch);
      };
      window.addEventListener("pointerdown", onFirstTouch, {once: true});
      window.addEventListener("keydown", onFirstTouch, {once: true});
    });
  } else {
    mark();
  }
}

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").then((registration) => {
      registration.update().catch(() => {});
    }).catch(() => { /* offline shell unavailable */ });
  });
  // A new build taking over reloads once, so he is never looking at an old shell.
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (sessionStorage.getItem("nexus-reloaded")) return;
    sessionStorage.setItem("nexus-reloaded", "1");
    location.reload();
  });
}
boot();
