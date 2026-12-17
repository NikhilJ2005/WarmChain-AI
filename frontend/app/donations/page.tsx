"use client";

import { useCallback, useEffect, useState } from "react";
import { Button, Card, ErrorAlert, Num, Select, SuccessAlert, TextInput, capitalize, quantityError } from "@/components/ui";
import { confirmDonation, getInventory, type Catalog, type DonationConfirmed, type DonationRowInput } from "@/lib/api";
import { usePersona } from "@/lib/persona";
import { useApiData } from "@/lib/useApiData";
import { useCatalog } from "@/lib/useCatalog";
import { useOperation } from "@/lib/useOperation";

type DraftRow = { id: number; collection_point: string; item_type: string; quantity: string; source_ref: string };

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
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Donations</h1>
        <p className="mt-1 text-slate-600">
          Record what arrived at each collection point. Each confirmed row becomes one inventory lot.
        </p>
      </div>
      <ErrorAlert error={catalogError} />
      {catalog && <DonationForm catalog={catalog} />}
      {catalog && <InventoryCard catalog={catalog} />}
    </div>
  );
}

function DonationForm({ catalog }: { catalog: Catalog }) {
  const { actor, isOrganizer } = usePersona();
  const [rows, setRows] = useState<DraftRow[]>(() => [blankRow(catalog)]);
  const [touched, setTouched] = useState(false);
  const [confirmed, setConfirmed] = useState<DonationConfirmed | null>(null);

  const send = useCallback(
    (input: DonationRowInput[], key: string) => confirmDonation(input, { actor, idempotencyKey: key }),
    [actor],
  );
  const op = useOperation(send);

  const errors = rows.map((r) => quantityError(r.quantity, catalog.max_quantity));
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
      setRows([blankRow(catalog, rows[0])]);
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
                <Select label="Collection point" value={row.collection_point} options={pointOptions}
                  onChange={(e) => update(row.id, { collection_point: e.target.value })} />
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
