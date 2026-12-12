import { Navigate, Route, Routes } from "react-router-dom";
import { Shell } from "./components/shell";
import Dashboard from "./pages/Dashboard";
import AiClipping from "./pages/AiClipping";
import Publish from "./pages/Publish";
import Settings from "./pages/Settings";
import Login from "./pages/Login";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { Skeleton } from "./components/ui";

export default function App() {
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<{ email: string }>("/api/auth/me"), retry: false });
  if (me.isLoading) return <div className="p-4"><Skeleton lines={4} /></div>;
  if (me.isError) return <Login onDone={() => me.refetch()} />;
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="clipping" element={<AiClipping />} />
        <Route path="publish" element={<Publish />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
