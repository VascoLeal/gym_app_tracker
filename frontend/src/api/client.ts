// The backend's URL, read from the environment (see .env / .env.example).
// import.meta.env is Vite's equivalent of process.env — anything prefixed
// VITE_ gets baked into the browser bundle at build time. A trailing slash is
// removed because every path below already starts with one.
export const API_BASE_URL: string = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

/**
 * A custom Error subclass so callers can check `error.status` to react
 * differently to, say, a 401 (bad credentials) vs a 409 (already exists)
 * vs a network failure, instead of parsing error.message strings.
 */
export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

// FastAPI's error responses look like {"detail": "some message"}. When a
// request doesn't match the expected shape at all, detail is a list instead,
// one entry per problem, each with a "msg".
function errorMessage(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((problem) => problem?.msg)
      .filter((msg): msg is string => typeof msg === "string");
    if (messages.length > 0) return messages.join(" ");
  }
  return `Request failed with status ${status}`;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  token?: string | null;
}

/**
 * Every API call in this app goes through here. It handles:
 * - JSON serialization of the request body
 * - attaching the Authorization: Bearer header when a token is provided
 * - turning a non-2xx response into a thrown ApiError, so callers can just
 *   `try { await apiFetch(...) } catch (e) { ... }` instead of manually
 *   checking response.ok every single time.
 */
export async function apiFetch<T>(
  path: string,
  { method = "GET", body, token }: RequestOptions = {}
): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (!response.ok) {
    const errorBody = await response.json().catch(() => ({}));
    throw new ApiError(response.status, errorMessage(errorBody.detail, response.status));
  }

  // 204 No Content responses have no body to parse.
  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}
