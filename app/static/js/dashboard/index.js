// Dashboard entry point: view switching, session and loading.

import { clearToken, getToken, request } from "../api.js";
import { $, showError } from "../dom.js";
import { initAnalysis } from "./analysis.js";
import { initApplications, loadApplications } from "./applications.js";
import { initCv, loadCv } from "./cv.js";
import { loadRanking } from "./matches.js";

const VIEWS = ["matches", "applications", "cv", "analysis"];
const DEMO_DOMAIN = "@demo.ilanuyum.invalid";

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
    $("user-email").textContent = email.endsWith(DEMO_DOMAIN) ? "Demo account" : email;
  } catch (ex) {
    showError($("list-error"), ex.message);
  }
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
  initApplications(refresh);
  initCv(refresh);
  initAnalysis();
  showUser();
  refresh();
  loadCv();
}
