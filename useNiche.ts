import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "./api";
import type { Niche } from "./types";

const KEY = "clipflow.niche";

// Persists the selected niche across pages (per browser; server stores the same value in settings).
export function useNiche() {
  const niches = useQuery({ queryKey: ["niches"], queryFn: () => api<Niche[]>("/api/niches") });
  const [nicheId, setNicheIdState] = useState<number | null>(() => {
    try {
      const v = Number(localStorage.getItem(KEY));
      return v || null;
    } catch {
      return null;
    }
  });
  useEffect(() => {
    if (nicheId === null && niches.data?.length) setNicheIdState(niches.data[0].id);
  }, [niches.data, nicheId]);
  const setNicheId = (id: number) => {
    setNicheIdState(id);
    try {
      localStorage.setItem(KEY, String(id));
    } catch {
      /* storage blocked: selection still works for this page view */
    }
  };
  return { nicheId, setNicheId, niches };
}
