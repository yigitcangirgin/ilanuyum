// Messages that stay in view wherever the page is scrolled, and the delete confirmation.

import { $, el } from "../dom.js";

const SHOW_MS = 8000;
let timer = null;
// Where the focus was before it entered the message.
let before = null;

// Errors stay until they are closed or replaced.
export function notify(text, { error = false, link = null } = {}) {
  clearTimeout(timer);
  const message = $("toast-message");
  message.replaceChildren(el("span", "", text));
  if (link) {
    const a = el("a", "", link.label);
    a.href = link.href;
    a.addEventListener("click", hideNotice);
    message.append(" ", a);
  }
  $("toast").classList.toggle("is-error", error);
  $("toast").classList.add("shown");
  if (!error) timer = setTimeout(expire, SHOW_MS);
}

function expire() {
  // Someone is reading it or about to press its link.
  if ($("toast").matches(":hover, :focus-within")) timer = setTimeout(expire, SHOW_MS);
  else hideNotice();
}

export function hideNotice() {
  clearTimeout(timer);
  const toast = $("toast");
  if (toast.contains(document.activeElement)) {
    const target = before?.isConnected ? before : document.querySelector(".view:not([hidden]) h1");
    if (target.tagName === "H1") target.tabIndex = -1;
    target.focus({ preventScroll: true });
  }
  toast.classList.remove("shown");
  $("toast-message").replaceChildren();
}

export function confirmDelete(title, text) {
  const dialog = $("confirm-dialog");
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "delete"), { once: true });
  });
}

export function initFeedback() {
  $("toast-close").addEventListener("click", hideNotice);
  $("toast").addEventListener("focusin", (e) => {
    if (!$("toast").contains(e.relatedTarget)) before = e.relatedTarget;
  });
}
