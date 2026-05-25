const form = document.querySelector("#researchForm");
const queryInput = document.querySelector("#query");
const messages = document.querySelector("#messages");
const submitButton = document.querySelector("#submitButton");
const newChat = document.querySelector("#newChat");
const historyList = document.querySelector("#historyList");
const historySearch = document.querySelector("#historySearch");
const searchPanel = document.querySelector("#searchPanel");
const searchChat = document.querySelector("#searchChat");
const toggleSidebar = document.querySelector("#toggleSidebar");
const accountButton = document.querySelector("#accountButton");
const accountMenu = document.querySelector("#accountMenu");
const accountMenuName = document.querySelector("#accountMenuName");
const accountMenuStatus = document.querySelector("#accountMenuStatus");
const accountLoginAction = document.querySelector("#accountLoginAction");
const accountLogoutAction = document.querySelector("#accountLogoutAction");
const accountName = document.querySelector("#accountName");
const accountStatus = document.querySelector("#accountStatus");
const authModal = document.querySelector("#authModal");
const authForm = document.querySelector("#authForm");
const authUsername = document.querySelector("#authUsername");
const authPassword = document.querySelector("#authPassword");
const authMessage = document.querySelector("#authMessage");
const registerButton = document.querySelector("#registerButton");
const loginButton = document.querySelector("#loginButton");
const authTitle = document.querySelector("#authTitle");
const authSubtitle = document.querySelector("#authSubtitle");
const authLoginTab = document.querySelector("#authLoginTab");
const authRegisterTab = document.querySelector("#authRegisterTab");
const captchaImage = document.querySelector("#captchaImage");
const captchaAnswer = document.querySelector("#captchaAnswer");
const refreshCaptcha = document.querySelector("#refreshCaptcha");
const modeButtons = [...document.querySelectorAll(".mode-option")];

const HISTORY_KEY_PREFIX = "deepResearch.chatHistory.v1";
const SIDEBAR_KEY = "deepResearch.sidebarCollapsed.v1";
const LAST_SESSION_KEY_PREFIX = "deepResearch.lastSession.v1";
const AUTH_TOKEN_KEY = "deepResearch.authToken.v1";
const REPLY_MODE_KEY = "deepResearch.replyMode.v1";
const STARTER_PROMPTS = [
  "调研一个产品或技术方向，整理市场现状、主要玩家、优缺点和选型建议。",
  "分析一篇论文或技术文章，提炼核心观点、证据链、局限和可复用方法。",
  "比较几个方案，按成本、效果、风险、落地复杂度给出推荐结论。",
];
let running = false;
let progressBubble = null;
let currentSessionId = null;
let activeRunSessionId = null;
let activeJobId = null;
let abortController = null;
let pageUnloading = false;
let explicitStopRequested = false;
let currentUser = null;
let replyMode = localStorage.getItem(REPLY_MODE_KEY) === "research" ? "research" : "chat";
let authMode = "login";
let captchaId = "";
let authPointerFrame = 0;
let authPointer = { x: 50, y: 50 };

function isCurrentSessionRunning() {
  return running && currentSessionId === activeRunSessionId;
}

function addMessage(role, html, { persist = true } = {}) {
  hideEmptyState();
  const article = document.createElement("article");
  article.className = `message ${role}`;
  article.innerHTML = `
    ${role === "user" ? "" : '<div class="avatar">D</div>'}
    <div class="bubble">${html}</div>
  `;
  messages.appendChild(article);
  messages.scrollTop = messages.scrollHeight;
  if (persist) saveCurrentSession();
  return article.querySelector(".bubble");
}

function showEmptyState() {
  if (messages.querySelector(".empty-state") || messages.querySelector(".message")) return;
  const section = document.createElement("section");
  section.className = "empty-state";
  section.innerHTML = `
    <div>
      <h2>今天想研究什么？</h2>
      <p>输入一个问题，我会自动规划范围、搜索资料、提取证据并生成报告。</p>
      <div class="starter-list">
        ${STARTER_PROMPTS.map((prompt) => `<button type="button">${escapeHtml(prompt)}</button>`).join("")}
      </div>
    </div>
  `;
  messages.appendChild(section);
}

function hideEmptyState() {
  messages.querySelector(".empty-state")?.remove();
}

function updateSubmitState() {
  submitButton.disabled = running || !queryInput.value.trim();
}

function setReplyMode(mode) {
  replyMode = mode === "research" ? "research" : "chat";
  localStorage.setItem(REPLY_MODE_KEY, replyMode);
  modeButtons.forEach((button) => {
    const active = button.dataset.mode === replyMode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-checked", active ? "true" : "false");
  });
}

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (char) => {
    const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" };
    return entities[char];
  });
}

function authToken() {
  return localStorage.getItem(AUTH_TOKEN_KEY) || "";
}

function authHeaders(extra = {}) {
  const token = authToken();
  return {
    ...extra,
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

async function authedFetch(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: authHeaders(options.headers || {}),
  });
  if (response.status === 401) {
    showAuthModal("请先登录后再开始研究。");
  }
  return response;
}

function setAuthMode(mode) {
  authMode = mode === "register" ? "register" : "login";
  const isRegister = authMode === "register";
  authTitle.textContent = isRegister ? "创建 Deep Research 账号" : "登录 Deep Research";
  authSubtitle.textContent = isRegister
    ? "创建账号后，历史聊天、后台研究任务和后续恢复都会按账号隔离。"
    : "登录后历史记录按账号隔离，研究任务可在后台继续运行。";
  loginButton.textContent = isRegister ? "创建账号" : "登录";
  registerButton.textContent = isRegister ? "返回登录" : "创建账号";
  authPassword.autocomplete = isRegister ? "new-password" : "current-password";
  authPassword.placeholder = isRegister ? "至少 8 位，包含字母和数字" : "输入密码";
  authLoginTab.classList.toggle("active", !isRegister);
  authRegisterTab.classList.toggle("active", isRegister);
  authLoginTab.setAttribute("aria-selected", isRegister ? "false" : "true");
  authRegisterTab.setAttribute("aria-selected", isRegister ? "true" : "false");
  authMessage.textContent = "";
  captchaAnswer.value = "";
  loadCaptcha();
}

async function showAuthModal(message = "", mode = "login") {
  setAuthMode(mode);
  authMessage.textContent = message;
  authModal.hidden = false;
  await loadCaptcha();
  authUsername.focus();
}

function hideAuthModal() {
  authModal.hidden = true;
  authMessage.textContent = "";
}

function setAccount(user) {
  currentUser = user;
  const username = user?.username || "未登录";
  accountName.textContent = username;
  accountStatus.textContent = user ? "后台任务已启用" : "点击登录";
  if (accountMenuName) accountMenuName.textContent = username;
  if (accountMenuStatus) accountMenuStatus.textContent = user ? "历史和任务已按账号隔离" : "登录后同步本机历史";
  if (accountLoginAction) accountLoginAction.hidden = Boolean(user);
  if (accountLogoutAction) accountLogoutAction.hidden = !user;
}

function toggleAccountMenu(forceOpen = null) {
  if (!accountMenu) return;
  const open = forceOpen === null ? accountMenu.hidden : forceOpen;
  accountMenu.hidden = !open;
  accountButton.setAttribute("aria-expanded", open ? "true" : "false");
}

async function logoutCurrentUser() {
  if (!currentUser) {
    toggleAccountMenu(false);
    showAuthModal();
    return;
  }
  if (running) detachResearchStream("已断开当前页面连接，后台研究会继续运行。");
  await authedFetch("/api/auth/logout", { method: "POST" }).catch(() => {});
  localStorage.removeItem(AUTH_TOKEN_KEY);
  setAccount(null);
  resetWorkspaceForAccount();
  toggleAccountMenu(false);
  showAuthModal("已退出登录。");
}

function storageScope() {
  return currentUser ? `user:${currentUser.id}` : "guest";
}

function historyKey() {
  return `${HISTORY_KEY_PREFIX}:${storageScope()}`;
}

function lastSessionKey() {
  return `${LAST_SESSION_KEY_PREFIX}:${storageScope()}`;
}

function resetWorkspaceForAccount() {
  currentSessionId = null;
  progressBubble = null;
  messages.innerHTML = "";
  queryInput.value = "";
  queryInput.dispatchEvent(new Event("input"));
  renderHistory(historySearch.value);
  const lastSessionId = localStorage.getItem(lastSessionKey());
  if (lastSessionId && findSession(lastSessionId)) {
    openSession(lastSessionId);
  } else {
    showEmptyState();
  }
}

async function loadCurrentUser() {
  if (!authToken()) {
    setAccount(null);
    return;
  }
  try {
    const response = await authedFetch("/api/auth/me");
    if (!response.ok) throw new Error("auth failed");
    const data = await response.json();
    setAccount(data.user);
  } catch {
    localStorage.removeItem(AUTH_TOKEN_KEY);
    setAccount(null);
  }
}

async function submitAuth(mode) {
  const username = authUsername.value.trim();
  const password = authPassword.value;
  const captchaValue = captchaAnswer.value.trim();
  authMessage.textContent = "";
  if (!username || !password || !captchaValue) {
    authMessage.textContent = "请输入用户名、密码和验证码。";
    return;
  }
  if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
    authMessage.textContent = "密码至少 8 位，并同时包含字母和数字。";
    return;
  }
  loginButton.disabled = true;
  registerButton.disabled = true;
  try {
    const response = await fetch(`/api/auth/${mode}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username,
        password,
        captchaId,
        captchaAnswer: captchaValue,
      }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      authMessage.textContent = data.detail || "登录失败。";
      await loadCaptcha();
      return;
    }
    localStorage.setItem(AUTH_TOKEN_KEY, data.token);
    setAccount(data.user);
    hideAuthModal();
    resetWorkspaceForAccount();
  } catch {
    authMessage.textContent = "无法连接服务，请稍后重试。";
    await loadCaptcha();
  } finally {
    loginButton.disabled = false;
    registerButton.disabled = false;
  }
}

async function loadCaptcha() {
  if (!captchaImage) return;
  captchaImage.removeAttribute("src");
  captchaImage.alt = "验证码加载中";
  captchaId = "";
  try {
    const response = await fetch("/api/auth/captcha", { cache: "no-store" });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "captcha failed");
    captchaId = data.captchaId || "";
    captchaImage.src = `${data.imageUrl || ""}?t=${Date.now()}`;
    captchaImage.alt = "验证码图片";
    captchaAnswer.value = "";
  } catch (error) {
    captchaImage.alt = error.message || "验证码加载失败，请刷新";
  }
}

function renderInlineMarkdown(text, sourceMap = {}) {
  let html = escapeHtml(text);
  const codeSpans = [];
  html = html.replace(/`([^`]+)`/g, (_, code) => {
    const token = `@@CODE_SPAN_${codeSpans.length}@@`;
    codeSpans.push(`<code>${code}</code>`);
    return token;
  });
  html = html
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/__([^_]+)__/g, "<strong>$1</strong>")
    .replace(/\*([^*\n]+)\*/g, "<em>$1</em>")
    .replace(/_([^_\n]+)_/g, "<em>$1</em>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>')
    .replace(/\[(S\d+)\](?!\()/g, (_, sourceId) => {
      const url = sourceMap[sourceId.toLowerCase()];
      if (!url) {
        return `[${sourceId}]`;
      }
      return `<a class="citation" href="${escapeHtml(url)}" target="_blank" rel="noreferrer" aria-label="打开来源 ${sourceId}">[${sourceId}]</a>`;
    });
  return codeSpans.reduce((result, code, index) => {
    return result.replace(`@@CODE_SPAN_${index}@@`, code);
  }, html);
}

function isTableDivider(line) {
  return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line);
}

function splitTableRow(line) {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

function renderTable(lines) {
  const headers = splitTableRow(lines[0]);
  const rows = lines.slice(2).map(splitTableRow);
  return `
    <div class="markdown-table-wrap">
      <table>
        <thead>
          <tr>${headers.map((cell) => `<th>${renderInlineMarkdown(cell)}</th>`).join("")}</tr>
        </thead>
        <tbody>
          ${rows
            .map(
              (row) =>
                `<tr>${row.map((cell) => `<td>${renderInlineMarkdown(cell)}</td>`).join("")}</tr>`,
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}

function sourceListId(item) {
  const match = item.trim().match(/^\[(S\d+)\]\s+/);
  return match ? ` id="source-${match[1].toLowerCase()}" class="source-item"` : "";
}

function extractSourceMap(lines) {
  const sourceMap = {};
  for (const line of lines) {
    const match = line.trim().match(/^(?:[-*+]\s+)?\[(S\d+)\]\s+.*?(https?:\/\/\S+)/);
    if (!match) continue;
    sourceMap[match[1].toLowerCase()] = match[2].replace(/[),.;，。；]+$/, "");
  }
  return sourceMap;
}

function renderMarkdown(text) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const sourceMap = extractSourceMap(lines);
  const html = [];
  let paragraph = [];
  let listItems = [];
  let quoteLines = [];
  let codeLines = [];
  let inCode = false;
  let codeLang = "";

  function flushParagraph() {
    if (!paragraph.length) return;
    html.push(`<p>${renderInlineMarkdown(paragraph.join(" "), sourceMap)}</p>`);
    paragraph = [];
  }

  function flushList() {
    if (!listItems.length) return;
    html.push(
      `<ul>${listItems
        .map((item) => `<li${sourceListId(item)}>${renderInlineMarkdown(item, sourceMap)}</li>`)
        .join("")}</ul>`,
    );
    listItems = [];
  }

  function flushQuote() {
    if (!quoteLines.length) return;
    html.push(`<blockquote>${quoteLines.map((line) => renderInlineMarkdown(line, sourceMap)).join("<br>")}</blockquote>`);
    quoteLines = [];
  }

  function flushLooseBlocks() {
    flushParagraph();
    flushList();
    flushQuote();
  }

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    const trimmed = line.trim();

    if (trimmed.startsWith("```")) {
      if (inCode) {
        html.push(
          `<pre><code${codeLang ? ` class="language-${escapeHtml(codeLang)}"` : ""}>${escapeHtml(
            codeLines.join("\n"),
          )}</code></pre>`,
        );
        inCode = false;
        codeLang = "";
        codeLines = [];
      } else {
        flushLooseBlocks();
        inCode = true;
        codeLang = trimmed.slice(3).trim().split(/\s+/)[0] || "";
      }
      continue;
    }

    if (inCode) {
      codeLines.push(line);
      continue;
    }

    if (!trimmed) {
      flushLooseBlocks();
      continue;
    }

    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      flushLooseBlocks();
      html.push("<hr>");
      continue;
    }

    if (index + 1 < lines.length && line.includes("|") && isTableDivider(lines[index + 1])) {
      flushLooseBlocks();
      const tableLines = [line, lines[index + 1]];
      index += 2;
      while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
        tableLines.push(lines[index]);
        index += 1;
      }
      index -= 1;
      html.push(renderTable(tableLines));
      continue;
    }

    const heading = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (heading) {
      flushLooseBlocks();
      const level = Math.min(heading[1].length + 1, 4);
      html.push(`<h${level}>${renderInlineMarkdown(heading[2], sourceMap)}</h${level}>`);
      continue;
    }

    const list = trimmed.match(/^[-*+]\s+(.+)$/) || trimmed.match(/^\d+\.\s+(.+)$/);
    if (list) {
      flushParagraph();
      flushQuote();
      listItems.push(list[1]);
      continue;
    }

    const quote = trimmed.match(/^>\s?(.*)$/);
    if (quote) {
      flushParagraph();
      flushList();
      quoteLines.push(quote[1]);
      continue;
    }

    flushList();
    flushQuote();
    paragraph.push(trimmed);
  }

  if (inCode) {
    html.push(`<pre><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
  }
  flushLooseBlocks();
  return html.join("");
}

function researchCardHtml(run = {}) {
  const confirmedSteps = normalizePlanSteps(run.confirmedPlanSteps || []);
  const plannedSteps = normalizePlanSteps(run.planSteps || []);
  const steps = confirmedSteps.length
    ? confirmedSteps
    : plannedSteps.length
      ? plannedSteps
      : ["正在生成研究计划..."];
  const totalQueries = run.totalQueries || 0;
  const completedQueries = run.completedQueries || 0;
  const searchPercent = totalQueries ? Math.round((completedQueries / totalQueries) * 100) : 0;
  const planWidth = run.phase === "planning" ? 30 : run.phase ? 100 : 12;
  const searchWidth = run.phase === "planning" ? 0 : Math.max(searchPercent, run.phase ? 12 : 0);
  const writeWidth = run.phase === "writing" ? 45 : ["done", "error"].includes(run.status) ? 100 : 0;
  const stopped = ["stopped", "error", "detached", "done"].includes(run.status) ? " stopped" : "";
  const stopDisabled = ["stopped", "error", "detached", "done"].includes(run.status) ? "disabled" : "";
  const planned = run.status === "planned";
  const activities = Array.isArray(run.activities) ? run.activities : [];
  const currentStep = run.currentStep || "正在规划研究...";
  const planTitle = run.planTitle || (run.query ? `${titleFromQuery(run.query)}研究计划` : "研究计划");
  return `
    <div class="research-card${stopped}" data-run-session="${escapeHtml(run.sessionId || "")}">
      <div class="research-head">
        <div>
          <h2>${escapeHtml(planned ? planTitle : "深度研究")}</h2>
          ${planned && run.planSummary
            ? `<p>${escapeHtml(run.planSummary)}</p>`
            : `<p>${escapeHtml(run.query || "正在准备研究任务")}</p>`}
        </div>
        ${planned
          ? ""
          : `<div class="research-actions">
              <button class="activity-button" type="button">活动</button>
              <button class="update-button" type="button">更新</button>
            </div>`}
      </div>
      <div class="check-list">
        ${steps
          .map((step, index) => {
            const done = run.status === "done" || index < completedQueries;
            const active = run.status === "running" && index === completedQueries;
            return `
              <div class="check-item${done ? " done" : ""}${active ? " active" : ""}">
                <span></span>
                <p>${escapeHtml(String(step))}</p>
              </div>
            `;
          })
          .join("")}
      </div>
      <div class="activity-panel" ${run.activityOpen ? "" : "hidden"}>
        <h3>活动历史</h3>
        <ol class="activity-list">
          ${activities.length
            ? activities.map((item) => `<li><span>${escapeHtml(item)}</span></li>`).join("")
            : "<li>暂无活动。</li>"}
        </ol>
      </div>
      ${planned
        ? ""
        : `<div class="research-status">
            <p class="current-step">${escapeHtml(currentStep)}</p>
            <span class="search-count">${Math.max(totalQueries, steps.length, 0)} 个搜索</span>
          </div>`}
      <div class="research-bottom">
        ${planned
          ? `<div class="plan-buttons">
              <button class="edit-plan-button" type="button">编辑</button>
              <button class="cancel-plan-button" type="button">取消</button>
              <button class="start-plan-button" type="button">开始</button>
            </div>`
          : `<div class="bar">
              <span class="plan-bar" style="width:${planWidth}%"></span>
              <span class="search-bar" style="width:${searchWidth}%"></span>
              <span class="write-bar" style="width:${writeWidth}%"></span>
            </div>
            <button class="stop-button" type="button" aria-label="Stop" ${stopDisabled}>■</button>`}
      </div>
    </div>
  `;
}

function resetRunUi(run = {}) {
  progressBubble = addMessage(
    "assistant",
    researchCardHtml(run),
    { persist: false },
  );
}

function loadHistory() {
  try {
    const raw = JSON.parse(localStorage.getItem(historyKey()) || "[]");
    return Array.isArray(raw) ? raw.map(sanitizeHistoryItem) : [];
  } catch {
    return [];
  }
}

function sanitizeHistoryItem(item) {
  const messages = item.messages || [];
  const hadRefreshNetworkError = messages.some((message) => isRefreshNetworkErrorHtml(message.html));
  const hasPlainChatAnswer = messages.some((message) => {
    return (
      message.role === "assistant" &&
      message.html?.includes("final-output") &&
      !message.html?.includes("answer-actions")
    );
  });
  let run = item.run ? { ...item.run } : item.run;
  if (run) {
    run.planSteps = normalizePlanSteps(run.planSteps);
    if (hadRefreshNetworkError && run.status === "error") {
      run.status = "detached";
      run.phase = "detached";
      run.currentStep = "页面已刷新或连接已断开。后台任务可能仍在运行，打开会话后会尝试恢复。";
    }
    if (hasPlainChatAnswer && run.status !== "running") {
      run = null;
    }
  }
  return {
    ...item,
    run,
    status: run?.status || (hasPlainChatAnswer ? "done" : item.status),
    messages: messages.filter((message) => {
      return !isResearchProgressHtml(message.html) && !isRefreshNetworkErrorHtml(message.html);
    }),
  };
}

function isResearchProgressHtml(html = "") {
  return html.includes("research-card") || html.includes("规划研究范围并保留关键比较对象");
}

function isRefreshNetworkErrorHtml(html = "") {
  return html.includes("network error") || html.includes("Failed to fetch");
}

function normalizePlanSteps(steps) {
  if (!Array.isArray(steps)) return [];
  return steps
    .map((step) => rewritePlanStep(String(step || "").replace(/\s+/g, " ").trim()))
    .filter(Boolean);
}

function isPlaceholderPlan(steps = []) {
  const normalized = normalizePlanSteps(steps);
  return normalized.length === 0 || (
    normalized.length === 1 && normalized[0] === "正在生成研究计划..."
  );
}

function isRootProgress(data = {}) {
  if (typeof data.is_root === "boolean") return data.is_root;
  if (typeof data.isRoot === "boolean") return data.isRoot;
  const currentDepth = Number(data.current_depth ?? data.currentDepth);
  const totalDepth = Number(data.total_depth ?? data.totalDepth);
  if (!Number.isFinite(currentDepth) || !Number.isFinite(totalDepth)) return true;
  return currentDepth >= totalDepth;
}

function rewritePlanStep(step) {
  const lower = step.toLowerCase();
  if (
    lower.includes("cover every explicitly requested entity") ||
    lower.includes("before narrowing into subtopics")
  ) {
    return "检索所有明确提到的对象，建立完整比较清单。";
  }
  if (lower.includes("recover missing coverage for")) {
    return step.replace(/recover missing coverage for/i, "补充检索").replace(/\.$/, "。");
  }
  return step;
}

function saveHistory(items) {
  localStorage.setItem(historyKey(), JSON.stringify(items.map(sanitizeHistoryItem).slice(0, 50)));
}

function findSession(id) {
  return loadHistory().find((item) => item.id === id);
}

function currentRunForSession(sessionId) {
  return findSession(sessionId)?.run || null;
}

function acceptedPlanSteps(data, sessionId) {
  const incoming = normalizePlanSteps(data.plan_steps || data.planSteps || []);
  if (!incoming.length) return null;
  const run = currentRunForSession(sessionId) || {};
  if (normalizePlanSteps(run.confirmedPlanSteps || []).length) return null;
  const existing = run.planSteps || [];
  if (isRootProgress(data) || isPlaceholderPlan(existing)) return incoming;
  return null;
}

function updateSession(id, updater) {
  const history = loadHistory();
  const index = history.findIndex((item) => item.id === id);
  if (index === -1) return null;
  updater(history[index]);
  history[index].updatedAt = new Date().toISOString();
  const [item] = history.splice(index, 1);
  history.unshift(item);
  saveHistory(history);
  renderHistory(historySearch.value);
  return item;
}

function setSessionRun(sessionId, patch) {
  if (!sessionId) return null;
  return updateSession(sessionId, (item) => {
    item.run = {
      ...(item.run || {}),
      sessionId,
      query: item.query,
      ...patch,
      updatedAt: new Date().toISOString(),
    };
    item.status = item.run.status || item.status || "ready";
  });
}

function addRunActivity(sessionId, text) {
  if (!sessionId || !text) return;
  updateSession(sessionId, (item) => {
    const run = item.run || { sessionId, query: item.query };
    const activities = [...(run.activities || []), text].slice(-80);
    item.run = { ...run, activities, updatedAt: new Date().toISOString() };
  });
  if (currentSessionId === sessionId) renderActivityList();
}

function renderActivityList() {
  const session = currentSessionId ? findSession(currentSessionId) : null;
  const activities = session?.run?.activities || [];
  const list = currentResearchCard()?.querySelector(".activity-list");
  if (!list) return;
  list.innerHTML = activities.length
    ? activities.map((item) => `<li><span>${escapeHtml(item)}</span></li>`).join("")
    : "<li>暂无活动。</li>";
}

function setSessionRunCursor(sessionId, cursor) {
  setSessionRun(sessionId, { eventCursor: cursor });
}

function clearSessionRun(sessionId) {
  if (!sessionId) return;
  updateSession(sessionId, (item) => {
    item.run = null;
    item.status = "ready";
  });
}

function appendSessionMessage(sessionId, role, html) {
  if (!sessionId) return;
  updateSession(sessionId, (item) => {
    item.messages = [...(item.messages || []), { role, html }];
  });
}

function updateSessionQuery(query) {
  if (!currentSessionId) return;
  updateSession(currentSessionId, (item) => {
    item.query ||= query;
    item.title ||= titleFromQuery(query);
    item.status = item.status || "ready";
  });
}

function titleFromQuery(query) {
  const compact = query.replace(/\s+/g, " ").trim();
  return compact.length > 22 ? `${compact.slice(0, 22)}...` : compact || "未命名研究";
}

function ensureSession(query) {
  if (currentSessionId) return;
  currentSessionId = crypto.randomUUID?.() || `session-${Date.now()}`;
  const history = loadHistory();
  history.unshift({
    id: currentSessionId,
    title: titleFromQuery(query),
    query,
    status: "ready",
    messages: [],
    updatedAt: new Date().toISOString(),
  });
  saveHistory(history);
  localStorage.setItem(lastSessionKey(), currentSessionId);
  renderHistory();
}

function serializeMessages() {
  return [...messages.querySelectorAll(".message")]
    .filter((node) => !node.querySelector(".research-card"))
    .map((node) => ({
      role: node.classList.contains("user") ? "user" : "assistant",
      html: node.querySelector(".bubble")?.innerHTML || "",
    }));
}

function markRestoredProgressCards() {
  messages.querySelectorAll(".research-card").forEach((card) => {
    card.classList.add("stopped");
    const step = card.querySelector(".current-step");
    const stopButton = card.querySelector(".stop-button");
    if (step && !["Done", "已停止"].includes(step.textContent.trim())) {
      step.textContent = "已中断";
    }
    if (stopButton) stopButton.disabled = true;
  });
}

function saveCurrentSession() {
  if (!currentSessionId) return;
  updateSession(currentSessionId, (item) => {
    item.messages = serializeMessages();
  });
  localStorage.setItem(lastSessionKey(), currentSessionId);
}

function updateSessionStatus(status, sessionId = currentSessionId) {
  if (!sessionId) return;
  updateSession(sessionId, (item) => {
    item.status = status;
    if (item.run) item.run.status = status;
  });
}

function currentSessionTitle() {
  const session = loadHistory().find((item) => item.id === currentSessionId);
  return session?.title || "deep-research";
}

function renderHistory(filter = "") {
  const normalized = filter.trim().toLowerCase();
  const history = loadHistory().filter((item) => {
    return (
      !normalized ||
      item.title.toLowerCase().includes(normalized) ||
      item.query.toLowerCase().includes(normalized)
    );
  });
  if (!history.length) {
    historyList.innerHTML = `<p class="empty-history">${normalized ? "没有匹配的历史聊天" : "暂无历史聊天"}</p>`;
    return;
  }
  historyList.innerHTML = history
    .map(
      (item) => `
        <div class="history-row ${item.id === currentSessionId ? "active" : ""}" data-id="${item.id}">
          <button class="history-open" type="button" data-id="${item.id}">
            <span class="status-dot ${escapeHtml(item.status || "ready")}"></span>
            <span>${escapeHtml(item.title)}</span>
          </button>
          <button class="history-delete" type="button" data-id="${item.id}" aria-label="删除聊天">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M18 6 6 18"></path>
              <path d="m6 6 12 12"></path>
            </svg>
          </button>
        </div>
      `,
    )
    .join("");
}

function openSession(id) {
  const session = loadHistory().find((item) => item.id === id);
  if (!session) return;
  currentSessionId = id;
  localStorage.setItem(lastSessionKey(), id);
  messages.innerHTML = "";
  for (const message of session.messages || []) {
    addMessage(message.role, message.html, { persist: false });
  }
  progressBubble = null;
  if (session.run?.status === "clarifying") {
    setReplyMode("research");
    queryInput.placeholder = "补充这些细节后，我会重新规划研究";
  } else if (session.run && session.run.status !== "done") {
    progressBubble = addMessage("assistant", researchCardHtml(session.run), { persist: false });
    if (session.run.jobId && ["running", "detached"].includes(session.run.status) && !running) {
      resumeJob(session.run.jobId, id);
    }
  }
  queryInput.value = "";
  queryInput.dispatchEvent(new Event("input"));
  renderHistory(historySearch.value);
  showEmptyState();
}

function deleteSession(id) {
  if (running && id === activeRunSessionId) return;
  const history = loadHistory().filter((item) => item.id !== id);
  saveHistory(history);
  if (currentSessionId === id) {
    currentSessionId = null;
    messages.innerHTML = "";
    queryInput.value = "";
    queryInput.dispatchEvent(new Event("input"));
    showEmptyState();
  }
  renderHistory(historySearch.value);
}

function currentResearchCard() {
  return progressBubble?.querySelector(".research-card") || null;
}

function removeProgressCardUi() {
  currentResearchCard()?.closest(".message")?.remove();
  progressBubble = null;
}

function renderPlanSteps(steps) {
  const card = currentResearchCard();
  const list = card?.querySelector(".check-list");
  if (!list || !Array.isArray(steps) || steps.length === 0) return;
  const normalized = normalizePlanSteps(steps);
  if (!normalized.length) return;
  const existing = [...list.querySelectorAll(".check-item p")].map((item) => item.textContent.trim());
  if (JSON.stringify(existing) === JSON.stringify(normalized)) return;
  list.innerHTML = normalized
    .map(
      (step, index) => `
        <div class="check-item${index === 0 ? " active" : ""}">
          <span></span>
          <p>${escapeHtml(step)}</p>
        </div>
      `,
    )
    .join("");
}

function setBar(id, value) {
  const bar = currentResearchCard()?.querySelector(id);
  if (bar) bar.style.width = `${Math.max(0, Math.min(100, value))}%`;
}

function activateStep(index) {
  const card = currentResearchCard();
  if (!card) return;
  card.querySelectorAll(".check-item").forEach((item, itemIndex) => {
    item.classList.toggle("done", itemIndex < index);
    item.classList.toggle("active", itemIndex === index);
  });
}

function setCurrentStep(text) {
  const node = currentResearchCard()?.querySelector(".current-step");
  if (node) node.textContent = text;
}

function setProgressStopped(text = "已停止") {
  setCurrentStep(text);
  const card = currentResearchCard();
  const stopButton = card?.querySelector(".stop-button");
  if (stopButton) stopButton.disabled = true;
  card?.classList.add("stopped");
}

function renderResearchError(message) {
  return `
    <div class="error-card">
      <strong>研究没有完成</strong>
      <p>${escapeHtml(message || "研究过程中发生错误，请稍后重试。")}</p>
    </div>
  `;
}

function handleEvent(payload) {
  const { event, data } = payload;
  const sessionId = activeRunSessionId;
  const isVisibleRun = currentSessionId === sessionId;
  const activity = activityText(event, data);
  if (activity) addRunActivity(sessionId, activity);
  if (event === "started") {
    const run = currentRunForSession(sessionId) || {};
    const totalQueries = data.breadth || run.totalQueries || 0;
    setSessionRun(sessionId, {
      status: "running",
      phase: "searching",
      currentStep: "已确认计划，正在启动搜索...",
      totalQueries,
      completedQueries: 0,
    });
    if (isVisibleRun) {
      setBar(".plan-bar", 100);
      activateStep(0);
      const count = currentResearchCard()?.querySelector(".search-count");
      if (count) count.textContent = `${totalQueries} 个搜索`;
      setCurrentStep("已确认计划，正在启动搜索...");
    }
  }
  if (event === "progress") {
    const rootProgress = isRootProgress(data);
    const planSteps = acceptedPlanSteps(data, sessionId);
    const existingRun = currentRunForSession(sessionId) || {};
    const totalQueries = rootProgress ? (data.total_queries || 0) : (existingRun.totalQueries || 0);
    const completedQueries = rootProgress
      ? (data.completed_queries || 0)
      : (existingRun.completedQueries || 0);
    const total = totalQueries || 1;
    const percent = Math.round((completedQueries / total) * 100);
    const currentStep = data.current_query ? `正在研究：${data.current_query}` : "正在搜索和筛选资料...";
    const patch = {
      status: "running",
      phase: "searching",
      totalQueries,
      completedQueries,
      currentStep,
    };
    if (planSteps) patch.planSteps = planSteps;
    setSessionRun(sessionId, patch);
    if (isVisibleRun) {
      if (planSteps) renderPlanSteps(planSteps);
      setBar(".plan-bar", 100);
      setBar(".search-bar", Math.max(12, percent));
      activateStep(completedQueries);
      const count = currentResearchCard()?.querySelector(".search-count");
      if (count) count.textContent = `${Math.max(1, totalQueries || 1)} 个搜索`;
      setCurrentStep(currentStep);
    }
  }
  if (event === "summary") {
    setSessionRun(sessionId, {
      status: "running",
      phase: "summarizing",
      currentStep: "已整理证据，正在准备报告...",
    });
    if (isVisibleRun) {
      setBar(".search-bar", 100);
      activateStep(Number.MAX_SAFE_INTEGER);
      setCurrentStep("已整理证据，正在准备报告...");
    }
  }
  if (event === "writing") {
    const message = data.message || "正在撰写最终报告...";
    setSessionRun(sessionId, { status: "running", phase: "writing", currentStep: message });
    if (isVisibleRun) {
      setBar(".write-bar", 45);
      activateStep(Number.MAX_SAFE_INTEGER);
      setCurrentStep(message);
    }
  }
  if (event === "final") {
    setSessionRun(sessionId, {
      status: "done",
      phase: "done",
      currentStep: "Done",
    });
    const rawOutput = data.output || "";
    const encoded = encodeURIComponent(rawOutput);
    const finalHtml = `
        <div class="answer-actions">
          <button class="copy-report" type="button" data-report="${encoded}">复制</button>
          <button class="download-report" type="button" data-report="${encoded}">下载 Markdown</button>
        </div>
        <div class="final-output">${renderMarkdown(rawOutput)}</div>
      `;
    if (isVisibleRun) {
      setBar(".write-bar", 100);
      activateStep(Number.MAX_SAFE_INTEGER);
      setCurrentStep("Done");
      const stopButton = currentResearchCard()?.querySelector(".stop-button");
      if (stopButton) stopButton.disabled = true;
      addMessage("assistant", finalHtml);
    } else {
      appendSessionMessage(sessionId, "assistant", finalHtml);
    }
    updateSessionStatus("done", sessionId);
  }
  if (event === "error") {
    setSessionRun(sessionId, {
      status: "error",
      phase: "error",
      currentStep: "Error",
    });
    updateSessionStatus("error", sessionId);
    if (isVisibleRun) {
      setCurrentStep("Error");
      addMessage("assistant", renderResearchError(data.message));
    } else {
      appendSessionMessage(sessionId, "assistant", renderResearchError(data.message));
    }
  }
  if (event === "stopped") {
    setSessionRun(sessionId, {
      status: "stopped",
      phase: "stopped",
      currentStep: data.message || "已停止",
    });
    updateSessionStatus("stopped", sessionId);
    if (isVisibleRun) setProgressStopped(data.message || "已停止");
  }
}

function activityText(event, data = {}) {
  if (event === "started") {
    return `开始研究：${data.query || "当前问题"}（${data.breadth || 0} 组搜索，${data.depth || 0} 层递归）`;
  }
  if (event === "progress") {
    const query = data.current_query || data.currentQuery;
    const done = data.completed_queries ?? data.completedQueries ?? 0;
    const total = data.total_queries ?? data.totalQueries ?? 0;
    return query ? `搜索 ${done}/${total}：${query}` : `更新研究进度 ${done}/${total}`;
  }
  if (event === "summary") {
    const completed = Array.isArray(data.completedQueries) ? data.completedQueries.length : 0;
    const failed = Array.isArray(data.failedQueries) ? data.failedQueries.length : 0;
    return `整理证据：完成 ${completed} 个查询，失败 ${failed} 个查询`;
  }
  if (event === "writing") return data.message || "开始撰写最终报告";
  if (event === "final") return "研究完成，已生成最终报告";
  if (event === "error") return `研究失败：${data.message || "未知错误"}`;
  if (event === "stopped") return data.message || "研究已停止";
  return "";
}

async function runResearch(event) {
  event.preventDefault();
  const query = queryInput.value.trim();
  if (!query) {
    const plannedRun = currentSessionId ? currentRunForSession(currentSessionId) : null;
    if (replyMode === "research" && plannedRun?.status === "planned") {
      queryInput.placeholder = `跟进问题或调整“${plannedRun.planTitle || "研究计划"}”`;
      queryInput.focus();
    }
    return;
  }
  if (replyMode === "research") {
    await startResearch(query, { appendUser: true });
  } else {
    await startChat(query, { appendUser: true });
  }
}

async function startChat(query, { appendUser }) {
  if (running) return;
  if (!query) return;
  if (!authToken()) {
    showAuthModal("请先登录后再开始对话。");
    return;
  }

  running = true;
  updateSubmitState();
  abortController = new AbortController();
  activeRunSessionId = null;
  activeJobId = null;
  ensureSession(query);
  updateSessionQuery(query);
  clearSessionRun(currentSessionId);
  removeProgressCardUi();
  if (appendUser) {
    addMessage("user", `<p>${escapeHtml(query)}</p>`);
  }
  const runSessionId = currentSessionId;
  queryInput.value = "";
  queryInput.dispatchEvent(new Event("input"));
  const pendingBubble = addMessage("assistant", `<div class="typing-answer"><span></span><span></span><span></span></div>`, { persist: false });

  try {
    const response = await authedFetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, sessionId: runSessionId }),
      signal: abortController.signal,
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.detail || `Request failed: ${response.status}`);
    }
    const data = await response.json();
    const answerHtml = `<div class="final-output">${renderMarkdown(data.answer || "")}</div>`;
    pendingBubble.innerHTML = answerHtml;
    saveCurrentSession();
    updateSessionStatus("done", runSessionId);
  } catch (error) {
    pendingBubble.innerHTML = renderResearchError(error.message || "普通回复失败，请稍后重试。");
    saveCurrentSession();
    updateSessionStatus("error", runSessionId);
  } finally {
    running = false;
    abortController = null;
    updateSubmitState();
  }
}

async function startResearch(query, { appendUser }) {
  if (running) return;
  const clarificationRun = currentSessionId ? currentRunForSession(currentSessionId) : null;
  const continuingClarification = clarificationRun?.status === "clarifying";
  const originalQuery = continuingClarification
    ? (clarificationRun.query || findSession(currentSessionId)?.query || query)
    : query;
  const planningQuery = continuingClarification
    ? [
        originalQuery,
        "用户已补充澄清信息，请基于原始问题和补充信息重新判断是否还需要澄清；若信息足够，生成研究计划。",
        `补充信息：${query}`,
      ].join("\n\n")
    : query;
  if (!query) {
    const plannedRun = currentSessionId ? currentRunForSession(currentSessionId) : null;
    if (plannedRun?.status === "planned") {
      queryInput.placeholder = `跟进问题或调整“${plannedRun.planTitle || "研究计划"}”`;
      queryInput.focus();
    }
    return;
  }
  if (!authToken()) {
    showAuthModal("请先登录后再开始研究。");
    return;
  }

  running = true;
  updateSubmitState();
  abortController = new AbortController();
  ensureSession(originalQuery);
  updateSessionQuery(originalQuery);
  if (appendUser) {
    addMessage("user", `<p>${escapeHtml(query)}</p>`);
  }
  const runSessionId = currentSessionId;
  const initialRun = {
    sessionId: runSessionId,
    query: originalQuery,
    status: "planning",
    phase: "planning",
    jobId: "",
    eventCursor: 0,
    planSteps: ["正在生成研究计划..."],
    totalQueries: 0,
    completedQueries: 0,
    currentStep: "正在生成研究计划...",
    activities: ["提交研究问题，等待系统规划。"],
  };
  setSessionRun(runSessionId, initialRun);
  queryInput.value = "";
  queryInput.dispatchEvent(new Event("input"));
  resetRunUi(initialRun);

  try {
    const planResponse = await authedFetch("/api/research/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: planningQuery, sessionId: runSessionId }),
      signal: abortController.signal,
    });
    if (!planResponse.ok) {
      const data = await planResponse.json().catch(() => ({}));
      throw new Error(data.detail || `Request failed: ${planResponse.status}`);
    }
    const preview = await planResponse.json();
    if (preview.needsClarification || preview.type === "clarification") {
      setSessionRun(runSessionId, {
        status: "clarifying",
        phase: "clarifying",
        query: originalQuery,
        clarificationQuestions: Array.isArray(preview.questions) ? preview.questions : [],
        currentStep: "等待补充研究细节。",
      });
      updateSessionStatus("clarifying", runSessionId);
      removeProgressCardUi();
      const questions = Array.isArray(preview.questions) ? preview.questions : [];
      const questionHtml = `
        <div class="clarify-card">
          <h2>先确认几个细节</h2>
          <p>这些信息会影响研究范围和最终建议。</p>
          <ol>
            ${questions.map((question) => `<li>${escapeHtml(question)}</li>`).join("")}
          </ol>
        </div>
      `;
      if (currentSessionId === runSessionId) {
        addMessage("assistant", questionHtml);
        queryInput.placeholder = "补充这些细节后，我会重新规划研究";
        queryInput.focus();
      } else {
        appendSessionMessage(runSessionId, "assistant", questionHtml);
      }
      return;
    }
    const plan = preview.plan || {};
    const plannedRun = {
      status: "planned",
      phase: "planned",
      planTitle: plan.title || `${titleFromQuery(originalQuery)}研究计划`,
      planSummary: plan.summary || "",
      planSteps: plan.steps || ["确认研究计划。"],
      confirmedPlanSteps: plan.steps || ["确认研究计划。"],
      planBreadth: plan.breadth || 0,
      planDepth: plan.depth || 0,
      planMode: plan.mode || "report",
      planRationale: plan.rationale || "",
      rewrittenQuery: plan.rewrittenQuery || planningQuery,
      assumptions: plan.assumptions || [],
      totalQueries: plan.breadth || 0,
      completedQueries: 0,
      currentStep: "确认后开始研究。",
      activities: [
        "提交研究问题，等待系统规划。",
        ...(continuingClarification ? ["已接收补充信息，重新规划研究。"] : []),
        "生成可审阅的研究计划。",
      ],
    };
    setSessionRun(runSessionId, plannedRun);
    if (currentSessionId === runSessionId) {
      removeProgressCardUi();
      progressBubble = addMessage("assistant", researchCardHtml({ ...initialRun, ...plannedRun }), { persist: false });
    }
  } catch (error) {
    handleRunError(error, runSessionId);
  } finally {
    running = false;
    abortController = null;
    updateSubmitState();
    if (currentSessionId === runSessionId) saveCurrentSession();
  }
}

async function startApprovedResearch(sessionId) {
  if (running) return;
  const run = currentRunForSession(sessionId);
  const query = run?.query || findSession(sessionId)?.query || "";
  if (!query) return;
  const researchQuery = run?.rewrittenQuery || "";

  running = true;
  updateSubmitState();
  abortController = new AbortController();
  activeRunSessionId = sessionId;
  activeJobId = null;
  document.body.classList.add("is-running");
  setSessionRun(sessionId, {
    status: "running",
    phase: "starting",
    currentStep: "正在启动后台研究...",
  });
  addRunActivity(sessionId, "确认计划，启动后台研究。");
  if (currentSessionId === sessionId) {
    removeProgressCardUi();
    progressBubble = addMessage("assistant", researchCardHtml(currentRunForSession(sessionId)), { persist: false });
  }

  try {
    const createResponse = await authedFetch("/api/research/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query,
        sessionId,
        researchQuery,
        plannedBreadth: run?.planBreadth || undefined,
        plannedDepth: run?.planDepth || undefined,
        plannedMode: run?.planMode || undefined,
      }),
      signal: abortController.signal,
    });
    if (!createResponse.ok) {
      const data = await createResponse.json().catch(() => ({}));
      throw new Error(data.detail || `Request failed: ${createResponse.status}`);
    }
    const created = await createResponse.json();
    activeJobId = created.job.id;
    setSessionRun(sessionId, { jobId: activeJobId, status: "running" });
    await connectJobStream(activeJobId, sessionId, 0);
  } catch (error) {
    handleRunError(error, sessionId);
  } finally {
    running = false;
    activeRunSessionId = null;
    activeJobId = null;
    abortController = null;
    explicitStopRequested = false;
    document.body.classList.remove("is-running");
    updateSubmitState();
    if (currentSessionId === sessionId) saveCurrentSession();
  }
}

async function resumeJob(jobId, runSessionId) {
  if (!jobId || !runSessionId || running) return;
  activeJobId = jobId;
  activeRunSessionId = runSessionId;
  setSessionRun(runSessionId, {
    status: "running",
    phase: "reconnecting",
    currentStep: "正在恢复后台研究进度...",
  });
  if (currentSessionId === runSessionId) {
    const card = currentResearchCard();
    card?.classList.remove("stopped");
    const stopButton = card?.querySelector(".stop-button");
    if (stopButton) stopButton.disabled = false;
    setCurrentStep("正在恢复后台研究进度...");
  }

  try {
    const { status, cursor } = await hydrateJob(jobId, runSessionId);
    if (["queued", "running"].includes(status)) {
      await connectJobStream(jobId, runSessionId, cursor);
      return;
    }
    if (status === "done") {
      setSessionRun(runSessionId, { status: "done", phase: "done", currentStep: "Done" });
      updateSessionStatus("done", runSessionId);
      if (currentSessionId === runSessionId) setProgressStopped("Done");
    }
    if (status === "stopped") {
      setSessionRun(runSessionId, { status: "stopped", phase: "stopped", currentStep: "已停止" });
      updateSessionStatus("stopped", runSessionId);
      if (currentSessionId === runSessionId) setProgressStopped("已停止");
    }
  } catch (error) {
    handleRunError(error, runSessionId);
  } finally {
    activeRunSessionId = null;
    activeJobId = null;
  }
}

async function hydrateJob(jobId, runSessionId) {
  const run = currentRunForSession(runSessionId) || {};
  const cursor = Math.max(0, Number(run.eventCursor || 0));
  const response = await authedFetch(`/api/research/jobs/${jobId}`);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const message = response.status === 404
      ? "后台任务不存在，可能服务已重启。请点击更新重新运行这次研究。"
      : (data.detail || `Request failed: ${response.status}`);
    throw new Error(message);
  }
  const snapshot = await response.json();
  const events = Array.isArray(snapshot.events) ? snapshot.events : [];
  activeJobId = jobId;
  activeRunSessionId = runSessionId;
  for (let index = cursor; index < events.length; index += 1) {
    const payload = { index: index + 1, ...events[index] };
    setSessionRunCursor(runSessionId, payload.index);
    handleEvent(payload);
  }
  return {
    status: snapshot.job?.status || "running",
    cursor: events.length,
  };
}

async function connectJobStream(jobId, runSessionId, cursor = 0) {
  running = true;
  activeJobId = jobId;
  activeRunSessionId = runSessionId;
  abortController = new AbortController();
  document.body.classList.add("is-running");
  updateSubmitState();
  try {
    const response = await authedFetch(`/api/research/jobs/${jobId}/stream?cursor=${cursor}`, {
      signal: abortController.signal,
    });
    if (!response.ok || !response.body) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.detail || `Request failed: ${response.status}`);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const line of lines) {
        if (!line.trim()) continue;
        const payload = JSON.parse(line);
        if (payload.index) setSessionRunCursor(runSessionId, payload.index);
        handleEvent(payload);
      }
    }
  } catch (error) {
    handleRunError(error, runSessionId);
  } finally {
    running = false;
    activeRunSessionId = null;
    activeJobId = null;
    abortController = null;
    document.body.classList.remove("is-running");
    updateSubmitState();
    if (currentSessionId === runSessionId) saveCurrentSession();
  }
}

function handleRunError(error, runSessionId) {
  const message = userFacingErrorMessage(error);
  if (error.name === "AbortError") {
    if (explicitStopRequested) {
      setSessionRun(runSessionId, { status: "stopped", phase: "stopped", currentStep: "已停止" });
      updateSessionStatus("stopped", runSessionId);
      if (currentSessionId === runSessionId) setProgressStopped("已停止");
    } else {
      setSessionRun(runSessionId, { status: "detached", phase: "detached", currentStep: "连接已暂停，后台任务可能仍在运行。" });
      if (currentSessionId === runSessionId) setProgressStopped("连接已暂停，后台任务可能仍在运行。");
    }
  } else if (pageUnloading || isNetworkDisconnect(error)) {
    setSessionRun(runSessionId, {
      status: "detached",
      phase: "detached",
      currentStep: "页面已刷新或连接已断开。正在等待重新连接。",
    });
    if (currentSessionId === runSessionId) setProgressStopped("页面已刷新或连接已断开。正在等待重新连接。");
  } else {
    setSessionRun(runSessionId, { status: "error", phase: "error", currentStep: "Error" });
    updateSessionStatus("error", runSessionId);
    if (currentSessionId === runSessionId) {
      addMessage("assistant", renderResearchError(message));
    } else {
      appendSessionMessage(runSessionId, "assistant", renderResearchError(message));
    }
  }
}

function userFacingErrorMessage(error) {
  const message = String(error?.message || "");
  if (
    message.includes("Cannot read properties") ||
    message.includes("undefined") ||
    message.includes("null")
  ) {
    return "前端状态已刷新或计划已失效，请重新生成研究计划。";
  }
  return message || "研究过程中发生错误，请稍后重试。";
}

function isNetworkDisconnect(error) {
  const message = String(error?.message || "").toLowerCase();
  return error?.name === "TypeError" && (
    message.includes("networkerror") ||
    message.includes("network error") ||
    message.includes("failed to fetch") ||
    message.includes("load failed")
  );
}

function stopResearch() {
  if (!running || !abortController) return;
  explicitStopRequested = true;
  if (activeJobId) {
    authedFetch(`/api/research/jobs/${activeJobId}/stop`, { method: "POST" }).catch(() => {});
  }
  abortController.abort();
  setProgressStopped("正在停止...");
}

function detachResearchStream(message = "连接已暂停，后台任务可能仍在运行。") {
  const sessionId = activeRunSessionId;
  if (!running || !abortController || !sessionId) return;
  setSessionRun(sessionId, {
    status: "detached",
    phase: "detached",
    currentStep: message,
  });
  if (currentSessionId === sessionId) setProgressStopped(message);
  abortController.abort();
}

function editPlannedResearch(card) {
  const sessionId = card?.dataset.runSession || currentSessionId;
  const run = currentRunForSession(sessionId);
  if (!run) return;
  queryInput.value = "";
  queryInput.placeholder = `跟进问题或调整“${run.planTitle || "研究计划"}”`;
  queryInput.dispatchEvent(new Event("input"));
  queryInput.focus();
}

function cancelPlannedResearch(card) {
  const sessionId = card?.dataset.runSession || currentSessionId;
  clearSessionRun(sessionId);
  if (currentSessionId === sessionId) {
    card?.closest(".message")?.remove();
    progressBubble = null;
    queryInput.placeholder = "获取详细报告";
    saveCurrentSession();
    showEmptyState();
  }
}

async function waitForIdle() {
  for (let attempt = 0; attempt < 30 && running; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
}

async function rerunCurrentResearch(event) {
  const card = event.target.closest(".research-card");
  if (running && card !== currentResearchCard()) return;
  const progressMessage = card?.closest(".message");
  let relatedUserMessage = progressMessage?.previousElementSibling;
  while (relatedUserMessage && !relatedUserMessage.classList.contains("user")) {
    relatedUserMessage = relatedUserMessage.previousElementSibling;
  }
  const fallbackUserMessage = [...messages.querySelectorAll(".message.user")].at(-1);
  const query = (relatedUserMessage?.textContent || fallbackUserMessage?.textContent || queryInput.value)
    .replace(/\s+/g, " ")
    .trim();
  if (!query) return;
  if (running) {
    stopResearch();
    await waitForIdle();
  }
  let node = progressMessage || relatedUserMessage?.nextElementSibling || fallbackUserMessage?.nextElementSibling;
  while (node) {
    const next = node.nextElementSibling;
    node.remove();
    node = next;
  }
  queryInput.value = query;
  queryInput.dispatchEvent(new Event("input"));
  await startResearch(query, { appendUser: false });
}

queryInput.addEventListener("input", () => {
  queryInput.style.height = "auto";
  queryInput.style.height = `${Math.min(queryInput.scrollHeight, 190)}px`;
  updateSubmitState();
});

queryInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

newChat.addEventListener("click", () => {
  currentSessionId = null;
  progressBubble = null;
  messages.innerHTML = "";
  queryInput.value = "";
  queryInput.dispatchEvent(new Event("input"));
  renderHistory(historySearch.value);
  showEmptyState();
});

searchChat.addEventListener("click", () => {
  searchPanel.hidden = !searchPanel.hidden;
  if (!searchPanel.hidden) historySearch.focus();
});

toggleSidebar.addEventListener("click", () => {
  document.body.classList.toggle("sidebar-collapsed");
  localStorage.setItem(SIDEBAR_KEY, document.body.classList.contains("sidebar-collapsed") ? "1" : "0");
});

messages.addEventListener("click", (event) => {
  const starter = event.target.closest(".starter-list button");
  if (starter) {
    queryInput.value = starter.textContent.trim();
    queryInput.dispatchEvent(new Event("input"));
    queryInput.focus();
    return;
  }

  const stopButton = event.target.closest(".stop-button");
  const stopCard = stopButton?.closest(".research-card");
  if (stopButton && stopCard?.dataset.runSession === activeRunSessionId) {
    stopResearch();
  }
  const startPlanButton = event.target.closest(".start-plan-button");
  if (startPlanButton) {
    const sessionId = startPlanButton.closest(".research-card")?.dataset.runSession || currentSessionId;
    startApprovedResearch(sessionId);
    return;
  }
  const editPlanButton = event.target.closest(".edit-plan-button");
  if (editPlanButton) {
    editPlannedResearch(editPlanButton.closest(".research-card"));
    return;
  }
  const cancelPlanButton = event.target.closest(".cancel-plan-button");
  if (cancelPlanButton) {
    cancelPlannedResearch(cancelPlanButton.closest(".research-card"));
    return;
  }
  const activityButton = event.target.closest(".activity-button");
  if (activityButton) {
    const card = activityButton.closest(".research-card");
    const panel = card?.querySelector(".activity-panel");
    if (!panel) return;
    const open = panel.hidden;
    panel.hidden = !open;
    const sessionId = card?.dataset.runSession || currentSessionId;
    setSessionRun(sessionId, { activityOpen: open });
    renderActivityList();
    return;
  }
  if (event.target.closest(".update-button")) {
    rerunCurrentResearch(event);
  }
  const reportButton = event.target.closest(".copy-report, .download-report");
  if (reportButton) {
    const markdown = decodeURIComponent(reportButton.dataset.report || "");
    if (reportButton.classList.contains("copy-report")) {
      navigator.clipboard?.writeText(markdown);
      reportButton.textContent = "已复制";
      setTimeout(() => {
        reportButton.textContent = "复制";
      }, 1200);
    } else {
      const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${currentSessionTitle()}.md`;
      link.click();
      URL.revokeObjectURL(url);
    }
  }
});

historySearch.addEventListener("input", () => renderHistory(historySearch.value));

accountButton.addEventListener("click", (event) => {
  event.stopPropagation();
  if (currentUser) {
    toggleAccountMenu();
    return;
  }
  toggleAccountMenu(false);
  showAuthModal();
});

accountMenu?.addEventListener("click", (event) => event.stopPropagation());

accountLoginAction?.addEventListener("click", () => {
  toggleAccountMenu(false);
  showAuthModal();
});

accountLogoutAction?.addEventListener("click", () => {
  logoutCurrentUser();
});

authForm.addEventListener("submit", (event) => {
  event.preventDefault();
  submitAuth(authMode);
});

registerButton.addEventListener("click", () => {
  setAuthMode(authMode === "login" ? "register" : "login");
});

authLoginTab.addEventListener("click", () => setAuthMode("login"));
authRegisterTab.addEventListener("click", () => setAuthMode("register"));
refreshCaptcha.addEventListener("click", loadCaptcha);
captchaImage.addEventListener("click", loadCaptcha);

modeButtons.forEach((button) => {
  button.addEventListener("click", () => setReplyMode(button.dataset.mode));
});

authModal.addEventListener("click", (event) => {
  if (event.target === authModal && currentUser) hideAuthModal();
});

authModal.addEventListener("pointermove", (event) => {
  const rect = authModal.getBoundingClientRect();
  authPointer = {
    x: Math.max(0, Math.min(100, ((event.clientX - rect.left) / rect.width) * 100)),
    y: Math.max(0, Math.min(100, ((event.clientY - rect.top) / rect.height) * 100)),
  };
  if (authPointerFrame) return;
  authPointerFrame = requestAnimationFrame(() => {
    authModal.style.setProperty("--auth-mouse-x", `${authPointer.x.toFixed(1)}%`);
    authModal.style.setProperty("--auth-mouse-y", `${authPointer.y.toFixed(1)}%`);
    authPointerFrame = 0;
  });
});

authModal.addEventListener("pointerleave", () => {
  authModal.style.setProperty("--auth-mouse-x", "50%");
  authModal.style.setProperty("--auth-mouse-y", "50%");
});

document.addEventListener("click", () => toggleAccountMenu(false));

window.addEventListener("beforeunload", () => {
  pageUnloading = true;
  if (running && activeRunSessionId) {
    setSessionRun(activeRunSessionId, {
      status: "detached",
      phase: "detached",
      currentStep: "页面已关闭，后台研究会继续运行；重新打开后会尝试恢复。",
    });
  }
});

historyList.addEventListener("click", (event) => {
  const deleteButton = event.target.closest(".history-delete");
  if (deleteButton) {
    deleteSession(deleteButton.dataset.id);
    return;
  }
  const button = event.target.closest(".history-open");
  if (button) openSession(button.dataset.id);
});

form.addEventListener("submit", runResearch);
if (localStorage.getItem(SIDEBAR_KEY) === "1") {
  document.body.classList.add("sidebar-collapsed");
}
setReplyMode(replyMode);

async function boot() {
  await loadCurrentUser();
  resetWorkspaceForAccount();
  if (!currentUser) showAuthModal();
}

boot();
