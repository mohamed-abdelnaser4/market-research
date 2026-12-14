import { Fragment } from "react";

const STEPS = ["Decompose", "Search", "Read", "Synthesize", "Round 2"];

const STATUS = {
  done: "Done",
  active: "In progress",
  queued: "Queued",
} as const;

function stepState(index: number, activeStage: number): keyof typeof STATUS {
  if (index < activeStage) {
    return "done";
  }
  if (index === activeStage) {
    return "active";
  }
  return "queued";
}

interface Props {
  activeStage: number;
}

export default function Stepper({ activeStage }: Props) {
  return (
    <div className="stepper" aria-label="Progress">
      {STEPS.map((label, index) => {
        const state = stepState(index, activeStage);
        return (
          <Fragment key={label}>
            {index > 0 && <span className="stepper-connector" />}
            <div className="stepper-step">
              <span className={`step-circle step-circle-${state}`}>{index + 1}</span>
              <span className="step-label">{label}</span>
              <span className="step-status">{STATUS[state]}</span>
            </div>
          </Fragment>
        );
      })}
    </div>
  );
}
