"use client";

import { useEffect, useState, useCallback } from "react";
import { useParams, useRouter } from "next/navigation";
import { api, Session, Proposal } from "@/lib/api";

const CANONICAL_FIELDS = [
  "client_name",
  "case_number",
  "status",
  "assigned_attorney",
  "practice_area",
  "opened_date",
  "phone",
  "email",
  "external_id",
];

const EXTRA_FIELD_SUGGESTIONS = [
  "extra_fields.insurance_company",
  "extra_fields.accident_date",
  "extra_fields.case_value",
  "extra_fields.case_type",
  "extra_fields.notes",
  "extra_fields.billing_amount",
  "extra_fields.court_name",
  "extra_fields.opposing_counsel",
];

const confidenceColor: Record<string, string> = {
  high: "bg-green-900/60 text-green-300 border-green-700",
  medium: "bg-yellow-900/60 text-yellow-300 border-yellow-700",
  low: "bg-red-900/60 text-red-300 border-red-700",
  no_match: "bg-neutral-800 text-neutral-400 border-neutral-700",
};

const confidenceLabel: Record<string, string> = {
  high: "High",
  medium: "Medium",
  low: "Low",
  no_match: "No Match",
};

export default function ReviewPage() {
  const params = useParams();
  const router = useRouter();
  const sessionId = params.sessionId as string;

  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadSession = useCallback(async () => {
    try {
      const s = await api.getSession(sessionId);
      setSession(s);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to load session");
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  const updateProposal = async (
    proposalId: string,
    decision: string,
    overrideCanonical?: string,
  ) => {
    try {
      await api.updateProposal(proposalId, decision, overrideCanonical);
      await loadSession();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to update proposal");
    }
  };

  const bulkAcceptGreen = async () => {
    if (!session) return;
    const pending = session.proposals.filter(
      (p) => p.confidence === "high" && p.human_decision === "pending",
    );
    for (const p of pending) {
      await api.updateProposal(p.id, "accepted");
    }
    await loadSession();
  };

  const bulkDiscardNoMatch = async () => {
    if (!session) return;
    const noMatch = session.proposals.filter(
      (p) =>
        p.human_decision === "pending" &&
        (p.confidence === "no_match" || !p.proposed_canonical),
    );
    for (const p of noMatch) {
      await api.updateProposal(p.id, "discarded");
    }
    await loadSession();
  };

  const applyMapping = async () => {
    setApplying(true);
    setError("");
    setSuccess("");
    try {
      const result = await api.applySession(sessionId);
      const fieldCount = Object.keys(result.field_map).length;
      router.push(
        `/firms/${result.firm_id}?toast=${encodeURIComponent(`Mapping applied — ${fieldCount} fields configured`)}`,
      );
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to apply mapping");
      setApplying(false);
    }
  };

  if (loading) {
    return (
      <main className="min-h-screen flex items-center justify-center">
        <p className="text-neutral-400">Loading session...</p>
      </main>
    );
  }

  if (!session) {
    return (
      <main className="min-h-screen flex items-center justify-center">
        <p className="text-red-400">Session not found</p>
      </main>
    );
  }

  const unresolvedCount = session.proposals.filter(
    (p) =>
      p.human_decision === "pending" &&
      (p.confidence === "low" || p.confidence === "medium"),
  ).length;

  const canApply = unresolvedCount === 0;

  return (
    <main className="min-h-screen">
      <div className="max-w-7xl mx-auto px-6 py-8">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div>
            <button
              onClick={() => router.push(`/firms/${session.firm_id}`)}
              className="text-sm text-neutral-500 hover:text-neutral-300 mb-2 inline-block cursor-pointer"
            >
              &larr; Back to firm
            </button>
            <h1 className="text-2xl font-bold">Field Mapping Review</h1>
            <p className="text-sm text-neutral-400 mt-1">
              Model: {session.llm_model || "N/A"} · Tokens:{" "}
              {session.llm_tokens_used || 0} · Latency:{" "}
              {session.llm_latency_ms || 0}ms
            </p>
          </div>
          <div className="flex gap-3">
            <button
              onClick={bulkDiscardNoMatch}
              className="bg-neutral-800 hover:bg-neutral-700 text-neutral-300 px-5 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer border border-neutral-700"
            >
              Discard No-Match
            </button>
            <button
              onClick={bulkAcceptGreen}
              className="bg-green-700 hover:bg-green-600 text-white px-5 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer"
            >
              Accept All High Confidence
            </button>
            <button
              onClick={applyMapping}
              disabled={!canApply || applying}
              className="bg-blue-600 hover:bg-blue-500 disabled:bg-neutral-700 disabled:text-neutral-500 text-white px-5 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer disabled:cursor-not-allowed"
            >
              {applying ? "Applying..." : "Apply Mapping"}
            </button>
          </div>
        </div>

        {/* Alerts */}
        {error && (
          <div className="bg-red-900/50 border border-red-700 text-red-200 px-4 py-3 rounded-lg mb-4">
            <div className="font-medium mb-1 text-sm">Mapping cannot be applied:</div>
            <ul className="list-disc list-inside text-xs space-y-1">
              {error.split("\n").map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          </div>
        )}
        {!canApply && (
          <div className="bg-yellow-900/40 border border-yellow-700 text-yellow-200 px-4 py-3 rounded-lg mb-4">
            {unresolvedCount} unresolved field(s) require your attention before
            applying.
          </div>
        )}

        {/* Bucket Summary */}
        {(() => {
          const canonical = session.proposals.filter(
            (p) => p.human_decision !== "discarded" && p.human_decision !== "unmapped" &&
              p.proposed_canonical && !p.proposed_canonical.startsWith("extra_fields.")
          ).length;
          const extra = session.proposals.filter(
            (p) => p.human_decision !== "discarded" &&
              p.proposed_canonical?.startsWith("extra_fields.")
          ).length;
          const discarded = session.proposals.filter(
            (p) => p.human_decision === "discarded"
          ).length;
          const pending = session.proposals.filter(
            (p) => p.human_decision === "pending"
          ).length;
          return (
            <div className="grid grid-cols-4 gap-4 mb-6">
              <div className="bg-green-950/40 border border-green-800/50 rounded-xl px-4 py-3 text-center">
                <div className="text-2xl font-bold text-green-400">{canonical}</div>
                <div className="text-xs text-green-300/70 mt-0.5">Canonical</div>
              </div>
              <div className="bg-purple-950/40 border border-purple-800/50 rounded-xl px-4 py-3 text-center">
                <div className="text-2xl font-bold text-purple-400">{extra}</div>
                <div className="text-xs text-purple-300/70 mt-0.5">Extra Fields</div>
              </div>
              <div className="bg-neutral-900 border border-neutral-800 rounded-xl px-4 py-3 text-center">
                <div className="text-2xl font-bold text-neutral-500">{discarded}</div>
                <div className="text-xs text-neutral-500 mt-0.5">Discarded</div>
              </div>
              <div className="bg-yellow-950/40 border border-yellow-800/50 rounded-xl px-4 py-3 text-center">
                <div className="text-2xl font-bold text-yellow-400">{pending}</div>
                <div className="text-xs text-yellow-300/70 mt-0.5">Pending Review</div>
              </div>
            </div>
          );
        })()}

        {/* Proposals Table */}
        <div className="bg-neutral-900 border border-neutral-800 rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-neutral-800/70 text-neutral-300 text-left">
                <th className="px-4 py-3 font-medium">CMS Field</th>
                <th className="px-4 py-3 font-medium">Samples</th>
                <th className="px-4 py-3 font-medium">Proposed Mapping</th>
                <th className="px-4 py-3 font-medium">Confidence</th>
                <th className="px-4 py-3 font-medium">Reason</th>
                <th className="px-4 py-3 font-medium">Action</th>
              </tr>
            </thead>
            <tbody>
              {session.proposals.map((p) => (
                <ProposalRow
                  key={p.id}
                  proposal={p}
                  onUpdate={updateProposal}
                />
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  );
}

function ProposalRow({
  proposal: p,
  onUpdate,
}: {
  proposal: Proposal;
  onUpdate: (id: string, decision: string, override?: string) => Promise<void>;
}) {
  const [overrideField, setOverrideField] = useState(
    p.human_override_canonical || "",
  );

  const effectiveCanonical =
    p.human_decision === "overridden"
      ? p.human_override_canonical
      : p.proposed_canonical;

  const isExtra = effectiveCanonical?.startsWith("extra_fields.");

  const rowBorder =
    p.human_decision === "discarded"
      ? "border-l-4 border-l-neutral-700 opacity-50"
      : p.human_decision === "accepted" && isExtra
        ? "border-l-4 border-l-purple-500"
        : p.human_decision === "accepted"
          ? "border-l-4 border-l-green-500"
          : p.human_decision === "overridden"
            ? "border-l-4 border-l-blue-500"
            : p.human_decision === "unmapped"
              ? "border-l-4 border-l-neutral-600"
              : p.confidence === "low"
                ? "border-l-4 border-l-red-500"
                : p.confidence === "medium"
                  ? "border-l-4 border-l-yellow-500"
                  : "border-l-4 border-l-transparent";

  return (
    <tr
      className={`border-t border-neutral-800 hover:bg-neutral-800/40 ${rowBorder}`}
    >
      <td className="px-4 py-3">
        <div className="font-mono text-xs text-neutral-300">
          {p.cms_field_key}
        </div>
        {p.cms_field_label && p.cms_field_label !== p.cms_field_key && (
          <div className="text-xs text-neutral-500 mt-0.5">
            {p.cms_field_label}
          </div>
        )}
        {p.combine_with && p.combine_with.length > 0 && (
          <div className="text-xs text-blue-400 mt-0.5">
            + {p.combine_with.join(", ")}
          </div>
        )}
      </td>

      <td className="px-4 py-3">
        <div className="flex flex-wrap gap-1">
          {(Array.isArray(p.sample_values) ? p.sample_values : [])
            .slice(0, 3)
            .map((s: string, i: number) => (
              <span
                key={i}
                className="bg-neutral-800 text-neutral-300 text-xs px-2 py-0.5 rounded"
              >
                {String(s).length > 20
                  ? String(s).slice(0, 20) + "…"
                  : String(s)}
              </span>
            ))}
        </div>
      </td>

      <td className="px-4 py-3">
        <span className="font-mono text-xs">
          {p.human_decision === "discarded" ? (
            <span className="text-neutral-600 italic line-through">discarded</span>
          ) : effectiveCanonical?.startsWith("extra_fields.") ? (
            <span className="text-purple-400">{effectiveCanonical.replace("extra_fields.", "extra: ")}</span>
          ) : effectiveCanonical ? (
            <span>{effectiveCanonical}</span>
          ) : (
            <span className="text-neutral-600 italic">unmapped</span>
          )}
        </span>
      </td>

      <td className="px-4 py-3">
        <span
          className={`text-xs px-2 py-1 rounded border ${
            confidenceColor[p.confidence] || confidenceColor.no_match
          }`}
        >
          {confidenceLabel[p.confidence] || p.confidence}
        </span>
      </td>

      <td className="px-4 py-3 text-xs text-neutral-400 max-w-xs">
        {p.reason}
      </td>

      <td className="px-4 py-3">
        <div className="flex items-center gap-2 flex-wrap">
          {p.human_decision === "pending" ? (
            <>
              <button
                onClick={() => onUpdate(p.id, "accepted")}
                className="text-green-400 hover:text-green-300 text-xs font-medium cursor-pointer"
                title="Accept this mapping"
              >
                ✓ Accept
              </button>
              <button
                onClick={() => onUpdate(p.id, "discarded")}
                className="text-neutral-500 hover:text-neutral-300 text-xs cursor-pointer"
                title="Discard — not needed"
              >
                ✕ Discard
              </button>
              <select
                value={overrideField}
                onChange={(e) => {
                  setOverrideField(e.target.value);
                  if (e.target.value) {
                    onUpdate(p.id, "overridden", e.target.value);
                  }
                }}
                className="bg-neutral-800 border border-neutral-700 text-neutral-300 text-xs rounded px-1.5 py-1"
              >
                <option value="">Reassign...</option>
                <optgroup label="Canonical">
                  {CANONICAL_FIELDS.map((f) => (
                    <option key={f} value={f}>{f}</option>
                  ))}
                </optgroup>
                <optgroup label="Extra Fields">
                  {EXTRA_FIELD_SUGGESTIONS.map((f) => (
                    <option key={f} value={f}>{f.replace("extra_fields.", "")}</option>
                  ))}
                </optgroup>
              </select>
            </>
          ) : (
            <div className="flex items-center gap-2">
              <span
                className={`text-xs font-medium capitalize ${
                  p.human_decision === "accepted"
                    ? "text-green-400"
                    : p.human_decision === "overridden"
                      ? "text-blue-400"
                      : p.human_decision === "discarded"
                        ? "text-neutral-600"
                        : "text-neutral-500"
                }`}
              >
                {p.human_decision}
              </span>
              <button
                onClick={() => onUpdate(p.id, "pending")}
                className="text-xs text-neutral-600 hover:text-neutral-400 cursor-pointer"
              >
                undo
              </button>
            </div>
          )}
        </div>
      </td>
    </tr>
  );
}
