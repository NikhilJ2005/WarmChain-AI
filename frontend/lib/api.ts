/** Typed client for the WarmChain API (base path /api/v1). */

export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, "");

export type FieldError = { field: string; message: string };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: Record<string, unknown>,
  ) {
    super(message);
  }

  /** True when retrying the very same request (same Idempotency-Key) is the right move. */
  get retryable(): boolean {
    return this.status === 0 || this.status === 503;
  }

  get fieldErrors(): FieldError[] {
    return (this.details?.fields as FieldError[] | undefined) ?? [];
  }
}

export type MutationOptions = { actor: string; idempotencyKey: string };

async function request<T>(path: string, init: RequestInit & { allowStatus?: number[] } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init.headers },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", `Cannot reach the WarmChain API at ${API_BASE_URL}. Check your connection, or the NEXT_PUBLIC_API_BASE_URL setting.`);
  }
  const body = await res.json().catch(() => null);
  if (res.ok || init.allowStatus?.includes(res.status)) return body as T;
  const err = body?.error;
  throw new ApiError(res.status, err?.code ?? "HTTP_ERROR", err?.message ?? `Request failed (${res.status}).`, err?.details);
}

function mutate<T>(method: "POST" | "PATCH", path: string, body: unknown, opts: MutationOptions): Promise<T> {
  return request<T>(path, {
    method,
    body: JSON.stringify(body),
    headers: { "X-Actor": opts.actor, "Idempotency-Key": opts.idempotencyKey },
  });
}

// ---------- types (mirror backend/app/schemas.py) ----------

export type TableHealth = { name: string; status: string };
export type Health = {
  status: "ok" | "degraded";
  version: string;
  stage: string;
  region: string;
  database: { engine: string; endpoint: "aws" | "local"; ok: boolean; tables: Record<string, TableHealth> };
  ai: { provider: string; configured: boolean; model_id: string | null; checked: boolean };
};

export type Catalog = {
  item_types: string[];
  priorities: string[];
  collection_points: Record<string, string>;
  shelters: Record<string, string>;
  max_quantity: number;
  max_donation_rows: number;
};

export type Lot = {
  lot_id: string;
  collection_point: string;
  item_type: string;
  accepted_qty: number;
  available_qty: number;
  reserved_qty: number;
  delivered_qty: number;
  source_ref?: string | null;
  version: number;
  created_at: string;
};

export type StockTotals = Pick<Lot, "accepted_qty" | "available_qty" | "reserved_qty" | "delivered_qty">;
export type Inventory = {
  lots: Lot[];
  totals_by_item: Record<string, StockTotals>;
  totals_by_point: Record<string, StockTotals>;
};

export type DonationRowInput = { collection_point: string; item_type: string; quantity: number; source_ref?: string };
export type DonationConfirmed = { operation_id: string; lots: Lot[] };

export type ShelterRequest = {
  request_id: string;
  shelter_id: string;
  shelter_name: string;
  item_type: string;
  requested_qty: number;
  reserved_qty: number;
  delivered_qty: number;
  remaining_need: number;
  priority: "urgent" | "high" | "normal";
  preferred_point?: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type RequestCreateInput = {
  shelter_id: string;
  item_type: string;
  requested_qty: number;
  priority: string;
  preferred_point?: string;
};
export type RequestUpdateInput = { expected_version: number; requested_qty?: number; priority?: string };

// ---------- endpoints ----------

/** Health returns 503 with a full body when degraded; both are valid answers. */
export const getHealth = () => request<Health>("/health", { allowStatus: [503] });
export const getCatalog = () => request<Catalog>("/catalog");
export const getInventory = () => request<Inventory>("/inventory");
export const confirmDonation = (rows: DonationRowInput[], o: MutationOptions) =>
  mutate<DonationConfirmed>("POST", "/donations/confirm", { rows }, o);
export const listRequests = () => request<{ requests: ShelterRequest[] }>("/requests");
export const createRequest = (body: RequestCreateInput, o: MutationOptions) =>
  mutate<ShelterRequest>("POST", "/requests", body, o);
export const updateRequest = (id: string, body: RequestUpdateInput, o: MutationOptions) =>
  mutate<ShelterRequest>("PATCH", `/requests/${id}`, body, o);

// ---------- planning, approval, tasks ----------

export type PlanLine = {
  request_id: string;
  shelter_id: string;
  shelter_name: string;
  priority: "urgent" | "high" | "normal";
  lot_id: string;
  item_type: string;
  quantity: number;
  collection_point: string;
  from_preferred_point: boolean | null;
  request_version: number;
  lot_version: number;
};
export type Shortage = {
  request_id: string;
  shelter_id: string;
  shelter_name: string;
  priority: string;
  item_type: string;
  unmet_qty: number;
};
export type ItemSummary = { available: number; needed: number; planned: number; unmet: number };
export type PlanView = {
  lines: PlanLine[];
  shortages: Shortage[];
  planned_units: number;
  unmet_units: number;
  by_item: Record<string, ItemSummary>;
  generated_at: string;
};

export type TaskStatus = "OPEN" | "CLAIMED" | "COLLECTED" | "DELIVERED" | "CANCELLED";
export type Task = {
  task_id: string;
  status: TaskStatus;
  lot_id: string;
  request_id: string;
  item_type: string;
  quantity: number;
  collection_point: string;
  shelter_id: string;
  shelter_name: string;
  volunteer_id?: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type ApproveInput = { lot_id: string; request_id: string; quantity: number; expected_request_version: number };
export type ApprovalResult = { operation_id: string; task: Task; lot: Lot; request: ShelterRequest };

export const getPlan = () => request<PlanView>("/plans", { method: "POST" });
export const approveLine = (body: ApproveInput, o: MutationOptions) =>
  mutate<ApprovalResult>("POST", "/allocations/approve", body, o);
export const listTasks = () => request<{ tasks: Task[] }>("/tasks");

export const lineToApproval = (l: PlanLine): ApproveInput => ({
  lot_id: l.lot_id,
  request_id: l.request_id,
  quantity: l.quantity,
  expected_request_version: l.request_version,
});

// ---------- task lifecycle & integrity ----------

export type TaskAction = "claim" | "release" | "collect" | "deliver" | "cancel" | "redirect";
export type TaskActionBody = {
  expected_version: number;
  reason?: string;
  new_request_id?: string;
  expected_new_request_version?: number;
};
export type TaskChangeResult = {
  operation_id: string;
  task: Task;
  lot?: Lot;
  request?: ShelterRequest;
  previous_request?: ShelterRequest;
};
export type IntegrityReport = {
  ok: boolean;
  violations: string[];
  lots: number;
  requests: number;
  tasks: number;
  tasks_by_status: Record<string, number>;
  checked_at: string;
};

export const taskAction = (taskId: string, action: TaskAction, body: TaskActionBody, o: MutationOptions) =>
  mutate<TaskChangeResult>("POST", `/tasks/${taskId}/${action}`, body, o);
export const getIntegrity = () => request<IntegrityReport>("/integrity");

/** Raw claim used by the race test: returns status instead of throwing. */
export async function rawClaim(taskId: string, version: number, actor: string) {
  const t0 = performance.now();
  try {
    await taskAction(taskId, "claim", { expected_version: version }, { actor, idempotencyKey: crypto.randomUUID() });
    return { actor, status: 200, code: "CLAIMED", ms: Math.round(performance.now() - t0) };
  } catch (e) {
    const err = e as ApiError;
    return { actor, status: err.status, code: err.code, ms: Math.round(performance.now() - t0) };
  }
}

// ---------- demo reset ----------

export type ResetSummary = {
  scenario: string;
  deleted: Record<string, number>;
  seeded: { lots: number; requests: number };
};

/** Demo-only: the key is typed by the presenter and never built into the site. */
export const resetDemo = (scenario: "winter-night" | "empty", demoKey: string) =>
  request<ResetSummary>("/admin/reset", {
    method: "POST",
    body: JSON.stringify({ scenario }),
    headers: { "X-Demo-Key": demoKey },
  });

// ---------- dashboard & audit ----------

export type DemandTotals = {
  requested_qty: number;
  reserved_qty: number;
  delivered_qty: number;
  remaining_need: number;
  open_requests: number;
};
export type ItemOverview = { stock: StockTotals; demand: DemandTotals; short_after_plan: number };
export type AuditEntry = {
  operation_id: string;
  created_at: string;
  actor: string;
  actor_role: string;
  action: string;
  summary: string;
  entity_ids: string[];
  status_code: number;
};
export type Dashboard = {
  items: Record<string, ItemOverview>;
  tasks_by_status: Record<TaskStatus, number>;
  units_in_transit: number;
  integrity_ok: boolean;
  integrity_violations: string[];
  recent_activity: AuditEntry[];
  generated_at: string;
};
export type AuditPage = { entries: AuditEntry[]; total: number; offset: number; limit: number; actions: string[] };

export const getDashboard = () => request<Dashboard>("/dashboard");
export const getAudit = (params: { limit?: number; offset?: number; action?: string; actor?: string; entity_id?: string }) => {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => v !== undefined && v !== "" && q.set(k, String(v)));
  return request<AuditPage>(`/audit?${q.toString()}`);
};

// ---------- AI intake ----------

export type DraftRow = { item_type: string; quantity: number; collection_point: string | null; needs_review: boolean };
export type DonationDraft = { rows: DraftRow[]; warnings: string[]; unsupported_items: string[]; model_id: string };

/** Read-only: drafts rows from free text with Claude on Bedrock. Nothing is saved. */
export const parseDonation = (text: string, actor: string) =>
  request<DonationDraft>("/donations/parse", { method: "POST", body: JSON.stringify({ text }), headers: { "X-Actor": actor } });
