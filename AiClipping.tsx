import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, post, ApiError } from "../api";
import type { Provider, Status, Video } from "../types";
import { Card, Empty, ErrorBox, Skeleton, Badge, rightsTone, fmt } from "../components/ui";
import { useNiche } from "../useNiche";
import { NicheSelect } from "../components/NicheSelect";

export default function AiClipping() {
  const qc = useQueryClient();
  const { nicheId, setNicheId, niches } = useNiche();
  const [keyword, setKeyword] = useState("");
  const [cc, setCc] = useState(false);
  const [provider, setProvider] = useState<string>("klap");
  const [message, setMessage] = useState<string | null>(null);
  const [watchId, setWatchId] = useState<string | null>(null);
  const [showTools, setShowTools] = useState(false);
  const toolList = useQuery({
    queryKey: ["tools"],
    queryFn: () => api<(Provider & { connect_with: string })[]>("/api/clipping/tools"),
    enabled: showTools,
  });

  const status = useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/api/status") });
  const videos = useQuery({
    queryKey: ["videos", nicheId], enabled: !!nicheId,
    queryFn: () => api<Video[]>(`/api/discovery/videos?niche_id=${nicheId}`),
  });

  const search = useMutation({
    mutationFn: (body: { niche_id?: number | null; keyword?: string; creative_commons_only: boolean }) =>
      post<{ videos: Video[]; errors: string[] }>("/api/discovery/search", body),
    onSuccess: (r) => {
      setMessage(r.errors.length ? r.errors.join(" ") : `${r.videos.length} videos found`);
      qc.invalidateQueries({ queryKey: ["videos"] });
    },
    onError: (e) => setMessage(e instanceof ApiError ? e.message : "Search failed"),
  });

  const startClip = useMutation({
    mutationFn: (v: Video) => post<{ status: string; reason: string | null }>("/api/clipping/jobs", { video_pk: v.id, provider }),
    onSuccess: (r) => {
      setMessage(r.status === "Rejected" ? `Rights check: ${r.reason}` : `Clipping job ${r.status}`);
      qc.invalidateQueries({ queryKey: ["clipjobs"] });
    },
    onError: (e) => setMessage(e instanceof ApiError ? e.message : "Could not start clipping"),
  });

  const providers = (status.data?.providers ?? []) as Provider[];
  const selected = providers.find((p) => p.slug === provider);

  return (
    <div className="space-y-4">
      <Card title="Search">
        <div className="grid gap-2 md:grid-cols-[1fr_auto]">
          <input aria-label="Manual YouTube keyword" className="rounded bg-slate-950 p-2 text-sm" placeholder="Keyword (optional)"
            value={keyword} maxLength={120} onChange={(e) => setKeyword(e.target.value)} />
          <button className="rounded bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 disabled:opacity-50"
            disabled={search.isPending || (!keyword && !nicheId)}
            onClick={() => search.mutate({ niche_id: keyword ? null : nicheId, keyword: keyword || undefined, creative_commons_only: cc })}>
            {search.isPending ? "Searching…" : "Search YouTube"}
          </button>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          <label className="flex items-center gap-2">
            <span className="text-slate-400">Through your niche</span>
            <div className="w-72 max-w-full"><NicheSelect niches={niches.data ?? []} value={nicheId} onChange={setNicheId} /></div>
          </label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={cc} onChange={(e) => setCc(e.target.checked)} /> Creative Commons only</label>
        </div>
        {message && <p className="mt-3 text-sm text-slate-300" role="status">{message}</p>}
        <ErrorBox error={search.error} />
      </Card>

      {watchId && (
        <Card title="Watch" action={<button className="rounded-pill bg-white/10 px-3 py-1 text-xs" onClick={() => setWatchId(null)}>Close</button>}>
          <div className="aspect-video w-full overflow-hidden rounded-2xl bg-black">
            {/* Official YouTube embed player. Some videos disable embedding; YouTube then shows its own message. */}
            <iframe title="YouTube video player" className="h-full w-full" src={`https://www.youtube-nocookie.com/embed/${watchId}`}
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowFullScreen />
          </div>
          <p className="mt-2 text-xs opacity-70">Watching is free. Sending to the clipping tool still requires the rights check to show TRUE.</p>
        </Card>
      )}

      <Card title="Tool palette — clipping providers"
        action={<button aria-label="Add clipping tool" aria-expanded={showTools} onClick={() => setShowTools((s) => !s)}
          className="rounded-pill bg-ink px-3 py-1 text-sm text-white">+</button>}>
        {status.isLoading ? <Skeleton /> : (
          <div className="grid gap-2 md:grid-cols-3">
            {providers.map((p) => (
              <button key={p.slug} onClick={() => setProvider(p.slug)} aria-pressed={provider === p.slug}
                className={`rounded-lg border p-3 text-left text-sm ${provider === p.slug ? "border-cyan-400" : "border-slate-800"}`}>
                <div className="font-medium">{p.name}</div>
                <div className="mt-1"><Badge tone={p.can_auto_clip ? "green" : p.api_support === "shortcut" ? "gray" : "yellow"}>{p.integration_status}</Badge></div>
                <a href={p.website} target="_blank" rel="noreferrer" className="mt-1 block text-xs text-cyan-300" onClick={(e) => e.stopPropagation()}>Official website</a>
              </button>
            ))}
          </div>
        )}
        {showTools && (
          <div className="mt-3 rounded-2xl bg-ink2 p-3 text-sm text-white">
            <p className="mb-2 text-xs opacity-70">Tools are connected on the server with their API key. Keys are never entered in this app or stored in the browser.</p>
            <ul className="space-y-2">
              {(toolList.data ?? []).map((t) => (
                <li key={t.slug} className="flex flex-wrap items-center justify-between gap-2">
                  <span>{t.name} · <span className="opacity-70">{t.integration_status}</span></span>
                  {!t.can_auto_clip && t.connect_with && <code className="text-xs opacity-70">set {t.connect_with}</code>}
                </li>
              ))}
            </ul>
          </div>
        )}
        {selected && !selected.can_auto_clip && (
          <p className="mt-3 text-sm text-amber-200">{selected.name} is not available for automatic clipping: {selected.integration_status}. Use its website manually.</p>
        )}
      </Card>

      <Card title="Suggested videos">
        {!nicheId && !videos.data?.length ? <Empty>Choose a niche or search a keyword.</Empty> : videos.isLoading ? <Skeleton lines={5} /> :
          videos.data?.length ? (
            <ul className="space-y-3">
              {videos.data.map((v) => (
                <li key={v.id} className="flex gap-3 rounded-lg border border-slate-800 p-3">
                  {v.thumbnail_url && <img src={v.thumbnail_url} alt="" className="h-20 w-36 flex-none rounded object-cover" loading="lazy" />}
                  <div className="min-w-0 flex-1 text-sm">
                    <a href={v.url} target="_blank" rel="noreferrer" className="line-clamp-2 font-medium text-cyan-300">{v.title}</a>
                    <div className="text-slate-400">{v.channel_title} · {v.published_at ? new Date(v.published_at).toLocaleDateString("en-IN") : "Not available"}</div>
                    <div className="mt-1 flex flex-wrap gap-2 text-xs">
                      <span>Views {fmt(v.views)}</span><span>Likes {fmt(v.likes)}</span><span>Comments {fmt(v.comments)}</span>
                      <span>Views/hour {fmt(v.views_per_hour)}</span>
                      <span>Relevance {fmt(v.relevance, "%")}</span>
                      <span>Trend {fmt(v.trend_score)}</span>
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <Badge tone={rightsTone(v.rights_status)}>Rights: {v.rights_status}</Badge>
                      <span className="text-xs text-slate-400">{v.rights_reason}</span>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-2">
                      <button className="rounded-pill bg-white/10 px-3 py-1 text-xs" onClick={() => setWatchId(v.video_id)}>Watch</button>
                      <button className="rounded-pill bg-accent px-3 py-1 text-xs font-semibold text-white disabled:opacity-40"
                        disabled={startClip.isPending || !selected?.can_auto_clip || v.rights_status !== "TRUE"}
                        title={v.rights_status !== "TRUE" ? "Rights must be TRUE before clipping" : undefined}
                        onClick={() => startClip.mutate(v)}>
                        Send to clipping tool
                      </button>
                    </div>
                    {!selected?.can_auto_clip && <p className="mt-1 text-xs text-amber-200">Choose a provider with a connected API to clip.</p>}
                  </div>
                </li>
              ))}
            </ul>
          ) : <Empty>No eligible video found. Run a search first.</Empty>}
      </Card>
    </div>
  );
}
