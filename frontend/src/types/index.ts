export interface AppConfig {
  ai: { configured: boolean; provider: string; model: string; providers: ProviderStatus[] };
  fallback_parsers: string[];
  limits: { max_upload_mb: number; max_files: number; max_file_kb: number };
  retention_hours: number;
  database: string;
  semgrep_available: boolean;
  osv_enabled: boolean;
}

export interface ProviderStatus { id: string; label: string; model: string; cooling_seconds: number }
export interface LanguageStat { name: string; files: number; lines: number; percent: number }
export interface Framework { name: string; evidence: string }
export interface Excluded { path: string; reason: string }

export interface ProjectMeta {
  source: string; files: number; folders: number; size: number; lines: number;
  languages: LanguageStat[]; frameworks: Framework[]; excluded: Excluded[]; excluded_counts: Record<string, number>;
}

export type Status = "idle" | "running" | "completed" | "completed_with_warnings" | "failed";

export interface Project {
  id: string; name: string; created_at: string; expires_at: string | null;
  status: Status; has_analysis: boolean; meta: ProjectMeta;
}
export type ProjectListItem = Omit<Project, "meta"> & { files: number };

export interface Stage { key: string; label: string; status: "pending" | "running" | "done" | "skipped" | "failed"; detail: string; done: number; total: number }
export interface Progress { stages: Stage[]; completed: number; total: number; error: string | null; warnings: string[]; results_ready?: boolean }
export interface StatusResponse { status: Status; progress: Progress; has_analysis: boolean }

export type Severity = "critical" | "high" | "medium" | "low" | "info";
export interface Finding {
  id: string; rule: string; title: string; severity: Severity; path: string; line: number; end_line: number;
  description: string; why: string; fix: string; category: string; kind: "quality" | "security";
  confidence: "high" | "medium" | "low"; source: "static" | "ai"; engine: string; snippet: string;
}

export interface CodeSymbol {
  name: string; kind: string; path: string; start_line: number; end_line: number; signature: string; parent: string;
  calls: string[]; complexity: number; loop_depth: number; recursive: boolean; doc: string;
}

export interface Route { method: string; route: string; path: string; line: number }
export interface ArchNode { id: string; label: string; language: string; lines: number; layer: string; entry: boolean; importance: number; symbols: string[]; routes: Route[]; models: string[]; issues: number }
export interface ArchEdge { source: string; target: string; type: "import" | "http"; detail: string; certainty: string; line: number }

export interface DsaGroup { key: string; label: string; description: string; count: number; occurrences: { path: string; line: number; evidence: string; confidence: string; symbol: string; snippet: string }[] }

export interface AiInsights {
  status: "pending" | "running" | "completed" | "partial" | "failed" | "not_configured"; message: string; model?: string;
  summary: null | { summary: string; purpose: string; what_it_does: string[]; how_it_works: string; components: { name: string; description: string; files: string[] }[]; learning_notes: string[]; caveats: string[] };
  review: null | { suggestions: Finding[]; improvements: string[] };
  coverage?: { summary_files: string[]; total_files: number; review_files: string[] };
}

export interface Analysis {
  generated_at: string;
  metrics: { files_analysed: number; files_total: number; lines: number; functions: number; classes: number; issues: number; security: number };
  languages: LanguageStat[]; frameworks: Framework[];
  dependencies: { name: string; spec: string; version: string; ecosystem: string; manifest: string; dev: boolean }[];
  entry_points: { path: string; reason: string }[]; important_files: string[]; symbols: CodeSymbol[]; findings: Finding[];
  architecture: { nodes: ArchNode[]; edges: ArchEdge[]; routes: Route[]; models: { name: string; orm: string; path: string; line: number }[]; external: { name: string; count: number }[] };
  dsa: DsaGroup[];
  tools: Record<"semgrep" | "osv", { status: string; detail: string }>;
  coverage: { stored_files: number; parsed_files: number; unsupported_files: string[]; failed_files: string[]; excluded: Record<string, number> };
  ai: AiInsights; warnings: string[];
}

export interface TreeFile { path: string; language: string; category: string; size: number; lines: number }
export interface Tree { files: TreeFile[]; excluded: Excluded[]; excluded_counts: Record<string, number> }
export interface FileContent extends TreeFile { content: string }

export interface Reference { path: string; start_line?: number; end_line?: number }
export type ExplainKind = "selection" | "file" | "function" | "class" | "algorithm" | "dsa" | "flow" | "complexity" | "dependencies";
export interface Explanation {
  what: string; why: string; steps: { title: string; detail: string }[]; inputs: string[]; outputs: string[];
  related: { name: string; path: string; relation: string }[]; concepts: string[]; improvements: string[];
  time_complexity: string; space_complexity: string; caveats: string[];
  problems: { line: number; severity: "error" | "warning"; title: string; detail: string; fix: string }[];
}
export interface ExplainResult { explanation: Explanation; references: Reference[]; coverage: string; cached: boolean; model: string; path: string; start_line: number; end_line: number; kind: ExplainKind }
export interface ImproveResult { improvement: { suggested_code: string; changes: string[]; advantages: string[]; disadvantages: string[]; caveats: string[] }; original_code: string; model: string; path: string; start_line: number; end_line: number }
export interface ChatMessage { id?: number; role: "user" | "assistant"; content: string; references: Reference[]; coverage?: string; pending?: boolean }
