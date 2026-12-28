// Landing page: the example papers and the demo.

import { initAccount } from "./account.js";
import { getToken, request, setToken } from "./api.js";
import { $, showError } from "./dom.js";
import { reveal } from "./motion.js";
import { initTrace } from "./trace.js";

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

if (getToken()) window.location.href = "/app";

reveal($("similarity"));

document.fonts.ready.then(() => new ResizeObserver(drawWires).observe($("papers")));

initAccount();
initTrace();

for (const button of document.querySelectorAll("[data-demo]")) {
  const label = button.textContent;
  const error = $(button.dataset.demo);
  button.disabled = false;
  button.addEventListener("click", async () => {
    showError(error, "");
    button.disabled = true;
    button.textContent = "Preparing your demo…";
    try {
      const data = await request("/auth/demo", { method: "POST" });
      setToken(data.access_token);
      window.location.href = "/app";
    } catch (ex) {
      showError(error, ex.message);
      button.disabled = false;
      button.textContent = label;
    }
  });
}
