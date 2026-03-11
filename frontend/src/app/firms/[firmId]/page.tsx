"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { api, Firm, SyncLog, CaseResult, Session } from "@/lib/api";

export default function FirmDetailPage() {
  const params = useParams();
  const router = useRouter();
  const searchParams = useSearchParams();
  const firmId = params.firmId as string;

  const [firm, setFirm] = useState<Firm | null>(null);
  const [syncLogs, setSyncLogs] = useState<SyncLog[]>([]);
  const [session, setSession] = useState<Session | null>(null);
  const [lookupQuery, setLookupQuery] = useState("");
  const [lookupResults, setLookupResults] = useState<CaseResult[] | null>(null);
  const [lookupLatency, setLookupLatency] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [searching, setSearching] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(() => searchParams.get("toast") || "");

  const load = useCallback(async () => {
    try {
      const [f, logs, sessions] = await Promise.all([
        api.getFirm(firmId),
        api.getSyncStatus(firmId).catch(() => []),
        api.listSessionsForFirm(firmId).catch(() => []),
      ]);
      setFirm(f);
      setSyncLogs(logs);
      setSession(sessions.length > 0 ? sessions[0] : null);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to load firm");
    } finally {
      setLoading(false);
    }
  }, [firmId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    const onFocus = () => load();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [load]);

  useEffect(() => {
    if (success) {
      const timer = setTimeout(() => setSuccess(""), 5000);
      if (searchParams.get("toast")) {
        window.history.replaceState({}, "", `/firms/${firmId}`);
      }
      return () => clearTimeout(timer);
    }
  }, [success, firmId, searchParams]);

  const triggerSync = async () => {
    setSyncing(true);
    setError("");
    setSuccess("");
    try {
      await api.triggerSync(firmId);
      setSuccess("Sync triggered successfully");
      setTimeout(() => load(), 2000);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const handleLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!lookupQuery.trim()) return;
    setSearching(true);
    setLookupResults(null);
    try {
      const res = await api.lookupCases(firmId, lookupQuery.trim());
      setLookupResults(res.results);
      setLookupLatency(res.latency_ms);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Lookup failed");
    } finally {
      setSearching(false);
    }
  };

  const startOnboarding = async (force: boolean) => {
    setStarting(true);
    setError("");
    try {
      const s = await api.startSession(firmId, force);
      router.push(`/onboarding/${s.id}`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to start onboarding");
      setStarting(false);
    }
  };

  if (loading) {
    return (
      <main className="min-h-screen flex items-center justify-center">
        <p className="text-neutral-500 text-sm">Loading...</p>
      </main>
    );
  }

  if (!firm) {
    return (
      <main className="min-h-screen flex items-center justify-center">
        <p className="text-red-400">Firm not found</p>
      </main>
    );
  }

  const hasCredentials = firm.has_credentials || firm.cms_provider === "filevine";
  const needsAuth = firm.cms_provider === "clio" && !firm.has_credentials;

  return (
    <main className="min-h-screen">
      <div className="max-w-5xl mx-auto px-6 py-10">
        <button
          onClick={() => router.push("/")}
          className="text-sm text-neutral-500 hover:text-neutral-300 mb-6 inline-block cursor-pointer"
        >
          &larr; Back to firms
        </button>

        {/* Header */}
        <div className="flex items-start justify-between mb-8">
          <div>
            <h1 className="text-2xl font-bold">{firm.name}</h1>
            <div className="flex items-center gap-3 mt-1 text-sm text-neutral-500">
              <span className="capitalize">{firm.cms_provider}</span>
              <span>·</span>
              <span>
                {Object.keys(firm.field_map).length > 0
                  ? `${Object.keys(firm.field_map).length} fields mapped`
                  : "No mapping"}
              </span>
              <span>·</span>
              <span>Sync every {firm.sync_interval_minutes}m</span>
            </div>
          </div>
          <button
            onClick={async () => {
              if (!confirm(`Delete "${firm.name}"? This will remove all cases, sync logs, and mapping data. This cannot be undone.`)) return;
              try {
                await api.deleteFirm(firmId);
                router.push("/");
              } catch {
                setError("Failed to delete firm");
              }
            }}
            className="text-neutral-600 hover:text-red-400 border border-neutral-800 hover:border-red-800 px-4 py-2 rounded-lg text-sm transition-colors cursor-pointer"
          >
            Delete Firm
          </button>
        </div>

        {error && (
          <div className="bg-red-900/30 border border-red-800/50 text-red-300 px-4 py-3 rounded-lg mb-6 text-sm">
            {error}
            <button onClick={() => setError("")} className="ml-2 text-red-500 cursor-pointer">×</button>
          </div>
        )}
        {success && (
          <div className="bg-green-900/30 border border-green-800/50 text-green-300 px-4 py-3 rounded-lg mb-6 text-sm">
            {success}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Auth & Onboarding */}
          <Section title="Setup">
            <div className="space-y-3">
              {firm.cms_provider === "clio" && (
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <div
                      className={`w-2 h-2 rounded-full ${needsAuth ? "bg-yellow-500" : "bg-green-500"}`}
                    />
                    <div>
                      <div className="text-sm font-medium">Clio Authorization</div>
                      <div className="text-xs text-neutral-500">
                        {needsAuth
                          ? "Connect to Clio to enable sync and onboarding"
                          : "Connected — tokens stored"}
                      </div>
                    </div>
                  </div>
                  <a
                    href={api.getClioAuthUrl(firmId)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                      needsAuth
                        ? "bg-blue-600 hover:bg-blue-500 text-white"
                        : "bg-neutral-800 hover:bg-neutral-700 text-neutral-300"
                    }`}
                  >
                    {needsAuth ? "Authorize Clio" : "Re-authorize"}
                  </a>
                </div>
              )}

              <div className="flex items-center justify-between">
                <div>
                  <div className="text-sm font-medium">Field Mapping</div>
                  <div className="text-xs text-neutral-500">
                    {session
                      ? `Last analyzed: ${new Date(session.created_at).toLocaleDateString()}`
                      : "Run AI-assisted auto-mapping"}
                  </div>
                </div>
                <div className="flex gap-2">
                  {session && (
                    <button
                      onClick={() => router.push(`/onboarding/${session.id}`)}
                      className="bg-neutral-800 hover:bg-neutral-700 text-neutral-300 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer"
                    >
                      Review
                    </button>
                  )}
                  <button
                    onClick={() => startOnboarding(!!session)}
                    disabled={starting}
                    className="bg-blue-600 hover:bg-blue-500 disabled:bg-blue-800 text-white px-3 py-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer disabled:cursor-wait"
                  >
                    {starting ? "..." : session ? "Re-analyze" : "Start Onboarding"}
                  </button>
                </div>
              </div>
            </div>
          </Section>

          {/* Sync */}
          <Section title="Sync">
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <div className="text-sm text-neutral-400">
                  {syncLogs.length > 0
                    ? `${syncLogs.length} sync run(s)`
                    : "No syncs yet"}
                </div>
                <button
                  onClick={triggerSync}
                  disabled={syncing}
                  className="bg-neutral-800 hover:bg-neutral-700 disabled:bg-neutral-800 text-neutral-300 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer disabled:cursor-wait"
                >
                  {syncing ? "Syncing..." : "Trigger Sync"}
                </button>
              </div>

              {syncLogs.length > 0 && (
                <div className="space-y-2">
                  {syncLogs.slice(0, 4).map((log) => (
                    <div
                      key={log.id}
                      className="flex items-center justify-between text-xs bg-neutral-800/50 rounded-lg px-3 py-2"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span
                          className={`w-2 h-2 rounded-full shrink-0 ${
                            log.status === "completed"
                              ? "bg-green-500"
                              : log.status === "running"
                                ? "bg-yellow-500 animate-pulse"
                                : log.status === "pending"
                                  ? "bg-neutral-500"
                                  : "bg-red-500"
                          }`}
                        />
                        <span className="text-neutral-300">
                          {log.error_message ? (
                            <span className="text-red-400">{log.error_message}</span>
                          ) : log.status === "pending" ? (
                            <span className="text-neutral-500">Queued...</span>
                          ) : (
                            `${log.records_upserted} upserted, ${log.records_failed} failed`
                          )}
                        </span>
                      </div>
                      <span className="text-neutral-600 shrink-0">
                        {new Date(log.started_at).toLocaleTimeString()}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Section>

          {/* Case Lookup */}
          <Section title="Case Lookup" className="lg:col-span-2">
            <form onSubmit={handleLookup} className="flex gap-2 mb-4">
              <input
                type="text"
                value={lookupQuery}
                onChange={(e) => setLookupQuery(e.target.value)}
                placeholder="Search by client name (e.g. 'Jon Carmike')..."
                className="flex-1 bg-neutral-800 border border-neutral-700 rounded-lg px-4 py-2 text-sm text-neutral-100 placeholder-neutral-600 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
              />
              <button
                type="submit"
                disabled={searching || !lookupQuery.trim()}
                className="bg-blue-600 hover:bg-blue-500 disabled:bg-neutral-700 disabled:text-neutral-500 text-white px-4 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer disabled:cursor-not-allowed"
              >
                {searching ? "..." : "Search"}
              </button>
            </form>

            {lookupResults !== null && (
              <div>
                <div className="text-xs text-neutral-500 mb-2">
                  {lookupResults.length} result(s)
                  {lookupLatency !== null && ` · ${lookupLatency.toFixed(1)}ms`}
                </div>
                {lookupResults.length === 0 ? (
                  <div className="text-sm text-neutral-600 py-4 text-center">
                    No matching cases found
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="text-neutral-500 text-left border-b border-neutral-800">
                          <th className="pb-2 pr-4 font-medium">Client</th>
                          <th className="pb-2 pr-4 font-medium">Case #</th>
                          <th className="pb-2 pr-4 font-medium">Status</th>
                          <th className="pb-2 pr-4 font-medium">Attorney</th>
                          <th className="pb-2 pr-4 font-medium">Practice Area</th>
                          <th className="pb-2 pr-4 font-medium">Phone</th>
                          <th className="pb-2 font-medium">Score</th>
                        </tr>
                      </thead>
                      <tbody>
                        {lookupResults.map((c) => (
                          <React.Fragment key={c.case_id}>
                          <tr className="border-b border-neutral-800/50">
                            <td className="py-2 pr-4 text-neutral-200 font-medium">
                              {c.client_name}
                            </td>
                            <td className="py-2 pr-4 text-neutral-400 font-mono">
                              {c.case_number || "—"}
                            </td>
                            <td className="py-2 pr-4">
                              <span
                                className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                                  c.status === "open"
                                    ? "bg-green-500/10 text-green-400"
                                    : c.status === "closed"
                                      ? "bg-neutral-500/10 text-neutral-400"
                                      : "bg-yellow-500/10 text-yellow-400"
                                }`}
                              >
                                {c.status || "—"}
                              </span>
                            </td>
                            <td className="py-2 pr-4 text-neutral-400">
                              {c.assigned_attorney || "—"}
                            </td>
                            <td className="py-2 pr-4 text-neutral-400">
                              {c.practice_area || "—"}
                            </td>
                            <td className="py-2 pr-4 text-neutral-400 font-mono">
                              {c.phone || "—"}
                            </td>
                            <td className="py-2">
                              <span
                                className={`font-mono ${
                                  c.match_score > 90
                                    ? "text-green-400"
                                    : c.match_score > 70
                                      ? "text-yellow-400"
                                      : "text-neutral-500"
                                }`}
                              >
                                {c.match_score.toFixed(0)}%
                              </span>
                            </td>
                          </tr>
                          {c.extra_fields && Object.keys(c.extra_fields).length > 0 && (
                            <tr className="border-b border-neutral-800/30">
                              <td colSpan={7} className="py-1.5 px-4">
                                <div className="flex flex-wrap gap-3">
                                  {Object.entries(c.extra_fields).map(([k, v]) => (
                                    <span key={k} className="text-[10px] text-purple-400/80">
                                      <span className="text-purple-500 font-medium">{k}:</span>{" "}
                                      <span className="text-neutral-400">{String(v ?? "—")}</span>
                                    </span>
                                  ))}
                                </div>
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </Section>

          {/* Field Map Preview */}
          {Object.keys(firm.field_map).length > 0 && (
            <Section title="Current Field Map" className="lg:col-span-2">
              {/* Canonical Fields */}
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 mb-4">
                {Object.entries(firm.field_map)
                  .filter(([k]) => k !== "extra_fields")
                  .map(([canonical, config]) => (
                    <div
                      key={canonical}
                      className="bg-neutral-800/50 rounded-lg px-3 py-2 border-l-2 border-green-600"
                    >
                      <div className="text-xs font-medium text-neutral-300 font-mono">
                        {canonical}
                      </div>
                      <div className="text-[10px] text-neutral-500 mt-0.5 font-mono truncate">
                        {(config as { source?: string[] })?.source?.join(" + ") || "—"}
                      </div>
                    </div>
                  ))}
              </div>
              {/* Extra Fields */}
              {firm.field_map.extra_fields && typeof firm.field_map.extra_fields === "object" && (
                <>
                  <div className="text-xs text-purple-400 font-medium mb-2">Extra Fields</div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                    {Object.entries(firm.field_map.extra_fields as Record<string, unknown>).map(
                      ([key, config]) => (
                        <div
                          key={key}
                          className="bg-neutral-800/50 rounded-lg px-3 py-2 border-l-2 border-purple-600"
                        >
                          <div className="text-xs font-medium text-purple-300 font-mono">
                            {key}
                          </div>
                          <div className="text-[10px] text-neutral-500 mt-0.5 font-mono truncate">
                            {(config as { source?: string[] })?.source?.join(" + ") || "—"}
                          </div>
                        </div>
                      ),
                    )}
                  </div>
                </>
              )}
            </Section>
          )}
        </div>
      </div>
    </main>
  );
}

function Section({
  title,
  children,
  className = "",
}: {
  title: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`bg-neutral-900 border border-neutral-800 rounded-xl p-5 ${className}`}
    >
      <h2 className="text-sm font-semibold text-neutral-300 mb-4">{title}</h2>
      {children}
    </div>
  );
}
