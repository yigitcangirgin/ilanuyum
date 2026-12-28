// Dashboard entry point: view switching, session and loading.

import { clearToken, getToken, request } from "../api.js";
import { $, showError } from "../dom.js";
import { initAnalysis } from "./analysis.js";
import { initApplications, loadApplications, openDialog } from "./applications.js";
import { initCv, loadCv } from "./cv.js";
import { initFeedback } from "./feedback.js";
import { loadRanking } from "./matches.js";

const VIEWS = ["matches", "applications", "cv", "analysis"];
const DEMO_DOMAIN = "@demo.ilanuyum.invalid";
const GUIDE_KEY = "linefit_guide_closed";

const refresh = () => Promise.all([loadApplications(), loadRanking()]);

function showView(moveFocus) {
  const hash = window.location.hash.slice(1);
  const current = VIEWS.includes(hash) ? hash : VIEWS[0];
  for (const view of VIEWS) $(`view-${view}`).hidden = view !== current;
  for (const link of document.querySelectorAll(".app-nav a")) {
    if (link.hash === `#${current}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (moveFocus) {
    const heading = $(`view-${current}`).querySelector("h1");
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

async function showUser() {
  try {
    const { email } = await request("/auth/me");
    const isDemo = email.endsWith(DEMO_DOMAIN);
    $("user-email").textContent = isDemo ? "Demo account" : email;
    $("demo-guide").hidden = !isDemo || sessionStorage.getItem(GUIDE_KEY) !== null;
  } catch (ex) {
    showError($("list-error"), ex.message);
  }
}

function closeGuide() {
  sessionStorage.setItem(GUIDE_KEY, "1");
  $("demo-guide").hidden = true;
  $("ranking-title").tabIndex = -1;
  $("ranking-title").focus({ preventScroll: true });
}

function logout() {
  clearToken();
  window.location.href = "/";
}

if (!getToken()) {
  window.location.href = "/";
} else {
  showView(false);
  window.addEventListener("hashchange", () => {
    if (window.location.hash !== "#main") showView(true);
  });
  $("logout-btn").addEventListener("click", logout);
  $("guide-close").addEventListener("click", closeGuide);
  $("guide-add").addEventListener("click", () => {
    window.location.hash = "applications";
    openDialog();
  });
  initFeedback();
  initApplications(refresh);
  initCv(refresh);
  initAnalysis();
  showUser();
  refresh();
  loadCv();
}
