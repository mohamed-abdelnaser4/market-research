import { groupCitations } from "../citations";
import { sectionTitle } from "../sectionTitle";
import type { Contradiction, ReportData, ReportSource } from "../types";

interface Props {
  data: ReportData;
  onNewBrief: () => void;
}

function parseDate(value: string): Date {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? new Date() : parsed;
}

function longDate(value: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(parseDate(value));
}

function shortDate(value: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(parseDate(value));
}

function roundsPhrase(rounds: number): string {
  const words = ["Zero", "One", "Two", "Three", "Four", "Five"];
  const word = words[rounds] ?? String(rounds);
  return `${word} research round${rounds === 1 ? "" : "s"}.`;
}

function CitationLink({
  number,
  source,
  memory,
}: {
  number: number;
  source?: ReportSource;
  memory: boolean;
}) {
  const marker = (
    <>
      {source ? (
        <a href={`#s${number}`} className="citation-link">
          {number}
        </a>
      ) : (
        number
      )}
      {memory && <span className="memory-mark">†</span>}
    </>
  );
  if (!source) {
    return marker;
  }
  return (
    <span className="citation">
      {marker}
      <span className="citation-popover" role="tooltip">
        <span className="popover-domain">{source.domain}</span>
        <span className="popover-date">Retrieved {shortDate(source.retrieved_at)}</span>
        {source.excerpts[0] && <span className="popover-excerpt">“{source.excerpts[0]}”</span>}
      </span>
    </span>
  );
}

function Narrative({
  text,
  sourcesByNumber,
}: {
  text: string;
  sourcesByNumber: Map<number, ReportSource>;
}) {
  return (
    <>
      {groupCitations(text).map((part, index) =>
        part.type === "citations" ? (
          <sup key={index} className="citation-group">
            {part.entries.map((entry, entryIndex) => (
              <span key={entryIndex}>
                {entryIndex > 0 && ", "}
                <CitationLink
                  number={entry.number}
                  source={sourcesByNumber.get(entry.number)}
                  memory={entry.memory}
                />
              </span>
            ))}
          </sup>
        ) : (
          <span key={index}>{part.text}</span>
        ),
      )}
    </>
  );
}

function ContradictionCallout({ contradiction }: { contradiction: Contradiction }) {
  const bothCited =
    contradiction.number_a > 0 &&
    contradiction.number_b > 0 &&
    contradiction.number_a !== contradiction.number_b;
  return (
    <div className="callout">
      <span className="callout-title">Sources disagree</span>
      <span className="callout-body">
        {bothCited
          ? `Source ${contradiction.number_a} and source ${contradiction.number_b} disagree. `
          : ""}
        {contradiction.reason}
      </span>
    </div>
  );
}

export default function ReportView({ data, onNewBrief }: Props) {
  const sourcesByNumber = new Map(data.sources.map((source) => [source.number, source]));

  async function handleSavePdf() {
    try {
      const [{ pdf }, { default: ReportDocument }] = await Promise.all([
        import("@react-pdf/renderer"),
        import("./ReportDocument"),
      ]);
      const blob = await pdf(<ReportDocument data={data} />).toBlob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `market-brief-${data.idea
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "")
        .slice(0, 60)}.pdf`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch {
      window.print();
    }
  }

  return (
    <>
      <div className="report-topbar no-print">
        <button type="button" className="link-button" onClick={onNewBrief}>
          New brief
        </button>
        <button type="button" className="primary primary-compact" onClick={handleSavePdf}>
          Save as PDF
        </button>
      </div>
      <div className="block-tight">
        <span className="eyebrow report-kicker">Brief · {longDate(data.generated_at)}</span>
        <h1 className="report-title">{data.idea}</h1>
        <p className="report-deck">
          {roundsPhrase(data.rounds)} Every claim links to a source and its quoted excerpt.
        </p>
      </div>
      {data.sections.map((section) => (
        <section className="report-section" key={section.id}>
          <h2>{sectionTitle(section)}</h2>
          <p className="report-body">
            <Narrative text={section.narrative} sourcesByNumber={sourcesByNumber} />
          </p>
          {section.contradictions.map((contradiction, index) => (
            <ContradictionCallout
              key={index}
              contradiction={contradiction}
            />
          ))}
        </section>
      ))}
      {data.not_pursued.length > 0 && (
        <section className="report-section report-section-ruled">
          <h2>Not pursued</h2>
          <p className="report-body">{data.not_pursued.join(" ")}</p>
        </section>
      )}
      <section className="report-section report-section-ruled">
        <h2>Sources</h2>
        <ol className="sources-list">
          {data.sources.map((source) => (
            <li id={`s${source.number}`} key={source.number}>
              <a href={source.url} target="_blank" rel="noreferrer">
                {source.label}
              </a>
              , retrieved {shortDate(source.retrieved_at)}
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}
