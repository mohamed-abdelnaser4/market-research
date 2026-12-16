import { useEffect, useState } from "react";
import { ApiError, cancelRun, fetchConfig, pollRun, startResearch } from "./api";
import ReportView from "./components/ReportView";
import RunningView from "./components/RunningView";
import StartView from "./components/StartView";
import type { ApiConfig, ReportData, ResearchRequest, RunProgress } from "./types";

type Phase = "start" | "running" | "report";

const EMPTY_PROGRESS: RunProgress = { round: 1, activeStage: 0, subquestions: [] };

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

export default function App() {
  const [config, setConfig] = useState<ApiConfig | null>(null);
  const [configError, setConfigError] = useState("");
  const [phase, setPhase] = useState<Phase>("start");
  const [runId, setRunId] = useState<string | null>(null);
  const [progress, setProgress] = useState<RunProgress>(EMPTY_PROGRESS);
  const [idea, setIdea] = useState("");
  const [report, setReport] = useState<ReportData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchConfig()
      .then(setConfig)
      .catch((err: unknown) =>
        setConfigError(err instanceof Error ? err.message : "Could not load configuration."),
      );
  }, []);

  useEffect(() => {
    if (phase !== "running" || !runId) {
      return;
    }
    let stopped = false;
    let version = -1;
    let timer: number | undefined;
    const tick = async () => {
      try {
        const snapshot = await pollRun(runId, version);
        if (stopped || snapshot.unchanged) {
          return;
        }
        version = snapshot.version;
        const subquestions = snapshot.subquestions ?? [];
        const round = snapshot.round ?? 1;
        setProgress({
          round,
          subquestions,
          activeStage: stageFor({ round, subquestions, activeStage: 0 }),
        });
        if (snapshot.status === "completed") {
          stopped = true;
          if (snapshot.report_data) {
            setReport(snapshot.report_data);
            setPhase("report");
          } else {
            setError("The agent returned a report in an unsupported format.");
            setPhase("start");
          }
        } else if (snapshot.status === "failed" || snapshot.status === "cancelled") {
          stopped = true;
          setError(
            snapshot.error ||
              (snapshot.status === "cancelled" ? "The run was cancelled." : "The run failed."),
          );
          setPhase("start");
        }
      } catch {
        // transient network error: keep polling
      } finally {
        if (!stopped) {
          timer = window.setTimeout(tick, 1000);
        }
      }
    };
    void tick();
    return () => {
      stopped = true;
      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
    };
  }, [phase, runId]);

  async function startResearchRun(request: ResearchRequest) {
    setIdea(request.idea);
    setProgress(EMPTY_PROGRESS);
    setReport(null);
    setError("");
    try {
      const started = await startResearch(request);
      setRunId(started.run_id);
      setPhase("running");
    } catch (err) {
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
    }
  }

  async function cancelRunHandler() {
    if (runId) {
      try {
        await cancelRun(runId);
      } catch {
        // stop polling anyway
      }
    }
    setRunId(null);
    setPhase("start");
  }

  function newBrief() {
    setRunId(null);
    setPhase("start");
    setReport(null);
    setError("");
  }

  const minutesUntilStop = config ? Math.round(config.limits.run_timeout_seconds / 60) : 20;

  return (
    <div className={`screen${phase === "report" ? " screen-report" : ""}`}>
      <div className="column">
        {phase === "start" && config && (
          <StartView config={config} onSubmit={startResearchRun} error={error} />
        )}
        {phase === "running" && config && (
          <RunningView
            idea={idea}
            progress={progress}
            roundsTotal={config.defaults.max_rounds}
            minutesUntilStop={minutesUntilStop}
            onCancel={cancelRunHandler}
          />
        )}
        {phase === "report" && report && <ReportView data={report} onNewBrief={newBrief} />}
        {!config && !configError && <p className="disclosure">Loading…</p>}
        {configError && <p className="error-line">{configError}</p>}
      </div>
    </div>
  );
}
