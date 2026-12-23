export type Verdict = "pass" | "regression" | "flaky" | "improved";

export type VerdictFilter = Verdict | "all";

export interface Candidate {
  name: string;
  description: string | null;
  metadata: Record<string, unknown>;
}

export interface VerdictRecord {
  id: string;
  run_id: string;
  scenario_id: string;
  scenario_name: string;
  scenario_version: number;
  verdict: Verdict;
  repeats: number;
  baseline_passed: number;
  candidate_passed: number;
  baseline_pass_rate: number;
  candidate_pass_rate: number;
  flakiness_score: number;
  noise_margin: number;
  reason: string;
  created_at: string;
  updated_at: string;
}

export interface RunSummary {
  id: string;
  project_id: string;
  name: string;
  verdict: Verdict;
  blocks_release: boolean;
  scenario_count: number;
  repeats: number;
  pass_count: number;
  regression_count: number;
  flaky_count: number;
  improved_count: number;
  candidate: Candidate;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface RunDetail extends RunSummary {
  verdicts: VerdictRecord[];
}

export interface RunListResponse {
  items: RunSummary[];
  next_cursor: string | null;
}

export interface ProblemFieldError {
  location: string;
  message: string;
  type: string;
}

export interface ScenarioSummary {
  id: string;
  project_id: string;
  name: string;
  description: string | null;
  tags: string[];
  latest_version: number;
  created_at: string;
  updated_at: string;
}

export interface ScenarioVersionMeta {
  version: number;
  schema_version: number;
  source_trace_id: string | null;
  created_at: string;
}

export interface ScenarioVersionDetail extends ScenarioVersionMeta {
  scenario_id: string;
  yaml: string;
  scenario: Record<string, unknown>;
}

export interface ScenarioDetail extends ScenarioSummary {
  version: ScenarioVersionDetail;
}

export interface ScenarioListResponse {
  items: ScenarioSummary[];
  next_cursor: string | null;
}

export interface ScenarioVersionListResponse {
  items: ScenarioVersionMeta[];
}

export type ScenarioValidationKind =
  "ok" | "too_large" | "invalid_yaml" | "too_deep" | "validation";

export interface ScenarioValidationSummary {
  name: string;
  description: string | null;
  tags: string[];
  user_turns: number;
  checks: number;
  recorded_calls: number;
  read_tools: string[];
  write_tools: string[];
}

export interface ScenarioValidationResponse {
  valid: boolean;
  kind: ScenarioValidationKind;
  message: string | null;
  errors: ProblemFieldError[];
  summary: ScenarioValidationSummary | null;
}

export type JsonValue =
  string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue };

export interface ToolCallRequest {
  id: string;
  name: string;
  arguments: Record<string, JsonValue>;
}

export interface Message {
  role: "system" | "user" | "assistant" | "tool";
  content?: string | null;
  tool_calls?: ToolCallRequest[];
  tool_call_id?: string | null;
  name?: string | null;
}

export interface Usage {
  input_tokens?: number | null;
  output_tokens?: number | null;
  cost_usd?: number | null;
}

export interface ModelCallStep {
  type: "model_call";
  index: number;
  provider: string;
  model: string;
  params?: Record<string, JsonValue>;
  messages: Message[];
  response: Message;
  usage?: Usage | null;
  latency_ms?: number | null;
  started_at?: string | null;
}

export interface ToolCallStep {
  type: "tool_call";
  index: number;
  tool_call_id?: string | null;
  name: string;
  arguments?: Record<string, JsonValue>;
  result?: JsonValue;
  status?: "ok" | "error";
  error?: string | null;
  duration_ms?: number | null;
  started_at?: string | null;
}

export type Step = ModelCallStep | ToolCallStep;

export interface RepeatCheck {
  index: number;
  type: string;
  passed: boolean;
  detail: string;
}

export interface RepeatFlag {
  tool: string;
  arguments: Record<string, JsonValue>;
  reason: string;
  policy: string;
}

export interface RunItemDetail {
  repeat_index: number;
  status: "ok" | "error";
  passed: boolean;
  error: string | null;
  final_answer: string | null;
  step_count: number;
  check_count: number;
  cost_usd: number | null;
  latency_ms: number | null;
  checks: RepeatCheck[];
  flags: RepeatFlag[];
  steps: Step[];
}

export interface RunScenarioComparison {
  run: RunSummary;
  verdict: VerdictRecord;
  baseline: RunItemDetail[];
  candidate: RunItemDetail[];
}

export interface VerdictTotals {
  pass_count: number;
  regression_count: number;
  flaky_count: number;
  improved_count: number;
}

export interface TrendPoint {
  verdict_id: string;
  run_id: string;
  run_name: string;
  candidate_name: string;
  scenario_id: string;
  scenario_name: string;
  scenario_version: number;
  verdict: Verdict;
  blocks_release: boolean;
  quarantined: boolean;
  repeats: number;
  baseline_passed: number;
  candidate_passed: number;
  baseline_pass_rate: number;
  candidate_pass_rate: number;
  flakiness_score: number;
  noise_margin: number;
  reason: string;
  created_at: string;
}

export interface ScenarioTrendsResponse {
  scenario: ScenarioSummary;
  totals: VerdictTotals;
  total: number;
  items: TrendPoint[];
  next_cursor: string | null;
}

export interface ScenarioTrendSummary {
  scenario: ScenarioSummary;
  latest_at: string;
  total: number;
  totals: VerdictTotals;
  latest: TrendPoint;
  recent: TrendPoint[];
}

export interface TrendListResponse {
  items: ScenarioTrendSummary[];
  next_cursor: string | null;
}
