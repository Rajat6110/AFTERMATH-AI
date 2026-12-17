"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type {
  AiProviders,
  AiStatus,
  AnalysisBrief,
  AnalysisDetail,
  GeneratedTest,
  Health,
  InvestigationBrief,
  InvestigationDetail,
  Me,
  Overview,
  Repo,
} from "./types";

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

/** Who is signed in, and how this server lets people sign in. */
export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<Me>("/api/auth/me"),
    staleTime: 60_000,
  });
}

/** True for anyone but the server's owner: they see their own things and use their own AI key. */
export function usePublicAccount() {
  const me = useMe().data;
  return !!me?.account && !me.account.is_admin;
}

export function useAiStatus() {
  return useQuery({
    queryKey: ["ai-status"],
    queryFn: () => api.get<AiStatus>("/api/ai/status"),
    staleTime: 30_000,
  });
}

export function useInvestigations(params: { analysisId?: number; limit?: number } = {}) {
  const q = new URLSearchParams();
  if (params.analysisId) q.set("analysis_id", String(params.analysisId));
  q.set("limit", String(params.limit ?? 50));
  return useQuery({
    queryKey: ["investigations", params.analysisId ?? "all", params.limit ?? 50],
    queryFn: () => api.get<InvestigationBrief[]>(`/api/investigations?${q}`),
    refetchInterval: (query) => ((query.state.data ?? []).some(analysisActive) ? 1500 : 20_000),
  });
}

export function useInvestigation(id: number) {
  return useQuery({
    queryKey: ["investigation", id],
    queryFn: () => api.get<InvestigationDetail>(`/api/investigations/${id}`),
    refetchInterval: (q) => {
      const d = q.state.data;
      if (!d) return false;
      if (analysisActive(d)) return 2000;
      return d.tests.some((t) => t.status === "approved" || t.status === "running") ? 1500 : false;
    },
    enabled: id > 0,
  });
}

export function useGeneratedTests(status?: string) {
  return useQuery({
    queryKey: ["generated-tests", status ?? "all"],
    queryFn: () => api.get<GeneratedTest[]>(`/api/tests${status ? `?status=${status}` : ""}`),
    refetchInterval: (q) =>
      (q.state.data ?? []).some((t) => t.status === "approved" || t.status === "running") ? 1500 : 20_000,
  });
}

export function useAiProviders() {
  return useQuery({
    queryKey: ["ai-providers"],
    queryFn: () => api.get<AiProviders>("/api/ai/providers"),
    staleTime: 60_000,
  });
}
