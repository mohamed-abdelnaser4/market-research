import type { ApiConfig, ResearchRequest, StreamEvent } from "./types";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function fetchConfig(): Promise<ApiConfig> {
  const response = await fetch("/api/config");
  if (!response.ok) {
    throw new ApiError("Could not load configuration.", response.status);
  }
  return (await response.json()) as ApiConfig;
}

function parseBlock(block: string): StreamEvent | null {
  let event = "message";
  const dataLines: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) {
      event = line.slice("event:".length).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice("data:".length).trim());
    }
  }
  if (dataLines.length === 0) {
    return null;
  }
  const data = JSON.parse(dataLines.join("\n"));
  return { event, data } as StreamEvent;
}

export async function streamResearch(
  request: ResearchRequest,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/research", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
    signal,
  });
  if (!response.ok || !response.body) {
    let detail = `Request failed with status ${response.status}.`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // keep the default message
    }
    throw new ApiError(detail, response.status);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    let separator = buffer.indexOf("\n\n");
    while (separator !== -1) {
      const block = buffer.slice(0, separator);
      buffer = buffer.slice(separator + 2);
      const parsed = parseBlock(block);
      if (parsed) {
        onEvent(parsed);
      }
      separator = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) {
    const parsed = parseBlock(buffer);
    if (parsed) {
      onEvent(parsed);
    }
  }
}
