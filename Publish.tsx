import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, patch, post, ApiError } from "../api";
import type { Channel, Clip, PublishJob, Status } from "../types";
import { Card, Empty, ErrorBox, Skeleton, Badge } from "../components/ui";
import { ChannelSwitcher } from "../components/ChannelSwitcher";
import { AutoPublishSwitch } from "../components/AutoPublishSwitch";

interface Published { youtube_video_id: string; title: string; url: string; latest_views: number | null }
interface Comment { author: string; text: string; likes: number | null; published_at: string | null }
type Draft = NonNullable<Clip["metadata"]> & { trim_start: number | null; trim_end: number | null };

export default function Publish() {
  const qc = useQueryClient();
  const clips = useQuery({ queryKey: ["clips"], queryFn: () => api<Clip[]>("/api/clips") });
  const channels = useQuery({ queryKey: ["channels"], queryFn: () => api<Channel[]>("/api/channels") });
  const jobs = useQuery({ queryKey: ["pubjobs"], queryFn: () => api<PublishJob[]>("/api/publish/jobs"), refetchInterval: 5000 });
  const published = useQuery({ queryKey: ["published"], queryFn: () => api<Published[]>("/api/published") });
  const status = useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/api/status") });

  const [selected, setSelected] = useState<Clip | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [channelId, setChannelId] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [comments, setComments] = useState<{ id: string; items: Comment[] } | null>(null);

  const open = (c: Clip) => {
    setSelected(c);
    setDraft(c.metadata ? { ...c.metadata, trim_start: null, trim_end: null } : null);
    setMsg(null);
  };

  const save = useMutation({
    mutationFn: (d: Draft) => patch(`/api/clips/${selected!.id}/metadata`, {
      title: d.title, description: d.description, hashtags: d.hashtags, tags: d.tags,
      category_id: d.category_id, privacy: d.privacy, made_for_kids: d.made_for_kids, video_type: d.video_type,
      trim_start: d.trim_start, trim_end: d.trim_end,
    }),
    onSuccess: () => { setMsg("Saved"); qc.invalidateQueries({ queryKey: ["clips"] }); },
    onError: (e) => setMsg(e instanceof ApiError ? e.message : "Save failed"),
  });

  const publish = useMutation({
    mutationFn: () => post("/api/publish/manual", { clip_id: selected!.id, channel_id: channelId }),
    onSuccess: () => { setMsg("Queued. The server uploads and shows the confirmed result below."); qc.invalidateQueries({ queryKey: ["pubjobs"] }); },
    onError: (e) => setMsg(e instanceof ApiError ? e.message : "Publish refused"),
  });

  const remove = useMutation({
    mutationFn: (id: number) => api(`/api/clips/${id}`, { method: "DELETE" }),
    onSuccess: () => { setSelected(null); setDraft(null); setMsg("Clip removed from ClipFlow. YouTube videos are not deleted."); qc.invalidateQueries({ queryKey: ["clips"] }); },
    onError: (e) => setMsg(e instanceof ApiError ? e.message : "Delete failed"),
  });

  const loadComments = async (id: string) => {
    try {
      const r = await api<{ comments: Comment[] }>(`/api/published/${id}/comments`);
      setComments({ id, items: r.comments });
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not load comments");
    }
  };

  const uploadThumb = async (id: string, file: File) => {
    try {
      const res = await fetch(`/api/published/${id}/thumbnail`, {
        method: "PUT", credentials: "same-origin",
        headers: { "content-type": file.type, "x-csrf-token": document.cookie.match(/clipflow_csrf=([^;]+)/)?.[1] ?? "" },
        body: file,
      });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `Thumbnail failed (${res.status})`);
      setMsg("Thumbnail set on YouTube");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Thumbnail failed");
    }
  };

  const neighbor = async (dir: "previous" | "next") => {
    if (!selected) return;
    const n = await api<{ previous: number | null; next: number | null }>(`/api/clips/${selected.id}/neighbors`);
    const id = n[dir];
    if (!id) { setMsg(`No ${dir} clip`); return; }
    const c = clips.data?.find((x) => x.id === id);
    if (c) open(c);
  };

  return (
    <div className="space-y-4">
      <Card title="Channel & automation">
        <div className="grid gap-4 md:grid-cols-2">
          <ChannelSwitcher channels={channels.data ?? []} selected={channelId} onSelect={setChannelId} />
          <AutoPublishSwitch enabled={!!status.data?.auto_publish.enabled} paused={!!status.data?.auto_publish.paused}
            blockers={status.data?.auto_publish.blockers ?? []} />
        </div>
      </Card>

      <div className="grid gap-4 md:grid-cols-[1fr_1.2fr]">
        <Card title="Completed clips" variant="light">
          {clips.isLoading ? <Skeleton /> : clips.data?.length ? (
            <ul className="space-y-2">
              {clips.data.map((c) => (
                <li key={c.id} className={`flex items-center justify-between gap-2 rounded-2xl p-3 text-sm ${selected?.id === c.id ? "ring-2 ring-coral" : "bg-white/50"}`}>
                  <div className="min-w-0">
                    <div className="truncate font-medium">{c.title}</div>
                    <div className="text-xs opacity-70">Source: {c.source_title} · {c.provider}</div>
                    <Badge tone={c.status === "Completed" ? "green" : "gray"}>{c.status}</Badge>
                  </div>
                  <button className="rounded-pill bg-ink px-3 py-1 text-xs text-white disabled:opacity-40" onClick={() => open(c)} disabled={!c.preview_url}>Preview</button>
                </li>
              ))}
            </ul>
          ) : <Empty>No completed clips yet.</Empty>}
          <ErrorBox error={clips.error} />
        </Card>

        <Card title="Clip editor">
          {!selected || !draft ? <Empty>Select a clip and press Preview.</Empty> : (
            <div className="space-y-3">
              {selected.preview_url && <video src={selected.preview_url} controls playsInline className="w-full rounded-2xl bg-black" />}
              <div className="flex flex-wrap gap-2">
                <button className="rounded-pill bg-white/10 px-4 py-2 text-sm" onClick={() => neighbor("previous")}>Previous clip</button>
                <button className="rounded-pill bg-white/10 px-4 py-2 text-sm" onClick={() => neighbor("next")}>Next clip</button>
                <button className="rounded-pill bg-rose-900/70 px-4 py-2 text-sm" onClick={() => { if (confirm("Remove this clip from ClipFlow? YouTube videos are not deleted.")) remove.mutate(selected.id); }}>Delete clip</button>
              </div>

              <div className="grid grid-cols-2 gap-2 text-sm">
                <label>Trim start (s)<input type="number" min={0} step="0.1" className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" value={draft.trim_start ?? ""} onChange={(e) => setDraft({ ...draft, trim_start: e.target.value === "" ? null : Number(e.target.value) })} /></label>
                <label>Trim end (s)<input type="number" min={0} step="0.1" className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" value={draft.trim_end ?? ""} onChange={(e) => setDraft({ ...draft, trim_end: e.target.value === "" ? null : Number(e.target.value) })} /></label>
              </div>
              <p className="text-xs opacity-70">Leave both empty to use the whole clip. Trimming needs ffmpeg on the server.</p>

              <label className="block text-sm">Title <input className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" maxLength={100} value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></label>
              <label className="block text-sm">Description <textarea className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" rows={4} value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} /></label>
              <label className="block text-sm">Hashtags (comma separated) <input className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" value={draft.hashtags.join(", ")} onChange={(e) => setDraft({ ...draft, hashtags: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} /></label>
              <label className="block text-sm">YouTube tags (comma separated) <input className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" value={draft.tags.join(", ")} onChange={(e) => setDraft({ ...draft, tags: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} /></label>
              <div className="grid grid-cols-3 gap-2 text-sm">
                <label>Type
                  <select className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" value={draft.video_type} onChange={(e) => setDraft({ ...draft, video_type: e.target.value as "short" | "long" })}>
                    <option value="short">Short</option><option value="long">Long</option>
                  </select>
                </label>
                <label>Category ID <input className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" value={draft.category_id} onChange={(e) => setDraft({ ...draft, category_id: e.target.value })} /></label>
                <label>Privacy
                  <select className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" value={draft.privacy} onChange={(e) => setDraft({ ...draft, privacy: e.target.value as "public" | "unlisted" | "private" })}>
                    <option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option>
                  </select>
                </label>
              </div>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={draft.made_for_kids} onChange={(e) => setDraft({ ...draft, made_for_kids: e.target.checked })} /> Made for kids</label>
              <button className="rounded-pill bg-ink px-4 py-2 text-sm text-white disabled:opacity-50" onClick={() => save.mutate(draft)} disabled={save.isPending}>Save details</button>

              <div className="border-t border-black/10 pt-3">
                <label className="block text-sm">Channel
                  <select aria-label="Channel" className="mt-1 w-full rounded-2xl bg-ink p-2 text-white" value={channelId ?? ""} onChange={(e) => setChannelId(Number(e.target.value))}>
                    <option value="">Choose an authorized channel…</option>
                    {channels.data?.map((c) => <option key={c.id} value={c.id} disabled={c.authorization !== "ok"}>{c.title}{c.authorization !== "ok" ? " (reconnect needed)" : ""}</option>)}
                  </select>
                </label>
                {channels.data?.length === 0 && <p className="mt-2 text-xs">No channel connected. Connect one in Settings.</p>}
                <button className="mt-3 w-full rounded-pill bg-accent px-4 py-3 text-sm font-semibold text-white disabled:opacity-50"
                  disabled={!channelId || publish.isPending} onClick={() => publish.mutate()}>
                  Publish to YouTube
                </button>
              </div>
            </div>
          )}
          {msg && <p className="mt-3 text-sm" role="status">{msg}</p>}
        </Card>
      </div>

      <Card title="Published videos — insights">
        {published.isLoading ? <Skeleton /> : published.data?.length ? (
          <ul className="space-y-2 text-sm">
            {published.data.map((p) => (
              <li key={p.youtube_video_id} className="rounded-2xl border border-white/10 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <a className="font-medium text-coral" href={p.url} target="_blank" rel="noreferrer">{p.title}</a>
                  <span className="text-xs opacity-80">Views {p.latest_views?.toLocaleString() ?? "Not available"}</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-2">
                  <button className="rounded-pill bg-white/10 px-3 py-1 text-xs" onClick={() => loadComments(p.youtube_video_id)}>View comments</button>
                  <label className="rounded-pill bg-white/10 px-3 py-1 text-xs">
                    Change thumbnail
                    <input type="file" accept="image/jpeg,image/png" className="hidden"
                      onChange={(e) => e.target.files?.[0] && uploadThumb(p.youtube_video_id, e.target.files[0])} />
                  </label>
                </div>
                {comments?.id === p.youtube_video_id && (
                  <ul className="mt-2 space-y-1 text-xs">
                    {comments.items.length ? comments.items.map((c, i) => (
                      <li key={i}><b>{c.author}</b>: {c.text} <span className="opacity-60">({c.likes ?? 0} likes)</span></li>
                    )) : <li className="opacity-70">No comments, or comments are disabled.</li>}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        ) : <Empty>No published videos yet.</Empty>}
      </Card>

      <Card title="Upload progress & history">
        {jobs.data?.length ? (
          <ul className="space-y-2 text-sm">
            {jobs.data.map((j) => (
              <li key={j.id} className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-white/10 p-3">
                <span className="truncate">{j.clip_title} → {j.channel} <span className="text-xs opacity-60">({j.trigger})</span></span>
                <span className="flex items-center gap-2">
                  {j.status === "Uploading" && <span className="text-xs">{j.progress_pct}%</span>}
                  <Badge tone={j.status === "Published" ? "green" : j.status === "Failed" || j.status === "Blocked" ? "red" : "cyan"}>{j.status}</Badge>
                  {j.youtube_url && <a className="text-coral" href={j.youtube_url} target="_blank" rel="noreferrer">Open on YouTube</a>}
                </span>
                {j.error && <span className="w-full text-xs text-rose-200">{j.error}</span>}
              </li>
            ))}
          </ul>
        ) : <Empty>No uploads yet.</Empty>}
      </Card>
    </div>
  );
}
