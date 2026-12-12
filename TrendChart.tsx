import { useEffect, useRef } from "react";
import { Chart, LineController, LineElement, PointElement, LinearScale, CategoryScale, Tooltip, Legend } from "chart.js";
import type { TrendPoint } from "../types";

Chart.register(LineController, LineElement, PointElement, LinearScale, CategoryScale, Tooltip, Legend);

// Plots only stored snapshot rows. Empty input renders an empty state, never sample data.
export function TrendChart({ points, metric }: { points: TrendPoint[]; metric: "avg_views_per_hour" | "avg_trend_score" }) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  const chart = useRef<Chart | null>(null);

  useEffect(() => {
    if (!ref.current || points.length === 0) return;
    const byKw = new Map<string, TrendPoint[]>();
    points.forEach((p) => byKw.set(p.keyword, [...(byKw.get(p.keyword) || []), p]));
    const labels = [...new Set(points.map((p) => new Date(p.captured_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "short", timeStyle: "short" })))];
    const datasets = [...byKw.entries()].map(([kw, rows], i) => ({
      label: kw,
      data: labels.map((l) => {
        const r = rows.find((x) => new Date(x.captured_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "short", timeStyle: "short" }) === l);
        return r ? r[metric] : null;
      }),
      borderColor: ["#22d3ee", "#a78bfa", "#34d399", "#fbbf24", "#f87171"][i % 5],
      spanGaps: true,
      tension: 0.25,
    }));
    chart.current?.destroy();
    chart.current = new Chart(ref.current, {
      type: "line",
      data: { labels, datasets },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { labels: { color: "#cbd5e1" } } },
        scales: { x: { ticks: { color: "#94a3b8" } }, y: { ticks: { color: "#94a3b8" } } } },
    });
    return () => chart.current?.destroy();
  }, [points, metric]);

  if (points.length === 0) return <p className="py-6 text-center text-sm text-slate-400">No snapshots yet. Trends appear after the first search or scheduled sync.</p>;
  return <div className="h-56"><canvas ref={ref} aria-label="Trend chart" role="img" /></div>;
}
