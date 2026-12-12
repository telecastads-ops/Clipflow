import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, patch, post, ApiError } from "../api";
import type { Channel, Status } from "../types";
import { Card, ErrorBox, Skeleton, Empty } from "../components/ui";

export default function Settings() {
  const qc = useQueryClient();
  const [msg, setMsg] = useState<string | null>(null);
  const status = useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/api/status") });
  const channels = useQuery({ queryKey: ["channels"], queryFn: () => api<Channel[]>("/api/channels") });
  const cfg = useQuery({ queryKey: ["settings"], queryFn: () => api<Record<string, unknown>>("/api/settings") });

  const update = useMutation({
    mutationFn: (body: Record<string, unknown>) => patch("/api/settings", body),
    onSuccess: () => { setMsg("Saved"); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: (e) => setMsg(e instanceof ApiError ? e.message : "Save failed"),
  });
  const autoPublish = useMutation({
    mutationFn: (body: { enabled: boolean; consent?: boolean; channel_id?: number | null; paused?: boolean }) =>
      post("/api/publish/auto", body),
    onSuccess: () => { setMsg("Auto Publish updated"); qc.invalidateQueries({ queryKey: ["status"] }); },
    onError: (e) => setMsg(e instanceof ApiError ? e.message : "Auto Publish could not be changed"),
  });

  const c = (cfg.data ?? {}) as Record<string, unknown>;
  const [consent, setConsent] = useState(false);

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card title="YouTube account">
        {channels.isLoading ? <Skeleton /> : (
          <>
            {channels.data?.length ? (
              <ul className="mb-3 space-y-1 text-sm">
                {channels.data.map((ch) => (
                  <li key={ch.id}>{ch.title} — {ch.authorization === "ok" ? "authorized" : "reconnect needed"}</li>
                ))}
              </ul>
            ) : <Empty>No channel connected.</Empty>}
            <button className="rounded bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950" onClick={async () => {
              try {
                const r = await api<{ auth_url: string }>("/api/oauth/youtube/start");
                window.location.href = r.auth_url;
              } catch (e) {
                setMsg(e instanceof ApiError ? e.message : "Could not start authorization");
              }
            }}>Connect YouTube channel (max 2)</button>
            <p className="mt-2 text-xs text-slate-400">Uses Google OAuth. Only the upload and channel-read permissions are requested.</p>
          </>
        )}
      </Card>

      <Card title="Clipping providers">
        {status.data?.providers.map((p) => (
          <p key={p.slug} className="text-sm">{p.name}: {p.integration_status}</p>
        ))}
        <p className="mt-2 text-xs text-slate-400">Provider keys are set on the server, never in this app.</p>
      </Card>

      <Card title="Discovery & scoring">
        <div className="space-y-2 text-sm">
          <label className="block">Relevance threshold (%)
            <input type="number" min={0} max={100} className="mt-1 w-full rounded bg-slate-950 p-2" defaultValue={Number(c.relevance_threshold ?? 70)}
              onBlur={(e) => update.mutate({ relevance_threshold: Number(e.target.value) })} />
          </label>
          <label className="block">Daily search budget (YouTube documents 100/day for search)
            <input type="number" min={1} max={100} className="mt-1 w-full rounded bg-slate-950 p-2" defaultValue={Number(c.daily_search_budget ?? 80)}
              onBlur={(e) => update.mutate({ daily_search_budget: Number(e.target.value) })} />
          </label>
          <label className="block">Max candidates to check per auto-pick
            <input type="number" min={1} max={50} className="mt-1 w-full rounded bg-slate-950 p-2" defaultValue={Number(c.max_candidates ?? 10)}
              onBlur={(e) => update.mutate({ max_candidates: Number(e.target.value) })} />
          </label>
        </div>
      </Card>

      <Card title="Publishing defaults">
        <div className="space-y-2 text-sm">
          <label className="block">Default visibility
            <select className="mt-1 w-full rounded bg-slate-950 p-2" value={String(c.default_visibility ?? "private")} onChange={(e) => update.mutate({ default_visibility: e.target.value })}>
              <option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option>
            </select>
          </label>
          <label className="block">Description template (use {"{title}"}, {"{source_title}"}, {"{channel}"})
            <textarea rows={3} className="mt-1 w-full rounded bg-slate-950 p-2" defaultValue={String(c.description_template ?? "")}
              onBlur={(e) => update.mutate({ description_template: e.target.value })} />
          </label>
        </div>
      </Card>

      <Card title="Auto Publish (default OFF)">
        <p className="mb-2 text-sm text-slate-300">When ON, every completed clip is checked by the rights gate and, if TRUE, uploaded to the chosen channel. FALSE and REVIEW clips are never published.</p>
        <label className="mb-2 flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          I understand clips will upload automatically to the chosen channel once rights are verified, and I can switch this off at any time.
        </label>
        <div className="flex flex-wrap gap-2">
          <button className="rounded bg-emerald-500 px-3 py-2 text-sm font-medium text-slate-950 disabled:opacity-50" disabled={!consent || autoPublish.isPending}
            onClick={() => autoPublish.mutate({ enabled: true, consent: true })}>Turn ON</button>
          <button className="rounded border border-rose-700 px-3 py-2 text-sm text-rose-200" onClick={() => autoPublish.mutate({ enabled: false })}>Turn OFF now</button>
          <button className="rounded border border-slate-700 px-3 py-2 text-sm" onClick={() => autoPublish.mutate({ enabled: true, paused: !(status.data?.auto_publish.paused) })}>
            {status.data?.auto_publish.paused ? "Resume" : "Pause"}
          </button>
        </div>
        {status.data?.auto_publish.blockers.length ? (
          <ul className="mt-2 list-disc pl-5 text-xs text-amber-200">{status.data.auto_publish.blockers.map((b) => <li key={b}>{b}</li>)}</ul>
        ) : null}
      </Card>

      <div className="md:col-span-2">
        {msg && <p role="status" className="text-sm text-slate-300">{msg}</p>}
        <ErrorBox error={update.error || autoPublish.error} />
      </div>
    </div>
  );
}
