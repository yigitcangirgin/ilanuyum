// "Applications": list, statistics, status changes and the add dialog.

import { jsonOptions, request } from "../api.js";
import { $, el, showError, tagList } from "../dom.js";
import { wait } from "../polling.js";
import { fillMatchOptions } from "./analysis.js";

const STATUSES = ["applied", "interview", "offer", "rejected"];

// Reloads every view that depends on the applications; set by initApplications.
let refresh = async () => {};

function skillsCell(app) {
  const td = el("td");
  if (app.skills && app.skills.length) {
    td.appendChild(tagList(app.skills));
  } else if (app.job_description) {
    td.appendChild(el("span", "muted", app.skills ? "None found" : "Extracting…"));
  } else {
    td.appendChild(el("span", "muted", "No job description"));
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
      await refresh();
      showError($("list-error"), ex.message);
    }
  });
  return select;
}

function companyCell(app) {
  const td = el("td");
  const company = el(app.job_url ? "a" : "span", "app-company", app.company);
  if (app.job_url) {
    company.href = app.job_url;
    company.target = "_blank";
    company.rel = "noopener noreferrer";
  }
  td.appendChild(company);
  td.appendChild(el("div", "app-position", app.position));
  if (app.notes) td.appendChild(el("div", "app-notes", app.notes));
  return td;
}

function renderRow(app) {
  const tr = el("tr");
  tr.appendChild(companyCell(app));
  tr.appendChild(skillsCell(app));
  tr.appendChild(el("td", "date", app.applied_at));
  const statusCell = el("td");
  statusCell.appendChild(statusSelect(app));
  tr.appendChild(statusCell);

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

async function loadList() {
  const filter = $("status-filter").value;
  const query = filter ? `?status=${encodeURIComponent(filter)}` : "";
  const [items, all] = await Promise.all([
    request(`/applications${query}`),
    filter ? request("/applications") : null,
  ]);
  const body = $("app-rows");
  body.replaceChildren(...items.map(renderRow));
  $("empty-msg").hidden = items.length > 0;
  fillMatchOptions(all || items);
}

export async function loadApplications() {
  showError($("list-error"), "");
  try {
    await Promise.all([loadStats(), loadList(), loadSkillStats()]);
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
  if (!e.target.reportValidity()) return;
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
    $("add-dialog").close();
    await refresh();
    if (payload.job_description) wait().then(refresh);
  } catch (ex) {
    showError(err, ex.message);
  }
}

export function initApplications(onChange) {
  refresh = onChange;
  $("f-date").value = todayIso();
  $("add-open").addEventListener("click", () => $("add-dialog").showModal());
  $("add-cancel").addEventListener("click", () => $("add-dialog").close());
  $("add-form").addEventListener("submit", onAdd);
  $("status-filter").addEventListener("change", loadApplications);
}
