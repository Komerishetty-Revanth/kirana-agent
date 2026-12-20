export const API = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");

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
  const init = { method };
  if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  return readJson(await fetch(`${API}${path}`, init));
}

export const isNetworkError = (error) => error instanceof TypeError;

export function errorText(error, copy) {
  if (error?.kind === "invalid") return copy.invalidResponse;
  if (error?.status === 409) return copy.duplicateRecord;
  if (isNetworkError(error)) return copy.networkError;
  return error instanceof Error && error.message ? error.message : copy.requestFailed;
}