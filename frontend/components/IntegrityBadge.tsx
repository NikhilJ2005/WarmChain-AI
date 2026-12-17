"use client";

import { getIntegrity } from "@/lib/api";
import { useApiData } from "@/lib/useApiData";

/** Live recomputation of every balance invariant from stored records. */
export function IntegrityBadge({ pollMs = 5_000 }: { pollMs?: number }) {
  const { data, error } = useApiData(getIntegrity, { pollMs });
  if (error) return <span className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600">Balances: unavailable</span>;
  if (!data) return <span className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600">Checking balances…</span>;
  return (
    <span
      title={data.ok ? `Checked ${data.lots} lots, ${data.requests} requests, ${data.tasks} tasks` : data.violations.join("\n")}
      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
        data.ok ? "bg-emerald-50 text-emerald-800" : "bg-rose-100 text-rose-800"
      }`}
    >
      <span aria-hidden>{data.ok ? "✓" : "✗"}</span>
      {data.ok ? "All balances reconcile" : `${data.violations.length} balance problem(s)`}
      <span className="font-normal text-slate-500">· {data.lots} lots · {data.tasks} tasks</span>
    </span>
  );
}
