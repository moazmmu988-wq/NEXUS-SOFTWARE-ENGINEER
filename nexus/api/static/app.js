// NEXUS SOFTWARE ENGINEER - dashboard logic. Everything shown here comes from
// /api/*; nothing is fabricated client-side.
const $ = (id) => document.getElementById(id);

const I18N = {
  ar: {subtitle: "مساعد هندسي محلي يعمل على الهاتف", tab_chat: "المحادثة", tab_memory: "الذاكرة",
       tab_sources: "المصادر", tab_learning: "التعلّم", tab_training: "التدريب",
       tab_models: "النماذج", tab_projects: "المشاريع", tab_lab: "المختبر",
       tab_settings: "الإعدادات", send: "إرسال",
       chat_placeholder: "اسأل: ماذا تعلمت؟ ومن أي مصدر؟", sources: "المصادر",
       toggle: "English"},
  en: {subtitle: "A local engineering assistant running on your phone", tab_chat: "Chat",
       tab_memory: "Memory", tab_sources: "Sources", tab_learning: "Learning",
       tab_training: "Training", tab_models: "Models", tab_projects: "Projects",
       tab_lab: "Lab", tab_settings: "Settings", send: "Send",
       chat_placeholder: "Ask: what did you learn, and from where?",
       sources: "Sources", toggle: "العربية"},
};
let LANG = localStorage.getItem("nexus-lang") || "ar";

function applyLang() {
  const dict = I18N[LANG];
  document.documentElement.lang = LANG;
  document.documentElement.dir = LANG === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.dataset.i18n;
    if (dict[key]) el.textContent = dict[key];
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    const key = el.dataset.i18nPlaceholder;
    if (dict[key]) el.placeholder = dict[key];
  });
  const toggle = $("lang-toggle");
  if (toggle) toggle.textContent = dict.toggle;
}

document.addEventListener("DOMContentLoaded", applyLang);
$("lang-toggle").addEventListener("click", () => {
  LANG = LANG === "ar" ? "en" : "ar";
  localStorage.setItem("nexus-lang", LANG);
  applyLang();
});

async function api(path, options) {
  const response = await fetch(path, Object.assign({headers: {"Content-Type": "application/json"}}, options));
  if (!response.ok) {
    let detail = response.statusText;
    try { detail = (await response.json()).detail || detail; } catch (e) {}
    throw new Error(detail);
  }
  return response.json();
}

function card(title, meta, body) {
  const div = document.createElement("div");
  div.className = "card";
  const h = document.createElement("h4");
  h.textContent = title;
  div.appendChild(h);
  if (meta) {
    const m = document.createElement("div");
    m.className = "meta";
    m.textContent = meta;
    div.appendChild(m);
  }
  if (body) {
    const p = document.createElement("div");
    p.textContent = body;
    div.appendChild(p);
  }
  return div;
}

function esc(text) { return String(text == null ? "" : text); }

// tabs
document.querySelectorAll("#tabs button").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#tabs button").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    btn.classList.add("active");
    $("tab-" + btn.dataset.tab).classList.add("active");
    loadTab(btn.dataset.tab);
  });
});

function loadTab(name) {
  if (name === "memory") loadMemory();
  if (name === "sources") loadSources();
  if (name === "learning") loadCycles();
  if (name === "training") loadRuns();
  if (name === "models") loadModels();
  if (name === "projects") loadProjects();
  if (name === "lab") loadLab();
  if (name === "settings") loadSettings();
}

// chat
$("chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = $("chat-input").value.trim();
  if (!question) return;
  const log = $("chat-log");
  const userMsg = document.createElement("div");
  userMsg.className = "msg user";
  userMsg.textContent = question;
  log.appendChild(userMsg);
  $("chat-input").value = "";
  try {
    const data = await api("/api/chat", {method: "POST", body: JSON.stringify({question, lang: LANG})});
    const botMsg = document.createElement("div");
    botMsg.className = "msg bot";
    botMsg.textContent = data.answer;
    log.appendChild(botMsg);
    const sources = $("chat-sources");
    sources.innerHTML = "";
    if (data.sources && data.sources.length) {
      const title = document.createElement("h3");
      title.textContent = I18N[LANG].sources;
      sources.appendChild(title);
      data.sources.forEach((s) => {
        sources.appendChild(card(`[${s.n}] ${s.title}`,
          `${s.source || ""} ${s.license ? "| " + s.license : ""} ${s.url ? "| " + s.url : ""}`,
          s.file ? "الملف: " + s.file : ""));
      });
    }
  } catch (error) {
    const botMsg = document.createElement("div");
    botMsg.className = "msg bot";
    botMsg.textContent = "خطأ: " + error.message;
    log.appendChild(botMsg);
  }
  log.scrollTop = log.scrollHeight;
});

// memory
async function loadMemory(query) {
  const list = $("memory-list");
  list.innerHTML = "";
  const url = query ? `/api/knowledge?q=${encodeURIComponent(query)}` : "/api/knowledge?limit=25";
  const data = await api(url);
  data.items.forEach((item) => {
    const meta = `${item.source || "غير معروف"} | ${item.license || "بدون ترخيص"} | ${item.chars} حرف`;
    const body = `${item.verified ? "موثّق" : "غير موثّق"} | ${item.file || "بلا ملف"}\n${item.url || ""}`;
    list.appendChild(card(item.title, meta, body));
  });
  if (!data.items.length) list.appendChild(card("لا يوجد عناصر", "", "شغّل بحثاً أو استلم ملفات من inbox"));
}
$("memory-search-btn").addEventListener("click", () => loadMemory($("memory-search").value.trim()));
$("rebuild-btn").addEventListener("click", async () => {
  const data = await api("/api/knowledge/rebuild-index", {method: "POST"});
  alert(`أُضيف ${data.added} وتُخطّي ${data.skipped}`);
  loadMemory();
});

// sources
async function loadSources() {
  const data = await api("/api/sources");
  const list = $("sources-list");
  list.innerHTML = "";
  data.sources.forEach((s) => {
    const div = card(s.name, `${s.base_url} | ${s.license}`, s.notes || "");
    const badge = document.createElement("span");
    badge.className = "badge " + (s.enabled ? "ok" : "warn");
    badge.textContent = s.enabled ? "مفعّل" : "متوقف";
    div.appendChild(badge);
    const toggle = document.createElement("button");
    toggle.className = "secondary";
    toggle.textContent = s.enabled ? "إيقاف" : "تشغيل";
    toggle.onclick = async () => {
      await api(`/api/sources/${encodeURIComponent(s.name)}/toggle?enabled=${!s.enabled}`, {method: "POST"});
      loadSources();
    };
    div.appendChild(toggle);
    list.appendChild(div);
  });
}
$("research-btn").addEventListener("click", async () => {
  const query = $("research-input").value.trim();
  if (!query) return;
  $("research-result").textContent = "جارٍ البحث...";
  const data = await api("/api/research", {method: "POST", body: JSON.stringify({query})});
  $("research-result").textContent =
    `تم تخزين ${data.stored} صفحة، مكرر ${data.duplicates}، أخطاء ${data.errors.length}`;
  loadMemory();
});
$("source-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  await api("/api/sources", {method: "POST", body: JSON.stringify({
    name: form.get("name"), base_url: form.get("base_url"), license: form.get("license")})});
  event.target.reset();
  loadSources();
});

// learning
$("learn-btn").addEventListener("click", async () => {
  $("learn-result").textContent = "دورة تعلّم قيد التشغيل...";
  const data = await api("/api/learn", {method: "POST"});
  $("learn-result").textContent =
    `تعلّم ${data.learned}، فشل ${data.failed}. التقرير: ${data.report_path}`;
  loadCycles();
});
async function loadCycles() {
  const data = await api("/api/learn/cycles");
  const list = $("cycles-list");
  list.innerHTML = "";
  data.cycles.forEach((c) => list.appendChild(card(
    `دورة #${c.id} (${c.trigger})`,
    `${c.started_at} | تعلّم ${c.learned} | فشل ${c.failed} | ${c.status}`,
    c.goal + (c.report_path ? "\n" + c.report_path : ""))));
}

// training
$("train-btn").addEventListener("click", async () => {
  $("train-result").textContent = "التدريب قيد التشغيل... قد يأخذ دقائق على الهاتف.";
  try {
    const data = await api("/api/train", {method: "POST", body: JSON.stringify({
      steps: Number($("train-steps").value) || null, resume: $("train-resume").checked})});
    $("train-result").textContent =
      `الإصدار ${data.version}: خسارة التدريب ${data.train_loss} | خسارة الاختبار ${data.val_loss} | ` +
      `perplexity ${data.eval.perplexity} | دقة الرمز التالي ${data.eval.next_token_accuracy} | ` +
      (data.promoted ? "تم اعتماده كإصدار نشط" : "لم يُعتمد لأنه ليس أفضل من النشط");
    loadRuns();
  } catch (error) {
    $("train-result").textContent = "فشل التدريب: " + error.message;
  }
});
async function loadRuns() {
  const data = await api("/api/training/runs");
  const list = $("runs-list");
  list.innerHTML = "";
  data.runs.forEach((r) => list.appendChild(card(
    `تجربة #${r.id} (${r.status})`,
    `${r.started_at} | خطوات ${r.steps} | تدريب ${r.train_loss} | اختبار ${r.val_loss} | ${r.corpus_chars} حرف`,
    r.notes || "")));
}

// models
async function loadModels() {
  const data = await api("/api/models");
  const list = $("models-list");
  list.innerHTML = "";
  if (data.active) {
    list.appendChild(card("الإصدار النشط: " + data.active.name,
      `خسارة الاختبار ${data.active.val_loss} | خطوة ${data.active.step}`, data.active.path));
  } else {
    list.appendChild(card("لا يوجد إصدار نشط", "", "شغّل التدريب أولاً"));
  }
  data.versions.forEach((v) => {
    const div = card(v.name, `خسارة ${v.val_loss} | ${v.created_at}`, v.notes || "");
    if (!v.is_active) {
      const btn = document.createElement("button");
      btn.className = "secondary";
      btn.textContent = "تنشيط";
      btn.onclick = async () => {
        try { await api(`/api/models/${encodeURIComponent(v.name)}/activate`, {method: "POST"}); loadModels(); }
        catch (error) { alert(error.message); }
      };
      div.appendChild(btn);
    }
    list.appendChild(div);
  });
  const status = await api("/api/status");
  $("teacher-status").textContent = JSON.stringify(status.teacher, null, 2);
}

// projects
$("project-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  $("project-result").textContent = "جارٍ التخطيط والتنفيذ...";
  try {
    const created = await api("/api/projects", {method: "POST", body: JSON.stringify({
      name: form.get("name"), request: form.get("request")})});
    const result = await api(`/api/projects/${created.project_id}/run`, {method: "POST"});
    $("project-result").textContent =
      `المشروع ${result.project}: ${result.status} (مراجعة: ${result.review_verdict})\n` +
      result.tasks.map((t) => `${t.role}: ${t.status} - ${t.summary || ""}`).join("\n") +
      `\nالملفات:\n${result.files.join("\n")}\nالمسار: ${result.root}`;
    loadProjects();
  } catch (error) {
    $("project-result").textContent = "فشل: " + error.message;
  }
});
async function loadProjects() {
  const data = await api("/api/projects");
  const list = $("projects-list");
  list.innerHTML = "";
  data.projects.forEach((p) => list.appendChild(card(
    `${p.name} (${p.status})`, `${p.created_at} | ${p.root_path}`, p.request)));
}

// lab
async function loadLab() {
  const data = await api("/api/lab");
  $("lab-mode").textContent = `الوضع: ${data.status.mode} | proot مثبت: ${data.status.proot_installed} | ` +
    `حد الذاكرة ${data.status.memory_limit_mb}MB | مهلة ${data.status.timeout_seconds}s`;
  const list = $("lab-runs");
  list.innerHTML = "";
  data.runs.forEach((r) => list.appendChild(card(
    `$ ${r.command}`, `${r.started_at} | exit ${r.exit_code} | ${r.duration_ms}ms | ${r.allowed ? "مسموح" : "مرفوض"}`,
    (r.stdout || r.stderr || "").slice(0, 300))));
}
$("lab-run-btn").addEventListener("click", async () => {
  const command = $("lab-command").value.trim();
  if (!command) return;
  const data = await api("/api/lab/run", {method: "POST", body: JSON.stringify({command})});
  $("lab-output").textContent = `exit=${data.exit_code} mode=${data.mode}\n${data.stdout}\n${data.stderr}`;
  loadLab();
});

// settings
async function loadSettings() {
  const inbox = await api("/api/inbox");
  $("inbox-path").textContent = inbox.path;
  $("inbox-files").textContent = inbox.files.length ? inbox.files.join(", ") : "المجلد فارغ";
  $("knowledge-path").textContent = inbox.path.replace(/inbox$/, "knowledge");
  const status = await api("/api/status");
  $("status-json").textContent = JSON.stringify(status, null, 2);
}
$("inbox-btn").addEventListener("click", async () => {
  const data = await api("/api/inbox/ingest", {method: "POST"});
  $("inbox-result").textContent =
    `مقبول ${data.accepted} | مكرر ${data.duplicates} | مرفوض ${data.rejected}\nالتقرير: ${data.report}`;
  loadSettings();
});
$("export-btn").addEventListener("click", () => { window.location = "/api/backup/export"; });
$("import-btn").addEventListener("click", async () => {
  try {
    const data = await api("/api/backup/import", {method: "POST",
      body: JSON.stringify({path: $("import-path").value.trim()})});
    $("backup-result").textContent = "تم الاستيراد: " + JSON.stringify(data);
  } catch (error) {
    $("backup-result").textContent = "فشل: " + error.message;
  }
});

loadSettings();
