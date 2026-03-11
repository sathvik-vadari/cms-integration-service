"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

const PROVIDERS = [
  { id: "clio", label: "Clio", description: "Real Clio API — requires OAuth authorization after creation" },
  { id: "filevine", label: "Filevine", description: "Mock Filevine — works immediately with local mock server" },
];

export default function NewFirmPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [provider, setProvider] = useState("clio");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError("Firm name is required");
      return;
    }

    setSaving(true);
    setError("");

    try {
      const credentials: Record<string, string> =
        provider === "filevine"
          ? { access_token: "mock-filevine-access-token", client_id: "test", client_secret: "test" }
          : {};

      const firm = await api.createFirm({
        name: name.trim(),
        cms_provider: provider,
        credentials,
      });

      router.push(`/firms/${firm.id}`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to create firm");
      setSaving(false);
    }
  };

  return (
    <main className="min-h-screen">
      <div className="max-w-xl mx-auto px-6 py-10">
        <button
          onClick={() => router.push("/")}
          className="text-sm text-neutral-500 hover:text-neutral-300 mb-6 inline-block cursor-pointer"
        >
          &larr; Back to firms
        </button>

        <h1 className="text-2xl font-bold mb-1">Add New Firm</h1>
        <p className="text-sm text-neutral-500 mb-8">
          Create a firm and connect it to a CMS provider.
        </p>

        {error && (
          <div className="bg-red-900/30 border border-red-800/50 text-red-300 px-4 py-3 rounded-lg mb-6 text-sm">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-6">
          {/* Firm Name */}
          <div>
            <label className="block text-sm font-medium text-neutral-300 mb-2">
              Firm Name
            </label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Johnson & Partners"
              className="w-full bg-neutral-900 border border-neutral-700 rounded-lg px-4 py-2.5 text-neutral-100 placeholder-neutral-600 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
              autoFocus
            />
          </div>

          {/* Provider Selection */}
          <div>
            <label className="block text-sm font-medium text-neutral-300 mb-2">
              CMS Provider
            </label>
            <div className="grid gap-3">
              {PROVIDERS.map((p) => (
                <label
                  key={p.id}
                  className={`flex items-start gap-3 p-4 rounded-lg border cursor-pointer transition-colors ${
                    provider === p.id
                      ? "bg-blue-600/10 border-blue-500/50"
                      : "bg-neutral-900 border-neutral-700 hover:border-neutral-600"
                  }`}
                >
                  <input
                    type="radio"
                    name="provider"
                    value={p.id}
                    checked={provider === p.id}
                    onChange={() => setProvider(p.id)}
                    className="mt-1 accent-blue-500"
                  />
                  <div>
                    <div className="text-sm font-medium">{p.label}</div>
                    <div className="text-xs text-neutral-500 mt-0.5">
                      {p.description}
                    </div>
                  </div>
                </label>
              ))}
            </div>
          </div>

          {/* Submit */}
          <button
            type="submit"
            disabled={saving}
            className="w-full bg-blue-600 hover:bg-blue-500 disabled:bg-blue-800 disabled:text-blue-400 text-white py-2.5 rounded-lg font-medium transition-colors cursor-pointer disabled:cursor-wait"
          >
            {saving ? "Creating..." : "Create Firm"}
          </button>
        </form>
      </div>
    </main>
  );
}
