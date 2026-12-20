"use client";

import { useCallback, useEffect, useState } from "react";
import { Button, Card, ErrorAlert, Num, Select, SuccessAlert, TextInput, capitalize, quantityError } from "@/components/ui";
import { ApiError, confirmDonation, getInventory, parseDonation, type Catalog, type DonationConfirmed, type DonationDraft, type DonationRowInput } from "@/lib/api";
import { usePersona } from "@/lib/persona";
import { useApiData } from "@/lib/useApiData";
import { useCatalog } from "@/lib/useCatalog";
import { useOperation } from "@/lib/useOperation";

type DraftRow = { id: number; collection_point: string; item_type: string; quantity: string; source_ref: string; review?: boolean };

let nextId = 1;
const blankRow = (catalog: Catalog, prev?: DraftRow): DraftRow => ({
  id: nextId++,
  collection_point: prev?.collection_point ?? Object.keys(catalog.collection_points)[0],
  item_type: catalog.item_types[0],
  quantity: "",
  source_ref: "",
});

export default function DonationsPage() {
  const { data: catalog, error: catalogError } = useCatalog();
  // One stable blank row, created once the catalog is known. (Recreating it per render
  // gave it a new id each time, so the first edit to a fresh form was silently lost.)
  const [rows, setRows] = useState<DraftRow[] | null>(null);
  useEffect(() => {
    if (catalog && rows === null) setRows([blankRow(catalog)]);
  }, [catalog, rows]);
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Donations</h1>
        <p className="mt-1 text-slate-600">
          Record what arrived at each collection point. Each confirmed row becomes one inventory lot.
        </p>
      </div>
      <ErrorAlert error={catalogError} />
      {catalog && <AiIntake catalog={catalog} onDraft={setRows} />}
      {catalog && rows && (
        <DonationForm catalog={catalog} rows={rows} setRows={(fn) => setRows((prev) => fn(prev ?? rows))} />
      )}
      {catalog && <InventoryCard catalog={catalog} />}
    </div>
  );
}

function DonationForm({ catalog, rows, setRows }: {
  catalog: Catalog; rows: DraftRow[]; setRows: (fn: (rs: DraftRow[]) => DraftRow[]) => void;
}) {
  const { actor, isOrganizer } = usePersona();
  const [touched, setTouched] = useState(false);
  const [confirmed, setConfirmed] = useState<DonationConfirmed | null>(null);

  const send = useCallback(
    (input: DonationRowInput[], key: string) => confirmDonation(input, { actor, idempotencyKey: key }),
    [actor],
  );
  const op = useOperation(send);

  const errors = rows.map((r) => quantityError(r.quantity, catalog.max_quantity) ?? (r.collection_point ? null : "Choose a collection point"));
  const valid = errors.every((e) => e === null);
  const totalUnits = valid ? rows.reduce((sum, r) => sum + Number(r.quantity), 0) : null;

  const update = (id: number, patch: Partial<DraftRow>) => setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  const submit = async () => {
    setTouched(true);
    if (!valid) return;
    const input = rows.map((r) => ({
      collection_point: r.collection_point,
      item_type: r.item_type,
      quantity: Number(r.quantity),
      ...(r.source_ref.trim() ? { source_ref: r.source_ref.trim() } : {}),
    }));
    const result = await op.run(input);
    if (result) {
      setConfirmed(result);
      setRows(() => [blankRow(catalog, rows[0])]);
      setTouched(false);
      window.dispatchEvent(new Event("warmchain:inventory-changed"));
    }
  };

  const pointOptions = Object.entries(catalog.collection_points);
  const itemOptions = catalog.item_types.map((t) => [t, capitalize(t)] as [string, string]);

  return (
    <Card title="Record a donation">
      {!isOrganizer && (
        <p className="mb-4 rounded-md bg-slate-100 p-3 text-sm text-slate-700">
          Switch to <strong>Organizer</strong> (top right) to record donations. Volunteers can view stock only.
        </p>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="space-y-3">
          {rows.map((row, i) => (
            <fieldset key={row.id} className="grid grid-cols-12 items-start gap-3">
              <legend className="sr-only">Row {i + 1}</legend>
              <div className="col-span-3">
                <Select label="Collection point" value={row.collection_point}
                  options={row.collection_point ? pointOptions : [["", "Choose…"], ...pointOptions]}
                  aria-invalid={touched && !row.collection_point}
                  onChange={(e) => update(row.id, { collection_point: e.target.value, review: false })} />
                {row.review && <p className="mt-1 text-xs text-amber-700">AI could not tell the point: choose it</p>}
              </div>
              <div className="col-span-2">
                <Select label="Item" value={row.item_type} options={itemOptions}
                  onChange={(e) => update(row.id, { item_type: e.target.value })} />
              </div>
              <div className="col-span-2">
                <TextInput label="Quantity" inputMode="numeric" placeholder="e.g. 35" value={row.quantity}
                  aria-invalid={touched && errors[i] !== null}
                  onChange={(e) => update(row.id, { quantity: e.target.value })} />
                {touched && errors[i] && <p className="mt-1 text-xs text-rose-700">{errors[i]}</p>}
              </div>
              <div className="col-span-4">
                <TextInput label="Source note (optional, no personal details)" maxLength={80} value={row.source_ref}
                  onChange={(e) => update(row.id, { source_ref: e.target.value })} />
              </div>
              <div className="col-span-1 pt-5">
                <Button variant="ghost" aria-label={`Remove row ${i + 1}`} disabled={rows.length === 1}
                  onClick={() => setRows((rs) => rs.filter((r) => r.id !== row.id))}>
                  ✕
                </Button>
              </div>
            </fieldset>
          ))}
        </div>
        <div className="mt-4 flex items-center gap-3">
          <Button variant="secondary" disabled={rows.length >= catalog.max_donation_rows}
            onClick={() => setRows((rs) => [...rs, blankRow(catalog, rs[rs.length - 1])])}>
            + Add row
          </Button>
          <Button type="submit" disabled={op.pending || !isOrganizer}>
            {op.pending ? "Saving…" : `Confirm ${rows.length} row${rows.length > 1 ? "s" : ""}${totalUnits ? ` · ${totalUnits} units` : ""}`}
          </Button>
          <span className="text-xs text-slate-500">All rows are saved together, or none are.</span>
        </div>
      </form>
      <ErrorAlert error={op.error} onRetry={submit} />
      {confirmed && !op.error && (
        <SuccessAlert>
          Saved {confirmed.lots.length} lot{confirmed.lots.length > 1 ? "s" : ""}:{" "}
          {confirmed.lots.map((l) => `${l.accepted_qty} ${l.item_type} at ${catalog.collection_points[l.collection_point]}`).join(", ")}.
        </SuccessAlert>
      )}
    </Card>
  );
}

function InventoryCard({ catalog }: { catalog: Catalog }) {
  const { data, error, loading, reload } = useApiData(getInventory, { pollMs: 10_000 });

  // Refresh immediately after a confirmation on this page.
  useEffect(() => {
    const onChange = () => void reload();
    window.addEventListener("warmchain:inventory-changed", onChange);
    return () => window.removeEventListener("warmchain:inventory-changed", onChange);
  }, [reload]);

  return (
    <Card title="Current stock" actions={<Button variant="secondary" onClick={() => void reload()}>Refresh</Button>}>
      <ErrorAlert error={error} />
      {loading && !data && <p className="text-sm text-slate-500">Loading stock…</p>}
      {data && data.lots.length === 0 && (
        <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">
          No stock yet. Record the first donation above; it will appear here.
        </p>
      )}
      {data && data.lots.length > 0 && (
        <div className="space-y-6">
          <div className="grid grid-cols-3 gap-4">
            {catalog.item_types.map((t) => {
              const tot = data.totals_by_item[t];
              return (
                <div key={t} className="rounded-lg border border-slate-200 p-4">
                  <p className="text-sm font-medium text-slate-600">{capitalize(t)}s available</p>
                  <p className="mt-1 text-3xl font-semibold tabular-nums">{tot?.available_qty ?? 0}</p>
                  <p className="mt-1 text-xs text-slate-500">
                    {tot?.reserved_qty ?? 0} reserved · {tot?.delivered_qty ?? 0} delivered · {tot?.accepted_qty ?? 0} received
                  </p>
                </div>
              );
            })}
          </div>
          <table className="w-full text-left text-sm [&_td]:px-2 [&_th]:px-2">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="py-2 font-medium">Lot</th>
                <th className="py-2 font-medium">Point</th>
                <th className="py-2 font-medium">Item</th>
                <th className="py-2 text-right font-medium">Received</th>
                <th className="py-2 text-right font-medium">Available</th>
                <th className="py-2 text-right font-medium">Reserved</th>
                <th className="py-2 text-right font-medium">Delivered</th>
                <th className="py-2 pl-4 font-medium">Source</th>
              </tr>
            </thead>
            <tbody>
              {data.lots.map((lot) => (
                <tr key={lot.lot_id} className="border-t border-slate-100">
                  <td className="py-2 font-mono text-xs">{lot.lot_id}</td>
                  <td className="py-2">{catalog.collection_points[lot.collection_point] ?? lot.collection_point}</td>
                  <td className="py-2 capitalize">{lot.item_type}</td>
                  <td className="py-2 text-right"><Num value={lot.accepted_qty} /></td>
                  <td className="py-2 text-right font-medium"><Num value={lot.available_qty} /></td>
                  <td className="py-2 text-right"><Num value={lot.reserved_qty} muted /></td>
                  <td className="py-2 text-right"><Num value={lot.delivered_qty} muted /></td>
                  <td className="py-2 pl-4 text-slate-500">{lot.source_ref || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

/** Paste a messy message; Claude on Bedrock drafts rows; the organizer reviews them in the form below. */
function AiIntake({ catalog, onDraft }: { catalog: Catalog; onDraft: (rows: DraftRow[]) => void }) {
  const { actor, isOrganizer } = usePersona();
  const [text, setText] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [draft, setDraft] = useState<DonationDraft | null>(null);

  const read = async () => {
    setPending(true);
    setError(null);
    setDraft(null);
    try {
      const d = await parseDonation(text, actor);
      setDraft(d);
      if (d.rows.length) {
        onDraft(d.rows.map((r) => ({
          ...blankRow(catalog),
          item_type: r.item_type,
          quantity: String(r.quantity),
          collection_point: r.collection_point ?? "",
          source_ref: "from message",
          review: r.needs_review,
        })));
      }
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "UNEXPECTED", "AI parsing failed."));
    } finally {
      setPending(false);
    }
  };

  return (
    <Card title="Paste a donation message (AI draft)">
      <p className="mb-3 text-sm text-slate-600">
        AI (Amazon Bedrock first, with a fallback provider) turns a message into draft rows below.{" "}
        <strong>Nothing is saved</strong> until you review the rows and press Confirm; the AI can never change stock by itself.
      </p>
      <textarea
        aria-label="Donation message"
        rows={3}
        maxLength={1000}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="e.g. Central received 35 blankets, 12 jackets and 18 sweaters. Someone may bring more tomorrow."
        className="w-full rounded-md border border-slate-300 p-2.5 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
      />
      <div className="mt-2 flex items-center gap-3">
        <Button disabled={pending || !isOrganizer || text.trim().length < 3} onClick={() => void read()}>
          {pending ? "Reading…" : "Read with AI"}
        </Button>
        <span className="text-xs text-slate-500">{text.length}/1000</span>
      </div>
      {error && (
        <div role="alert" className="mt-3 rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          {error.message} <span className="font-mono text-xs">({error.code})</span>
        </div>
      )}
      {draft && (
        <div className="mt-3 rounded-md border border-sky-200 bg-sky-50 p-3 text-sm text-sky-900">
          <p className="font-medium">
            {draft.rows.length
              ? `Drafted ${draft.rows.length} row${draft.rows.length === 1 ? "" : "s"} below. Check them, then confirm.`
              : "No donation rows found in this message."}
          </p>
          <p className="mt-1 text-xs text-sky-700">Drafted by {draft.model_id}</p>
          {[...draft.warnings, ...draft.unsupported_items.map((u) => `Not a supported item, ignored: ${u}`)].map((w, i) => (
            <p key={i} className="mt-1">⚠ {w}</p>
          ))}
        </div>
      )}
    </Card>
  );
}
