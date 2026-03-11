"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, Firm, Session } from "@/lib/api";

function StatusBadge({ label, color }: { label: string; color: string }) {
  const colors: Record<string, string> = {
    green: "bg-green-500/10 text-green-400 ring-green-500/20",
    yellow: "bg-yellow-500/10 text-yellow-400 ring-yellow-500/20",
    blue: "bg-blue-500/10 text-blue-400 ring-blue-500/20",
    gray: "bg-neutral-500/10 text-neutral-400 ring-neutral-500/20",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium ring-1 ring-inset ${colors[color] || colors.gray}`}
    >
      {label}
    </span>
  );
}

function ProgressBar({ reviewed, total }: { reviewed: number; total: number }) {
  const pct = total > 0 ? Math.round((reviewed / total) * 100) : 0;
  return (
    <div className="flex items-center gap-2">
      <div className="flex-1 h-1.5 bg-neutral-800 rounded-full overflow-hidden">
        <div
          className="h-full bg-blue-500 rounded-full transition-all duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="text-xs text-neutral-500 tabular-nums w-8 text-right">{pct}%</span>
    </div>
  );
}

export default function Home() {
  const router = useRouter();
  const [firms, setFirms] = useState<Firm[]>([]);
  const [firmSessions, setFirmSessions] = useState<Record<string, Session | null>>({});
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    loadFirms();
  }, []);

  const loadFirms = async (showRefresh = false) => {
    if (showRefresh) setRefreshing(true);
    try {
      const firmList = await api.listFirms();
      setFirms(firmList);

      const sessionMap: Record<string, Session | null> = {};
      await Promise.all(
        firmList.map(async (firm) => {
          try {
            const sessions = await api.listSessionsForFirm(firm.id);
            sessionMap[firm.id] = sessions.length > 0 ? sessions[0] : null;
          } catch {
            sessionMap[firm.id] = null;
          }
        })
      );
      setFirmSessions(sessionMap);
      setError("");
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to load");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  const startOnboarding = async (firmId: string, force: boolean) => {
    setStarting(firmId);
    setError("");
    try {
      const session = await api.startSession(firmId, force);
      router.push(`/onboarding/${session.id}`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to start session");
      setStarting(null);
    }
  };

  const mappedCount = firms.filter((f) => Object.keys(f.field_map).length > 0).length;
  const pendingCount = Object.values(firmSessions).filter(
    (s) => s && s.proposals.some((p) => p.human_decision === "pending")
  ).length;

  return (
    <main className="min-h-screen">
      <div className="max-w-5xl mx-auto px-6 py-10">
        {/* Header */}
        <div className="flex items-start justify-between mb-8">
          <div>
            <h1 className="text-2xl font-bold mb-1">Firms</h1>
            <p className="text-sm text-neutral-500">
              Manage firms, configure field mappings, and run syncs.
            </p>
          </div>
          <button
            onClick={() => loadFirms(true)}
            disabled={refreshing}
            className="text-neutral-400 hover:text-neutral-200 p-2 rounded-lg hover:bg-neutral-800 transition-colors cursor-pointer disabled:cursor-wait"
            title="Refresh"
          >
            <svg
              className={`w-4 h-4 ${refreshing ? "animate-spin" : ""}`}
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
              />
            </svg>
          </button>
        </div>

        {/* Stats */}
        {!loading && firms.length > 0 && (
          <div className="grid grid-cols-3 gap-4 mb-8">
            <div className="bg-neutral-900 border border-neutral-800 rounded-xl px-5 py-4">
              <div className="text-2xl font-bold">{firms.length}</div>
              <div className="text-xs text-neutral-500 mt-0.5">Total Firms</div>
            </div>
            <div className="bg-neutral-900 border border-neutral-800 rounded-xl px-5 py-4">
              <div className="text-2xl font-bold text-green-400">{mappedCount}</div>
              <div className="text-xs text-neutral-500 mt-0.5">Fully Mapped</div>
            </div>
            <div className="bg-neutral-900 border border-neutral-800 rounded-xl px-5 py-4">
              <div className="text-2xl font-bold text-yellow-400">{pendingCount}</div>
              <div className="text-xs text-neutral-500 mt-0.5">Pending Review</div>
            </div>
          </div>
        )}

        {error && (
          <div className="bg-red-900/30 border border-red-800/50 text-red-300 px-4 py-3 rounded-lg mb-6 text-sm">
            {error}
          </div>
        )}

        {loading ? (
          <div className="flex items-center gap-2 text-neutral-500 text-sm py-12 justify-center">
            <svg className="animate-spin h-4 w-4" viewBox="0 0 24 24">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
            </svg>
            Loading firms...
          </div>
        ) : firms.length === 0 ? (
          <div className="text-center py-16 bg-neutral-900 border border-neutral-800 rounded-xl">
            <div className="text-neutral-500 text-sm">No firms yet</div>
            <button
              onClick={() => router.push("/firms/new")}
              className="mt-3 bg-blue-600 hover:bg-blue-500 text-white px-4 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer"
            >
              Add Your First Firm
            </button>
          </div>
        ) : (
          <div className="grid gap-3">
            {firms.map((firm) => {
              const session = firmSessions[firm.id];
              const fieldCount = Object.keys(firm.field_map).length;
              const totalProposals = session?.proposals.length || 0;
              const reviewedProposals = session?.proposals.filter((p) => p.human_decision !== "pending").length || 0;

              const onboardingStatus = !session
                ? "not_started"
                : session.proposals.every((p) => p.human_decision !== "pending")
                  ? "ready"
                  : "in_review";

              return (
                <div
                  key={firm.id}
                  className="group bg-neutral-900 border border-neutral-800 hover:border-neutral-700 rounded-xl p-5 transition-colors"
                >
                  <div className="flex items-start justify-between gap-4">
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2.5 mb-1">
                        <button
                          onClick={() => router.push(`/firms/${firm.id}`)}
                          className="text-base font-semibold truncate hover:text-blue-400 transition-colors cursor-pointer text-left"
                        >
                          {firm.name}
                        </button>
                        <StatusBadge
                          label={firm.cms_provider}
                          color={firm.cms_provider === "clio" ? "blue" : "green"}
                        />
                        {fieldCount > 0 ? (
                          <StatusBadge label={`${fieldCount} fields`} color="green" />
                        ) : (
                          <StatusBadge label="Unmapped" color="yellow" />
                        )}
                      </div>

                      {session && (
                        <div className="mt-3 space-y-2">
                          <div className="flex items-center gap-3 text-xs text-neutral-500">
                            <span>{reviewedProposals}/{totalProposals} fields reviewed</span>
                            <span>·</span>
                            <span>
                              {new Date(session.created_at).toLocaleDateString("en-US", {
                                month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
                              })}
                            </span>
                          </div>
                          <div className="max-w-xs">
                            <ProgressBar reviewed={reviewedProposals} total={totalProposals} />
                          </div>
                        </div>
                      )}
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        onClick={() => router.push(`/firms/${firm.id}`)}
                        className="bg-neutral-800 hover:bg-neutral-700 text-neutral-300 px-4 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer"
                      >
                        Details
                      </button>
                      {onboardingStatus === "not_started" ? (
                        <button
                          onClick={() => startOnboarding(firm.id, false)}
                          disabled={starting === firm.id}
                          className="bg-blue-600 hover:bg-blue-500 disabled:bg-blue-800 disabled:text-blue-400 text-white px-4 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer disabled:cursor-wait"
                        >
                          {starting === firm.id ? "Analyzing..." : "Start Onboarding"}
                        </button>
                      ) : (
                        <button
                          onClick={() => router.push(`/onboarding/${session!.id}`)}
                          className="bg-blue-600 hover:bg-blue-500 text-white px-4 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer"
                        >
                          {onboardingStatus === "ready" ? "View Mapping" : "Continue Review"}
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </main>
  );
}
