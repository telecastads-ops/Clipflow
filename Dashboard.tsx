import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import type { Niche, Status, TrendPoint, Video, PublishJob, ClipJob } from "../types";
import { Card, Skeleton, ErrorBox, Empty, Badge, fmt } from "../components/ui";
import { TrendChart } from "../components/TrendChart";
import { useNiche } from "../useNiche";
import { NicheSelect } from "../components/NicheSelect";

function CapabilityList() {
  const caps = useQuery({ queryKey: ["caps"], queryFn: () => api<{ feature: string; status: string }[]>("/api/capabilities") });
  if (caps.isLoading) return <Skeleton />;
  return (
    <ul className="space-y-1 text-sm">
      {caps.data?.map((c) => <li key={c.feature}><b>{c.feature}:</b> {c.status}</li>)}
    </ul>
  );
}

export default function Dashboard() {
  const { nicheId, setNicheId, niches } = useNiche();
  const status = useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/api/status"), refetchInterval: 60_000 });
  const trends = useQuery({
    queryKey: ["trends", nicheId], enabled: !!nicheId,
    queryFn: () => api<TrendPoint[]>(`/api/trends?niche_id=${nicheId}`),
  });
  const videos = useQuery({
    queryKey: ["videos", nicheId], enabled: !!nicheId,
    queryFn: () => api<Video[]>(`/api/discovery/videos?niche_id=${nicheId}`),
  });
  const clipJobs = useQuery({ queryKey: ["clipjobs"], queryFn: () => api<ClipJob[]>("/api/clipping/jobs") });
  const pubJobs = useQuery({ queryKey: ["pubjobs"], queryFn: () => api<PublishJob[]>("/api/publish/jobs") });
  const published = useQuery({ queryKey: ["published"], queryFn: () => api<{ title: string; latest_views: number | null; latest_snapshot_utc: string | null; url: string }[]>("/api/published") });

  const s = status.data;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card title="Niche">
        <NicheSelect niches={niches.data ?? []} value={nicheId} onChange={setNicheId} />
      </Card>

      <Card title="Connections & automation">
        {status.isLoading ? <Skeleton /> : s && (
          <ul className="space-y-1 text-sm">
            <li>YouTube API: <Badge tone={s.youtube_api.startsWith("API") ? "green" : "gray"}>{s.youtube_api}</Badge></li>
            <li>Google OAuth: <Badge tone={s.oauth.startsWith("Client") ? "green" : "gray"}>{s.oauth}</Badge></li>
            <li>Channels connected: {s.channels} / 2</li>
            <li>Auto Publish: <Badge tone={s.auto_publish.enabled ? "green" : "gray"}>{s.auto_publish.enabled ? (s.auto_publish.paused ? "Paused" : "On") : "Off"}</Badge></li>
            <li className="text-slate-400">Last sync: {s.last_sync_utc ? new Date(s.last_sync_utc).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) + " IST" : "Not run yet"} {s.last_sync_status && `(${s.last_sync_status})`}</li>
            <li className="text-slate-400">Search quota today: {s.quota.search_calls} / {s.quota.search_budget} (YouTube hard limit documented: {s.quota.search_hard_limit_documented})</li>
          </ul>
        )}
        <ErrorBox error={status.error} />
      </Card>

      <Card title="Trend overview (stored snapshots)">
        {!nicheId ? <Empty>Choose a niche to see its trend history.</Empty> : trends.isLoading ? <Skeleton /> : <TrendChart points={trends.data ?? []} metric="avg_trend_score" />}
      </Card>

      <Card title="Views per hour (stored snapshots)">
        {!nicheId ? <Empty>Choose a niche.</Empty> : <TrendChart points={trends.data ?? []} metric="avg_views_per_hour" />}
      </Card>

      <Card title="Discovery summary">
        {!nicheId ? <Empty>Choose a niche.</Empty> : videos.isLoading ? <Skeleton /> : (
          <p className="text-sm">{videos.data?.length ?? 0} videos stored · {videos.data?.filter((v) => v.rights_status === "TRUE").length ?? 0} with verified rights</p>
        )}
      </Card>

      <Card title="Clipping jobs">
        {clipJobs.data?.length ? (
          <ul className="space-y-1 text-sm">
            {clipJobs.data.slice(0, 5).map((j) => (
              <li key={j.id} className="flex justify-between gap-2"><span className="truncate">{j.video_title}</span><Badge tone={j.status === "Completed" ? "green" : j.status === "Failed" ? "red" : "cyan"}>{j.status}</Badge></li>
            ))}
          </ul>
        ) : <Empty>No clipping jobs yet.</Empty>}
      </Card>

      <Card title="Publishing">
        {pubJobs.data?.length ? (
          <ul className="space-y-1 text-sm">
            {pubJobs.data.slice(0, 5).map((j) => (
              <li key={j.id} className="flex justify-between gap-2"><span className="truncate">{j.clip_title}</span><Badge tone={j.status === "Published" ? "green" : j.status === "Failed" || j.status === "Blocked" ? "red" : "cyan"}>{j.status}</Badge></li>
            ))}
          </ul>
        ) : <Empty>Nothing published yet.</Empty>}
      </Card>

      <Card title="Published videos — latest stored views">
        {published.data?.length ? (
          <ul className="space-y-1 text-sm">
            {published.data.slice(0, 8).map((p) => (
              <li key={p.url} className="flex justify-between gap-2"><a className="truncate text-cyan-300" href={p.url} target="_blank" rel="noreferrer">{p.title}</a><span>{fmt(p.latest_views)}</span></li>
            ))}
          </ul>
        ) : <Empty>No published videos yet.</Empty>}
      </Card>

      <Card title="Features & honest status" variant="light">
        <CapabilityList />
      </Card>

      <p className="text-xs text-slate-500 md:col-span-2">
        Scores are comparative analytics within a result set, not a probability of virality or a forecast of views.
      </p>
    </div>
  );
}
