"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { AnalysisBrief, AnalysisDetail, Health, Overview, Repo } from "./types";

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

const analysisActive = (a: { status: string } | undefined) =>
  a?.status === "queued" || a?.status === "running";

export function useAnalyses(repoId?: number, limit = 50) {
  return useQuery({
    queryKey: ["analyses", repoId ?? "all", limit],
    queryFn: () =>
      api.get<AnalysisBrief[]>(repoId ? `/api/repos/${repoId}/analyses` : `/api/analyses?limit=${limit}`),
    refetchInterval: (q) => ((q.state.data ?? []).some(analysisActive) ? 1000 : 20_000),
  });
}

export function useAnalysis(id: number) {
  return useQuery({
    queryKey: ["analysis", id],
    queryFn: () => api.get<AnalysisDetail>(`/api/analyses/${id}`),
    refetchInterval: (q) => (analysisActive(q.state.data) ? 800 : false),
    enabled: id > 0,
  });
}
