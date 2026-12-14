import type { ReportSection } from "./types";

const RUBRIC_TITLES: Record<string, string> = {
  customer_problem: "Customer problem",
  market_size: "Market size and growth",
  competitors: "Competitors and substitutes",
  pricing: "Pricing and willingness to pay",
  distribution: "Distribution and acquisition",
  regulatory: "Regulatory and legal risk",
  trends: "Trends",
};

export function sectionTitle(section: ReportSection): string {
  const label = RUBRIC_TITLES[section.rubric_area];
  if (label) {
    return label;
  }
  const firstSentence = section.question.split(/(?<=[.!?])\s/)[0] ?? section.question;
  return firstSentence.length > 90
    ? `${firstSentence.slice(0, 87).trimEnd()}…`
    : firstSentence;
}
