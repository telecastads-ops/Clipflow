import { useState } from "react";
import { post, ApiError } from "../api";

export default function Login({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <form className="mx-auto mt-16 max-w-sm space-y-3 p-4" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      setError(null);
      try {
        await post("/api/auth/login", { email, password });
        onDone();
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Sign-in failed");
      } finally {
        setBusy(false);
      }
    }}>
      <h1 className="text-xl font-semibold text-cyan-300">ClipFlow</h1>
      <label className="block text-sm">Email <input type="email" autoComplete="username" required className="mt-1 w-full rounded bg-slate-950 p-2" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
      <label className="block text-sm">Password <input type="password" autoComplete="current-password" required className="mt-1 w-full rounded bg-slate-950 p-2" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
      {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
      <button disabled={busy} className="w-full rounded-pill bg-accent py-3 font-semibold text-white disabled:opacity-50">{busy ? "Signing in…" : "Sign in"}</button>
      <div className="flex items-center gap-2 text-xs opacity-70"><span className="h-px flex-1 bg-white/20" />or<span className="h-px flex-1 bg-white/20" /></div>
      <a href="/api/auth/google/start" className="block w-full rounded-pill bg-mist py-3 text-center font-semibold text-ink">Sign in with Gmail</a>
    </form>
  );
}
