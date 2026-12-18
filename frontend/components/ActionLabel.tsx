const LABELS: Record<string, [string, string]> = {
  "donation.confirm": ["Donation", "bg-emerald-50 text-emerald-800"],
  "request.create": ["New request", "bg-sky-50 text-sky-800"],
  "request.update": ["Request edited", "bg-sky-50 text-sky-800"],
  "allocation.approve": ["Approved", "bg-violet-50 text-violet-800"],
  "task.claim": ["Claimed", "bg-violet-50 text-violet-800"],
  "task.release": ["Released", "bg-slate-100 text-slate-700"],
  "task.collect": ["Collected", "bg-amber-50 text-amber-800"],
  "task.deliver": ["Delivered", "bg-emerald-50 text-emerald-800"],
  "task.cancel": ["Cancelled", "bg-rose-50 text-rose-800"],
  "task.redirect": ["Redirected", "bg-amber-50 text-amber-800"],
  "demo.reset": ["Demo reset", "bg-slate-100 text-slate-700"],
};

export const actionLabel = (action: string) => LABELS[action]?.[0] ?? action;

export function ActionLabel({ action }: { action: string }) {
  const [label, style] = LABELS[action] ?? [action, "bg-slate-100 text-slate-700"];
  return <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${style}`}>{label}</span>;
}
