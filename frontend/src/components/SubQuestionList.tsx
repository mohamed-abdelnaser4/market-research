import type { SubQuestionProgress } from "../types";

interface Props {
  subquestions: SubQuestionProgress[];
}

function statusLabel(status: string): { text: string; active: boolean } {
  switch (status) {
    case "new":
      return { text: "Searching", active: true };
    case "discovered":
      return { text: "Reading sources", active: true };
    case "extracted":
      return { text: "Reading sources", active: true };
    case "synthesized":
    case "exhausted":
      return { text: "Done", active: false };
    default:
      return { text: "Queued", active: false };
  }
}

export default function SubQuestionList({ subquestions }: Props) {
  return (
    <div className="subquestions">
      <span className="eyebrow subquestions-label">Sub-questions</span>
      {subquestions.map((subquestion) => {
        const status = statusLabel(subquestion.status);
        return (
          <div className="subquestion-row" key={subquestion.id}>
            <span className="subquestion-text">{subquestion.text}</span>
            <span className={`subquestion-status${status.active ? " is-active" : ""}`}>
              {status.text}
            </span>
          </div>
        );
      })}
    </div>
  );
}
