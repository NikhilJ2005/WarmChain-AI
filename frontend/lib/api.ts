/** Typed client for the WarmChain API (base path /api/v1). */

export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, "");

export type ApiErrorBody = {
  error: { code: string; message: string; details?: Record<string, unknown> };
};

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: Record<string, unknown>,
  ) {
    super(message);
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<{ status: number; data: T }> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", `Cannot reach the API at ${API_BASE_URL}.`);
  }
  const body = await res.json().catch(() => null);
  if (!res.ok && !(body && !("error" in body))) {
    const err = (body as ApiErrorBody | null)?.error;
    throw new ApiError(res.status, err?.code ?? "HTTP_ERROR", err?.message ?? `Request failed (${res.status}).`, err?.details);
  }
  return { status: res.status, data: body as T };
}

export type TableHealth = { name: string; status: string };

export type Health = {
  status: "ok" | "degraded";
  version: string;
  stage: string;
  region: string;
  database: { engine: string; endpoint: "aws" | "local"; ok: boolean; tables: Record<string, TableHealth> };
  ai: { provider: string; configured: boolean; model_id: string | null; checked: boolean };
};

/** Health returns 503 with a full body when degraded; both are valid answers. */
export const getHealth = () => apiFetch<Health>("/health");
