import type { ApiConfig, ReportData, ResearchRequest, SubQuestionProgress } from "./types";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export interface StartResponse {
  run_id: string;
  status: string;
}

export interface RunSnapshot {
  run_id: string;
  status: string;
  version: number;
  round?: number;
  subquestions?: SubQuestionProgress[];
  report?: string;
  report_data?: ReportData;
  error?: string;
  unchanged?: boolean;
}

async function readError(response: Response): Promise<ApiError> {
  let detail = `Request failed with status ${response.status}.`;
  try {
    const body = await response.json();
    if (typeof body.detail === "string") {
      detail = body.detail;
    }
  } catch {
    // keep the default message
  }
  return new ApiError(detail, response.status);
}

export async function fetchConfig(): Promise<ApiConfig> {
  const response = await fetch("/api/config");
  if (!response.ok) {
    throw new ApiError("Could not load configuration.", response.status);
  }
  return (await response.json()) as ApiConfig;
}

export async function startResearch(request: ResearchRequest): Promise<StartResponse> {
  const response = await fetch("/api/research", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    throw await readError(response);
  }
  return (await response.json()) as StartResponse;
}

export async function pollRun(runId: string, since?: number): Promise<RunSnapshot> {
  const query = since === undefined ? "" : `?since=${since}`;
  const response = await fetch(`/api/runs/${runId}${query}`);
  if (!response.ok) {
    throw await readError(response);
  }
  return (await response.json()) as RunSnapshot;
}

export async function cancelRun(runId: string): Promise<void> {
  const response = await fetch(`/api/runs/${runId}`, { method: "DELETE" });
  if (!response.ok && response.status !== 404) {
    throw await readError(response);
  }
}
