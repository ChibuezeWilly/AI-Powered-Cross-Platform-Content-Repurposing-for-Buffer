export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type Workspace = { id: string; name: string; role: string; active_brand_id: string | null };

function isTokenExpired(accessToken: string): boolean {
  try {
    const payload = accessToken.split(".")[1];
    if (!payload) return true;
    const normalized = payload.replace(/-/g, "+").replace(/_/g, "/");
    const decoded = JSON.parse(atob(normalized)) as { exp?: number };
    if (!decoded.exp) return false;
    return decoded.exp * 1000 <= Date.now();
  } catch {
    return true;
  }
}

export function token(): string | null {
  if (typeof window === "undefined") return null;
  const accessToken = localStorage.getItem("contentradar_token");
  if (!accessToken) return null;
  if (isTokenExpired(accessToken)) {
    clearSession();
    return null;
  }
  return accessToken;
}

export function workspaceId(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("contentradar_workspace");
}

export function saveSession(accessToken: string, workspace?: string) {
  localStorage.setItem("contentradar_token", accessToken);
  if (workspace) localStorage.setItem("contentradar_workspace", workspace);
}

export function clearSession() {
  localStorage.removeItem("contentradar_token");
  localStorage.removeItem("contentradar_workspace");
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "application/json");
  const access = token();
  if (access) headers.set("Authorization", `Bearer ${access}`);
  const workspace = workspaceId();
  if (workspace) headers.set("X-Workspace-Id", workspace);
  const response = await fetch(`${API_URL}${path}`, { ...options, headers });
  const text = await response.text();
  const data = text ? JSON.parse(text) : {};
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "Request failed.";
    if (response.status === 401 && detail === "Sign in to continue.") {
      clearSession();
      if (typeof window !== "undefined" && window.location.pathname !== "/login") {
        window.location.replace("/login");
      }
      return new Promise<T>(() => {});
    }
    throw new Error(detail);
  }
  return data as T;
}
