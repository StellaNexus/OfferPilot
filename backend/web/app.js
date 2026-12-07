/* OfferPilot 网页版 —— 原生 JS，无构建步骤，手机浏览器优先。 */
"use strict";

var BASE_DIR = (function () {
  var path = location.pathname || "/";
  var cut = path.lastIndexOf("/");
  return path.slice(0, cut + 1) || "/";
})();
var API_BASE = BASE_DIR + "api/v1";
var STORAGE_KEY = "offerpilot.settings.v1";

var MODES = [
  { key: "quick", label: "快速", count: 3, desc: "3 题 · 约 8 分钟" },
  { key: "standard", label: "标准", count: 5, desc: "5 题 · 约 15 分钟" },
  { key: "full_interview", label: "完整", count: 8, desc: "8 题 · 接近真实面试" }
];

var TABS = [
  { key: "practice", label: "练习", ico: "◎" },
  { key: "history", label: "记录", ico: "☰" },
  { key: "stats", label: "统计", ico: "◔" },
  { key: "settings", label: "设置", ico: "⚙" }
];

var state = {
  meta: null,
  metaError: null,
  settings: null,
  view: "practice",
  mode: "quick",
  draft: { title: "", company: "", description: "", jobId: null, answer: "" },
  session: null,
  result: null,
  report: null,
  history: null,
  historyError: null,
  detail: null,
  detailTurns: null,
  detailError: null,
  stats: null,
  statsError: null,
  jobs: [],
  busy: false
};

/* -------------------------------------------------------------- 本地设置 */
function loadSettings() {
  var base = { token: "", provider: "", model: "", key: "" };
  try {
    var raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return base;
    var saved = JSON.parse(raw);
    Object.keys(base).forEach(function (k) {
      if (typeof saved[k] === "string") base[k] = saved[k];
    });
  } catch (err) { /* 隐私模式下 localStorage 可能不可用，忽略 */ }
  return base;
}

function saveSettings(patch) {
  state.settings = Object.assign({}, state.settings, patch);
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state.settings)); } catch (err) {}
}

/* -------------------------------------------------------------- DOM 工具 */
function h(tag, attrs) {
  var node = document.createElement(tag);
  if (attrs) {
    Object.keys(attrs).forEach(function (key) {
      var value = attrs[key];
      if (value === null || value === undefined || value === false) return;
      if (key === "class") node.className = value;
      else if (key.slice(0, 2) === "on") node.addEventListener(key.slice(2).toLowerCase(), value);
      else if (key === "style") node.setAttribute("style", value);
      else node.setAttribute(key, value);
    });
  }
  appendKids(node, Array.prototype.slice.call(arguments, 2));
  return node;
}

function appendKids(node, kids) {
  kids.forEach(function (kid) {
    if (kid === null || kid === undefined || kid === false) return;
    if (Array.isArray(kid)) { appendKids(node, kid); return; }
    node.appendChild(kid.nodeType ? kid : document.createTextNode(String(kid)));
  });
}

function txt(value) { return document.createTextNode(value); }

function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

var toastTimer = null;
function toast(message, tone) {
  var box = document.getElementById("toast");
  if (!box) return;
  box.textContent = message;
  box.className = "toast show" + (tone === "error" ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(function () { box.className = "toast"; }, 3200);
}

function setBusy(flag, text) {
  state.busy = !!flag;
  var box = document.getElementById("busy");
  var label = document.getElementById("busyText");
  if (!box) return;
  if (text && label) label.textContent = text;
  box.hidden = !flag;
}

/* -------------------------------------------------------------- 接口封装 */
function apiHeaders(extra) {
  var headers = Object.assign({ Accept: "application/json" }, extra || {});
  var s = state.settings || loadSettings();
  if (s.token) headers["X-API-Token"] = s.token;
  if (s.provider) headers["X-AI-Provider"] = s.provider;
  if (s.model) headers["X-AI-Model"] = s.model;
  if (s.key) headers["X-AI-Key"] = s.key;
  return headers;
}

async function api(path, options) {
  var opts = options || {};
  var headers = apiHeaders(opts.headers);
  var body = opts.body;
  if (body !== null && body !== undefined && typeof body !== "string") {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  var res;
  try {
    res = await fetch(API_BASE + path, { method: opts.method || "GET", headers: headers, body: body });
  } catch (err) {
    throw new Error("连不上服务，检查网络或服务地址");
  }
  if (res.status === 204) return null;
  var text = await res.text();
  var data = null;
  if (text) {
    try { data = JSON.parse(text); } catch (err) { data = { detail: text }; }
  }
  if (!res.ok) {
    var detail = data && (data.detail || data.message);
    var message = typeof detail === "string" ? detail : JSON.stringify(detail || "请求失败 " + res.status);
    var error = new Error(message);
    error.status = res.status;
    throw error;
  }
  return data;
}

/* -------------------------------------------------------------- 小工具 */
function modeLabel(key) {
  var hit = null;
  MODES.forEach(function (m) { if (m.key === key) hit = m; });
  return hit ? hit.label : key;
}

function scoreTone(value) {
  if (value === null || value === undefined) return "";
  if (value >= 8) return "good";
  if (value >= 6) return "mid";
  return "bad";
}

function scoreColor(value) {
  if (value >= 8) return "var(--ok)";
  if (value >= 6) return "var(--warn)";
  return "var(--bad)";
}

function shortTime(value) {
  if (!value) return "";
  return String(value).replace(" ", " · ").slice(0, 16);
}

function round1(value) {
  if (value === null || value === undefined) return "-";
  return String(Math.round(value * 10) / 10);
}

function scoreBar(name, value) {
  return h("div", { class: "score-row" },
    h("span", { class: "name" }, name),
    h("div", { class: "bar" }, h("i", { style: "width:" + Math.max(2, Math.min(100, value * 10)) + "%;background:" + scoreColor(value) })),
    h("span", { class: "val" }, round1(value)));
}

function block(title, body, tone) {
  return h("div", { class: "block" + (tone ? " " + tone : "") },
    h("h4", null, title),
    h("div", { class: "body" }, body || "-"));
}

function listBlock(title, items) {
  var list = h("ul", { style: "margin:6px 0 0;padding-left:18px" });
  (items || []).forEach(function (item) { list.appendChild(h("li", null, item)); });
  return h("div", { class: "block" }, h("h4", null, title), list);
}

function emptyState(text, action) {
  return h("div", { class: "empty" }, h("p", null, text), action || null);
}

/* -------------------------------------------------------------- 渲染骨架 */
function render() {
  renderTopbar();
  var app = document.getElementById("app");
  if (!app) return;
  clear(app);
  app.appendChild(currentView());
  renderTabbar();
  window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
}

function currentView() {
  if (state.view === "history") return state.detail ? renderDetail() : renderHistory();
  if (state.view === "stats") return renderStats();
  if (state.view === "settings") return renderSettings();
  if (state.report) return renderReport();
  if (state.session) return renderSession();
  return renderStart();
}

function renderTopbar() {
  var bar = document.getElementById("topbar");
  if (!bar) return;
  clear(bar);
  var statusText = "连接中";
  var warn = false;
  if (state.metaError) { statusText = "服务异常"; warn = true; }
  else if (state.meta) {
    if (state.meta.mock) { statusText = "演示模式"; warn = true; }
    else if (state.meta.ai_ready) { statusText = "AI 就绪"; }
    else { statusText = "缺少 Key"; warn = true; }
  }
  var pill = h("button", { class: "pill" + (warn ? " warn" : ""), type: "button" },
    h("span", { class: "dot" }), h("span", null, statusText));
  pill.addEventListener("click", function () { nav("settings"); });
  bar.appendChild(h("div", { class: "brand" },
    h("div", { class: "brand-mark" }, "O"),
    h("div", { class: "brand-text" },
      h("div", { class: "brand-title" }, "OfferPilot"),
      h("div", { class: "brand-sub" }, "AI 面试陪练"))));
  bar.appendChild(h("div", { class: "topbar-right" }, pill));
}

function renderTabbar() {
  var bar = document.getElementById("tabbar");
  if (!bar) return;
  clear(bar);
  TABS.forEach(function (tab) {
    var btn = h("button", { class: "tab" + (state.view === tab.key ? " active" : ""), type: "button" },
      h("span", { class: "ico" }, tab.ico), h("span", null, tab.label));
    btn.addEventListener("click", function () { nav(tab.key); });
    bar.appendChild(btn);
  });
}

async function nav(view) {
  state.view = view;
  if (view !== "history") state.detail = null;
  render();
  if (view === "history" && !state.history) await loadHistory();
  if (view === "stats") await loadStats();
}

/* -------------------------------------------------------------- 开始练习 */
function renderStart() {
  var wrap = h("div", { class: "stack" });
  wrap.appendChild(h("div", { class: "stack" },
    h("h1", null, "开始一场模拟面试"),
    h("p", { class: "muted small" }, "粘贴目标岗位的 JD，AI 按岗位出题、逐题打分，最后给一份复盘报告。")));

  var modeRow = h("div", { class: "chips" });
  MODES.forEach(function (m) {
    var chip = h("button", { class: "chip" + (state.mode === m.key ? " active" : ""), type: "button" },
      h("b", null, m.label), h("span", { class: "tiny" }, m.desc));
    chip.addEventListener("click", function () { state.mode = m.key; render(); });
    modeRow.appendChild(chip);
  });
  wrap.appendChild(h("div", { class: "card stack" }, h("h3", null, "练习强度"), modeRow));

  var draft = state.draft;
  var titleInput = h("input", { type: "text", placeholder: "例如：AI 工程师（实习生）", maxlength: "120" });
  titleInput.value = draft.title;
  titleInput.addEventListener("input", function () { draft.title = titleInput.value; });

  var companyInput = h("input", { type: "text", placeholder: "例如：广东易积网络股份有限公司", maxlength: "120" });
  companyInput.value = draft.company;
  companyInput.addEventListener("input", function () { draft.company = companyInput.value; });

  var descInput = h("textarea", { placeholder: "把岗位职责和任职要求整段粘进来，越完整，出题越贴近。", maxlength: "8000" });
  descInput.value = draft.description;
  descInput.addEventListener("input", function () { draft.description = descInput.value; });

  var form = h("div", { class: "card stack" },
    h("h3", null, "目标岗位"),
    h("div", { class: "field" }, h("span", { class: "label" }, "岗位名称"), titleInput),
    h("div", { class: "field" }, h("span", { class: "label" }, "公司"), companyInput),
    h("div", { class: "field" }, h("span", { class: "label" }, "岗位描述"), descInput));

  if (state.jobs && state.jobs.length) {
    var select = h("select");
    select.appendChild(h("option", { value: "" }, "从岗位库选择（可选）"));
    state.jobs.forEach(function (job) {
      select.appendChild(h("option", { value: String(job.id) }, job.company + " · " + job.title));
    });
    select.value = draft.jobId ? String(draft.jobId) : "";
    select.addEventListener("change", function () {
      var id = select.value ? Number(select.value) : null;
      draft.jobId = id;
      if (!id) return;
      state.jobs.forEach(function (job) {
        if (job.id !== id) return;
        draft.title = job.title;
        draft.company = job.company;
        draft.description = job.description;
      });
      render();
    });
    form.appendChild(h("div", { class: "field" }, h("span", { class: "label" }, "已有岗位"), select));
  }

  var startBtn = h("button", { class: "btn primary block", type: "button" }, "生成题目并开始");
  startBtn.addEventListener("click", function () { startSession(startBtn); });
  form.appendChild(startBtn);
  form.appendChild(h("p", { class: "tiny muted" }, "出题会调用一次大模型，通常 5-15 秒。题干来自模型生成，仅作练习用途。"));
  wrap.appendChild(form);

  wrap.appendChild(h("div", { class: "card flat stack" },
    h("h3", null, "每场练习你会得到"),
    h("div", { class: "row small muted" }, h("span", null, "三维评分（准确性 / 完整性 / 表达）")),
    h("div", { class: "row small muted" }, h("span", null, "每题的核心问题、改进建议与参考回答")),
    h("div", { class: "row small muted" }, h("span", null, "全场复盘：优势、短板与下一步"))));

  return wrap;
}

async function startSession(button) {
  var draft = state.draft;
  var description = (draft.description || "").trim();
  if (description.length < 20) { toast("先把岗位描述粘进来，至少 20 字", "error"); return; }
  var payload = { mode: state.mode };
  if (draft.jobId) {
    payload.job_id = draft.jobId;
  } else {
    payload.job = {
      title: (draft.title || "").trim() || "目标岗位",
      company: (draft.company || "").trim() || "目标公司",
      description: description
    };
  }
  button.disabled = true;
  setBusy(true, "面试官正在按 JD 出题…");
  try {
    var session = await api("/practice/sessions", { method: "POST", body: payload });
    state.session = session;
    state.result = null;
    state.report = null;
    state.draft.answer = "";
    loadJobs();
    render();
  } catch (err) {
    toast(err.message, "error");
  } finally {
    button.disabled = false;
    setBusy(false);
  }
}

/* -------------------------------------------------------------- 练习中 */
function renderSession() {
  var session = state.session;
  var wrap = h("div", { class: "stack" });
  var answered = session.answered || 0;
  var total = session.total || 0;
  var pct = total ? Math.round((answered / total) * 100) : 0;
  var current = Math.min(session.current_index || 1, total || 1);

  wrap.appendChild(h("div", { class: "card stack" },
    h("div", { class: "row between" },
      h("div", { style: "min-width:0" },
        h("div", { class: "tiny muted" }, (session.job_company || "目标公司") + " · " + modeLabel(session.mode)),
        h("div", { class: "card-title", style: "white-space:nowrap;overflow:hidden;text-overflow:ellipsis" }, session.job_title || "模拟面试")),
      h("div", { class: "pill" }, "第 " + current + " / " + (total || "-") + " 题")),
    h("div", { class: "progress" }, h("i", { style: "width:" + pct + "%" })),
    h("div", { class: "row between tiny muted" },
      h("span", null, "已作答 " + answered + " 题"),
      h("span", null, session.avg_score === null ? "尚无平均分" : "平均 " + round1(session.avg_score) + " 分"))));

  if (state.result) wrap.appendChild(renderResult(state.result, session));
  else wrap.appendChild(renderQuestion(session));
  return wrap;
}

function currentQuestion(session) {
  var found = null;
  (session.questions || []).forEach(function (item) {
    if (item.idx === session.current_index) found = item;
  });
  if (found) return found;
  var list = session.questions || [];
  return list.length ? list[list.length - 1] : null;
}

function renderQuestion(session) {
  var question = currentQuestion(session);
  if (!question) return emptyState("这场练习没有题目，请重新开始。");

  var meta = h("div", { class: "qmeta" },
    h("span", { class: "tag" }, question.category || "综合"),
    h("span", { class: "tag neutral" }, "难度 " + question.difficulty + "/5"));

  var box = h("textarea", { id: "answerBox", placeholder: "先给结论，再讲做法和结果。写口语化一点没关系。", maxlength: "4000" });
  box.value = state.draft.answer || "";

  var counter = h("span", { class: "tiny muted" }, (box.value.trim().length) + " 字");
  box.addEventListener("input", function () {
    state.draft.answer = box.value;
    counter.textContent = box.value.trim().length + " 字";
  });

  var preview = h("div", { class: "block", id: "previewBox", hidden: "hidden" });

  var submit = h("button", { class: "btn primary block", type: "button" }, "提交回答");
  submit.addEventListener("click", function () { submitAnswer(box, submit); });

  return h("div", { class: "card stack" },
    meta,
    h("div", { class: "question" }, question.content),
    h("div", { class: "stack", style: "margin-top:6px" },
      box,
      h("div", { class: "row between" }, counter, h("span", { class: "tiny muted" }, "Ctrl + Enter 提交"))),
    preview,
    submit,
    h("div", { class: "row between" },
      h("button", { class: "btn ghost sm", type: "button", onclick: finishSession }, "结束并生成报告"),
      h("button", { class: "btn ghost sm", type: "button", onclick: function () { state.session = null; state.draft.answer = ""; render(); } }, "放弃这场")));
}

function renderResult(result, session) {
  var scores = result.scores || {};
  var card = h("div", { class: "card stack" },
    h("div", { class: "row between" },
      h("div", { class: "overall" }, h("b", { style: "color:" + scoreColor(result.scores ? result.scores.overall : 0) }, round1(scores.overall)), h("span", { class: "small muted" }, "本场综合分")),
      h("span", { class: "tag neutral" }, "第 " + result.question_idx + " 题 · " + (result.tag || "综合"))));

  card.appendChild(scoreBar("准确性", scores.accuracy || 0));
  card.appendChild(scoreBar("完整性", scores.completeness || 0));
  card.appendChild(scoreBar("表达", scores.expression || 0));
  card.appendChild(block("核心问题", result.core_issue, "warn"));
  card.appendChild(block("怎么改", result.improvement));
  if (result.reference_answer) {
    card.appendChild(h("details", null,
      h("summary", null, "参考回答（点开）"),
      h("div", { class: "body" }, result.reference_answer)));
  }
  if (result.follow_up) card.appendChild(block("面试官追问", result.follow_up, "ok"));

  var actions = h("div", { class: "stack" });
  if (result.next_action === "follow_up") {
    var again = h("button", { class: "btn primary block", type: "button" }, "回答这个追问");
    again.addEventListener("click", function () {
      state.result = null;
      state.draft.answer = "";
      render();
    });
    actions.appendChild(again);
  } else if (result.next_action === "next_question") {
    var next = h("button", { class: "btn primary block", type: "button" }, "下一题");
    next.addEventListener("click", function () { goNextQuestion(session); });
    actions.appendChild(next);
  } else {
    var finish = h("button", { class: "btn primary block", type: "button" }, "生成本场复盘报告");
    finish.addEventListener("click", finishSession);
    actions.appendChild(finish);
  }
  actions.appendChild(h("button", { class: "btn ghost sm", type: "button", onclick: finishSession }, "直接结束并生成报告"));
  card.appendChild(actions);
  return card;
}

async function goNextQuestion(session) {
  state.result = null;
  state.draft.answer = "";
  try {
    state.session = await api("/practice/sessions/" + session.id);
  } catch (err) {
    toast(err.message, "error");
  }
  render();
}

async function submitAnswer(box, button) {
  var content = (box.value || "").trim();
  if (!content) { toast("先写下你的回答", "error"); return; }
  var idx = state.session.current_index;
  button.disabled = true;
  button.textContent = "评分中…";
  setBusy(true, "面试官正在阅读你的回答…");
  setPreview("");
  try {
    var result = await streamAnswer(idx, content);
    applyResult(result);
  } catch (err) {
    if (err.fallback) {
      try {
        var retry = await api("/practice/sessions/" + state.session.id + "/answer",
          { method: "POST", body: { content: content, question_idx: idx } });
        applyResult(retry);
      } catch (err2) { toast(err2.message, "error"); }
    } else {
      toast(err.message, "error");
    }
  } finally {
    setBusy(false);
    button.disabled = false;
    button.textContent = "提交回答";
  }
}

function applyResult(result) {
  state.result = result;
  state.draft.answer = "";
  refreshSession();
  render();
}

async function refreshSession() {
  if (!state.session) return;
  try {
    state.session = await api("/practice/sessions/" + state.session.id);
    render();
  } catch (err) { /* 刷新失败不影响当前展示 */ }
}

function setPreview(text) {
  var box = document.getElementById("previewBox");
  if (!box) return;
  if (!text) { box.hidden = true; box.textContent = ""; return; }
  box.hidden = false;
  box.textContent = text;
}

function parseEvent(raw) {
  var name = "message";
  var payload = "";
  raw.split("\n").forEach(function (line) {
    if (line.slice(0, 6) === "event:") name = line.slice(6).trim();
    else if (line.slice(0, 5) === "data:") payload += line.slice(5).trim();
  });
  if (!payload) return null;
  try { return { event: name, data: JSON.parse(payload) }; } catch (err) { return null; }
}

async function streamAnswer(questionIdx, content) {
  var url = API_BASE + "/practice/sessions/" + state.session.id + "/answer/stream";
  var headers = apiHeaders({ "Content-Type": "application/json", Accept: "text/event-stream" });
  var res;
  try {
    res = await fetch(url, {
      method: "POST",
      headers: headers,
      body: JSON.stringify({ content: content, question_idx: questionIdx })
    });
  } catch (err) {
    var netErr = new Error("连不上服务");
    netErr.fallback = true;
    throw netErr;
  }
  if (!res.ok || !res.body) {
    var text = await res.text();
    var message = "评分失败 " + res.status;
    try { var parsed = JSON.parse(text); message = parsed.detail || message; } catch (err) {}
    var httpErr = new Error(message);
    httpErr.fallback = true;
    throw httpErr;
  }

  var reader = res.body.getReader();
  var decoder = new TextDecoder("utf-8");
  var buffer = "";
  var result = null;

  while (true) {
    var chunk = await reader.read();
    if (chunk.done) break;
    buffer += decoder.decode(chunk.value, { stream: true });
    var cut = buffer.indexOf("\n\n");
    while (cut !== -1) {
      var raw = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      var event = parseEvent(raw);
      if (event) {
        if (event.event === "stage") {
          setBusy(true, event.data.message || "评分中…");
        } else if (event.event === "partial") {
          setPreview("参考回答生成中：\n" + event.data.value);
        } else if (event.event === "result") {
          result = event.data;
        } else if (event.event === "error") {
          var streamErr = new Error(event.data.message || "评分失败");
          streamErr.fallback = true;
          throw streamErr;
        }
      }
      cut = buffer.indexOf("\n\n");
    }
  }

  if (!result) {
    var missing = new Error("没有拿到评分结果");
    missing.fallback = true;
    throw missing;
  }
  return result;
}

async function finishSession() {
  if (!state.session) { toast("还没有进行中的练习", "error"); return; }
  if (!state.session.answered) { toast("先答完至少一题", "error"); return; }
  setBusy(true, "正在生成复盘报告…");
  try {
    state.report = await api("/practice/sessions/" + state.session.id + "/finish", { method: "POST" });
    state.result = null;
    render();
  } catch (err) {
    toast(err.message, "error");
  } finally {
    setBusy(false);
  }
}

/* -------------------------------------------------------------- 复盘报告 */
function renderReport() {
  var report = state.report;
  var wrap = h("div", { class: "stack" });
  wrap.appendChild(h("div", { class: "card stack" },
    h("div", { class: "tiny muted" }, state.session ? (state.session.job_company + " · " + modeLabel(state.session.mode)) : "模拟面试"),
    h("h2", null, "本场复盘"),
    h("div", { class: "overall" }, h("b", { style: "color:" + scoreColor(report.overall) }, round1(report.overall)), h("span", { class: "small muted" }, "综合分 · 共 " + report.turns + " 次作答")),
    scoreBar("准确性", report.dimensions ? report.dimensions.accuracy : 0),
    scoreBar("完整性", report.dimensions ? report.dimensions.completeness : 0),
    scoreBar("表达", report.dimensions ? report.dimensions.expression : 0),
    h("p", { class: "tiny muted" }, "生成时间 " + (report.generated_at || ""))));

  wrap.appendChild(listBlock("你的优势", report.strengths));
  wrap.appendChild(listBlock("需要补的地方", report.improvements));
  wrap.appendChild(listBlock("下一步练什么", report.next_steps));
  if (report.advice) wrap.appendChild(block("面试官建议", report.advice));
  if (report.weak_tags && report.weak_tags.length) {
    var tags = h("div", { class: "chips" });
    report.weak_tags.forEach(function (tag) { tags.appendChild(h("span", { class: "tag neutral" }, tag)); });
    wrap.appendChild(h("div", { class: "card stack" }, h("h3", null, "高频失分点"), tags));
  }

  var again = h("button", { class: "btn primary block", type: "button" }, "再练一场");
  again.addEventListener("click", function () {
    state.session = null;
    state.report = null;
    state.result = null;
    state.draft.answer = "";
    state.view = "practice";
    render();
  });
  wrap.appendChild(h("div", { class: "stack" }, again,
    h("button", { class: "btn ghost block", type: "button", onclick: function () { nav("history"); } }, "查看全部练习记录")));
  return wrap;
}

/* -------------------------------------------------------------- 记录 */
async function loadHistory() {
  try {
    state.history = await api("/practice/sessions?limit=30");
    state.historyError = null;
  } catch (err) {
    state.history = [];
    state.historyError = err.message;
  }
  render();
}

function renderHistory() {
  var wrap = h("div", { class: "stack" });
  wrap.appendChild(h("div", { class: "row between" },
    h("h1", { style: "font-size:19px" }, "练习记录"),
    h("button", { class: "btn ghost sm", type: "button", onclick: loadHistory }, "刷新")));

  if (state.historyError) wrap.appendChild(block("读取失败", state.historyError, "warn"));

  if (!state.history) {
    wrap.appendChild(emptyState("加载中…"));
    return wrap;
  }
  if (!state.history.length) {
    var go = h("button", { class: "btn primary sm", type: "button", onclick: function () { nav("practice"); } }, "去练一场");
    wrap.appendChild(emptyState("还没有练习记录。", h("div", { style: "margin-top:10px" }, go)));
    return wrap;
  }

  var list = h("div", { class: "list" });
  state.history.forEach(function (session) {
    var score = session.avg_score;
    var item = h("button", { class: "item", type: "button" },
      h("div", { class: "main" },
        h("div", { class: "title" }, session.job_title || "模拟面试"),
        h("div", { class: "sub" }, (session.job_company || "") + " · " + modeLabel(session.mode) + " · " + shortTime(session.updated_at))),
      h("div", { class: "score " + scoreTone(score) }, score === null ? "-" : round1(score)));
    item.addEventListener("click", function () { openDetail(session.id); });
    list.appendChild(item);
  });
  wrap.appendChild(list);
  return wrap;
}

async function openDetail(sessionId) {
  setBusy(true, "加载记录…");
  try {
    state.detail = await api("/practice/sessions/" + sessionId);
    state.detailTurns = await api("/practice/sessions/" + sessionId + "/turns");
  } catch (err) {
    state.detailError = err.message;
    toast(err.message, "error");
  } finally {
    setBusy(false);
    render();
  }
}

function renderDetail() {
  var session = state.detail;
  var wrap = h("div", { class: "stack" });
  var back = h("button", { class: "btn ghost sm", type: "button" }, "← 返回记录");
  back.addEventListener("click", function () { state.detail = null; state.detailTurns = null; render(); });
  wrap.appendChild(back);

  wrap.appendChild(h("div", { class: "card stack" },
    h("div", { class: "tiny muted" }, (session.job_company || "") + " · " + modeLabel(session.mode) + " · " + shortTime(session.created_at)),
    h("h2", { style: "margin:0" }, session.job_title || "模拟面试"),
    h("div", { class: "row between small" },
      h("span", { class: "muted" }, "作答 " + session.answered + "/" + session.total + " · " + (session.status === "FINISHED" ? "已完成" : "未结束")),
      h("span", null, "平均 " + (session.avg_score === null ? "-" : round1(session.avg_score))))));

  if (session.report) wrap.appendChild(statBlockFromReport(session.report));

  var turns = state.detailTurns || [];
  if (!turns.length) {
    wrap.appendChild(emptyState("这场还没有作答记录。"));
  } else {
    turns.forEach(function (turn, index) {
      var card = h("div", { class: "card stack" },
        h("div", { class: "row between" },
          h("span", { class: "tag neutral" }, "第 " + (turn.question_idx || index + 1) + " 题 · " + (turn.kind === "follow_up" ? "追问" : "作答")),
          turn.accuracy === null ? null : h("span", { class: "small muted" }, "准确 " + turn.accuracy + " · 完整 " + turn.completeness + " · 表达 " + turn.expression)),
        h("div", { class: "small muted" }, turn.question || ""),
        h("div", { class: "block" }, h("h4", null, "你的回答"), h("div", { class: "body" }, turn.content || "")),
        turn.core_issue ? block("核心问题", turn.core_issue, "warn") : null,
        turn.improvement ? block("怎么改", turn.improvement) : null);
      if (turn.reference_answer) {
        card.appendChild(h("details", null, h("summary", null, "参考回答"), h("div", { class: "body" }, turn.reference_answer)));
      }
      wrap.appendChild(card);
    });
  }

  var actions = h("div", { class: "stack" });
  if (session.status !== "FINISHED") {
    var finish = h("button", { class: "btn primary block", type: "button" }, "生成复盘报告");
    finish.addEventListener("click", async function () {
      setBusy(true, "正在生成复盘报告…");
      try {
        var report = await api("/practice/sessions/" + session.id + "/finish", { method: "POST" });
        state.detail = Object.assign({}, session, { report: report, status: "FINISHED" });
        toast("报告已生成");
      } catch (err) { toast(err.message, "error"); }
      finally { setBusy(false); render(); }
    });
    actions.appendChild(finish);
  }
  var del = h("button", { class: "btn danger block", type: "button" }, "删除这条记录");
  del.addEventListener("click", async function () {
    if (!window.confirm("删除后不可恢复，确定删除？")) return;
    try {
      await api("/practice/sessions/" + session.id, { method: "DELETE" });
      state.detail = null;
      state.detailTurns = null;
      state.history = null;
      toast("已删除");
      await loadHistory();
    } catch (err) { toast(err.message, "error"); }
  });
  actions.appendChild(del);
  wrap.appendChild(actions);
  return wrap;
}

function statBlockFromReport(report) {
  return h("div", { class: "card stack" },
    h("div", { class: "row between" },
      h("h2", { style: "margin:0" }, "复盘报告"),
      h("span", { class: "overall" }, h("b", { style: "color:" + scoreColor(report.overall) }, round1(report.overall)))),
    scoreBar("准确性", report.dimensions ? report.dimensions.accuracy : 0),
    scoreBar("完整性", report.dimensions ? report.dimensions.completeness : 0),
    scoreBar("表达", report.dimensions ? report.dimensions.expression : 0),
    listBlock("优势", report.strengths),
    listBlock("待改进", report.improvements),
    listBlock("下一步", report.next_steps),
    report.advice ? block("建议", report.advice) : null);
}

/* -------------------------------------------------------------- 统计 */
async function loadStats() {
  try {
    state.stats = await api("/stats");
    state.statsError = null;
  } catch (err) {
    state.statsError = err.message;
  }
  render();
}

function renderStats() {
  var wrap = h("div", { class: "stack" });
  wrap.appendChild(h("div", { class: "row between" },
    h("h1", { style: "font-size:19px" }, "练习统计"),
    h("button", { class: "btn ghost sm", type: "button", onclick: loadStats }, "刷新")));

  if (state.statsError) { wrap.appendChild(block("读取失败", state.statsError, "warn")); return wrap; }
  if (!state.stats) { wrap.appendChild(emptyState("加载中…")); return wrap; }
  var stats = state.stats;

  wrap.appendChild(h("div", { class: "card stack" },
    h("div", { class: "kv" }, h("span", { class: "k" }, "练习场次"), h("span", { class: "v" }, String(stats.sessions))),
    h("div", { class: "kv" }, h("span", { class: "k" }, "已完成"), h("span", { class: "v" }, String(stats.finished))),
    h("div", { class: "kv" }, h("span", { class: "k" }, "平均分"), h("span", { class: "v" }, stats.avg_score === null ? "-" : round1(stats.avg_score))),
    h("div", { class: "kv" }, h("span", { class: "k" }, "AI 调用"), h("span", { class: "v" }, String(stats.ai_calls))),
    h("div", { class: "kv" }, h("span", { class: "k" }, "失败率"), h("span", { class: "v" }, (stats.ai_error_rate * 100).toFixed(1) + "%")),
    h("div", { class: "kv" }, h("span", { class: "k" }, "平均耗时"), h("span", { class: "v" }, stats.avg_latency_ms + " ms"))));

  wrap.appendChild(h("div", { class: "card stack" },
    h("h3", null, "三维均分"),
    scoreBar("准确性", stats.dimensions ? stats.dimensions.accuracy : 0),
    scoreBar("完整性", stats.dimensions ? stats.dimensions.completeness : 0),
    scoreBar("表达", stats.dimensions ? stats.dimensions.expression : 0)));

  if (stats.weak_tags && stats.weak_tags.length) {
    var tags = h("div", { class: "chips" });
    stats.weak_tags.forEach(function (item) {
      tags.appendChild(h("span", { class: "tag neutral" }, item.tag + " · " + item.count + " 次 · " + round1(item.avg) + " 分"));
    });
    wrap.appendChild(h("div", { class: "card stack" }, h("h3", null, "高频失分点"), tags));
  }

  if (stats.recent && stats.recent.length) {
    var list = h("div", { class: "list" });
    stats.recent.forEach(function (item) {
      var row = h("button", { class: "item", type: "button" },
        h("div", { class: "main" },
          h("div", { class: "title" }, item.job_title || "模拟面试"),
          h("div", { class: "sub" }, modeLabel(item.mode) + " · " + shortTime(item.updated_at))),
        h("div", { class: "score " + scoreTone(item.avg_score) }, item.avg_score === null ? "-" : round1(item.avg_score)));
      row.addEventListener("click", function () { state.view = "history"; openDetail(item.id); });
      list.appendChild(row);
    });
    wrap.appendChild(h("div", { class: "stack" }, h("h3", null, "最近练习"), list));
  }
  return wrap;
}

/* -------------------------------------------------------------- 设置 */
function renderSettings() {
  var settings = state.settings;
  var wrap = h("div", { class: "stack" });
  wrap.appendChild(h("h1", { style: "font-size:19px" }, "设置"));

  var tokenInput = h("input", { type: "password", placeholder: "服务端配置的访问口令", autocomplete: "off" });
  tokenInput.value = settings.token;

  var providerSelect = h("select");
  [["", "使用服务端默认"], ["deepseek", "DeepSeek"], ["openai", "OpenAI"], ["custom", "自建兼容网关"]].forEach(function (pair) {
    providerSelect.appendChild(h("option", { value: pair[0] }, pair[1]));
  });
  providerSelect.value = settings.provider || "";

  var modelInput = h("input", { type: "text", placeholder: "可选，例如 deepseek-chat" });
  modelInput.value = settings.model;

  var keyInput = h("input", { type: "password", placeholder: "可选，用自己的模型 Key（只存在你手机本地）", autocomplete: "off" });
  keyInput.value = settings.key;

  var saveBtn = h("button", { class: "btn primary block", type: "button" }, "保存设置");
  saveBtn.addEventListener("click", function () {
    saveSettings({
      token: tokenInput.value.trim(),
      provider: providerSelect.value,
      model: modelInput.value.trim(),
      key: keyInput.value.trim()
    });
    toast("已保存到本机");
    testConnection();
  });

  var testBtn = h("button", { class: "btn block", type: "button" }, "测试连接");
  testBtn.addEventListener("click", function () { testConnection(); });

  var clearBtn = h("button", { class: "btn ghost block", type: "button" }, "清空本机口令与 Key");
  clearBtn.addEventListener("click", function () {
    saveSettings({ token: "", provider: "", model: "", key: "" });
    toast("已清空");
    render();
  });

  wrap.appendChild(h("div", { class: "card stack" },
    h("h3", null, "访问口令"),
    h("p", { class: "tiny muted" }, "服务端设置了 OFFERPILOT_TOKEN 时，所有接口都需要这个口令（请求头 X-API-Token）。口令只保存在浏览器本地。"),
    tokenInput));

  wrap.appendChild(h("div", { class: "card stack" },
    h("h3", null, "模型来源"),
    h("p", { class: "tiny muted" }, "不填就用服务端配好的模型；填了自己的 Key，请求会带上 X-AI-* 头，由服务端转发到对应厂商。"),
    providerSelect, modelInput, keyInput));

  wrap.appendChild(h("div", { class: "stack" }, saveBtn, testBtn, clearBtn));

  var meta = state.meta;
  var info = h("div", { class: "card stack" }, h("h3", null, "服务状态"));
  if (state.metaError) info.appendChild(block("连接失败", state.metaError, "warn"));
  if (meta) {
    info.appendChild(h("div", { class: "kv" }, h("span", { class: "k" }, "版本"), h("span", { class: "v" }, meta.version)));
    info.appendChild(h("div", { class: "kv" }, h("span", { class: "k" }, "模型已配置"), h("span", { class: "v" }, meta.ai_ready ? "是" : "否（演示模式）")));
    info.appendChild(h("div", { class: "kv" }, h("span", { class: "k" }, "演示模式"), h("span", { class: "v" }, meta.mock ? "是" : "否")));
    info.appendChild(h("div", { class: "kv" }, h("span", { class: "k" }, "需要口令"), h("span", { class: "v" }, meta.auth_required ? "是" : "否")));
    info.appendChild(h("div", { class: "kv" }, h("span", { class: "k" }, "题库规模"), h("span", { class: "v" }, JSON.stringify(meta.bank || {}))));
  }
  wrap.appendChild(info);
  wrap.appendChild(h("p", { class: "tiny muted", style: "text-align:center" }, "OfferPilot · 本地部署版 · 请求经 /api/v1 直连"));
  return wrap;
}

async function testConnection() {
  setBusy(true, "测试连接…");
  try {
    state.meta = await api("/meta");
    state.metaError = null;
    toast("连接正常 · v" + state.meta.version);
  } catch (err) {
    state.metaError = err.message;
    toast(err.message, "error");
  } finally {
    setBusy(false);
    render();
  }
}

/* -------------------------------------------------------------- 岗位库 */
async function loadJobs() {
  try {
    state.jobs = await api("/jobs");
  } catch (err) {
    state.jobs = [];
  }
}

/* -------------------------------------------------------------- 快捷键 */
function bindShortcuts() {
  document.addEventListener("keydown", function (event) {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      var box = document.getElementById("answerBox");
      if (!box) return;
      event.preventDefault();
      var btn = box.parentNode.parentNode.querySelector("button.btn.primary");
      if (btn) btn.click();
    }
  });
}

/* -------------------------------------------------------------- 启动 */
/* 支持 ?token=xxx 一次性带走口令：写进本机后立刻从地址栏抹掉。 */
function adoptTokenFromUrl() {
  var params;
  try { params = new URLSearchParams(location.search); } catch (err) { return; }
  var token = params.get("token");
  if (!token) return;
  saveSettings({ token: token });
  params.delete("token");
  var rest = params.toString();
  try {
    history.replaceState(null, "", location.pathname + (rest ? "?" + rest : "") + (location.hash || ""));
  } catch (err) { /* 老浏览器忽略 */ }
}

async function boot() {
  state.settings = loadSettings();
  adoptTokenFromUrl();
  render();
  bindShortcuts();
  try {
    state.meta = await api("/meta");
    state.metaError = null;
  } catch (err) {
    state.metaError = err.message;
  }
  await loadJobs();
  render();
}

document.addEventListener("DOMContentLoaded", boot);
