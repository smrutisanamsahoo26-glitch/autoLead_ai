import { ENV } from "../config/env";

const ACCESS_KEY = "autolead_access_token";
const REFRESH_KEY = "autolead_refresh_token";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export const tokenStorage = {
  getAccess: () => localStorage.getItem(ACCESS_KEY),
  getRefresh: () => localStorage.getItem(REFRESH_KEY),
  setTokens: (access: string, refresh: string) => {
    localStorage.setItem(ACCESS_KEY, access);
    localStorage.setItem(REFRESH_KEY, refresh);
  },
  clear: () => {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
  },
};

async function refreshAccessToken(): Promise<string | null> {
  const refresh = tokenStorage.getRefresh();
  if (!refresh) return null;

  const resp = await fetch(`${ENV.API_BASE_URL}/auth/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh }),
  });
  if (!resp.ok) {
    tokenStorage.clear();
    return null;
  }
  const data = (await resp.json()) as { access: string; refresh?: string };
  tokenStorage.setTokens(data.access, data.refresh || refresh);
  return data.access;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  retryOn401 = true
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  const access = tokenStorage.getAccess();
  if (access) {
    headers.set("Authorization", `Bearer ${access}`);
  }

  const resp = await fetch(`${ENV.API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (resp.status === 401 && retryOn401 && !path.startsWith("/auth/login")) {
    const newAccess = await refreshAccessToken();
    if (newAccess) {
      return request<T>(path, options, false);
    }
  }

  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    let code = "api_error";
    try {
      const errBody = await resp.json();
      if (errBody?.error?.message) {
        message = errBody.error.message;
        code = errBody.error.code || code;
      } else if (errBody?.detail) {
        message = String(errBody.detail);
      }
    } catch {
      // ignore non-JSON error
    }
    throw new ApiError(message, resp.status, code);
  }

  if (resp.status === 204) {
    return {} as T;
  }
  return (await resp.json()) as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path, { method: "GET" }),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: "POST",
      body: body !== undefined ? JSON.stringify(body) : undefined,
    }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
};
