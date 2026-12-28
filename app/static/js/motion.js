// Chart motion. The final values are always in the page first; motion only replays how they
// got there, so nothing is lost with reduced motion or in a background tab.

const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)");
const DURATION = 700;
const running = new WeakMap();

const canMove = () => !REDUCED.matches && !document.hidden;

const onScreen = new IntersectionObserver(
  (entries) => {
    for (const { isIntersecting, target } of entries) {
      if (!isIntersecting) continue;
      onScreen.unobserve(target);
      target.classList.remove("waiting");
      target.play?.();
    }
  },
  { rootMargin: "0px 0px -12% 0px" },
);

// Paper shows everything at once.
window.addEventListener("beforeprint", () => {
  for (const node of document.querySelectorAll(".waiting")) node.classList.remove("waiting");
});

// Holds a chart at its starting state until it is first seen, then lets it draw in.
export function reveal(node, play) {
  if (!canMove()) return;
  node.classList.add("waiting");
  node.play = play;
  onScreen.observe(node);
}

// Counts a number up or down to its new value; a newer call takes over from an older one.
export function countTo(node, to, from = Number(node.textContent) || 0) {
  cancelAnimationFrame(running.get(node));
  if (from === to || !canMove()) {
    node.textContent = to;
    return;
  }
  const start = performance.now();
  const step = (now) => {
    const t = Math.min(1, Math.max(0, now - start) / DURATION);
    node.textContent = Math.round(from + (to - from) * (1 - (1 - t) ** 3));
    if (t < 1) running.set(node, requestAnimationFrame(step));
  };
  running.set(node, requestAnimationFrame(step));
}

// Sets the share a bar shows, 0 to 1. CSS moves it there from its old value.
export function setShare(node, share) {
  node.style.setProperty("--share", share);
}
