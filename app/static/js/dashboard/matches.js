// "Best matches": postings ranked by how much of them the CV covers.

import { request } from "../api.js";
import { $, el } from "../dom.js";
import { countTo, reveal } from "../motion.js";
import { POLL_LIMIT, wait } from "../polling.js";

const LIMIT = 50;

// Scores already on screen, so a reload only replays the postings that changed.
let shown = new Map();
// Postings the visitor opened or closed; the best match starts open.
const opened = new Map();
let rendered = "";
let loadId = 0;

function coveredList(items) {
  const list = el("ul", "evidence");
  for (const [i, ev] of items.entries()) {
    const li = el("li");
    li.style.setProperty("--i", i);
    const requirement = el("div");
    requirement.appendChild(el("span", "hl", ev.requirement));
    li.appendChild(requirement);
    li.appendChild(el("p", "evidence-cv", ev.cv_text));
    list.appendChild(li);
  }
  return list;
}

function gapList(items) {
  const box = el("div", "gaps");
  box.appendChild(el("h3", "", "Not found in your CV"));
  const list = el("ul");
  for (const ev of items) {
    const li = el("li");
    li.appendChild(el("span", "gap", ev.requirement));
    list.appendChild(li);
  }
  box.appendChild(list);
  return box;
}

// One block per requirement, covered ones first, like the list next to it.
function coverageBar(item) {
  const bar = el("div", "coverage");
  bar.setAttribute("aria-hidden", "true");
  for (let i = 0; i < item.total; i += 1) {
    const block = el("span", i < item.covered ? "covered" : "");
    block.style.setProperty("--i", i);
    bar.appendChild(block);
  }
  return bar;
}

function renderRankItem(item, index) {
  const id = item.application_id;
  const li = el("li", item.covered ? "rank-item" : "rank-item none");
  const head = el("div", "rank-head");
  const score = el("p", "rank-score");
  const number = el("span", "", item.score);
  score.append(number, el("span", "rank-percent", "%"));
  const title = el("div", "rank-title");
  title.append(el("h2", "", item.company), el("p", "", item.position));
  const progress = el("div", "rank-progress");
  progress.append(
    el("p", "rank-meta", `${item.covered} of ${item.total} requirements covered`),
    coverageBar(item),
  );
  const toggle = el("button", "rank-toggle");
  toggle.type = "button";
  toggle.dataset.focus = `toggle-${id}`;
  toggle.setAttribute("aria-label", `Requirements of ${item.company}`);
  head.append(score, title, progress, toggle);

  const body = el("div", "rank-body");
  body.id = `requirements-${id}`;
  toggle.setAttribute("aria-controls", body.id);
  const covered = item.evidence.filter((ev) => ev.covered);
  const gaps = item.evidence.filter((ev) => !ev.covered);
  if (covered.length) body.appendChild(coveredList(covered));
  if (gaps.length) body.appendChild(gapList(gaps));
  if (!item.total) body.appendChild(el("p", "hint", "No requirements were recognised in this posting."));
  const analyze = el("a", "rank-analyze", "Analyze with AI");
  analyze.href = "#analysis";
  analyze.dataset.focus = `analyze-${id}`;
  analyze.setAttribute("aria-label", `Analyze with AI: ${item.company}`);
  analyze.addEventListener("click", () => { $("m-application").value = id; });
  body.appendChild(analyze);

  const setOpen = (open) => {
    body.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
  };
  setOpen(opened.get(id) ?? index === 0);
  toggle.addEventListener("click", () => {
    opened.set(id, body.hidden);
    setOpen(body.hidden);
  });

  li.append(head, body);
  const before = shown.get(id);
  if (before !== item.score) reveal(li, () => countTo(number, item.score, before ?? 0));
  return li;
}

function showEmpty(message, nextLabel, nextView) {
  $("ranking-message").textContent = message;
  const next = $("ranking-next");
  next.hidden = !nextView;
  if (nextView) {
    next.textContent = nextLabel;
    next.href = `#${nextView}`;
  }
  $("ranking-empty").hidden = false;
}

function summary(items) {
  const covered = items.reduce((sum, item) => sum + item.covered, 0);
  const total = items.reduce((sum, item) => sum + item.total, 0);
  const which = items.length === LIMIT ? `your best ${LIMIT} postings` : `${items.length} posting${items.length === 1 ? "" : "s"}`;
  return `Your CV covers ${covered} of ${total} requirements across ${which}.`;
}

function render(items) {
  // Nothing changed, so an open posting or the focus in it is left alone.
  const key = JSON.stringify(items);
  if (key === rendered) return;
  rendered = key;
  const focused = document.activeElement?.closest("#ranking [data-focus]")?.dataset.focus;
  $("ranking").replaceChildren(...items.map(renderRankItem));
  if (focused) {
    document.querySelector(`#ranking [data-focus="${focused}"]`)?.focus({ preventScroll: true });
  }
  shown = new Map(items.map((item) => [item.application_id, item.score]));
  $("ranking-summary").textContent = summary(items);
  $("ranking-summary").hidden = items.length === 0;
}

export async function loadRanking(attempt = 0) {
  loadId += 1;
  const id = loadId;
  const pending = $("ranking-pending");
  try {
    const data = await request(`/me/matches?limit=${LIMIT}`);
    if (id !== loadId) return;
    $("ranking-empty").hidden = true;
    render(data.items);
    const waiting = data.not_indexed.length;
    pending.textContent = `Reading ${waiting} posting${waiting === 1 ? "" : "s"}…`;
    pending.hidden = waiting === 0;
    if (waiting && attempt < POLL_LIMIT) {
      wait().then(() => id === loadId && loadRanking(attempt + 1));
    }
    if (!data.items.length && !waiting) {
      showEmpty("Your CV is ready. Add a posting with its job description to see how it fits.", "Go to applications", "applications");
    }
  } catch (ex) {
    if (id !== loadId) return;
    render([]);
    pending.hidden = true;
    if (ex.status === 409) showEmpty(`${ex.message}. Each requirement is then matched to the CV line that covers it.`, "Go to your CV", "cv");
    else showEmpty(ex.message);
  }
}
