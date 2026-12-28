// "AI analysis": start an LLM analysis and poll for its result.

import { jsonOptions, request } from "../api.js";
import { $, el, showError, tagList } from "../dom.js";
import { countTo, reveal, setShare } from "../motion.js";
import { POLL_LIMIT, wait } from "../polling.js";

const MATCH_LABELS = {
  pending: "Queued…",
  running: "Analyzing…",
  done: "Done",
  failed: "Analysis failed",
};

export function fillMatchOptions(items) {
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

function showMatchStatus(status, detail) {
  const box = $("match-status");
  box.textContent = detail ? `${MATCH_LABELS[status]}: ${detail}` : MATCH_LABELS[status];
  box.className = `match-status ${status}`;
  box.hidden = false;
}

function renderMatch(match) {
  $("match-score").textContent = match.score;
  setShare($("match-meter"), match.score / 100);
  reveal($("match-result"), () => countTo($("match-score"), match.score, 0));
  $("match-summary").textContent = match.summary;
  $("match-matched").replaceChildren(...tagList(match.matched_skills, "tag-matched").children);
  $("match-missing").replaceChildren(...tagList(match.missing_skills, "tag-missing").children);
  $("match-suggestions").replaceChildren(...match.suggestions.map((s) => el("li", "", s)));
  $("match-evidence").replaceChildren(
    ...(match.evidence || []).map((ev) => el("li", "", `${ev.skill}: ${ev.text}`)),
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
    await wait();
  }
  showMatchStatus("pending", "still in the queue, check back later");
}

async function onMatch(e) {
  e.preventDefault();
  const err = $("match-error");
  showError(err, "");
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
    $("match-result").hidden = true;
    $("match-placeholder").hidden = true;
    showMatchStatus(match.status);
    await pollMatch(applicationId, match.id);
  } catch (ex) {
    $("match-status").hidden = true;
    $("match-placeholder").hidden = !$("match-result").hidden;
    showError(err, ex.message);
  } finally {
    button.disabled = false;
  }
}

export function initAnalysis() {
  $("match-form").addEventListener("submit", onMatch);
}
