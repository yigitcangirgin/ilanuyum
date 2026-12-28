// "Your CV": upload, indexing status and delete.

import { request } from "../api.js";
import { $, showError } from "../dom.js";
import { POLL_LIMIT, wait } from "../polling.js";

// Reloads every view that depends on the CV; set by initCv.
let refresh = async () => {};

function showCvStatus(text, failed = false) {
  const box = $("cv-status");
  box.textContent = text;
  box.className = failed ? "cv-status failed" : "cv-status";
}

function renderCv(cv) {
  $("cv-delete").hidden = !cv;
  if (!cv) {
    showCvStatus("No CV uploaded yet.");
  } else if (cv.indexed) {
    showCvStatus(`${cv.filename}: Ready, ${cv.chunk_count} text section${cv.chunk_count === 1 ? "" : "s"}`);
  } else {
    showCvStatus(`${cv.filename}: Indexing…`);
  }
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
  showCvStatus("Still indexing, check back later.");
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
    renderCv(cv);
    await pollCv();
  } catch (ex) {
    showError(err, ex.message);
  } finally {
    button.disabled = false;
  }
}

async function onCvDelete() {
  if (!window.confirm("Delete your CV and its embeddings?")) return;
  showError($("cv-error"), "");
  try {
    await request("/me/cv", { method: "DELETE" });
    cvPollId += 1;
    renderCv(null);
    await refresh();
  } catch (ex) {
    showError($("cv-error"), ex.message);
  }
}

export function initCv(onChange) {
  refresh = onChange;
  $("cv-form").addEventListener("submit", onCvUpload);
  $("cv-delete").addEventListener("click", onCvDelete);
}
