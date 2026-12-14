import type { RunProgress } from "../types";
import HeaderBar from "./HeaderBar";
import Stepper from "./Stepper";
import SubQuestionList from "./SubQuestionList";

interface Props {
  idea: string;
  progress: RunProgress;
  roundsTotal: number;
  minutesUntilStop: number;
  onCancel: () => void;
}

export default function RunningView({
  idea,
  progress,
  roundsTotal,
  minutesUntilStop,
  onCancel,
}: Props) {
  const visibleSubquestions = progress.subquestions.filter((subquestion) =>
    progress.round === 1
      ? !/^sq-r\d+-/.test(subquestion.id)
      : subquestion.id.startsWith(`sq-r${progress.round}-`),
  );
  return (
    <>
      <HeaderBar />
      <div className="block-tight block-running">
        <span className="eyebrow">
          Round {progress.round} of {roundsTotal}
        </span>
        <h1 className="running-heading">Researching: {idea}</h1>
      </div>
      <Stepper activeStage={progress.activeStage} />
      <SubQuestionList subquestions={visibleSubquestions} />
      <div className="action-row">
        <button type="button" className="secondary" onClick={onCancel}>
          Cancel run
        </button>
        <span className="helper">
          You can leave this tab open. Runs stop after {minutesUntilStop} minutes.
        </span>
      </div>
    </>
  );
}
