import { DemoControls } from "@/components/DemoControls";
import { SystemStatus } from "@/components/SystemStatus";

export default function DashboardPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
        <p className="mt-1 text-slate-600">
          Donated blankets and jackets in, confirmed deliveries out, with every stock change
          recorded atomically.
        </p>
      </div>
      <SystemStatus />
      <DemoControls />
    </div>
  );
}
