"use client";

import { useCallback, useEffect, useState } from "react";
import { ActionLabel, actionLabel } from "@/components/ActionLabel";
import { Button, Card, ErrorAlert, Select, TextInput } from "@/components/ui";
import { ApiError, getAudit, type AuditEntry } from "@/lib/api";
import { localTime, timeAgo } from "@/lib/time";

const PAGE = 50;

export default function AuditPage() {
  const [filters, setFilters] = useState({ action: "", actor: "", entity_id: "" });
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [actions, setActions] = useState<string[]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async (offset: number) => {
    setLoading(true);
    try {
      const page = await getAudit({ ...filters, limit: PAGE, offset });
      setEntries((prev) => (offset === 0 ? page.entries : [...prev, ...page.entries]));
      setActions(page.actions);
      setTotal(page.total);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "UNEXPECTED", "Could not load the audit log."));
    } finally {
      setLoading(false);
    }
  }, [filters]);

  // Debounced so typing in a filter doesn't send a request per keystroke.
  useEffect(() => {
    const t = window.setTimeout(() => void load(0), 300);
    return () => window.clearTimeout(t);
  }, [load]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Audit log</h1>
        <p className="mt-1 text-slate-600">
          Every committed change, newest first. Each entry was written in the same DynamoDB transaction as the change
          itself, so a change cannot exist without its record (and failed attempts leave none).
        </p>
      </div>
      <Card title={`${total} recorded change${total === 1 ? "" : "s"}`}
        actions={<Button variant="secondary" disabled={loading} onClick={() => void load(0)}>Refresh</Button>}>
        <form className="mb-4 grid grid-cols-3 gap-3" onSubmit={(e) => e.preventDefault()}>
          <Select label="Action" value={filters.action} onChange={(e) => setFilters({ ...filters, action: e.target.value })}
            options={[["", "All actions"], ...actions.map((a) => [a, actionLabel(a)] as [string, string])]} />
          <TextInput label="Who (e.g. v1, organizer)" value={filters.actor} onChange={(e) => setFilters({ ...filters, actor: e.target.value })} />
          <TextInput label="Record ID (LOT-, REQ-, TASK-)" value={filters.entity_id} onChange={(e) => setFilters({ ...filters, entity_id: e.target.value })} />
        </form>
        <ErrorAlert error={error} />
        {!loading && entries.length === 0 && !error && (
          <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">No matching changes.</p>
        )}
        {entries.length > 0 && (
          <table className="w-full text-left text-sm [&_td]:px-2 [&_th]:px-2">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="py-2 font-medium">When</th>
                <th className="py-2 font-medium">Who</th>
                <th className="py-2 font-medium">Action</th>
                <th className="py-2 font-medium">What happened</th>
                <th className="py-2 font-medium">Records</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <tr key={e.operation_id} className="border-t border-slate-100 align-top">
                  <td className="whitespace-nowrap py-2 text-slate-500" title={localTime(e.created_at)}>{timeAgo(e.created_at)}</td>
                  <td className="whitespace-nowrap py-2 font-mono text-xs">{e.actor}</td>
                  <td className="py-2"><ActionLabel action={e.action} /></td>
                  <td className="py-2">{e.summary}</td>
                  <td className="py-2">
                    <div className="flex flex-wrap gap-1">
                      {e.entity_ids.map((id) => (
                        <button key={id} type="button" onClick={() => setFilters({ action: "", actor: "", entity_id: id })}
                          className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-600 hover:bg-slate-200"
                          title="Show every change to this record">{id}</button>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {entries.length < total && (
          <Button variant="secondary" className="mt-4" disabled={loading} onClick={() => void load(entries.length)}>
            {loading ? "Loading…" : `Load more (${total - entries.length} older)`}
          </Button>
        )}
        <p className="mt-3 text-xs text-slate-400">Click a record ID to see that record&apos;s full history.</p>
      </Card>
    </div>
  );
}
