import type { TaskStatus } from "@/lib/api";

const STYLE: Record<TaskStatus, string> = {
  OPEN: "bg-sky-50 text-sky-800",
  CLAIMED: "bg-violet-50 text-violet-800",
  COLLECTED: "bg-amber-50 text-amber-800",
  DELIVERED: "bg-emerald-50 text-emerald-800",
  CANCELLED: "bg-slate-100 text-slate-600",
};

export function TaskStatusBadge({ status }: { status: TaskStatus }) {
  return <span className={`rounded-full px-2 py-0.5 text-xs font-semibold tracking-wide ${STYLE[status]}`}>{status}</span>;
}
