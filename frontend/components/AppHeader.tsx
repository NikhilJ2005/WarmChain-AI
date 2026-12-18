"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { PERSONAS, usePersona } from "@/lib/persona";

// Screens are added here as they are wired to real endpoints (no dead links).
const NAV = [
  { href: "/", label: "Dashboard" },
  { href: "/donations/", label: "Donations" },
  { href: "/requests/", label: "Requests & planner" },
  { href: "/tasks/", label: "Volunteer tasks" },
  { href: "/audit/", label: "Audit" },
];

export function AppHeader() {
  const pathname = usePathname();
  const { actor, setActor } = usePersona();
  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-6 px-6 py-4">
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
          <span aria-hidden className="text-xl">❄️</span>
          <span>WarmChain AI</span>
        </Link>
        <nav aria-label="Main" className="flex flex-1 gap-1 text-sm">
          {NAV.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`rounded-md px-3 py-1.5 ${active ? "bg-slate-100 font-medium text-slate-900" : "text-slate-600 hover:text-slate-900"}`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
        <label className="flex items-center gap-2 text-sm text-slate-600">
          Acting as
          <select
            value={actor}
            onChange={(e) => setActor(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm text-slate-900"
          >
            {PERSONAS.map((p) => (
              <option key={p.actor} value={p.actor}>{p.label}</option>
            ))}
          </select>
        </label>
      </div>
      <p className="bg-amber-50 py-1 text-center text-xs text-amber-800">
        Demo workspace: all shelters, volunteers and donations are synthetic. Personas are not real sign-in.
      </p>
    </header>
  );
}
