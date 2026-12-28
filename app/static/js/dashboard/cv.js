// "Your CV": upload, indexing status and delete.

import { request } from "../api.js";
import { $, showError } from "../dom.js";
import { POLL_LIMIT, wait } from "../polling.js";
import { confirmDelete, notify } from "./feedback.js";

// Reloads every view that depends on the CV; set by initCv.
let refresh = async () => {};

function showCvStatus(text, ready = false) {
  $("cv-status").textContent = text;
  $("cv-status").classList.toggle("ready", ready);
}

function renderCv(cv) {
  $("cv-delete").hidden = !cv;
  $("cv-badge").classList.toggle("off", !cv);
  $("cv-name").textContent = cv ? cv.filename : "No CV yet";
  if (!cv) showCvStatus("Upload one to compare it with your postings.");
  else if (cv.indexed) showCvStatus(`Ready, ${cv.chunk_count} line${cv.chunk_count === 1 ? "" : "s"} to compare`, true);
  else showCvStatus("Reading your CV…");
}

function showPicked() {
  const file = $("cv-file").files[0];
  $("cv-picked").textContent = file ? file.name : "Choose a file or drop it here, up to 2 MB";
}

async function fetchCv() {
  try {
    return await request("/me/cv");
  } catch (ex) {
    if (ex.status === 404) return null;
    throw ex;
  }
}

let cvPollId = 0;

async function pollCv() {
  cvPollId += 1;
  const id = cvPollId;
  for (let i = 0; i < POLL_LIMIT; i += 1) {
    const cv = await fetchCv();
    if (id !== cvPollId) return;
    renderCv(cv);
    if (!cv || cv.indexed) {
      await refresh();
      return;
    }
    await wait();
  }
  showCvStatus("This takes longer than usual. Check back later.");
}

export async function loadCv() {
  try {
    const cv = await fetchCv();
    renderCv(cv);
    if (cv && !cv.indexed) {
      pollCv().catch((ex) => showError($("cv-error"), ex.message));
    }
  } catch (ex) {
    showError($("cv-error"), ex.message);
  }
}

async function onCvUpload(e) {
  e.preventDefault();
  const err = $("cv-error");
  showError(err, "");
  const file = $("cv-file").files[0];
  if (!file) {
    showError(err, "Choose a PDF file first.");
    return;
  }
  const button = e.target.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const body = new FormData();
    body.append("file", file);
    const cv = await request("/me/cv", { method: "POST", body });
    e.target.reset();
    showPicked();
    renderCv(cv);
    await pollCv();
  } catch (ex) {
    showError(err, ex.message);
  } finally {
    button.disabled = false;
    button.focus();
  }
}

async function onCvDelete() {
  const sure = await confirmDelete(
    "Delete your CV?",
    "Its stored text and vectors are removed. Your postings stay, and finished AI analyses keep the lines they quoted.",
  );
  if (!sure) return;
  showError($("cv-error"), "");
  try {
    await request("/me/cv", { method: "DELETE" });
    cvPollId += 1;
    renderCv(null);
    $("cv-file").focus();
    notify("Your CV was deleted.");
    await refresh();
  } catch (ex) {
    showError($("cv-error"), ex.message);
  }
}

export function initCv(onChange) {
  refresh = onChange;
  $("cv-form").addEventListener("submit", onCvUpload);
  $("cv-file").addEventListener("change", showPicked);
  $("cv-delete").addEventListener("click", onCvDelete);
}
