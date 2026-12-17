"use client";

import { useCallback, useState } from "react";
import {
  Button,
  Card,
  ErrorAlert,
  Num,
  PriorityBadge,
  Select,
  SuccessAlert,
  TextInput,
  capitalize,
  quantityError,
} from "@/components/ui";
import { Planner } from "@/components/Planner";
import { TasksTable } from "@/components/TasksTable";
import {
  createRequest,
  getPlan,
  listRequests,
  listTasks,
  updateRequest,
  type Catalog,
  type RequestCreateInput,
  type RequestUpdateInput,
  type ShelterRequest,
} from "@/lib/api";
import { usePersona } from "@/lib/persona";
import { useApiData } from "@/lib/useApiData";
import { useCatalog } from "@/lib/useCatalog";
import { useOperation } from "@/lib/useOperation";

export default function RequestsPage() {
  const { data: catalog, error: catalogError } = useCatalog();
  const [editing, setEditing] = useState<string | null>(null);
  const [approving, setApproving] = useState(false);
  const paused = editing !== null || approving;
  const list = useApiData(listRequests, { pollMs: 5_000, paused });
  const plan = useApiData(getPlan, { pollMs: 5_000, paused });
  const tasks = useApiData(listTasks, { pollMs: 5_000, paused });
  const reloadAll = () => {
    void list.reload();
    void plan.reload();
    void tasks.reload();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Requests &amp; planner</h1>
        <p className="mt-1 text-slate-600">
          What each shelter has asked for. The list is in the order stock will be allocated: priority, then oldest first.
        </p>
      </div>
      <ErrorAlert error={catalogError} />
      {catalog && <CreateRequestForm catalog={catalog} onCreated={reloadAll} />}
      {catalog && (
        <Card
          title="Outstanding demand"
          actions={<Button variant="secondary" onClick={() => void list.reload()}>Refresh</Button>}
        >
          <ErrorAlert error={list.error} />
          {list.loading && !list.data && <p className="text-sm text-slate-500">Loading requests…</p>}
          {list.data && list.data.requests.length === 0 && (
            <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">
              No requests yet. Add what a shelter needs above.
            </p>
          )}
          {list.data && list.data.requests.length > 0 && (
            <RequestsTable
              catalog={catalog}
              requests={list.data.requests}
              editing={editing}
              setEditing={setEditing}
              onChanged={reloadAll}
            />
          )}
          <p className="mt-3 text-xs text-slate-400">Updates every 5 seconds (paused while you edit).</p>
        </Card>
      )}
      {catalog && (
        <Planner
          catalog={catalog}
          plan={plan.data}
          planError={plan.error}
          reloadPlan={plan.reload}
          onApproved={() => {
            void list.reload();
            void tasks.reload();
          }}
          setBusy={setApproving}
        />
      )}
      {catalog && (
        <Card title="Delivery tasks" actions={<Button variant="secondary" onClick={() => void tasks.reload()}>Refresh</Button>}>
          <ErrorAlert error={tasks.error} />
          {tasks.data && <TasksTable tasks={tasks.data.tasks} catalog={catalog} />}
        </Card>
      )}
    </div>
  );
}

function CreateRequestForm({ catalog, onCreated }: { catalog: Catalog; onCreated: () => void }) {
  const { actor, isOrganizer } = usePersona();
  const [form, setForm] = useState({
    shelter_id: Object.keys(catalog.shelters)[0],
    item_type: catalog.item_types[0],
    requested_qty: "",
    priority: "normal",
    preferred_point: "",
  });
  const [touched, setTouched] = useState(false);
  const [created, setCreated] = useState<ShelterRequest | null>(null);

  const send = useCallback(
    (input: RequestCreateInput, key: string) => createRequest(input, { actor, idempotencyKey: key }),
    [actor],
  );
  const op = useOperation(send);
  const qtyError = quantityError(form.requested_qty, catalog.max_quantity);

  const submit = async () => {
    setTouched(true);
    if (qtyError) return;
    const input: RequestCreateInput = {
      shelter_id: form.shelter_id,
      item_type: form.item_type,
      requested_qty: Number(form.requested_qty),
      priority: form.priority,
      ...(form.preferred_point ? { preferred_point: form.preferred_point } : {}),
    };
    const result = await op.run(input);
    if (result) {
      setCreated(result);
      setForm((f) => ({ ...f, requested_qty: "" }));
      setTouched(false);
      onCreated();
    }
  };

  return (
    <Card title="Add a shelter request">
      {!isOrganizer && (
        <p className="mb-4 rounded-md bg-slate-100 p-3 text-sm text-slate-700">
          Switch to <strong>Organizer</strong> to add or edit requests.
        </p>
      )}
      <form
        className="grid grid-cols-12 items-start gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="col-span-3">
          <Select label="Shelter" value={form.shelter_id} options={Object.entries(catalog.shelters)}
            onChange={(e) => setForm({ ...form, shelter_id: e.target.value })} />
        </div>
        <div className="col-span-2">
          <Select label="Item" value={form.item_type}
            options={catalog.item_types.map((t) => [t, capitalize(t)] as [string, string])}
            onChange={(e) => setForm({ ...form, item_type: e.target.value })} />
        </div>
        <div className="col-span-2">
          <TextInput label="Quantity needed" inputMode="numeric" placeholder="e.g. 60" value={form.requested_qty}
            aria-invalid={touched && qtyError !== null}
            onChange={(e) => setForm({ ...form, requested_qty: e.target.value })} />
          {touched && qtyError && <p className="mt-1 text-xs text-rose-700">{qtyError}</p>}
        </div>
        <div className="col-span-2">
          <Select label="Priority" value={form.priority}
            options={catalog.priorities.map((p) => [p, capitalize(p)] as [string, string])}
            onChange={(e) => setForm({ ...form, priority: e.target.value })} />
        </div>
        <div className="col-span-2">
          <Select label="Preferred point" value={form.preferred_point}
            options={[["", "Any"], ...Object.entries(catalog.collection_points)]}
            onChange={(e) => setForm({ ...form, preferred_point: e.target.value })} />
        </div>
        <div className="col-span-1 pt-5">
          <Button type="submit" disabled={op.pending || !isOrganizer}>{op.pending ? "Saving…" : "Add"}</Button>
        </div>
      </form>
      <ErrorAlert error={op.error} onRetry={submit} />
      {created && !op.error && (
        <SuccessAlert>
          Added: {created.shelter_name} needs {created.requested_qty} {created.item_type}s ({created.priority}).
        </SuccessAlert>
      )}
    </Card>
  );
}

function RequestsTable({
  catalog,
  requests,
  editing,
  setEditing,
  onChanged,
}: {
  catalog: Catalog;
  requests: ShelterRequest[];
  editing: string | null;
  setEditing: (id: string | null) => void;
  onChanged: () => void;
}) {
  const totals = requests.reduce(
    (t, r) => ({ requested: t.requested + r.requested_qty, remaining: t.remaining + r.remaining_need }),
    { requested: 0, remaining: 0 },
  );
  return (
    <table className="w-full text-left text-sm [&_td]:px-2 [&_th]:px-2">
      <thead className="text-xs uppercase text-slate-500">
        <tr>
          <th className="py-2 font-medium">#</th>
          <th className="py-2 font-medium">Shelter</th>
          <th className="py-2 font-medium">Item</th>
          <th className="py-2 font-medium">Priority</th>
          <th className="py-2 text-right font-medium">Requested</th>
          <th className="py-2 text-right font-medium">Reserved</th>
          <th className="py-2 text-right font-medium">Delivered</th>
          <th className="py-2 text-right font-medium">Still needed</th>
          <th className="py-2 pl-4 font-medium">Preferred</th>
          <th className="py-2 font-medium"><span className="sr-only">Actions</span></th>
        </tr>
      </thead>
      <tbody>
        {requests.map((r, i) =>
          editing === r.request_id ? (
            <EditRow key={r.request_id} catalog={catalog} request={r} onDone={(changed) => {
              setEditing(null);
              if (changed) onChanged();
            }} />
          ) : (
            <tr key={r.request_id} className="border-t border-slate-100">
              <td className="py-2 text-slate-400 tabular-nums">{i + 1}</td>
              <td className="py-2">{r.shelter_name}</td>
              <td className="py-2 capitalize">{r.item_type}</td>
              <td className="py-2"><PriorityBadge priority={r.priority} /></td>
              <td className="py-2 text-right"><Num value={r.requested_qty} /></td>
              <td className="py-2 text-right"><Num value={r.reserved_qty} muted /></td>
              <td className="py-2 text-right"><Num value={r.delivered_qty} muted /></td>
              <td className={`py-2 text-right font-medium ${r.remaining_need > 0 ? "text-rose-700" : "text-emerald-700"}`}>
                {r.remaining_need > 0 ? <Num value={r.remaining_need} /> : "Covered"}
              </td>
              <td className="py-2 pl-4 text-slate-500">
                {r.preferred_point ? catalog.collection_points[r.preferred_point] : "Any"}
              </td>
              <td className="py-2 text-right">
                <Button variant="ghost" disabled={editing !== null} onClick={() => setEditing(r.request_id)}>Edit</Button>
              </td>
            </tr>
          ),
        )}
      </tbody>
      <tfoot>
        <tr className="border-t-2 border-slate-200 font-medium">
          <td colSpan={4} className="py-2">Total</td>
          <td className="py-2 text-right tabular-nums">{totals.requested}</td>
          <td colSpan={2} />
          <td className="py-2 text-right tabular-nums">{totals.remaining}</td>
          <td colSpan={2} />
        </tr>
      </tfoot>
    </table>
  );
}

function EditRow({ catalog, request, onDone }: { catalog: Catalog; request: ShelterRequest; onDone: (changed: boolean) => void }) {
  const { actor, isOrganizer } = usePersona();
  const [qty, setQty] = useState(String(request.requested_qty));
  const [priority, setPriority] = useState<string>(request.priority);
  const send = useCallback(
    (input: RequestUpdateInput, key: string) => updateRequest(request.request_id, input, { actor, idempotencyKey: key }),
    [actor, request.request_id],
  );
  const op = useOperation(send);
  const qtyError = quantityError(qty, catalog.max_quantity);
  const committed = request.reserved_qty + request.delivered_qty;

  const save = async () => {
    if (qtyError) return;
    const input: RequestUpdateInput = { expected_version: request.version };
    if (Number(qty) !== request.requested_qty) input.requested_qty = Number(qty);
    if (priority !== request.priority) input.priority = priority;
    if (input.requested_qty === undefined && input.priority === undefined) return onDone(false);
    const result = await op.run(input);
    if (result) onDone(true);
  };

  return (
    <tr className="border-t border-slate-100 bg-brand-50/40 align-top">
      <td colSpan={3} className="py-2 pr-3">
        <p className="font-medium">{request.shelter_name} · <span className="capitalize">{request.item_type}</span></p>
        <p className="text-xs text-slate-500">
          Version {request.version}. Minimum allowed: {committed} ({request.reserved_qty} reserved + {request.delivered_qty} delivered).
        </p>
        <ErrorAlert error={op.error} onRetry={save} />
        {op.error?.code === "STALE_VERSION" && (
          <Button variant="secondary" className="mt-2" onClick={() => onDone(true)}>Load latest and edit again</Button>
        )}
      </td>
      <td className="py-2">
        <Select label="Priority" value={priority}
          options={catalog.priorities.map((p) => [p, capitalize(p)] as [string, string])}
          onChange={(e) => setPriority(e.target.value)} />
      </td>
      <td className="py-2">
        <TextInput label="Requested" inputMode="numeric" value={qty} aria-invalid={qtyError !== null}
          onChange={(e) => setQty(e.target.value)} />
        {qtyError && <p className="mt-1 text-xs text-rose-700">{qtyError}</p>}
      </td>
      <td colSpan={5} className="py-2 pt-6 text-right">
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => onDone(false)}>Cancel</Button>
          <Button disabled={op.pending || !isOrganizer || qtyError !== null} onClick={() => void save()}>
            {op.pending ? "Saving…" : "Save"}
          </Button>
        </div>
      </td>
    </tr>
  );
}
