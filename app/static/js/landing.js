// Landing page: the example papers, demo, registration and login.

import { getToken, jsonOptions, request, setToken } from "./api.js";
import { $, showError } from "./dom.js";
import { reveal } from "./motion.js";

const NARROW = window.matchMedia("(max-width: 640px)");

// Connects each highlighted requirement to the CV sentence that covers it.
function drawWires() {
  const papers = $("papers");
  const svg = papers.querySelector(".wires");
  const origin = papers.getBoundingClientRect();
  for (const [i, from] of papers.querySelectorAll("[data-from]").entries()) {
    const to = papers.querySelector(`[data-to="${from.dataset.from}"]`);
    // A highlight can wrap; start at its first line and end at the first line of the target.
    const a = from.getClientRects()[0];
    const b = to.getClientRects()[0];
    const y1 = a.top + a.height / 2 - origin.top;
    const y2 = b.top + b.height / 2 - origin.top;
    let d;
    if (NARROW.matches) {
      const x1 = a.left - origin.left;
      const x2 = b.left - origin.left;
      const edge = 14 - i * 10;
      d = `M${x1} ${y1}C${edge} ${y1} ${edge} ${y1} ${edge} ${y1 + 24}V${y2 - 24}C${edge} ${y2} ${edge} ${y2} ${x2} ${y2}`;
    } else {
      const x1 = a.right - origin.left;
      const x2 = b.left - origin.left;
      const bend = Math.max(24, (x2 - x1) / 2);
      d = `M${x1} ${y1}C${x1 + bend} ${y1} ${x2 - bend} ${y2} ${x2} ${y2}`;
    }
    // Reuse the paths on resize so the draw-in animation plays only once.
    let path = svg.children[i];
    if (!path) {
      path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("pathLength", "1");
      svg.appendChild(path);
    }
    path.setAttribute("d", d);
  }
}

async function login(email, password) {
  const form = new URLSearchParams({ username: email, password });
  const data = await request("/auth/login", { method: "POST", body: form });
  setToken(data.access_token);
  window.location.href = "/app";
}

if (getToken()) window.location.href = "/app";

reveal($("similarity"));

document.fonts.ready.then(() => new ResizeObserver(drawWires).observe($("papers")));

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!e.target.reportValidity()) return;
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
    demoButton.textContent = "Preparing your demo…";
    try {
      const data = await request("/auth/demo", { method: "POST" });
      setToken(data.access_token);
      window.location.href = "/app";
    } catch (ex) {
      showError(err, ex.message);
      demoButton.disabled = false;
      demoButton.textContent = "Try the demo";
    }
  });
}

$("register-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!e.target.reportValidity()) return;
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
