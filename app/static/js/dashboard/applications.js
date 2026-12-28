// "Applications": list, statistics, status changes and the add dialog.

import { jsonOptions, request } from "../api.js";
import { $, el, showError, tagList } from "../dom.js";
import { countTo, reveal, setShare } from "../motion.js";
import { wait } from "../polling.js";
import { fillMatchOptions } from "./analysis.js";
import { confirmDelete, hideNotice, notify } from "./feedback.js";

const STATUSES = ["applied", "interview", "offer", "rejected"];
const TOP_SKILLS = 8;
const TIP_NAMES = 5;
const TIP_CHARS = 30;
const DATE = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

// Every saved application, whatever the filter shows; the skill chart names them.
let saved = [];

// Reloads every view that depends on the applications; set by initApplications.
let refresh = async () => {};

// The application open in the dialog, or null while a new one is added.
let editing = null;
let saving = false;
let listId = 0;

const capital = (word) => word.charAt(0).toUpperCase() + word.slice(1);

// Rows are rebuilt on every load; this puts the focus back where the visitor was working.
function focusRow(id, selector) {
  const target = document.querySelector(`#app-rows tr[data-id="${id}"] ${selector}`);
  (target ?? $("status-filter")).focus();
}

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
    const opt = el("option", "", capital(s));
    opt.value = s;
    opt.selected = s === app.status;
    select.appendChild(opt);
  }
  select.addEventListener("change", async () => {
    try {
      await request(`/applications/${app.id}`, jsonOptions("PATCH", { status: select.value }));
      hideNotice();
      await refresh();
      focusRow(app.id, "select");
    } catch (ex) {
      select.value = app.status;
      notify(`The status of ${app.company} was not changed. ${ex.message}`, { error: true });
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
  const level = [
    app.seniority && capital(app.seniority),
    app.experience_years && `${app.experience_years}+ years`,
  ].filter(Boolean);
  if (level.length) td.appendChild(el("div", "app-level", level.join(", ")));
  if (app.notes) td.appendChild(el("div", "app-notes", app.notes));
  return td;
}

function iconButton(kind, label, onClick) {
  const button = el("button", `icon-btn icon-${kind}`);
  button.type = "button";
  button.setAttribute("aria-label", label);
  button.title = capital(kind);
  button.addEventListener("click", onClick);
  return button;
}

async function onDelete(app) {
  const sure = await confirmDelete(
    `Delete ${app.company}?`,
    "The application, its notes and its AI analyses are removed. This cannot be undone.",
  );
  if (!sure) return;
  const row = document.querySelector(`#app-rows tr[data-id="${app.id}"]`);
  const neighbour = row?.nextElementSibling ?? row?.previousElementSibling;
  try {
    await request(`/applications/${app.id}`, { method: "DELETE" });
    await refresh();
    notify(`${app.company} was deleted.`);
    focusRow(neighbour?.dataset.id, ".icon-delete");
  } catch (ex) {
    notify(`${app.company} was not deleted. ${ex.message}`, { error: true });
  }
}

function renderRow(app) {
  const tr = el("tr");
  tr.dataset.id = app.id;
  tr.appendChild(companyCell(app));
  tr.appendChild(skillsCell(app));
  tr.appendChild(el("td", "date", DATE.format(new Date(app.applied_at))));
  const statusCell = el("td");
  statusCell.appendChild(statusSelect(app));
  tr.appendChild(statusCell);
  const actions = el("td", "actions");
  const name = `${app.company} - ${app.position}`;
  actions.append(
    iconButton("edit", `Edit ${name}`, () => openDialog(app)),
    iconButton("delete", `Delete ${name}`, () => onDelete(app)),
  );
  tr.appendChild(actions);
  return tr;
}

async function loadStats() {
  const stats = await request("/applications/stats");
  countTo($("stat-total"), stats.total);
  for (const s of STATUSES) {
    const count = stats.by_status[s] ?? 0;
    countTo($(`stat-${s}`), count);
    const share = stats.total ? count / stats.total : 0;
    setShare($(`bar-${s}`), share);
    $(`share-${s}`).textContent = `${Math.round(share * 100)}%`;
  }
}

const STATE_LABELS = { true: "postings, in your CV", false: "postings, not in your CV", null: "postings" };

function skillRow(skill) {
  const li = el("li");
  li.dataset.skill = skill;
  // A button, so the detail also opens with the keyboard and on touch.
  const row = el("button", "bar-row");
  row.type = "button";
  row.appendChild(el("span", "bar-name", skill));
  const track = el("span", "bar-track");
  track.appendChild(el("span", "bar"));
  track.appendChild(el("span", "bar-value"));
  row.appendChild(track);
  row.appendChild(el("span", "sr-only bar-state"));
  const tip = el("span", "tip");
  tip.id = `tip-${skill.replace(/\W/g, (c) => c.charCodeAt(0))}`;
  row.setAttribute("aria-describedby", tip.id);
  const fill = () => {
    li.classList.remove("tip-off");
    const names = saved.filter((app) => app.skills?.includes(skill)).map((app) => app.company.length > TIP_CHARS ? `${app.company.slice(0, TIP_CHARS)}…` : app.company);
    const more = names.length - TIP_NAMES;
    tip.textContent = `Asked for by ${names.slice(0, TIP_NAMES).join(", ")}${more > 0 ? ` and ${more} more` : ""}`;
  };
  row.addEventListener("pointerenter", fill);
  row.addEventListener("focus", fill);
  li.append(row, tip);
  return li;
}

async function loadSkillStats() {
  const skills = await request("/applications/skills/stats");
  const top = skills.slice(0, TOP_SKILLS);
  const most = top.length ? top[0].count : 1;
  const compared = top.length > 0 && top[0].in_cv !== null;
  const have = skills.filter((item) => item.in_cv).length;
  $("skills-takeaway").textContent = compared
    ? `Your CV shows ${have} of the ${skills.length} skills your postings ask for.`
    : "Upload your CV to see which of these it shows.";
  $("skills-takeaway").hidden = top.length === 0;
  $("skills-legend").hidden = !compared;
  const list = $("skill-stats");
  // Keep the rows that stay, so their bars move from the old length to the new one.
  const rows = new Map([...list.children].map((li) => [li.dataset.skill, li]));
  list.replaceChildren(
    ...top.map(({ skill, count, in_cv: inCv }, i) => {
      const li = rows.get(skill) ?? skillRow(skill);
      li.style.setProperty("--i", i);
      li.querySelector(".bar-value").textContent = count;
      setShare(li, count / most);
      li.classList.toggle("is-gap", inCv === false);
      li.querySelector(".bar-state").textContent = STATE_LABELS[inCv];
      return li;
    }),
  );
  if (rows.size === 0 && skills.length) reveal(list);
  const others = skills.slice(TOP_SKILLS);
  const names = (inCv) => others.filter((item) => item.in_cv === inCv).map((item) => item.skill).join(", ");
  $("skill-others").textContent = [
    names(null) && `Also asked for: ${names(null)}.`,
    names(true) && `Also in your CV: ${names(true)}.`,
    names(false) && `Also not in your CV: ${names(false)}.`,
  ].filter(Boolean).join(" ");
  $("skill-others").hidden = others.length === 0;
  $("skills-empty").hidden = skills.length > 0;
}

async function loadList() {
  listId += 1;
  const id = listId;
  const filter = $("status-filter").value;
  const query = filter ? `?status=${encodeURIComponent(filter)}` : "";
  const [items, all] = await Promise.all([
    request(`/applications${query}`),
    filter ? request("/applications") : null,
  ]);
  // A slower answer to an earlier filter must not replace this one.
  if (id !== listId) return;
  $("app-rows").replaceChildren(...items.map(renderRow));
  saved = all || items;
  $("list-count").textContent = filter ? `${items.length} of ${saved.length}` : `${saved.length} in total`;
  document.querySelector(".app-table").hidden = items.length === 0;
  $("empty-msg").textContent = saved.length ? "No applications with this status." : "No applications yet. Add the first one to see its skills and score.";
  $("empty-msg").hidden = items.length > 0;
  fillMatchOptions(saved);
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

export function openDialog(app = null) {
  editing = app;
  const form = $("add-form");
  form.reset();
  showError($("add-error"), "");
  $("add-title").textContent = app ? "Edit application" : "Add application";
  $("add-submit").textContent = app ? "Save changes" : "Add application";
  $("f-date").value = todayIso();
  if (app) {
    for (const input of form.elements) {
      if (input.name) input.value = app[input.name] ?? "";
    }
  }
  $("add-dialog").showModal();
}

async function onSave(e) {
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
  const app = editing;
  const button = $("add-submit");
  // A second click must not save it twice.
  saving = button.disabled = $("add-cancel").disabled = true;
  try {
    if (app) await request(`/applications/${app.id}`, jsonOptions("PATCH", payload));
    else await request("/applications", jsonOptions("POST", payload));
    $("add-dialog").close();
    await refresh();
    notify(
      `${payload.company} was ${app ? "saved" : "added"}.`,
      payload.job_description ? { link: { label: "See how it matches", href: "#matches" } } : {},
    );
    if (app) focusRow(app.id, ".icon-edit");
    if (payload.job_description) wait().then(refresh);
  } catch (ex) {
    showError(err, ex.message);
  } finally {
    saving = button.disabled = $("add-cancel").disabled = false;
    if ($("add-dialog").open) button.focus();
  }
}

export function initApplications(onChange) {
  refresh = onChange;
  reveal($("status-chart"));
  $("add-open").addEventListener("click", () => openDialog());
  $("add-cancel").addEventListener("click", () => $("add-dialog").close());
  // Closed while saving, the answer would arrive in whatever dialog is open by then.
  $("add-dialog").addEventListener("cancel", (e) => saving && e.preventDefault());
  // A second Escape in a row skips the cancel event, so the key is stopped too.
  $("add-dialog").addEventListener("keydown", (e) => {
    if (saving && e.key === "Escape") e.preventDefault();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    for (const li of document.querySelectorAll("#skill-stats li:is(:hover, :focus-within)")) li.classList.add("tip-off");
  });
  $("add-form").addEventListener("submit", onSave);
  $("status-filter").addEventListener("change", loadApplications);
}
