import { useState } from "react";
import { api, ApiError } from "../api";
import type { Channel } from "../types";

// Shows connected channels as chips. "+ Add channel" and "Switch account" both open Google's account
// picker; the two-channel maximum is enforced by the server.
export function ChannelSwitcher({ channels, selected, onSelect }: {
  channels: Channel[]; selected: number | null; onSelect: (id: number) => void;
}) {
  const [err, setErr] = useState<string | null>(null);
  const connect = async (switchAccount: boolean) => {
    try {
      const r = await api<{ auth_url: string }>(`/api/oauth/youtube/start?switch_account=${switchAccount}`);
      window.location.href = r.auth_url;
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Could not start authorization");
    }
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        {channels.map((c) => (
          <button key={c.id} onClick={() => onSelect(c.id)} disabled={c.authorization !== "ok"} aria-pressed={selected === c.id}
            className={`rounded-pill px-4 py-2 text-sm ${selected === c.id ? "bg-accent text-white" : "bg-white/10"} disabled:opacity-40`}>
            {c.title}{c.authorization !== "ok" ? " · reconnect" : ""}
          </button>
        ))}
        <button onClick={() => connect(false)} aria-label="Add channel" className="rounded-pill bg-ink px-4 py-2 text-sm text-white">+ Add channel</button>
        {channels.length > 0 && (
          <button onClick={() => connect(true)} className="rounded-pill bg-white/10 px-4 py-2 text-sm">Switch Google account</button>
        )}
      </div>
      {err && <p role="alert" className="text-xs text-rose-200">{err}</p>}
    </div>
  );
}
