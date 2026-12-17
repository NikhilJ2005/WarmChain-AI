import { TaskStatusBadge } from "@/components/TaskStatusBadge";
import type { Catalog, Task } from "@/lib/api";

export function TasksTable({ tasks, catalog }: { tasks: Task[]; catalog: Catalog }) {
  if (tasks.length === 0) {
    return (
      <p className="rounded-md bg-slate-50 p-4 text-sm text-slate-600">
        No delivery tasks yet. Approving a plan line opens one for volunteers.
      </p>
    );
  }
  return (
    <table className="w-full text-left text-sm [&_td]:px-2 [&_th]:px-2">
      <thead className="text-xs uppercase text-slate-500">
        <tr>
          <th className="py-2 font-medium">Task</th>
          <th className="py-2 font-medium">Status</th>
          <th className="py-2 text-right font-medium">Quantity</th>
          <th className="py-2 font-medium">Pick up at</th>
          <th className="py-2 font-medium">Deliver to</th>
          <th className="py-2 font-medium">Volunteer</th>
        </tr>
      </thead>
      <tbody>
        {tasks.map((t) => (
          <tr key={t.task_id} className="border-t border-slate-100">
            <td className="py-2 font-mono text-xs">{t.task_id}</td>
            <td className="py-2"><TaskStatusBadge status={t.status} /></td>
            <td className="py-2 text-right tabular-nums">{t.quantity} <span className="capitalize text-slate-500">{t.item_type}</span></td>
            <td className="py-2">{catalog.collection_points[t.collection_point] ?? t.collection_point}</td>
            <td className="py-2">{t.shelter_name}</td>
            <td className="py-2 text-slate-500">{t.volunteer_id ?? "Unclaimed"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
