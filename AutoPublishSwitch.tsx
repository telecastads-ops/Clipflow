import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { post, ApiError } from "../api";

// ON/OFF switch for Auto Publish. OFF is always allowed immediately. ON needs consent and a setup check.
export function AutoPublishSwitch({ enabled, paused, blockers }: { enabled: boolean; paused: boolean; blockers: string[] }) {
  const qc = useQueryClient();
  const [consent, setConsent] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const change = useMutation({
    mutationFn: (body: { enabled: boolean; consent?: boolean; paused?: boolean }) => post("/api/publish/auto", body),
    onSuccess: () => { setErr(null); qc.invalidateQueries({ queryKey: ["status"] }); },
    onError: (e) => setErr(e instanceof ApiError ? e.message : "Could not change Auto Publish"),
  });

  return (
    <div className="rounded-2xl bg-ink2 p-4 text-white">
      <div className="flex items-center justify-between gap-3">
        <div>
          <div className="text-sm font-semibold">Auto Publish</div>
          <div className="text-xs opacity-70">{enabled ? (paused ? "On, paused" : "On: completed clips upload when rights are TRUE") : "Off (default)"}</div>
        </div>
        <button role="switch" aria-checked={enabled} aria-label="Auto Publish"
          disabled={change.isPending || (!enabled && !consent)}
          onClick={() => change.mutate({ enabled: !enabled, consent })}
          className={`relative h-8 w-14 rounded-pill transition-colors disabled:opacity-40 ${enabled ? "bg-accent" : "bg-white/20"}`}>
          <span className={`absolute top-1 h-6 w-6 rounded-full bg-white transition-all ${enabled ? "left-7" : "left-1"}`} />
        </button>
      </div>
      {!enabled && (
        <label className="mt-3 flex items-start gap-2 text-xs">
          <input type="checkbox" className="mt-0.5" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          I agree clips will upload automatically to my chosen channel once rights are verified. I can turn this off at any time.
        </label>
      )}
      {enabled && (
        <button className="mt-3 rounded-pill bg-white/10 px-4 py-2 text-xs" onClick={() => change.mutate({ enabled: true, paused: !paused })}>
          {paused ? "Resume" : "Pause"}
        </button>
      )}
      {blockers.length > 0 && <ul className="mt-2 list-disc pl-5 text-xs text-amber-200">{blockers.map((b) => <li key={b}>{b}</li>)}</ul>}
      {err && <p role="alert" className="mt-2 text-xs text-rose-200">{err}</p>}
    </div>
  );
}
