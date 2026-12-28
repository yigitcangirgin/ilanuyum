// DOM helpers. User data is only ever written with textContent.

export const $ = (id) => document.getElementById(id);

export function showError(el, message) {
  el.textContent = message;
  el.hidden = !message;
}

export function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

export function tagList(items, className = "") {
  const ul = el("ul", "tags");
  for (const item of items) ul.appendChild(el("li", `tag ${className}`.trim(), item));
  return ul;
}
