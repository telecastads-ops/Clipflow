import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { useEffect, useState } from "react";

// Exactly three primary navigation items. Settings is reached from the header, not the nav.
const icon = (d: string) => (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d={d} />
  </svg>
);
const NAV = [
  { to: "/", label: "Dashboard", svg: icon("M3 12l9-8 9 8M5 10v10h14V10") },
  { to: "/clipping", label: "AI Clipping", svg: icon("M4 6h16M4 12h10M4 18h7M17 15l3 3-3 3") },
  { to: "/publish", label: "Publish", svg: icon("M12 3v12m0-12l-4 4m4-4l4 4M5 21h14") },
];

export function Shell() {
  const [online, setOnline] = useState(navigator.onLine);
  const loc = useLocation();
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);

  return (
    <div className="flex min-h-screen flex-col text-ink">
      <header className="sticky top-0 z-20 flex h-16 items-center justify-between px-4">
        <span className="rounded-pill bg-ink px-4 py-2 text-sm font-semibold tracking-tight text-white">ClipFlow</span>
        <div className="flex items-center gap-2 text-xs">
          {!online && (
            <span className="rounded-pill bg-amber-100 px-3 py-1 text-amber-900">
              Offline: search, clipping and publishing unavailable
            </span>
          )}
          <Link to="/settings" aria-label="Settings" className="rounded-pill bg-ink px-4 py-2 text-white">
            Settings
          </Link>
        </div>
      </header>

      <main className="flex-1 px-4 pb-32 pt-2 md:mx-auto md:w-full md:max-w-6xl" key={loc.pathname}>
        <Outlet />
      </main>

      <nav
        aria-label="Primary"
        className="fixed inset-x-0 bottom-4 z-20 mx-auto flex w-[min(92vw,420px)] items-center justify-around rounded-pill bg-ink p-2 shadow-float"
      >
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            end={n.to === "/"}
            className={({ isActive }) =>
              `flex flex-1 flex-col items-center gap-0.5 rounded-pill px-3 py-2 text-xs transition-colors ${
                isActive ? "bg-accent font-semibold text-white" : "text-slate-300"
              }`
            }
          >
            {n.svg}
            <span>{n.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
