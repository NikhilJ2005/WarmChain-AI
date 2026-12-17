"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, getHealth, type Health } from "@/lib/api";

type State =
  | { kind: "loading" }
  | { kind: "ready"; health: Health; checkedAt: Date }
  | { kind: "error"; message: string };

function Badge({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${
        ok ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"
      }`}
    >
      <span aria-hidden>{ok ? "●" : "▲"}</span>
      {children}
    </span>
  );
}

export function SystemStatus() {
  const [state, setState] = useState<State>({ kind: "loading" });

  const load = useCallback(async () => {
    setState({ kind: "loading" });
    try {
      const { data } = await getHealth();
      setState({ kind: "ready", health: data, checkedAt: new Date() });
    } catch (e) {
      setState({ kind: "error", message: e instanceof ApiError ? e.message : "Unexpected error." });
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section aria-labelledby="status-heading" className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex items-center justify-between">
        <h2 id="status-heading" className="text-lg font-semibold">System status</h2>
        <button
          type="button"
          onClick={load}
          disabled={state.kind === "loading"}
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {state.kind === "loading" ? "Checking…" : "Re-check"}
        </button>
      </div>

      {state.kind === "error" && (
        <p role="alert" className="mt-4 rounded-md bg-rose-50 p-3 text-sm text-rose-800">
          {state.message}
        </p>
      )}

      {state.kind === "ready" && (
        <div className="mt-4 space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-3">
            <Badge ok={state.health.database.ok}>
              {state.health.database.ok ? "Database connected" : "Database degraded"}
            </Badge>
            <span className="text-slate-500">
              DynamoDB ({state.health.database.endpoint === "aws" ? `AWS ${state.health.region}` : "local endpoint"}) ·
              stage {state.health.stage} · v{state.health.version}
            </span>
          </div>
          <table className="w-full text-left">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="py-1 font-medium">Table</th>
                <th className="py-1 font-medium">Name</th>
                <th className="py-1 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(state.health.database.tables).map(([logical, t]) => (
                <tr key={logical} className="border-t border-slate-100">
                  <td className="py-1.5 capitalize">{logical}</td>
                  <td className="py-1.5 font-mono text-xs text-slate-600">{t.name}</td>
                  <td className="py-1.5">
                    <Badge ok={t.status === "ACTIVE"}>{t.status}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-slate-500">
            AI intake:{" "}
            {state.health.ai.configured
              ? `configured (${state.health.ai.model_id}); not called by health checks`
              : "not configured; manual entry only"}
          </p>
          <p className="text-xs text-slate-400">Checked {state.checkedAt.toLocaleTimeString()}</p>
        </div>
      )}
    </section>
  );
}
