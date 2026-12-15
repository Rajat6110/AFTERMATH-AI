export type RunStatus = "queued" | "running" | "done" | "failed";

export interface Run {
  id: number;
  repository_id: number;
  revision_id: number | null;
  kind: string;
  status: RunStatus;
  stage: string;
  progress: number;
  message: string | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface Revision {
  id: number;
  commit_sha: string;
  parent_sha: string | null;
  branch: string | null;
  message: string | null;
  committed_at: string | null;
  scanned_at: string | null;
}

export interface LanguageStat {
  name: string;
  files: number;
  loc: number;
  is_code: boolean;
  share: number;
}

export interface RepoStats {
  file_count?: number;
  total_files?: number;
  excluded_count?: number;
  excluded_by_reason?: Record<string, number>;
  loc?: number;
  code_loc?: number;
  size_bytes?: number;
  languages?: LanguageStat[];
  primary_language?: string | null;
  contributors?: { name: string; commits: number }[];
  contributor_count?: number;
  commits_scanned?: number;
  // Phase 2+
  graph?: GraphSummary;
}

export interface GraphSummary {
  files: number;
  edges: number;
  symbols: number;
  cycles: number;
  files_in_cycles: number;
  health: number;
  parse_failed: number;
  external_packages: number;
}

export interface Repo {
  id: number;
  provider: string;
  owner: string;
  name: string;
  full_name: string;
  url: string;
  default_branch: string | null;
  status: "pending" | "ready" | "failed";
  stats: RepoStats;
  created_at: string;
  last_scanned_at: string | null;
  latest_revision: Revision | null;
  latest_run: Run | null;
}

export interface FileEntry {
  path: string;
  language: string | null;
  size: number;
  loc: number;
  excluded_reason: string | null;
  parse_status: string;
}

export interface Tree {
  revision: Revision | null;
  files: FileEntry[];
}

export interface FileContent {
  path: string;
  language: string | null;
  loc: number;
  size: number;
  content: string;
  truncated: boolean;
}

export interface Commit {
  sha: string;
  parents: string[];
  author: string;
  authored_at: string;
  subject: string;
}

export interface AuditEvent {
  id: number;
  actor: string;
  action: string;
  target: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface Overview {
  repositories: number;
  ready: number;
  files_indexed: number;
  loc: number;
  languages: number;
  active_runs: number;
  recent_runs: Run[];
}

export interface Health {
  status: "nominal" | "degraded";
  database: boolean;
  job_backend: string;
  version: string;
}

// ── Phase 2: dependency graph ────────────────────────────────────────────────

export type GraphLevel = "file" | "symbol";

export interface GraphNode {
  id: string;
  label: string;
  path: string | null;
  importers: number;
  imports: number;
  heat: number;
  hot: boolean;
  cluster: number;
  in_cycle: boolean;
  is_test: boolean;
  loc?: number;
  folder?: string;
  parse_status?: string;
  kind?: string;
  qualified_name?: string;
}

export interface GraphEdge {
  source: string;
  target: string;
  types: string[];
  weight: number;
  confidence: string;
}

export interface GraphView {
  nodes: GraphNode[];
  edges: GraphEdge[];
  stats: Partial<GraphSummary> & { shown: number; max: number; total: number };
}

export interface HotFile {
  path: string;
  importers: number;
  imports: number;
  loc: number;
  in_cycle: boolean;
}

export interface HealthFactor {
  name: string;
  penalty: number;
  detail: string;
}

export interface RepoHealth {
  score: number;
  factors: HealthFactor[];
  summary: GraphSummary;
  external_packages: [string, number][];
}

export interface SymbolRef {
  id: number;
  qualified_name: string;
  kind: string;
}

export interface EdgeRow {
  type: "imports" | "calls" | "inherits" | "tests";
  confidence: "high" | "medium" | "low";
  line: number | null;
  evidence: string | null;
  external: string | null;
  source_path: string;
  target_path: string | null;
  source_symbol: SymbolRef;
  target_symbol: SymbolRef | null;
}

export interface FileSymbol {
  id: number;
  name: string;
  qualified_name: string;
  kind: string;
  start_line: number;
  end_line: number;
  signature: string | null;
  docstring: string | null;
  is_public: boolean;
  is_test: boolean;
  used_by: number;
}

export interface FileDetail {
  path: string;
  language: string | null;
  loc: number;
  parse_status: string;
  metrics: {
    importers: number;
    imports: number;
    pagerank: number;
    in_cycle: boolean;
    cluster: number | null;
  };
  cycle: string[] | null;
  tested_by: string[];
  incoming: EdgeRow[];
  outgoing_internal: EdgeRow[];
  outgoing_external: string[];
  symbols: FileSymbol[];
}

export interface SymbolHit {
  id: number;
  name: string;
  qualified_name: string;
  kind: string;
  path: string;
  start_line: number;
}

export interface SymbolDetail extends SymbolHit {
  end_line: number;
  signature: string | null;
  docstring: string | null;
  callers: EdgeRow[];
  callees: EdgeRow[];
}
