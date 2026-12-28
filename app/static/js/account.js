// The account card: tabs, field checks, registration and login.

import { EXPIRED_KEY, jsonOptions, request, setToken } from "./api.js";
import { $, showError } from "./dom.js";

const TABS = [$("register-title"), $("login-title")];

function selectTab(tab) {
  for (const other of TABS) {
    const on = other === tab;
    other.setAttribute("aria-selected", String(on));
    other.tabIndex = on ? 0 : -1;
    $(other.getAttribute("aria-controls")).hidden = !on;
  }
}

function problem(input) {
  const { valueMissing, typeMismatch, tooShort } = input.validity;
  const isEmail = input.type === "email";
  if (valueMissing) return isEmail ? "Enter your email address." : "Enter your password.";
  if (typeMismatch || (isEmail && !/@[^@\s]+\.[^@\s]+$/.test(input.value.trim()))) {
    return "Enter a full address, such as name@example.com.";
  }
  // tooShort only covers typed text, so a pasted or filled value is measured too.
  if (tooShort || input.value.length < input.minLength) return `Use at least ${input.minLength} characters.`;
  return "";
}

function check(input) {
  const message = problem(input);
  showError($(`${input.id}-error`), message);
  input.setAttribute("aria-invalid", String(Boolean(message)));
  return !message;
}

function initForm(form, busyLabel, send) {
  const inputs = [...form.querySelectorAll("input")];
  const button = form.querySelector("[type=submit]");
  // Disabled in the page, so nothing is sent before this script checks it.
  button.disabled = false;
  const label = button.textContent;
  const error = form.querySelector(".form-error");
  for (const input of inputs) {
    // An empty field is only a mistake once the form is sent.
    input.addEventListener("blur", () => input.value && check(input));
    input.addEventListener("input", () => input.getAttribute("aria-invalid") === "true" && check(input));
  }
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError(error, "");
    const wrong = inputs.filter((input) => !check(input));
    if (wrong.length) {
      wrong[0].focus();
      return;
    }
    button.disabled = true;
    button.textContent = busyLabel;
    try {
      await send(...inputs.map((input) => input.value));
    } catch (ex) {
      showError(error, ex.message);
      button.disabled = false;
      button.textContent = label;
    }
  });
}

async function login(email, password) {
  const form = new URLSearchParams({ username: email, password });
  const data = await request("/auth/login", { method: "POST", body: form });
  setToken(data.access_token);
  window.location.href = "/app";
}

async function register(email, password) {
  await request("/auth/register", jsonOptions("POST", { email, password }));
  try {
    await login(email, password);
  } catch {
    // The account exists now; sending the same form again could only fail.
    selectTab($("login-title"));
    $("login-email").value = email;
    showNotice("Your account was created. Log in to open it.");
    $("login-password").focus();
    throw new Error("Your account was created. Log in to open it.");
  }
}

function showNotice(text) {
  $("login-notice").textContent = text;
  $("login-notice").hidden = false;
}

// The address a link just opened; its hashchange comes later and must not undo what follows.
let opening = "";

// The address names a form when a page opens there or the Back button returns to it.
function followHash() {
  const { hash } = window.location;
  const done = hash === opening;
  opening = "";
  if (done) return;
  const tab = TABS.find((item) => hash === `#${item.id}`);
  if (tab) selectTab(tab);
}

export function initAccount() {
  for (const [i, tab] of TABS.entries()) {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (e) => {
      const next = { ArrowLeft: TABS[1 - i], ArrowRight: TABS[1 - i], Home: TABS[0], End: TABS[1] }[e.key];
      if (!next) return;
      e.preventDefault();
      selectTab(next);
      next.focus();
    });
    // The header and hero links open the form they name.
    for (const link of document.querySelectorAll(`a[href="#${tab.id}"]`)) {
      link.addEventListener("click", () => {
        if (window.location.hash !== link.hash) opening = link.hash;
        selectTab(tab);
      });
    }
  }
  followHash();
  window.addEventListener("hashchange", followHash);
  if (sessionStorage.getItem(EXPIRED_KEY)) {
    sessionStorage.removeItem(EXPIRED_KEY);
    showNotice("You were logged out because your session ended. Log in to continue.");
  }
  for (const toggle of document.querySelectorAll(".password-toggle")) {
    const input = $(toggle.getAttribute("aria-controls"));
    toggle.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      toggle.textContent = show ? "Hide" : "Show";
      toggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  }
  initForm($("register-form"), "Creating your account…", register);
  initForm($("login-form"), "Logging in…", login);
}
