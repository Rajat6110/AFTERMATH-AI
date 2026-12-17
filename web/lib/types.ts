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
  parse_partial?: number;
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
  latest_analysis?: AnalysisBrief | null;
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

// ── Phase 3: change analysis ─────────────────────────────────────────────────

export type AnalysisKind = "commit" | "compare" | "pr" | "diff";
export type RiskLevel = "low" | "medium" | "high";
export type ChangeKind =
  | "added"
  | "removed"
  | "renamed"
  | "signature_changed"
  | "body_changed"
  | "moved"
  | "cosmetic";

export interface ChangedFile {
  path: string;
  old_path: string | null;
  status: "added" | "deleted" | "renamed" | "modified";
  additions: number;
  deletions: number;
  language: string | null;
  analysed: boolean;
  note: string | null;
}

export interface RiskFactor {
  key: string;
  name: string;
  points: number;
  max: number;
  value: string | number | null;
  detail: string;
}

export interface AnalysisSummary {
  direct?: number;
  transitive?: number;
  affected_files?: number;
  affected_tests?: number;
  recommended_tests?: number;
  changed_symbols?: number;
  seeds?: number;
  by_depth?: Record<string, number>;
  max_depth?: number;
  graph_revision?: string | null;
  truncated?: boolean;
  warnings?: string[];
  parse_failed?: string[];
}

export interface AnalysisBrief {
  id: number;
  repository_id: number;
  kind: AnalysisKind;
  title: string | null;
  base_ref: string | null;
  head_ref: string | null;
  base_sha: string | null;
  head_sha: string | null;
  pr_number: number | null;
  status: RunStatus;
  stage: string;
  error: string | null;
  files_changed: number;
  additions: number;
  deletions: number;
  risk_level: RiskLevel | null;
  risk_score: number | null;
  summary: AnalysisSummary;
  created_at: string;
  completed_at: string | null;
  duration_ms: number | null;
  repository_name: string | null;
}

export interface ChangedSymbol {
  id: number;
  symbol_id: number | null;
  path: string;
  qualified_name: string;
  kind: string;
  change_kind: ChangeKind;
  old_path: string | null;
  old_name: string | null;
  old_signature: string | null;
  new_signature: string | null;
  old_start: number | null;
  old_end: number | null;
  new_start: number | null;
  new_end: number | null;
  is_public: boolean;
  dependants: number;
}

export interface EvidenceStep {
  from: string;
  to: string | null;
  via: "imports" | "calls" | "inherits" | "subclass" | "uses-class" | null;
  confidence: string;
  path: string;
  line: number | null;
  evidence: string | null;
  inferred: boolean;
}

export interface Finding {
  id: number;
  path: string;
  depth: number;
  is_test: boolean;
  confirmed: boolean;
  severity: "breaking" | "direct" | "transitive";
  explanation: string;
  evidence: EvidenceStep[];
  symbols: string[];
}

export interface TestPick {
  id: number;
  test_path: string;
  kind: string;
  rationale: string;
  depth: number;
  rank: number;
  status: string;
}

export interface AnalysisDetail extends AnalysisBrief {
  files: ChangedFile[];
  risk_factors: RiskFactor[];
  diff_truncated: boolean;
  changed_symbols: ChangedSymbol[];
  findings: Finding[];
  tests: TestPick[];
}

export interface DiffHunk {
  old_start: number;
  old_len: number;
  new_start: number;
  new_len: number;
  section: string;
  lines: string[];
}

export interface DiffFile {
  path: string;
  old_path: string | null;
  status: ChangedFile["status"];
  binary: boolean;
  hidden: string | null;
  hunks: DiffHunk[];
}

export interface AnalysisDiff {
  truncated: boolean;
  files: DiffFile[];
}

export interface AnalysisCone {
  analysis_id: number;
  repository_id: number;
  title: string | null;
  risk_level: RiskLevel | null;
  seeds: string[];
  affected: { path: string; depth: number; confirmed: boolean; is_test: boolean }[];
}

export interface PullRequest {
  number: number;
  title: string;
  author: string | null;
  head: string;
  base: string;
  updated_at: string;
  draft: boolean;
  analysis: AnalysisBrief | null;
}

// ── Phase 4: AI investigation ────────────────────────────────────────────────

export type AgentName =
  | "repository_analysis"
  | "dependency_mapping"
  | "impact_assessment"
  | "test_generation"
  | "review";

export interface EvidenceRef {
  path: string;
  line: number;
  side: "base" | "head";
  quote: string;
}

export interface AgentSummary {
  status: "pending" | "done" | "skipped" | "cached" | "failed";
  reason?: string;
  error?: string;
  duration_ms?: number;
  tool_calls?: number;
  input_tokens?: number;
  output_tokens?: number;
  cost_usd?: number;
  model?: string;
}

export interface RejectedClaim {
  path: string;
  line: number | null;
  severity: string;
  title: string;
  explanation: string;
  reason: string;
}

export interface InvestigationReport {
  headline?: string;
  summary_points?: string[];
  open_questions?: string[];
  confidence?: "high" | "medium" | "low";
  confidence_reason?: string;
  agents?: Partial<Record<AgentName, AgentSummary>>;
  rejected_claims?: RejectedClaim[];
  evidence?: { refs: number; verified: number };
  early_exit?: boolean;
  cost_known?: boolean;
  brief?: { summary: string; key_modules: { path: string; role: string }[]; conventions: string[] };
}

export interface InvestigationFinding {
  id: number;
  path: string;
  line: number | null;
  severity: "high" | "medium" | "low";
  title: string;
  explanation: string;
  evidence: EvidenceRef[];
  human_verdict: "confirmed" | "rejected" | null;
}

export type GeneratedTestStatus =
  | "proposed"
  | "approved"
  | "running"
  | "passed"
  | "failed"
  | "errored"
  | "rejected";

export interface SideResult {
  outcome: "passed" | "failed" | "error" | "timeout";
  exit_code: number;
  duration_ms: number;
  tests: number;
  failures: number;
  errors: number;
  skipped: number;
  output: string;
}

export interface GeneratedTest {
  id: number;
  analysis_id: number;
  investigation_id: number | null;
  test_path: string;
  kind: string;
  rationale: string;
  status: GeneratedTestStatus;
  code: string | null;
  evidence: EvidenceRef[];
  results: {
    base?: SideResult;
    head?: SideResult;
    verdict?: "catches" | "guards" | "new" | "broken" | "error";
    verdict_text?: string;
  };
  log: string | null;
  approved_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  repository_name: string | null;
  analysis_title: string | null;
}

export interface InvestigationBrief {
  id: number;
  analysis_id: number;
  repository_id: number;
  status: RunStatus;
  stage: string;
  provider: string;
  model: string;
  error: string | null;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  cost_usd: number;
  budget_tokens: number;
  created_at: string;
  completed_at: string | null;
  duration_ms: number | null;
  headline: string | null;
  findings_count: number;
  repository_name: string | null;
  analysis_title: string | null;
}

export interface InvestigationDetail extends InvestigationBrief {
  report: InvestigationReport;
  analysis: AnalysisBrief | null;
  findings: InvestigationFinding[];
  tests: GeneratedTest[];
}

export interface InvestigationEvent {
  seq: number;
  type:
    | "agent_started"
    | "agent_done"
    | "agent_failed"
    | "agent_skipped"
    | "tool_call"
    | "progress"
    | "usage"
    | "finding"
    | "claim_rejected"
    | "error"
    | "done";
  agent: AgentName | null;
  data: Record<string, unknown>;
  created_at: string;
}

export interface AiKeySummary {
  configured: boolean;
  provider: string | null;
  model: string | null;
  hint: string | null;
}

export interface Account {
  id: number;
  name: string;
  email: string | null;
  github: string | null;
  is_admin: boolean;
  ai_key: AiKeySummary;
}

export interface Me {
  enabled: boolean;
  user: string | null;
  account: Account | null;
  methods: { password: boolean; github: boolean; signup: boolean };
}

export interface AiStatus {
  configured: boolean;
  provider: string | null;
  model: string | null;
  key_source?: "server" | "user" | null;
  shared_daily_limit?: number;
  providers: string[];
  budget_tokens: number;
  sandbox: { mode: string; available: boolean };
}

export interface AgentStats {
  name: AgentName;
  description: string;
  effort: string;
  tools: string[];
  runs: number;
  skipped: number;
  failed: number;
  avg_duration_ms: number | null;
  avg_tool_calls: number | null;
  avg_cost_usd: number | null;
  tokens: number;
}

export interface AgentsOverview {
  provider: string | null;
  model: string | null;
  configured: boolean;
  budget_tokens: number;
  agents: AgentStats[];
  investigations: { done: number; cost_usd: number; avg_duration_ms: number | null };
  human_review: { reviewed: number; confirmed: number; rejected: number; rejected_rate: number | null };
}

export interface AiProvider {
  id: string;
  label: string;
  configured: boolean;
  default_model: string | null;
  base_url: string | null;
  key_variable: string | null;
  also_reads: string[];
  base_variable: string | null;
  structured_output: boolean;
  note: string;
}

export interface AiProviders {
  provider: string | null;
  model: string | null;
  providers: AiProvider[];
}
