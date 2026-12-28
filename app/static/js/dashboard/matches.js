// "Best matches": postings ranked by how much of them the CV covers.

import { request } from "../api.js";
import { $, el } from "../dom.js";
import { countTo, reveal } from "../motion.js";

// Scores already on screen, so a reload only replays the postings that changed.
let shown = new Map();

function renderEvidence(item) {
  const list = el("ul", "evidence");
  for (const [i, ev] of item.evidence.entries()) {
    const li = el("li");
    li.style.setProperty("--i", i);
    const requirement = el("div");
    requirement.appendChild(el("span", ev.covered ? "hl" : "gap", ev.requirement));
    li.appendChild(requirement);
    li.appendChild(
      ev.covered
        ? el("div", "evidence-cv", ev.cv_text)
        : el("div", "gap-note", "Not found in your CV"),
    );
    list.appendChild(li);
  }
  if (item.total > item.evidence.length) {
    list.appendChild(el("li", "evidence-more", `Showing ${item.evidence.length} of ${item.total} requirements`));
  }
  return list;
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

function renderRankItem(item) {
  const li = el("li", "rank-item");
  const score = el("p", "rank-score");
  const number = el("span", "", item.score);
  score.appendChild(number);
  score.appendChild(el("span", "rank-percent", "%"));
  li.appendChild(score);
  const about = el("div");
  about.appendChild(el("h2", "", item.company));
  about.appendChild(el("p", "", item.position));
  about.appendChild(el("p", "rank-meta", `${item.covered} of ${item.total} requirements covered`));
  about.appendChild(coverageBar(item));
  const analyze = el("a", "rank-analyze", "Analyze with AI");
  analyze.href = "#analysis";
  analyze.setAttribute("aria-label", `Analyze with AI: ${item.company}`);
  analyze.addEventListener("click", () => { $("m-application").value = item.application_id; });
  about.appendChild(analyze);
  li.appendChild(about);
  li.appendChild(renderEvidence(item));
  const before = shown.get(item.application_id);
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

export async function loadRanking() {
  const list = $("ranking");
  const pending = $("ranking-pending");
  $("ranking-empty").hidden = true;
  try {
    const data = await request("/me/matches?limit=20");
    list.replaceChildren(...data.items.map(renderRankItem));
    shown = new Map(data.items.map((item) => [item.application_id, item.score]));
    const covered = data.items.reduce((sum, item) => sum + item.covered, 0);
    const total = data.items.reduce((sum, item) => sum + item.total, 0);
    const postings = data.items.length;
    $("ranking-summary").textContent = `Your CV covers ${covered} of ${total} requirements across ${postings} posting${postings === 1 ? "" : "s"}.`;
    $("ranking-summary").hidden = postings === 0;
    const waiting = data.not_indexed.length;
    pending.textContent = `${waiting} posting${waiting === 1 ? "" : "s"} indexing…`;
    pending.hidden = waiting === 0;
    if (!data.items.length && !waiting) {
      showEmpty("Your CV is ready. Add a posting with its job description to see how it fits.", "Go to applications", "applications");
    }
  } catch (ex) {
    list.replaceChildren();
    $("ranking-summary").hidden = true;
    pending.hidden = true;
    if (ex.status === 409) showEmpty(`${ex.message}. Each requirement is then matched to the CV sentence that covers it.`, "Go to your CV", "cv");
    else showEmpty(ex.message);
  }
}
