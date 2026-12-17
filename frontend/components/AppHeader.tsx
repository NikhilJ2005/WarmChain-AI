import Link from "next/link";

// Screens are added to NAV as they are wired to real endpoints (no dead links).
const NAV: { href: string; label: string }[] = [{ href: "/", label: "Dashboard" }];

export function AppHeader() {
  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
          <span aria-hidden className="text-xl">❄️</span>
          <span>WarmChain AI</span>
        </Link>
        <nav aria-label="Main" className="flex gap-6 text-sm text-slate-600">
          {NAV.map((item) => (
            <Link key={item.href} href={item.href} className="hover:text-slate-900">
              {item.label}
            </Link>
          ))}
        </nav>
      </div>
      <p className="bg-amber-50 py-1 text-center text-xs text-amber-800">
        Demo workspace: all shelters, volunteers and donations are synthetic.
      </p>
    </header>
  );
}
