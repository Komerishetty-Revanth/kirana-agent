export const API = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");

const SHOP_TOKEN_KEY = "kirana.shopToken";

function storedShopToken() {
  if (typeof sessionStorage === "undefined") return "";
  return (sessionStorage.getItem(SHOP_TOKEN_KEY) || "").trim();
}

function requestShopToken() {
  if (typeof window === "undefined" || typeof window.prompt !== "function") return "";
  const token = (window.prompt("Enter the shop access code") || "").trim();
  if (token) sessionStorage.setItem(SHOP_TOKEN_KEY, token);
  return token;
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
export async function api(path, { method = "GET", body } = {}) {
  let retryAfterUnauthorized = true;

  while (true) {
    const headers = {};
    const init = { method, headers };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    const token = storedShopToken();
    if (token) headers.Authorization = `Bearer ${token}`;

    const response = await fetch(`${API}${path}`, init);
    if (response.status === 401 && retryAfterUnauthorized) {
      retryAfterUnauthorized = false;
      sessionStorage.removeItem(SHOP_TOKEN_KEY);
      const suppliedToken = requestShopToken();
      if (!suppliedToken) return readJson(response);
      continue;
    }
    return readJson(response);
  }
}

export const isNetworkError = (error) => error instanceof TypeError;

export function errorText(error, copy) {
  if (error?.kind === "invalid") return copy.invalidResponse;
  if (error?.status === 409) return copy.duplicateRecord;
  if (isNetworkError(error)) return copy.networkError;
  return error instanceof Error && error.message ? error.message : copy.requestFailed;
}