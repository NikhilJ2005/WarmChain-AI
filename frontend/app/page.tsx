"use client";

import Link from "next/link";
import { ActionLabel } from "@/components/ActionLabel";
import { DemoControls } from "@/components/DemoControls";
import { IntegrityBadge } from "@/components/IntegrityBadge";
import { SystemStatus } from "@/components/SystemStatus";
import { Card, ErrorAlert, capitalize } from "@/components/ui";
import { getDashboard, type Dashboard, type ItemOverview, type TaskStatus } from "@/lib/api";
import { timeAgo } from "@/lib/time";
import { useApiData } from "@/lib/useApiData";

export default function DashboardPage() {
  const { data, error, loading } = useApiData(getDashboard, { pollMs: 5_000 });
  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
          <p className="mt-1 text-slate-600">
            Donated blankets and jackets in, confirmed deliveries out, with every stock change recorded atomically.
          </p>
        </div>
        <IntegrityBadge />
      </div>
      <ErrorAlert error={error} />
      {loading && !data && <p className="text-sm text-slate-500">Loading the latest numbers…</p>}
      {data && (
        <>
          <NextStep data={data} />
          <div className="grid grid-cols-3 gap-4">
            {Object.entries(data.items).map(([item, o]) => <ItemCard key={item} item={item} o={o} />)}
          </div>
          <div className="grid grid-cols-5 gap-4">
            <div className="col-span-2"><TaskPipeline data={data} /></div>
            <div className="col-span-3"><RecentActivity data={data} /></div>
          </div>
        </>
      )}
      <details className="rounded-xl border border-slate-200 bg-white p-4 text-sm shadow-sm">
        <summary className="cursor-pointer font-medium text-slate-700">System status (AWS connection and tables)</summary>
        <div className="mt-4"><SystemStatus /></div>
      </details>
      <DemoControls />
    </div>
  );
}

/** The single most useful thing to do next, derived from the numbers. */
function NextStep({ data }: { data: Dashboard }) {
  const items = Object.values(data.items);
  const stock = items.reduce((s, o) => s + o.stock.accepted_qty, 0);
  const allocatable = items.reduce((s, o) => s + Math.min(o.stock.available_qty, o.demand.remaining_need), 0);
  const open = data.tasks_by_status.OPEN;
  const needed = items.reduce((s, o) => s + o.demand.remaining_need, 0);

  let text: string, href: string, cta: string;
  if (stock === 0) [text, href, cta] = ["No stock recorded yet.", "/donations/", "Record the first donation"];
  else if (needed === 0 && open === 0) [text, href, cta] = ["Every shelter request is covered. Add new requests as they come in.", "/requests/", "Add a request"];
  else if (allocatable > 0) [text, href, cta] = [`${allocatable} units can be allocated to shelters right now.`, "/requests/", "Review the plan"];
  else if (open > 0) [text, href, cta] = [`${open} pickup${open === 1 ? " is" : "s are"} waiting for a volunteer.`, "/tasks/", "Open volunteer tasks"];
  else [text, href, cta] = ["Remaining demand needs more donations.", "/donations/", "Record a donation"];

  return (
    <div className="flex items-center justify-between rounded-xl border border-brand-600/20 bg-brand-50 px-5 py-4">
      <p className="font-medium text-slate-800"><span className="mr-2 text-brand-600">Next step:</span>{text}</p>
      <Link href={href} className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700">{cta} →</Link>
    </div>
  );
}

const SEGMENTS = [
  { key: "available_qty", label: "available", color: "bg-emerald-500" },
  { key: "reserved_qty", label: "reserved", color: "bg-amber-400" },
  { key: "delivered_qty", label: "delivered", color: "bg-sky-500" },
] as const;

function ItemCard({ item, o }: { item: string; o: ItemOverview }) {
  const total = o.stock.accepted_qty;
  const summary = SEGMENTS.map((s) => `${o.stock[s.key]} ${s.label}`).join(", ");
  return (
    <section aria-label={`${item}s`} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-baseline justify-between">
        <h2 className="font-semibold">{capitalize(item)}s</h2>
        <span className="text-xs text-slate-500">{total} received</span>
      </div>
      <p className="mt-2 text-3xl font-semibold tabular-nums">{o.stock.available_qty}<span className="ml-1 text-sm font-normal text-slate-500">available</span></p>
      <div role="img" aria-label={`${capitalize(item)} stock: ${summary}`} className="mt-3 flex h-2.5 overflow-hidden rounded-full bg-slate-100">
        {total > 0 && SEGMENTS.map((s) => (
          <div key={s.key} className={s.color} style={{ width: `${(o.stock[s.key] / total) * 100}%` }} />
        ))}
      </div>
      <ul className="mt-2 flex gap-3 text-xs text-slate-600">
        {SEGMENTS.map((s) => (
          <li key={s.key} className="flex items-center gap-1">
            <span aria-hidden className={`inline-block h-2 w-2 rounded-full ${s.color}`} />
            <span className="tabular-nums">{o.stock[s.key]}</span> {s.label}
          </li>
        ))}
      </ul>
      <div className="mt-4 border-t border-slate-100 pt-3 text-sm">
        {o.demand.requested_qty === 0 ? (
          <p className="text-slate-500">No shelter has asked for {item}s.</p>
        ) : (
          <>
            <p className="text-slate-700">
              <strong className="tabular-nums">{o.demand.remaining_need}</strong> still needed by {o.demand.open_requests} shelter request{o.demand.open_requests === 1 ? "" : "s"}
            </p>
            <p className={`mt-1 font-medium ${o.short_after_plan > 0 ? "text-rose-700" : "text-emerald-700"}`}>
              {o.short_after_plan > 0 ? `▲ ${o.short_after_plan} short even after allocating all stock` : "● Current stock can cover it"}
            </p>
          </>
        )}
      </div>
    </section>
  );
}

const PIPELINE: { status: TaskStatus; label: string }[] = [
  { status: "OPEN", label: "Waiting for a volunteer" },
  { status: "CLAIMED", label: "Claimed" },
  { status: "COLLECTED", label: "In a volunteer's car" },
  { status: "DELIVERED", label: "Delivered" },
];

function TaskPipeline({ data }: { data: Dashboard }) {
  return (
    <Card title="Deliveries">
      <ol className="space-y-2">
        {PIPELINE.map((p, i) => (
          <li key={p.status} className="flex items-center justify-between rounded-md bg-slate-50 px-3 py-2 text-sm">
            <span className="text-slate-600"><span className="mr-2 text-slate-400">{i + 1}.</span>{p.label}</span>
            <span className="text-lg font-semibold tabular-nums">{data.tasks_by_status[p.status] ?? 0}</span>
          </li>
        ))}
      </ol>
      <p className="mt-3 text-sm text-slate-600">
        <strong className="tabular-nums">{data.units_in_transit}</strong> units on their way · {data.tasks_by_status.CANCELLED ?? 0} cancelled
      </p>
      <Link href="/tasks/" className="mt-2 inline-block text-sm font-medium text-brand-600 hover:underline">Open volunteer tasks →</Link>
    </Card>
  );
}

function RecentActivity({ data }: { data: Dashboard }) {
  return (
    <Card title="Recent activity" actions={<Link href="/audit/" className="text-sm font-medium text-brand-600 hover:underline">Full audit log →</Link>}>
      {data.recent_activity.length === 0 ? (
        <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">Nothing yet. Every committed change will appear here.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {data.recent_activity.map((e) => (
            <li key={e.operation_id} className="flex items-start gap-3 py-2 text-sm">
              <ActionLabel action={e.action} />
              <span className="flex-1 text-slate-700">{e.summary}</span>
              <span className="whitespace-nowrap text-xs text-slate-400" title={e.created_at}>{timeAgo(e.created_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
