"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { Health, Overview, Repo } from "./types";

const isActive = (r: Repo) =>
  r.latest_run?.status === "queued" || r.latest_run?.status === "running";

export function useRepos() {
  return useQuery({
    queryKey: ["repos"],
    queryFn: () => api.get<Repo[]>("/api/repos"),
    refetchInterval: (q) => ((q.state.data ?? []).some(isActive) ? 1000 : 15_000),
  });
}

export function useRepo(id: number) {
  return useQuery({
    queryKey: ["repo", id],
    queryFn: () => api.get<Repo>(`/api/repos/${id}`),
    refetchInterval: (q) => (q.state.data && isActive(q.state.data) ? 1000 : false),
  });
}

export function useOverview() {
  return useQuery({
    queryKey: ["overview"],
    queryFn: () => api.get<Overview>("/api/overview"),
    refetchInterval: (q) => ((q.state.data?.active_runs ?? 0) > 0 ? 1500 : 15_000),
  });
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => api.get<Health>("/api/health"),
    refetchInterval: 10_000,
    retry: 0,
  });
}
