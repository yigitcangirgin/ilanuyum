// "How it is built": follows one CV upload through the parts of the system.

import { $ } from "./dom.js";
import { reveal } from "./motion.js";

const STEP_MS = 2800;
// Every connection of the map, drawn behind the parts.
const LINKS = ["B R", "R S", "S D", "S Q", "Q W", "W D"];

const map = document.querySelector(".trace-map");
const svg = map.querySelector("svg");
const steps = [...document.querySelectorAll(".trace-steps li")];
const play = $("trace-play");
let current = 0;
let timer = null;

function addPath(className) {
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("class", className);
  path.setAttribute("pathLength", "1");
  svg.appendChild(path);
  return path;
}

const links = LINKS.map(() => addPath("link"));
const route = addPath("route");
const packet = addPath("packet");

const node = (key) => map.querySelector(`[data-node="${key}"]`);

// Runs through the middle of each part; the parts cover the lines behind them.
function lineThrough(keys) {
  const origin = map.getBoundingClientRect();
  const points = keys.split(" ").map((key) => {
    const box = node(key).getBoundingClientRect();
    return `${box.left + box.width / 2 - origin.left} ${box.top + box.height / 2 - origin.top}`;
  });
  return `M${points.join("L")}`;
}

function draw() {
  for (const [i, keys] of LINKS.entries()) links[i].setAttribute("d", lineThrough(keys));
  const d = lineThrough(steps[current].dataset.path);
  route.setAttribute("d", d);
  packet.setAttribute("d", d);
}

function show(index) {
  current = index;
  const keys = steps[index].dataset.path.split(" ");
  for (const [i, step] of steps.entries()) {
    const on = i === index;
    step.classList.toggle("on", on);
    if (on) step.querySelector("button").setAttribute("aria-current", "step");
    else step.querySelector("button").removeAttribute("aria-current");
  }
  for (const part of map.querySelectorAll("[data-node]")) {
    part.classList.toggle("on", keys.includes(part.dataset.node));
    part.classList.toggle("end", part.dataset.node === keys.at(-1));
  }
  draw();
  // Restarts the movement along the new route.
  svg.classList.remove("moving");
  svg.getBoundingClientRect();
  svg.classList.add("moving");
}

function stop(label) {
  clearTimeout(timer);
  timer = null;
  play.textContent = label;
}

function next() {
  timer = setTimeout(() => {
    if (current === steps.length - 1) {
      stop("Play again");
      return;
    }
    show(current + 1);
    next();
  }, STEP_MS);
}

function start() {
  show(current === steps.length - 1 ? 0 : current);
  play.textContent = "Pause";
  next();
}

export function initTrace() {
  new ResizeObserver(draw).observe(map);
  show(0);
  play.hidden = false;
  play.addEventListener("click", () => (timer ? stop("Play") : start()));
  for (const [i, step] of steps.entries()) {
    step.querySelector("button").addEventListener("click", () => {
      stop("Play");
      show(i);
    });
  }
  // Plays once when it is first seen, unless the visitor already used it.
  reveal($("trace"), () => timer === null && current === 0 && start());
}
