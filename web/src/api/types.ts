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
