// JSON API client: token storage, requests and error messages.

const TOKEN_KEY = "ilanuyum_token";

export const getToken = () => {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
};
export const setToken = (t) => localStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => {
  try { localStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ }
};

// FastAPI returns {detail: "text"} or {detail: [{loc, msg}, ...]} for 422.
function errorMessage(body, fallback) {
  const d = body && body.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    return d.map((e) => {
      const field = Array.isArray(e.loc) ? e.loc[e.loc.length - 1] : "";
      return field ? `${field}: ${e.msg}` : e.msg;
    }).join("; ");
  }
  return fallback;
}

export async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(path, { ...options, headers });
  const isAuthCall = ["/auth/login", "/auth/register", "/auth/demo"].some((p) =>
    path.startsWith(p),
  );
  if (res.status === 401 && !isAuthCall) {
    clearToken();
    window.location.href = "/";
    throw new Error("Session expired");
  }
  const body = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const error = new Error(errorMessage(body, `Request failed (${res.status})`));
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
