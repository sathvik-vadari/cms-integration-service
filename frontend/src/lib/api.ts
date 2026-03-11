const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...options?.headers },
    ...options,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    const detail = body.detail;
    if (detail?.errors && Array.isArray(detail.errors)) {
      throw new Error(detail.errors.join("\n"));
    }
    throw new Error(detail?.message || (typeof detail === "string" ? detail : res.statusText));
  }
  return res.json();
}

export interface Firm {
  id: string;
  name: string;
  cms_provider: string;
  is_active: boolean;
  field_map: Record<string, unknown>;
  has_credentials: boolean;
  sync_interval_minutes: number;
  created_at: string;
  updated_at: string;
}

export interface Proposal {
  id: string;
  cms_field_key: string;
  cms_field_label: string | null;
  sample_values: string[] | null;
  proposed_canonical: string | null;
  combine_with: string[] | null;
  join_separator: string | null;
  confidence: "high" | "medium" | "low" | "no_match";
  reason: string | null;
  human_decision: "pending" | "accepted" | "overridden" | "unmapped" | "discarded";
  human_override_canonical: string | null;
}

export interface Session {
  id: string;
  firm_id: string;
  status: string;
  llm_model: string | null;
  llm_tokens_used: number | null;
  llm_latency_ms: number | null;
  created_by: string | null;
  created_at: string;
  proposals: Proposal[];
}

export interface SyncLog {
  id: string;
  firm_id: string;
  trigger: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  records_fetched: number;
  records_upserted: number;
  records_failed: number;
  error_message: string | null;
}

export interface CaseResult {
  case_id: string;
  client_name: string;
  case_number: string | null;
  status: string | null;
  practice_area: string | null;
  assigned_attorney: string | null;
  phone: string | null;
  email: string | null;
  date_opened: string | null;
  date_closed: string | null;
  extra_fields: Record<string, unknown>;
  match_score: number;
}

export interface LookupResponse {
  query: string;
  firm_id: string;
  results: CaseResult[];
  latency_ms: number;
}

export const api = {
  // --- Firms ---
  listFirms: () => apiFetch<Firm[]>("/api/v1/firms/"),

  getFirm: (firmId: string) => apiFetch<Firm>(`/api/v1/firms/${firmId}`),

  createFirm: (data: {
    name: string;
    cms_provider: string;
    credentials?: Record<string, string>;
    field_map?: Record<string, unknown>;
  }) =>
    apiFetch<Firm>("/api/v1/firms/", {
      method: "POST",
      body: JSON.stringify({
        credentials: {},
        field_map: {},
        ...data,
      }),
    }),

  deleteFirm: (firmId: string) =>
    apiFetch<void>(`/api/v1/firms/${firmId}`, { method: "DELETE" }),

  // --- Auth ---
  getClioAuthUrl: (firmId: string) =>
    `${API_BASE}/api/v1/auth/clio/authorize?firm_id=${firmId}`,

  // --- Sync ---
  triggerSync: (firmId: string) =>
    apiFetch<{ message: string; sync_log_id: string; firm_id: string }>(
      `/api/v1/sync/trigger/${firmId}`,
      { method: "POST" }
    ),

  getSyncStatus: (firmId: string) =>
    apiFetch<SyncLog[]>(`/api/v1/sync/status/${firmId}`),

  // --- Case Lookup ---
  lookupCases: (firmId: string, name: string) =>
    apiFetch<LookupResponse>(
      `/api/v1/cases/lookup?firm_id=${firmId}&name=${encodeURIComponent(name)}`
    ),

  // --- Onboarding ---
  listSessionsForFirm: (firmId: string) =>
    apiFetch<Session[]>(`/api/v1/onboarding/sessions/by-firm/${firmId}`),

  startSession: (firmId: string, force = false, createdBy = "onboarding_user") =>
    apiFetch<Session>("/api/v1/onboarding/sessions", {
      method: "POST",
      body: JSON.stringify({ firm_id: firmId, created_by: createdBy, force }),
    }),

  getSession: (sessionId: string) =>
    apiFetch<Session>(`/api/v1/onboarding/sessions/${sessionId}`),

  updateProposal: (
    proposalId: string,
    decision: string,
    overrideCanonical?: string | null
  ) =>
    apiFetch<{ message: string }>(`/api/v1/onboarding/proposals/${proposalId}`, {
      method: "PUT",
      body: JSON.stringify({
        human_decision: decision,
        human_override_canonical: overrideCanonical || null,
      }),
    }),

  applySession: (sessionId: string) =>
    apiFetch<{ message: string; firm_id: string; field_map: Record<string, unknown> }>(
      `/api/v1/onboarding/sessions/${sessionId}/apply`,
      { method: "POST" }
    ),
};
