import { useMemo, useState } from "react";
import type { Niche } from "../types";

// Drop-down with a search bar. Niches are grouped by category; search matches name, category and keywords.
export function NicheSelect({ niches, value, onChange, label = "Saved niche" }: {
  niches: Niche[]; value: number | null; onChange: (id: number) => void; label?: string;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const current = niches.find((n) => n.id === value);

  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const match = (n: Niche) =>
      !needle || n.name.toLowerCase().includes(needle) || (n.category || "").toLowerCase().includes(needle) ||
      n.keywords.some((k) => k.toLowerCase().includes(needle));
    const map = new Map<string, Niche[]>();
    niches.filter(match).forEach((n) => map.set(n.category || "Custom", [...(map.get(n.category || "Custom") || []), n]));
    return [...map.entries()];
  }, [niches, q]);

  return (
    <div className="relative">
      <button type="button" aria-label={label} aria-haspopup="listbox" aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between rounded-2xl bg-ink p-3 text-left text-sm text-white">
        <span className="truncate">{current ? `${current.name} · ${current.category}` : "Choose a niche…"}</span>
        <span aria-hidden>▾</span>
      </button>

      {open && (
        <div className="absolute z-30 mt-2 w-full overflow-hidden rounded-panel bg-ink text-white shadow-float">
          <div className="p-3">
            <input autoFocus type="search" aria-label="Search niches" placeholder="Search niches or keywords…"
              value={q} onChange={(e) => setQ(e.target.value)}
              className="w-full rounded-pill bg-ink2 px-4 py-2 text-sm text-white placeholder:text-slate-400" />
          </div>
          <ul role="listbox" className="max-h-72 overflow-y-auto pb-2">
            {groups.length === 0 && <li className="px-4 py-3 text-sm opacity-70">No niche matches “{q}”.</li>}
            {groups.map(([cat, items]) => (
              <li key={cat} role="presentation">
                <div className="px-4 pt-2 text-xs uppercase tracking-wide text-coral">{cat}</div>
                <ul>
                  {items.map((n) => (
                    <li key={n.id} role="option" aria-selected={n.id === value}>
                      <button type="button" onClick={() => { onChange(n.id); setOpen(false); setQ(""); }}
                        className={`w-full px-4 py-2 text-left text-sm hover:bg-white/10 ${n.id === value ? "text-coral" : ""}`}>
                        {n.name}
                      </button>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
