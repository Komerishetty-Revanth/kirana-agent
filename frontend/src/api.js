export const API = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");

// The signed-in session token lives in this browser tab only; closing the tab signs out.
const SESSION_KEY = "kirana.session";

// Fired on window when the API refuses a request for lack of a valid sign-in.
export const LOGIN_REQUIRED_EVENT = "kirana:login-required";

export function savedToken() {
  if (typeof sessionStorage === "undefined") return "";
  return (sessionStorage.getItem(SESSION_KEY) || "").trim();
}

export function saveToken(token) {
  sessionStorage.setItem(SESSION_KEY, token);
}

export function clearToken() {
  if (typeof sessionStorage !== "undefined") sessionStorage.removeItem(SESSION_KEY);
}

function detailText(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((issue) => (typeof issue?.msg === "string" ? issue.msg : ""))
      .filter(Boolean)
      .join("; ");
  }
  return "";
}

async function readJson(response) {
  let data;
  try {
    data = await response.json();
  } catch {
    if (response.ok) {
      const error = new Error("invalid-response");
      error.kind = "invalid";
      throw error;
    }
  }
  if (!response.ok) {
    const error = new Error(detailText(data?.detail) || `HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return data;
}

// One helper for every API call. Network failures surface as TypeError.
// A 401 clears the saved session and asks the app to show the sign-in form.
// Pass auth: false for the sign-in request itself.
export async function api(path, { method = "GET", body, auth = true } = {}) {
  const headers = {};
  const init = { method, headers };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const token = savedToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  const response = await fetch(`${API}${path}`, init);
  if (response.status === 401 && auth) {
    clearToken();
    if (typeof window !== "undefined") window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
  }
  return readJson(response);
}

export const isNetworkError = (error) => error instanceof TypeError;

// Downloads a file from the API with the signed-in token, then saves it under fallbackName.
export async function downloadFile(path, fallbackName) {
  const headers = {};
  const token = savedToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${API}${path}`, { headers });
  if (response.status === 401) {
    clearToken();
    if (typeof window !== "undefined") window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
  }
  if (!response.ok) {
    const error = new Error(`HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  return fallbackName;
}

export function errorText(error, copy) {
  if (error?.kind === "invalid") return copy.invalidResponse;
  if (error?.status === 409) return copy.duplicateRecord;
  if (isNetworkError(error)) return copy.networkError;
  return error instanceof Error && error.message ? error.message : copy.requestFailed;
}