import { useEffect, useRef, useState } from "react";
import { ApiError, fetchConfig, streamResearch } from "./api";
import ReportView from "./components/ReportView";
import RunningView from "./components/RunningView";
import StartView from "./components/StartView";
import type {
  ApiConfig,
  ReportData,
  ResearchRequest,
  RunProgress,
  StatusData,
} from "./types";

type Phase = "start" | "running" | "report";

function stageFor(progress: RunProgress): number {
  if (progress.round > 1) {
    return 4;
  }
  if (progress.subquestions.length === 0) {
    return 0;
  }
  const statuses = progress.subquestions.map((subquestion) => subquestion.status);
  if (statuses.some((status) => status === "new")) {
    return 1;
  }
  if (statuses.some((status) => status === "discovered")) {
    return 2;
  }
  if (statuses.every((status) => ["extracted", "exhausted", "synthesized"].includes(status))) {
    return 3;
  }
  return 0;
}

function mergeProgress(previous: RunProgress, data: StatusData): RunProgress {
  const round = data.round ?? previous.round;
  let subquestions = previous.subquestions;
  if (data.subquestions && data.subquestions.length > 0) {
    const byId = new Map(subquestions.map((item) => [item.id, item]));
    for (const item of data.subquestions) {
      const existing = byId.get(item.id);
      byId.set(item.id, {
        id: item.id,
        text: item.text || existing?.text || "",
        status: item.status,
      });
    }
    subquestions = [...byId.values()];
  }
  const next: RunProgress = { round, activeStage: previous.activeStage, subquestions };
  next.activeStage = Math.max(previous.activeStage, stageFor(next));
  return next;
}

export default function App() {
  const [config, setConfig] = useState<ApiConfig | null>(null);
  const [configError, setConfigError] = useState("");
  const [phase, setPhase] = useState<Phase>("start");
  const [progress, setProgress] = useState<RunProgress>({
    round: 1,
    activeStage: 0,
    subquestions: [],
  });
  const [idea, setIdea] = useState("");
  const [report, setReport] = useState<ReportData | null>(null);
  const [error, setError] = useState("");
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    fetchConfig()
      .then(setConfig)
      .catch((err: unknown) =>
        setConfigError(err instanceof Error ? err.message : "Could not load configuration."),
      );
  }, []);

  async function startResearch(request: ResearchRequest) {
    setIdea(request.idea);
    setProgress({ round: 1, activeStage: 0, subquestions: [] });
    setReport(null);
    setError("");
    setPhase("running");
    const controller = new AbortController();
    controllerRef.current = controller;
    try {
      await streamResearch(
        request,
        (event) => {
          if (event.event === "status") {
            setProgress((previous) => mergeProgress(previous, event.data));
          } else if (event.event === "report") {
            if (event.data.report_data) {
              setReport(event.data.report_data);
              setPhase("report");
            } else {
              setError("The agent returned a report in an unsupported format.");
              setPhase("start");
            }
          } else if (event.event === "error") {
            setError(event.data.message);
            setPhase("start");
          }
        },
        controller.signal,
      );
    } catch (err) {
      if (controller.signal.aborted) {
        return;
      }
      if (err instanceof ApiError) {
        setError(
          err.status === 429 ? `Rate limited or too many runs: ${err.message}` : err.message,
        );
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("The run failed.");
      }
      setPhase("start");
    } finally {
      if (controllerRef.current === controller) {
        controllerRef.current = null;
      }
    }
  }

  function cancelRun() {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setPhase("start");
  }

  function newBrief() {
    setPhase("start");
    setReport(null);
    setError("");
  }

  const minutesUntilStop = config
    ? Math.round(config.limits.run_timeout_seconds / 60)
    : 10;

  return (
    <div className={`screen${phase === "report" ? " screen-report" : ""}`}>
      <div className="column">
        {phase === "start" && config && (
          <StartView config={config} onSubmit={startResearch} error={error} />
        )}
        {phase === "running" && config && (
          <RunningView
            idea={idea}
            progress={progress}
            roundsTotal={config.defaults.max_rounds}
            minutesUntilStop={minutesUntilStop}
            onCancel={cancelRun}
          />
        )}
        {phase === "report" && report && (
          <ReportView data={report} onNewBrief={newBrief} />
        )}
        {!config && !configError && <p className="disclosure">Loading…</p>}
        {configError && <p className="error-line">{configError}</p>}
      </div>
    </div>
  );
}
