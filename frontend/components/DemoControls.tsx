"use client";

import { useState } from "react";
import { Button, Card, ErrorAlert, Select, SuccessAlert, TextInput } from "@/components/ui";
import { ApiError, resetDemo, type ResetSummary } from "@/lib/api";

/** Presenter-only reset. The key lives only in this input (sessionStorage), never in the build. */
export function DemoControls() {
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState(() => (typeof window === "undefined" ? "" : sessionStorage.getItem("warmchain.demoKey") ?? ""));
  const [scenario, setScenario] = useState<"winter-night" | "empty">("winter-night");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [done, setDone] = useState<ResetSummary | null>(null);

  const run = async () => {
    const what = scenario === "empty" ? "an EMPTY workspace" : "the clean winter-night scenario";
    if (!window.confirm(`Delete ALL donations, requests, tasks and audit history, and load ${what}?`)) return;
    setPending(true);
    setError(null);
    setDone(null);
    try {
      sessionStorage.setItem("warmchain.demoKey", key);
      setDone(await resetDemo(scenario, key));
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "UNEXPECTED", "Reset failed."));
    } finally {
      setPending(false);
    }
  };

  if (!open) {
    return (
      <div className="text-right">
        <Button variant="ghost" onClick={() => setOpen(true)}>Demo controls…</Button>
      </div>
    );
  }
  return (
    <Card title="Demo controls" actions={<Button variant="ghost" onClick={() => setOpen(false)}>Hide</Button>}>
      <p className="mb-4 text-sm text-slate-600">
        Wipes every table and loads synthetic data: 120 blankets at Central Hall against 150 needed by three shelters,
        plus jackets and sweaters at North Depot. Needs the demo key chosen at deploy time.
      </p>
      <form className="flex items-end gap-3" onSubmit={(e) => { e.preventDefault(); void run(); }}>
        <div className="w-72">
          <TextInput label="Demo key" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
        </div>
        <div className="w-64">
          <Select label="Load" value={scenario} onChange={(e) => setScenario(e.target.value as "winter-night" | "empty")}
            options={[["winter-night", "Winter-night scenario"], ["empty", "Empty workspace"]]} />
        </div>
        <Button type="submit" disabled={pending || key.length < 12}>{pending ? "Resetting…" : "Reset demo data"}</Button>
      </form>
      <ErrorAlert error={error} />
      {done && (
        <SuccessAlert>
          Reset complete: removed {Object.values(done.deleted).reduce((a, b) => a + b, 0)} records; loaded{" "}
          {done.seeded.lots} lots and {done.seeded.requests} requests. Refresh any open pages.
        </SuccessAlert>
      )}
    </Card>
  );
}
