"use client";

import { useCallback, useState } from "react";
import { Button, Card, ErrorAlert, PriorityBadge, SuccessAlert, capitalize } from "@/components/ui";
import {
  ApiError,
  approveLine,
  getPlan,
  lineToApproval,
  type ApproveInput,
  type Catalog,
  type PlanLine,
  type PlanView,
} from "@/lib/api";
import { usePersona } from "@/lib/persona";
import { useOperation } from "@/lib/useOperation";

type Props = {
  catalog: Catalog;
  plan: PlanView | null;
  planError: ApiError | null;
  reloadPlan: () => Promise<void>;
  onApproved: () => void;
  setBusy: (busy: boolean) => void;
};

const REPLAN_CODES = new Set(["STALE_PLAN", "INSUFFICIENT_STOCK", "EXCEEDS_NEED"]);

export function Planner({ catalog, plan, planError, reloadPlan, onApproved, setBusy }: Props) {
  const { actor, isOrganizer } = usePersona();
  const [message, setMessage] = useState<string | null>(null);
  const [batchError, setBatchError] = useState<ApiError | null>(null);
  const [batchRunning, setBatchRunning] = useState(false);

  const send = useCallback(
    (input: ApproveInput, key: string) => approveLine(input, { actor, idempotencyKey: key }),
    [actor],
  );
  const op = useOperation(send);

  const describe = (l: { quantity: number; item_type: string; shelter_name: string; collection_point: string }) =>
    `${l.quantity} ${l.item_type}${l.quantity === 1 ? "" : "s"} from ${catalog.collection_points[l.collection_point]} for ${l.shelter_name}`;

  const approveOne = async (line: PlanLine) => {
    setMessage(null);
    setBatchError(null);
    setBusy(true);
    const result = await op.run(lineToApproval(line));
    setBusy(false);
    if (result) setMessage(`Reserved ${describe(line)}. Task ${result.task.task_id} is open for volunteers.`);
    await reloadPlan();
    onApproved();
  };

  /** Approve all: re-plan, approve the top line, repeat. Every line is its own atomic transaction. */
  const approveAll = async () => {
    setMessage(null);
    setBatchError(null);
    op.clearError();
    setBatchRunning(true);
    setBusy(true);
    let approved = 0;
    try {
      for (let i = 0; i < 50; i++) {
        const fresh = await getPlan();
        const next = fresh.lines[0];
        if (!next) break;
        await approveLine(lineToApproval(next), { actor, idempotencyKey: crypto.randomUUID() });
        approved += 1;
      }
      setMessage(`Approved ${approved} line${approved === 1 ? "" : "s"}. Each was reserved in its own transaction.`);
    } catch (e) {
      setBatchError(e instanceof ApiError ? e : new ApiError(0, "UNEXPECTED", "Something went wrong."));
      if (approved) setMessage(`Approved ${approved} line${approved === 1 ? "" : "s"} before stopping.`);
    } finally {
      setBatchRunning(false);
      setBusy(false);
      await reloadPlan();
      onApproved();
    }
  };

  const error = batchError ?? op.error;
  const busy = op.pending || batchRunning;

  return (
    <Card
      title="Allocation plan"
      actions={
        <div className="flex gap-2">
          <Button variant="secondary" disabled={busy} onClick={() => void reloadPlan()}>Refresh plan</Button>
          <Button disabled={busy || !isOrganizer || !plan?.lines.length} onClick={() => void approveAll()}>
            {batchRunning ? "Approving…" : `Approve all${plan?.lines.length ? ` (${plan.lines.length})` : ""}`}
          </Button>
        </div>
      }
    >
      <p className="mb-4 text-sm text-slate-600">
        Preview only: nothing is reserved until you approve a line. Urgent requests are served first, then the oldest;
        the oldest donations go out first.
      </p>
      <ErrorAlert error={planError} />
      {plan && <ItemSummaries plan={plan} />}

      {plan && plan.lines.length === 0 && plan.shortages.length === 0 && (
        <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">
          Nothing to allocate: every request is covered, or there are no requests yet.
        </p>
      )}

      {plan && plan.lines.length > 0 && (
        <table className="mt-4 w-full text-left text-sm [&_td]:px-2 [&_th]:px-2">
          <thead className="text-xs uppercase text-slate-500">
            <tr>
              <th className="py-2 font-medium">Priority</th>
              <th className="py-2 font-medium">Shelter</th>
              <th className="py-2 text-right font-medium">Quantity</th>
              <th className="py-2 font-medium">From</th>
              <th className="py-2"><span className="sr-only">Approve</span></th>
            </tr>
          </thead>
          <tbody>
            {plan.lines.map((l) => (
              <tr key={`${l.request_id}-${l.lot_id}`} className="border-t border-slate-100">
                <td className="py-2"><PriorityBadge priority={l.priority} /></td>
                <td className="py-2">{l.shelter_name}</td>
                <td className="py-2 text-right font-medium tabular-nums">{l.quantity} <span className="font-normal capitalize text-slate-500">{l.item_type}</span></td>
                <td className="py-2">
                  {catalog.collection_points[l.collection_point]}{" "}
                  <span className="font-mono text-xs text-slate-400">{l.lot_id}</span>
                  {l.from_preferred_point === false && (
                    <span className="ml-2 rounded bg-amber-50 px-1.5 py-0.5 text-xs text-amber-800">not the preferred point</span>
                  )}
                </td>
                <td className="py-2 text-right">
                  <Button variant="secondary" disabled={busy || !isOrganizer} onClick={() => void approveOne(l)}>
                    Approve
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {plan && plan.shortages.length > 0 && (
        <div className="mt-4 rounded-md border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900">
          <p className="font-medium">Not enough stock for {plan.unmet_units} unit{plan.unmet_units === 1 ? "" : "s"}:</p>
          <ul className="mt-1 list-disc pl-5">
            {plan.shortages.map((s) => (
              <li key={s.request_id}>
                {s.shelter_name} still needs <strong>{s.unmet_qty}</strong> {s.item_type}{s.unmet_qty === 1 ? "" : "s"} ({s.priority})
              </li>
            ))}
          </ul>
        </div>
      )}

      <ErrorAlert error={error} />
      {error && REPLAN_CODES.has(error.code) && (
        <p className="mt-2 text-sm text-slate-600">The plan above has been refreshed from the latest records.</p>
      )}
      {message && <SuccessAlert>{message}</SuccessAlert>}
      {!isOrganizer && <p className="mt-3 text-sm text-slate-500">Switch to Organizer to approve allocations.</p>}
    </Card>
  );
}

function ItemSummaries({ plan }: { plan: PlanView }) {
  const items = Object.entries(plan.by_item).filter(([, s]) => s.needed > 0 || s.available > 0);
  if (!items.length) return null;
  return (
    <div className="grid grid-cols-3 gap-4">
      {items.map(([item, s]) => (
        <div key={item} className={`rounded-lg border p-4 ${s.unmet > 0 ? "border-rose-200" : "border-slate-200"}`}>
          <p className="text-sm font-medium text-slate-600">{capitalize(item)}s</p>
          <p className="mt-1 text-sm tabular-nums">
            <strong className="text-lg">{s.available}</strong> available · <strong className="text-lg">{s.needed}</strong> still needed
          </p>
          <p className={`mt-1 text-sm font-medium ${s.unmet > 0 ? "text-rose-700" : "text-emerald-700"}`}>
            {s.unmet > 0 ? `${s.unmet} short after this plan` : s.needed > 0 ? "Fully coverable" : "No open demand"}
          </p>
        </div>
      ))}
    </div>
  );
}
