// İlanUyum front-end: plain fetch + DOM APIs (user data only via textContent).
"use strict";

const TOKEN_KEY = "ilanuyum_token";
const STATUSES = ["applied", "interview", "offer", "rejected"];
const MATCH_LABELS = {
  pending: "Queued…",
  running: "Analyzing…",
  done: "Done",
  failed: "Analysis failed",
};
const POLL_MS = 2000;
const POLL_LIMIT = 30;
const EVIDENCE_SHOWN = 3;

const $ = (id) => document.getElementById(id);
const getToken = () => {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
};
const setToken = (t) => localStorage.setItem(TOKEN_KEY, t);
const clearToken = () => {
  try { localStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ }
};

function showError(el, message) {
  el.textContent = message;
  el.hidden = !message;
}

// FastAPI returns {detail: "text"} or {detail: [{loc, msg}, ...]} for 422.
function errorMessage(body, fallback) {
  const d = body && body.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    return d.map((e) => {
      const field = Array.isArray(e.loc) ? e.loc[e.loc.length - 1] : "";
      return field ? `${field}: ${e.msg}` : e.msg;
    }).join("; ");
  }
  return fallback;
}

async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(path, { ...options, headers });
  const isAuthCall = ["/auth/login", "/auth/register", "/auth/demo"].some((p) =>
    path.startsWith(p),
  );
  if (res.status === 401 && !isAuthCall) {
    clearToken();
    window.location.href = "/";
    throw new Error("Session expired");
  }
  const body = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const error = new Error(errorMessage(body, `Request failed (${res.status})`));
    error.status = res.status;
    throw error;
  }
  return body;
}

const jsonOptions = (method, data) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});

/* ---------- Landing page ---------- */

async function login(email, password) {
  const form = new URLSearchParams({ username: email, password });
  const data = await request("/auth/login", { method: "POST", body: form });
  setToken(data.access_token);
  window.location.href = "/app";
}

function initIndex() {
  if (getToken()) { window.location.href = "/app"; return; }

  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("login-error");
    showError(err, "");
    const fd = new FormData(e.target);
    try {
      await login(fd.get("username"), fd.get("password"));
    } catch (ex) {
      showError(err, ex.message);
    }
  });

  const demoButton = $("demo-button");
  if (demoButton) {
    demoButton.addEventListener("click", async () => {
      const err = $("demo-error");
      showError(err, "");
      demoButton.disabled = true;
      try {
        const data = await request("/auth/demo", { method: "POST" });
        setToken(data.access_token);
        window.location.href = "/app";
      } catch (ex) {
        showError(err, ex.message);
        demoButton.disabled = false;
      }
    });
  }

  $("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("register-error");
    showError(err, "");
    const fd = new FormData(e.target);
    const email = fd.get("email");
    const password = fd.get("password");
    try {
      await request("/auth/register", jsonOptions("POST", { email, password }));
      await login(email, password);
    } catch (ex) {
      showError(err, ex.message);
    }
  });
}

/* ---------- Dashboard ---------- */

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function tagList(items, className = "") {
  const ul = el("ul", "tags");
  for (const item of items) ul.appendChild(el("li", `tag ${className}`.trim(), item));
  return ul;
}

function skillsCell(app) {
  const td = el("td", "skills");
  if (app.skills && app.skills.length) {
    td.appendChild(tagList(app.skills));
  } else if (app.job_description) {
    td.appendChild(el("span", "muted", app.skills ? "None found" : "Extracting…"));
  } else {
    td.appendChild(el("span", "muted", "—"));
  }
  return td;
}

function statusSelect(app) {
  const select = el("select", `status-select status-${app.status}`);
  select.setAttribute("aria-label", `Status for ${app.company}`);
  for (const s of STATUSES) {
    const opt = el("option", "", s.charAt(0).toUpperCase() + s.slice(1));
    opt.value = s;
    opt.selected = s === app.status;
    select.appendChild(opt);
  }
  select.addEventListener("change", async () => {
    try {
      await request(`/applications/${app.id}`, jsonOptions("PATCH", { status: select.value }));
      await refresh();
    } catch (ex) {
      showError($("list-error"), ex.message);
      await refresh();
    }
  });
  return select;
}

function renderRow(app) {
  const tr = el("tr");
  const company = el("td");
  if (app.job_url) {
    const a = el("a", "", app.company);
    a.href = app.job_url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    company.appendChild(a);
  } else {
    company.textContent = app.company;
  }
  tr.appendChild(company);
  tr.appendChild(el("td", "", app.position));
  tr.appendChild(el("td", "date", app.applied_at));
  const statusCell = el("td");
  statusCell.appendChild(statusSelect(app));
  tr.appendChild(statusCell);
  tr.appendChild(skillsCell(app));
  tr.appendChild(el("td", "notes", app.notes || ""));

  const actions = el("td");
  const del = el("button", "btn btn-danger", "Delete");
  del.type = "button";
  del.setAttribute("aria-label", `Delete ${app.company} - ${app.position}`);
  del.addEventListener("click", async () => {
    if (!window.confirm(`Delete application at ${app.company}?`)) return;
    try {
      await request(`/applications/${app.id}`, { method: "DELETE" });
      await refresh();
    } catch (ex) {
      showError($("list-error"), ex.message);
    }
  });
  actions.appendChild(del);
  tr.appendChild(actions);
  return tr;
}

async function loadStats() {
  const stats = await request("/applications/stats");
  $("stat-total").textContent = stats.total;
  for (const s of STATUSES) $(`stat-${s}`).textContent = stats.by_status[s] ?? 0;
}

async function loadSkillStats() {
  const skills = await request("/applications/skills/stats");
  const list = $("skill-stats");
  list.replaceChildren(
    ...skills.map(({ skill, count }) => {
      const li = el("li", "tag", skill);
      li.appendChild(el("span", "tag-count", count));
      return li;
    }),
  );
  $("skills-empty").hidden = skills.length > 0;
}

function fillMatchOptions(items) {
  const select = $("m-application");
  const selected = select.value;
  select.replaceChildren(
    ...items.map((app) => {
      const opt = el("option", "", `${app.company} – ${app.position}`);
      opt.value = app.id;
      opt.selected = String(app.id) === selected;
      return opt;
    }),
  );
}

async function loadList() {
  const filter = $("status-filter").value;
  const query = filter ? `?status=${encodeURIComponent(filter)}` : "";
  const items = await request(`/applications${query}`);
  const body = $("app-rows");
  body.replaceChildren(...items.map(renderRow));
  $("empty-msg").hidden = items.length > 0;
  fillMatchOptions(items);
}

function showCvStatus(text, failed = false) {
  const box = $("cv-status");
  box.textContent = text;
  box.className = failed ? "cv-status failed" : "cv-status";
}

function renderCv(cv) {
  $("cv-delete").hidden = !cv;
  if (!cv) {
    showCvStatus("No CV uploaded yet.");
  } else if (cv.indexed) {
    showCvStatus(`${cv.filename}: Ready, ${cv.chunk_count} chunks`);
  } else {
    showCvStatus(`${cv.filename}: Indexing…`);
  }
}

async function fetchCv() {
  try {
    return await request("/me/cv");
  } catch (ex) {
    if (ex.status === 404) return null;
    throw ex;
  }
}

let cvPollId = 0;

async function pollCv() {
  cvPollId += 1;
  const id = cvPollId;
  for (let i = 0; i < POLL_LIMIT; i += 1) {
    const cv = await fetchCv();
    if (id !== cvPollId) return;
    renderCv(cv);
    if (!cv || cv.indexed) {
      await loadRanking();
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  showCvStatus("Still indexing, check back later.");
}

async function loadCv() {
  try {
    const cv = await fetchCv();
    renderCv(cv);
    if (cv && !cv.indexed) {
      pollCv().catch((ex) => showError($("cv-error"), ex.message));
    }
  } catch (ex) {
    showError($("cv-error"), ex.message);
  }
}

function renderEvidence(item) {
  const list = el("ul", "evidence");
  for (const ev of item.evidence.slice(0, EVIDENCE_SHOWN)) {
    const li = el("li", ev.covered ? "evidence-covered" : "evidence-gap");
    li.appendChild(el("span", "evidence-req", ev.requirement));
    if (ev.covered) {
      li.appendChild(el("span", "evidence-link", "↔"));
      li.appendChild(el("span", "evidence-cv", ev.cv_text));
    } else {
      li.appendChild(el("span", "evidence-link", "·"));
      li.appendChild(el("span", "evidence-missing", "Not found in your CV"));
    }
    list.appendChild(li);
  }
  return list;
}

function renderRankItem(item) {
  const li = el("li", "rank-item");
  const head = el("div", "rank-head");
  head.appendChild(el("span", "", `${item.company} – ${item.position}`));
  head.appendChild(el("span", "rank-score", `${item.score}/100`));
  li.appendChild(head);
  const bar = el("div", "rank-bar");
  bar.setAttribute("role", "img");
  bar.setAttribute("aria-label", `Match score ${item.score} out of 100`);
  const fill = el("div", "rank-bar-fill");
  fill.style.width = `${Math.max(0, Math.min(100, item.score))}%`;
  bar.appendChild(fill);
  li.appendChild(bar);
  li.appendChild(el("p", "rank-meta", `${item.covered} of ${item.total} requirements covered`));
  li.appendChild(renderEvidence(item));
  return li;
}

async function loadRanking() {
  const list = $("ranking");
  const empty = $("ranking-empty");
  const pending = $("ranking-pending");
  try {
    const data = await request("/me/matches?limit=20");
    list.replaceChildren(...data.items.map(renderRankItem));
    empty.textContent = "No postings with a description to rank yet.";
    empty.hidden = data.items.length > 0;
    const waiting = data.not_indexed.length;
    pending.textContent = `${waiting} posting${waiting === 1 ? "" : "s"} indexing…`;
    pending.hidden = waiting === 0;
  } catch (ex) {
    list.replaceChildren();
    empty.textContent = ex.message;
    empty.hidden = false;
    pending.hidden = true;
  }
}

async function onCvUpload(e) {
  e.preventDefault();
  const err = $("cv-error");
  showError(err, "");
  const file = $("cv-file").files[0];
  if (!file) {
    showError(err, "Choose a PDF file first.");
    return;
  }
  const button = e.target.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const body = new FormData();
    body.append("file", file);
    const cv = await request("/me/cv", { method: "POST", body });
    e.target.reset();
    renderCv(cv);
    await pollCv();
  } catch (ex) {
    showError(err, ex.message);
  } finally {
    button.disabled = false;
  }
}

async function onCvDelete() {
  if (!window.confirm("Delete your CV and its embeddings?")) return;
  showError($("cv-error"), "");
  try {
    await request("/me/cv", { method: "DELETE" });
    cvPollId += 1;
    renderCv(null);
    await loadRanking();
  } catch (ex) {
    showError($("cv-error"), ex.message);
  }
}

async function refresh() {
  try {
    showError($("list-error"), "");
    await Promise.all([loadStats(), loadList(), loadSkillStats(), loadRanking()]);
  } catch (ex) {
    showError($("list-error"), ex.message);
  }
}

function todayIso() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

async function onAdd(e) {
  e.preventDefault();
  const err = $("add-error");
  showError(err, "");
  const fd = new FormData(e.target);
  const payload = {
    company: fd.get("company"),
    position: fd.get("position"),
    job_url: fd.get("job_url") || null,
    status: fd.get("status"),
    applied_at: fd.get("applied_at") || todayIso(),
    notes: fd.get("notes") || null,
    job_description: fd.get("job_description") || null,
  };
  try {
    await request("/applications", jsonOptions("POST", payload));
    e.target.reset();
    $("f-date").value = todayIso();
    await refresh();
    if (payload.job_description) setTimeout(refresh, POLL_MS);
  } catch (ex) {
    showError(err, ex.message);
  }
}

function showMatchStatus(status, detail) {
  const box = $("match-status");
  box.textContent = detail ? `${MATCH_LABELS[status]}: ${detail}` : MATCH_LABELS[status];
  box.className = `match-status ${status}`;
  box.hidden = false;
}

function renderMatch(match) {
  $("match-score").textContent = match.score;
  $("match-summary").textContent = match.summary;
  $("match-matched").replaceChildren(...tagList(match.matched_skills, "tag-matched").children);
  $("match-missing").replaceChildren(...tagList(match.missing_skills, "tag-missing").children);
  $("match-suggestions").replaceChildren(...match.suggestions.map((s) => el("li", "", s)));
  $("match-evidence").replaceChildren(
    ...(match.evidence || []).map((ev) => el("li", "", `${ev.skill} — ${ev.text}`)),
  );
  $("match-evidence-block").hidden = !(match.evidence && match.evidence.length);
  $("match-result").hidden = false;
}

async function pollMatch(applicationId, matchId) {
  for (let i = 0; i < POLL_LIMIT; i += 1) {
    const match = await request(`/applications/${applicationId}/matches/${matchId}`);
    if (match.status === "done") {
      showMatchStatus("done");
      renderMatch(match);
      return;
    }
    if (match.status === "failed") {
      showMatchStatus("failed", match.error);
      return;
    }
    showMatchStatus(match.status);
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  showMatchStatus("pending", "still in the queue, check back later");
}

async function onMatch(e) {
  e.preventDefault();
  const err = $("match-error");
  showError(err, "");
  $("match-result").hidden = true;
  const applicationId = $("m-application").value;
  if (!applicationId) {
    showError(err, "Add an application first.");
    return;
  }
  const cvText = $("m-cv").value.trim();
  const button = e.target.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const match = await request(
      `/applications/${applicationId}/match`,
      jsonOptions("POST", cvText ? { cv_text: cvText } : {}),
    );
    showMatchStatus(match.status);
    await pollMatch(applicationId, match.id);
    await refresh();
  } catch (ex) {
    $("match-status").hidden = true;
    showError(err, ex.message);
  } finally {
    button.disabled = false;
  }
}

async function initDashboard() {
  if (!getToken()) { window.location.href = "/"; return; }
  $("f-date").value = todayIso();
  $("logout-btn").addEventListener("click", () => {
    clearToken();
    window.location.href = "/";
  });
  $("add-form").addEventListener("submit", onAdd);
  $("match-form").addEventListener("submit", onMatch);
  $("cv-form").addEventListener("submit", onCvUpload);
  $("cv-delete").addEventListener("click", onCvDelete);
  $("status-filter").addEventListener("change", refresh);
  try {
    const me = await request("/auth/me");
    $("user-email").textContent = me.email;
  } catch (ex) {
    showError($("list-error"), ex.message);
  }
  await Promise.all([refresh(), loadCv()]);
}

document.addEventListener("DOMContentLoaded", () => {
  const page = document.body.dataset.page;
  if (page === "index") initIndex();
  else if (page === "dashboard") initDashboard();
});
