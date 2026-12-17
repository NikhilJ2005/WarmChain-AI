"use client";

import { useCallback, useMemo, useState } from "react";
import { IntegrityBadge } from "@/components/IntegrityBadge";
import { TaskStatusBadge } from "@/components/TaskStatusBadge";
import { Button, Card, ErrorAlert, Select, SuccessAlert } from "@/components/ui";
import {
  listRequests,
  listTasks,
  rawClaim,
  taskAction,
  type Catalog,
  type ShelterRequest,
  type Task,
  type TaskAction,
  type TaskActionBody,
} from "@/lib/api";
import { usePersona } from "@/lib/persona";
import { useApiData } from "@/lib/useApiData";
import { useCatalog } from "@/lib/useCatalog";
import { useOperation } from "@/lib/useOperation";

type Filter = "open" | "mine" | "active" | "all";
type Notice = { kind: "success" | "error"; text: string; code?: string };
const FILTERS: [Filter, string][] = [
  ["open", "Open"],
  ["mine", "My tasks"],
  ["active", "In progress"],
  ["all", "All"],
];

export default function TasksPage() {
  const { data: catalog, error: catalogError } = useCatalog();
  const { actor, isOrganizer } = usePersona();
  const myId = actor.split(":")[1];
  const [filter, setFilter] = useState<Filter>("open");
  const [busy, setBusy] = useState(false);
  // Page-level so it survives the task leaving the current filter after a refresh.
  const [notice, setNotice] = useState<Notice | null>(null);
  const tasks = useApiData(listTasks, { pollMs: 5_000, paused: busy });
  const requests = useApiData(listRequests, { pollMs: 10_000, paused: busy });

  const shown = useMemo(() => {
    const all = tasks.data?.tasks ?? [];
    const rank: Record<string, number> = { CLAIMED: 0, COLLECTED: 1, OPEN: 2, DELIVERED: 3, CANCELLED: 4 };
    const filtered = all.filter((t) =>
      filter === "open" ? t.status === "OPEN"
        : filter === "mine" ? t.volunteer_id === myId && ["CLAIMED", "COLLECTED", "DELIVERED"].includes(t.status)
          : filter === "active" ? ["CLAIMED", "COLLECTED"].includes(t.status)
            : true,
    );
    return filtered.sort((a, b) => rank[a.status] - rank[b.status] || a.created_at.localeCompare(b.created_at));
  }, [tasks.data, filter, myId]);

  const counts = useMemo(() => {
    const all = tasks.data?.tasks ?? [];
    return {
      open: all.filter((t) => t.status === "OPEN").length,
      mine: all.filter((t) => t.volunteer_id === myId && ["CLAIMED", "COLLECTED", "DELIVERED"].includes(t.status)).length,
      active: all.filter((t) => ["CLAIMED", "COLLECTED"].includes(t.status)).length,
      all: all.length,
    };
  }, [tasks.data, myId]);

  const refresh = () => {
    void tasks.reload();
    void requests.reload();
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Volunteer tasks</h1>
          <p className="mt-1 text-slate-600">
            {isOrganizer
              ? "You are the organizer: cancel tasks before pickup, or redirect in-flight goods if a shelter's need changes."
              : "Claim an open pickup, collect it, deliver it. If someone else claims it first, you'll see it immediately."}
          </p>
        </div>
        <IntegrityBadge />
      </div>
      <ErrorAlert error={catalogError ?? tasks.error} />
      {catalog && (
        <Card
          title="Pickups"
          actions={
            <div role="tablist" aria-label="Filter tasks" className="flex gap-1 rounded-lg bg-slate-100 p-1 text-sm">
              {FILTERS.map(([key, label]) => (
                <button
                  key={key}
                  role="tab"
                  aria-selected={filter === key}
                  onClick={() => setFilter(key)}
                  className={`rounded-md px-3 py-1 ${filter === key ? "bg-white font-medium shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
                >
                  {label} <span className="tabular-nums text-slate-400">{counts[key]}</span>
                </button>
              ))}
            </div>
          }
        >
          <div aria-live="polite">
            {notice?.kind === "error" && (
              <div role="alert" className="mb-4 rounded-md border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900">
                <p className="font-medium">{notice.text} <span className="font-mono text-xs text-rose-700">({notice.code})</span></p>
              </div>
            )}
            {notice?.kind === "success" && <div className="mb-4"><SuccessAlert>{notice.text}</SuccessAlert></div>}
          </div>
          {tasks.loading && !tasks.data && <p className="text-sm text-slate-500">Loading tasks…</p>}
          {tasks.data && shown.length === 0 && (
            <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">
              {filter === "open"
                ? "No open pickups right now. The organizer opens one by approving a plan line."
                : "Nothing here yet."}
            </p>
          )}
          <ul className="space-y-3">
            {shown.map((t) => (
              <TaskRow key={t.task_id} task={t} catalog={catalog} myId={myId}
                requests={requests.data?.requests ?? []} onChanged={refresh} setBusy={setBusy} setNotice={setNotice} />
            ))}
          </ul>
          <p className="mt-3 text-xs text-slate-400">Updates every 5 seconds.</p>
        </Card>
      )}
      {catalog && <RaceTest tasks={tasks.data?.tasks ?? []} onDone={refresh} />}
    </div>
  );
}

function TaskRow({ task, catalog, myId, requests, onChanged, setBusy, setNotice }: {
  task: Task; catalog: Catalog; myId: string; requests: ShelterRequest[]; onChanged: () => void;
  setBusy: (b: boolean) => void; setNotice: (n: Notice | null) => void;
}) {
  const { actor, isOrganizer } = usePersona();
  const [redirecting, setRedirecting] = useState(false);
  const [target, setTarget] = useState("");
  const send = useCallback(
    (input: { action: TaskAction; body: TaskActionBody }, key: string) =>
      taskAction(task.task_id, input.action, input.body, { actor, idempotencyKey: key }),
    [actor, task.task_id],
  );
  const op = useOperation(send);
  const mine = task.volunteer_id === myId;

  const run = async (action: TaskAction, extra: Partial<TaskActionBody> = {}, done?: string) => {
    setNotice(null);
    setBusy(true);
    const result = await op.run({ action, body: { expected_version: task.version, ...extra } });
    setBusy(false);
    const err = op.getLastError();
    if (result && done) setNotice({ kind: "success", text: `${task.task_id}: ${done}` });
    if (err) setNotice({ kind: "error", text: `${task.task_id}: ${err.message}`, code: err.code });
    onChanged();
  };

  const targets = requests.filter(
    (r) => r.item_type === task.item_type && r.request_id !== task.request_id && r.remaining_need >= task.quantity,
  );

  return (
    <li className={`rounded-lg border p-4 ${mine && !isOrganizer ? "border-brand-600/40 bg-brand-50/40" : "border-slate-200"}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <TaskStatusBadge status={task.status} />
            <span className="font-medium">
              {task.quantity} <span className="capitalize">{task.item_type}</span>{task.quantity === 1 ? "" : "s"}
            </span>
            <span className="font-mono text-xs text-slate-400">{task.task_id}</span>
          </div>
          <p className="text-sm text-slate-600">
            Pick up at <strong>{catalog.collection_points[task.collection_point]}</strong> → deliver to{" "}
            <strong>{task.shelter_name}</strong>
            {task.volunteer_id && <> · {mine ? "claimed by you" : `claimed by ${task.volunteer_id}`}</>}
          </p>
        </div>
        <div className="flex gap-2">
          {!isOrganizer && task.status === "OPEN" && (
            <Button disabled={op.pending} onClick={() => void run("claim", {}, "Claimed. It's yours: go collect it.")}>Claim</Button>
          )}
          {!isOrganizer && mine && task.status === "CLAIMED" && (
            <>
              <Button variant="secondary" disabled={op.pending} onClick={() => void run("release", {}, "Released for another volunteer.")}>Release</Button>
              <Button disabled={op.pending} onClick={() => void run("collect", {}, "Marked as collected.")}>Mark collected</Button>
            </>
          )}
          {!isOrganizer && mine && task.status === "COLLECTED" && (
            <Button disabled={op.pending} onClick={() => void run("deliver", {}, "Delivered. Thank you!")}>Mark delivered</Button>
          )}
          {isOrganizer && ["OPEN", "CLAIMED"].includes(task.status) && (
            <Button variant="secondary" disabled={op.pending}
              onClick={() => void run("cancel", { reason: "cancelled by organizer" }, "Cancelled; the units are back in stock.")}>
              Cancel task
            </Button>
          )}
          {isOrganizer && ["CLAIMED", "COLLECTED"].includes(task.status) && (
            <Button variant="secondary" disabled={op.pending} onClick={() => setRedirecting((r) => !r)}>Redirect…</Button>
          )}
        </div>
      </div>
      {redirecting && isOrganizer && (
        <div className="mt-3 flex items-end gap-3 rounded-md bg-slate-50 p-3">
          {targets.length === 0 ? (
            <p className="text-sm text-slate-600">No other shelter still needs {task.quantity} {task.item_type}s.</p>
          ) : (
            <>
              <div className="w-96">
                <Select label="Send these goods to" value={target} onChange={(e) => setTarget(e.target.value)}
                  options={[["", "Choose a shelter…"], ...targets.map((r) => [r.request_id, `${r.shelter_name} (still needs ${r.remaining_need})`] as [string, string])]} />
              </div>
              <Button disabled={!target || op.pending} onClick={() => {
                const r = targets.find((x) => x.request_id === target)!;
                void run("redirect", { new_request_id: r.request_id, expected_new_request_version: r.version },
                  `Redirected to ${r.shelter_name}. The volunteer delivers there instead.`);
                setRedirecting(false);
              }}>Redirect</Button>
            </>
          )}
        </div>
      )}
    </li>
  );
}

type RaceResult = { actor: string; status: number; code: string; ms: number };

function RaceTest({ tasks, onDone }: { tasks: Task[]; onDone: () => void }) {
  const open = tasks.filter((t) => t.status === "OPEN");
  const [taskId, setTaskId] = useState("");
  const [n, setN] = useState("5");
  const [results, setResults] = useState<RaceResult[] | null>(null);
  const [raced, setRaced] = useState<{ taskId: string; version: number } | null>(null);
  const [releaseError, setReleaseError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const selected = open.find((t) => t.task_id === taskId) ?? open[0];

  const race = async () => {
    if (!selected) return;
    setRunning(true);
    setResults(null);
    setReleaseError(null);
    setRaced({ taskId: selected.task_id, version: selected.version });
    const actors = Array.from({ length: Number(n) }, (_, i) => `volunteer:race-${i + 1}`);
    // Fire all claims at once; the server decides with one conditional write.
    const out = await Promise.all(actors.map((a) => rawClaim(selected.task_id, selected.version, a)));
    setResults(out);
    setRunning(false);
    onDone();
  };

  const winners = results?.filter((r) => r.status === 200) ?? [];
  const winner = winners[0];

  /** Undo the race: the winner releases the exact task it won (claim bumped its version by one). */
  const releaseWinner = async () => {
    if (!winner || !raced) return;
    try {
      await taskAction(raced.taskId, "release", { expected_version: raced.version + 1 },
        { actor: winner.actor, idempotencyKey: crypto.randomUUID() });
      setResults(null);
      setRaced(null);
    } catch (e) {
      setReleaseError(e instanceof Error ? e.message : "Release failed.");
    }
    onDone();
  };

  return (
    <Card title="Race test: many volunteers, one bundle">
      <p className="mb-4 text-sm text-slate-600">
        Sends claims from several volunteers <strong>at the same instant</strong> for one open task. DynamoDB&apos;s
        conditional write lets exactly one win; the rest are told it is already taken.
      </p>
      {open.length === 0 ? (
        <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">Needs an open task: approve a plan line first.</p>
      ) : (
        <div className="flex items-end gap-3">
          <div className="w-96">
            <Select label="Task" value={selected?.task_id ?? ""} onChange={(e) => setTaskId(e.target.value)}
              options={open.map((t) => [t.task_id, `${t.task_id} · ${t.quantity} ${t.item_type} → ${t.shelter_name}`] as [string, string])} />
          </div>
          <div className="w-40">
            <Select label="Volunteers racing" value={n} onChange={(e) => setN(e.target.value)}
              options={["2", "5", "10"].map((x) => [x, `${x} at once`] as [string, string])} />
          </div>
          <Button disabled={running} onClick={() => void race()}>{running ? "Racing…" : "Start race"}</Button>
        </div>
      )}
      {results && (
        <div className="mt-4">
          <p className={`text-sm font-semibold ${winners.length === 1 ? "text-emerald-700" : "text-rose-700"}`}>
            {winners.length === 1
              ? `✓ Exactly one winner (${winner.actor.split(":")[1]}) for ${raced?.taskId}; ${results.length - 1} rejected with 409.`
              : `✗ ${winners.length} winners. This should never happen.`}
          </p>
          <table className="mt-2 w-full max-w-xl text-left text-sm [&_td]:px-2 [&_th]:px-2">
            <thead className="text-xs uppercase text-slate-500">
              <tr><th className="py-1">Volunteer</th><th className="py-1">HTTP</th><th className="py-1">Result</th><th className="py-1 text-right">Time</th></tr>
            </thead>
            <tbody>
              {results.map((r) => (
                <tr key={r.actor} className="border-t border-slate-100">
                  <td className="py-1">{r.actor.split(":")[1]}</td>
                  <td className={`py-1 font-mono ${r.status === 200 ? "text-emerald-700" : "text-rose-700"}`}>{r.status}</td>
                  <td className="py-1 font-mono text-xs">{r.code}</td>
                  <td className="py-1 text-right tabular-nums">{r.ms} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
          {winner && (
            <Button variant="secondary" className="mt-3" onClick={() => void releaseWinner()}>
              Release the winner&apos;s claim (reopen the task)
            </Button>
          )}
          {releaseError && <p role="alert" className="mt-2 text-sm text-rose-700">{releaseError}</p>}
        </div>
      )}
    </Card>
  );
}
