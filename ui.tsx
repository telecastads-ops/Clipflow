import type { ReactNode } from "react";

// variant "dark" = charcoal panel, "light" = mint-grey panel (matches the reference palette)
export function Card({ title, children, action, variant = "dark" }: {
  title: string; children: ReactNode; action?: ReactNode; variant?: "dark" | "light";
}) {
  const cls = variant === "light"
    ? "bg-mist text-ink"
    : "bg-ink text-slate-100";
  return (
    <section className={`rounded-panel p-5 shadow-float ${cls}`}>
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="animate-pulse space-y-2" aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }).map((_, i) => (
        <div key={i} className="h-4 rounded-pill bg-white/10" />
      ))}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-center text-sm opacity-70">{children}</p>;
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded-2xl bg-rose-950/70 px-4 py-2 text-sm text-rose-100">
      {error instanceof Error ? error.message : "Something went wrong"}
    </p>
  );
}

export function Badge({ tone, children }: { tone: "green" | "yellow" | "red" | "gray" | "cyan"; children: ReactNode }) {
  const cls = {
    green: "bg-emerald-900/70 text-emerald-100",
    yellow: "bg-amber-900/70 text-amber-100",
    red: "bg-rose-900/70 text-rose-100",
    gray: "bg-white/10 text-slate-100",
    cyan: "bg-orange-900/50 text-orange-100",
  }[tone];
  return <span className={`inline-block rounded-pill px-3 py-1 text-xs ${cls}`}>{children}</span>;
}

export function rightsTone(s: string): "green" | "yellow" | "red" {
  return s === "TRUE" ? "green" : s === "FALSE" ? "red" : "yellow";
}

export function fmt(n: number | null | undefined, suffix = ""): string {
  return n === null || n === undefined ? "Not available" : `${n.toLocaleString()}${suffix}`;
}
