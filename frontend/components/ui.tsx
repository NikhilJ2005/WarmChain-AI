"use client";

import { useId } from "react";
import { ApiError } from "@/lib/api";

export function Card({ title, actions, children }: { title: string; actions?: React.ReactNode; children: React.ReactNode }) {
  const id = `card-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  return (
    <section aria-labelledby={id} className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-4 flex items-center justify-between gap-4">
        <h2 id={id} className="text-lg font-semibold">{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  );
}

export function Button({
  variant = "primary",
  className = "",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" }) {
  const styles = {
    primary: "bg-brand-600 text-white hover:bg-brand-700",
    secondary: "border border-slate-300 bg-white text-slate-800 hover:bg-slate-50",
    ghost: "text-slate-600 hover:bg-slate-100",
  }[variant];
  return (
    <button
      type="button"
      {...props}
      className={`rounded-md px-3 py-1.5 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50 ${styles} ${className}`}
    />
  );
}

const inputClass =
  "w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600 aria-[invalid=true]:border-rose-500";

const labelClass = "block text-xs font-medium text-slate-600";

export function Select({ label, options, ...props }: React.SelectHTMLAttributes<HTMLSelectElement> & { label: string; options: [string, string][] }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className={labelClass}>{label}</label>
      <select id={id} {...props} className={`mt-1 ${inputClass}`}>
        {options.map(([value, text]) => (
          <option key={value} value={value}>{text}</option>
        ))}
      </select>
    </div>
  );
}

export function TextInput({ label, ...props }: React.InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className={labelClass}>{label}</label>
      <input id={id} {...props} className={`mt-1 ${inputClass}`} />
    </div>
  );
}

export function ErrorAlert({ error, onRetry }: { error: ApiError | null; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <div role="alert" className="mt-4 rounded-md border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900">
      <p className="font-medium">
        {error.message} <span className="font-mono text-xs text-rose-700">({error.code})</span>
      </p>
      {error.fieldErrors.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {error.fieldErrors.map((f, i) => (
            <li key={i}>
              <span className="font-mono text-xs">{f.field || "request"}</span>: {f.message}
            </li>
          ))}
        </ul>
      )}
      {error.retryable && onRetry && (
        <Button variant="secondary" className="mt-2" onClick={onRetry}>
          Try again (safe: applied at most once)
        </Button>
      )}
    </div>
  );
}

export function SuccessAlert({ children }: { children: React.ReactNode }) {
  return (
    <div role="status" className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
      {children}
    </div>
  );
}

const PRIORITY_STYLE: Record<string, string> = {
  urgent: "bg-rose-50 text-rose-700",
  high: "bg-amber-50 text-amber-800",
  normal: "bg-slate-100 text-slate-700",
};

export function PriorityBadge({ priority }: { priority: string }) {
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium capitalize ${PRIORITY_STYLE[priority] ?? ""}`}>
      {priority}
    </span>
  );
}

export function Num({ value, muted }: { value: number; muted?: boolean }) {
  return <span className={`tabular-nums ${muted && value === 0 ? "text-slate-400" : ""}`}>{value}</span>;
}

export const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** Whole number in [1, max], or an error message. Mirrors server validation for instant feedback. */
export function quantityError(raw: string, max: number): string | null {
  if (raw.trim() === "") return "Required";
  if (!/^\d+$/.test(raw.trim())) return "Whole number only";
  const n = Number(raw);
  if (n < 1) return "Must be at least 1";
  if (n > max) return `At most ${max}`;
  return null;
}
