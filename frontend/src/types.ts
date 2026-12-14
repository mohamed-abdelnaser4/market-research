export interface RunLimits {
  max_rounds: number;
  max_subquestions: number;
  max_sources_per_subquestion: number;
}

export interface ApiConfig {
  defaults: RunLimits;
  ceilings: RunLimits;
  available: boolean;
  max_idea_chars: number;
  limits: {
    per_ip_per_hour: number;
    per_ip_per_day: number;
    max_concurrent_runs: number;
    run_timeout_seconds: number;
  };
}

export interface ResearchRequest {
  idea: string;
  target_customer?: string;
  geography?: string;
  rounds?: number;
  subquestions?: number;
  sources_per_subquestion?: number;
}

export interface SubQuestionProgress {
  id: string;
  text: string;
  status: string;
}

export interface StatusData {
  node: string;
  message: string;
  round?: number;
  subquestions?: SubQuestionProgress[];
}

export interface Contradiction {
  claim_a: string;
  claim_b: string;
  number_a: number;
  number_b: number;
  reason: string;
}

export interface ReportSection {
  id: string;
  rubric_area: string;
  question: string;
  narrative: string;
  contradictions: Contradiction[];
  open_questions: string[];
}

export interface ReportSource {
  number: number;
  title: string;
  url: string;
  label: string;
  domain: string;
  retrieved_at: string;
  excerpts: string[];
}

export interface ReportData {
  idea: string;
  target_customer: string;
  geography: string;
  generated_at: string;
  rounds: number;
  sections: ReportSection[];
  not_pursued: string[];
  sources: ReportSource[];
  cited_source_numbers: number[];
}

export type StreamEvent =
  | { event: "status"; data: StatusData }
  | { event: "report"; data: { report: string; report_data?: ReportData } }
  | { event: "done"; data: { run_id: string } }
  | { event: "error"; data: { message: string } };

export interface RunProgress {
  round: number;
  activeStage: number;
  subquestions: SubQuestionProgress[];
}
