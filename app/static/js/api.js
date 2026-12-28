// JSON API client: token storage, requests and error messages.

const TOKEN_KEY = "ilanuyum_token";

export const getToken = () => {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
};
export const setToken = (t) => localStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => {
  try { localStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ }
};

const FIELDS = {
  company: "Company",
  position: "Position",
  job_url: "Link",
  applied_at: "Date",
  notes: "Notes",
  job_description: "Job description",
  cv_text: "CV text",
  email: "Email",
  password: "Password",
};

function fieldMessage({ loc, msg, type }) {
  const field = Array.isArray(loc) ? loc.at(-1) : "";
  if (field === "email") return "Enter a full email address, such as name@example.com.";
  if (field === "job_url" && type === "value_error") return "The link must start with http:// or https://.";
  const name = FIELDS[field];
  if (!name) return msg;
  return type === "string_too_short" ? `${name} cannot be empty.` : `${name}: ${msg}`;
}

// FastAPI returns {detail: "text"} or {detail: [{loc, msg, type}, ...]} for 422.
function errorMessage(body, status) {
  const detail = body && body.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map(fieldMessage).join(" ");
  return `Something went wrong on the server (${status}). Try again in a moment.`;
}

// Shown on the login form after the session has run out.
export const EXPIRED_KEY = "linefit_expired";

export async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let res;
  try {
    res = await fetch(path, { ...options, headers });
  } catch {
    throw new Error("The server cannot be reached. Check your connection and try again.");
  }
  const isAuthCall = ["/auth/login", "/auth/register", "/auth/demo"].some((p) =>
    path.startsWith(p),
  );
  if (res.status === 401 && !isAuthCall) {
    clearToken();
    try { sessionStorage.setItem(EXPIRED_KEY, "1"); } catch { /* ignore */ }
    window.location.href = "/#login-title";
    throw new Error("Session expired");
  }
  const body = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const error = new Error(errorMessage(body, res.status));
    error.status = res.status;
    throw error;
  }
  return body;
}

export const jsonOptions = (method, data) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});
