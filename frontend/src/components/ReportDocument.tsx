import { Document, Link, Page, StyleSheet, Text, View } from "@react-pdf/renderer";
import { groupCitations } from "../citations";
import { sectionTitle } from "../sectionTitle";
import type { ReportData } from "../types";

const styles = StyleSheet.create({
  page: {
    backgroundColor: "#FBF8F2",
    color: "#1F1B16",
    fontFamily: "Times-Roman",
    fontSize: 10.5,
    paddingTop: 56,
    paddingHorizontal: 56,
    paddingBottom: 64,
    lineHeight: 1.45,
  },
  kicker: {
    fontFamily: "Helvetica",
    fontSize: 8,
    fontWeight: 600,
    letterSpacing: 1.2,
    color: "#6B645A",
    textTransform: "uppercase",
    marginBottom: 10,
  },
  title: {
    fontFamily: "Times-Bold",
    fontSize: 26,
    lineHeight: 1.12,
    marginBottom: 8,
  },
  deck: {
    fontFamily: "Times-Italic",
    fontSize: 12,
    color: "#4A443B",
    marginBottom: 22,
  },
  section: {
    marginBottom: 18,
  },
  h2: {
    fontFamily: "Times-Bold",
    fontSize: 15,
    marginBottom: 6,
  },
  body: {
    fontSize: 10.5,
    lineHeight: 1.5,
  },
  citation: {
    fontFamily: "Helvetica",
    fontSize: 7,
    verticalAlign: "super",
    color: "#1F3A5F",
  },
  callout: {
    backgroundColor: "#FBF1DC",
    borderWidth: 1,
    borderColor: "#E8CF9E",
    borderRadius: 4,
    padding: 10,
    marginTop: 8,
  },
  calloutTitle: {
    fontFamily: "Helvetica",
    fontSize: 9,
    fontWeight: 600,
    color: "#7A4B00",
    marginBottom: 4,
  },
  calloutBody: {
    fontSize: 10,
    lineHeight: 1.4,
  },
  ruled: {
    borderTopWidth: 1,
    borderTopColor: "#E3DCCD",
    paddingTop: 12,
  },
  sourceItem: {
    fontSize: 9,
    lineHeight: 1.6,
    color: "#4A443B",
    marginBottom: 2,
  },
  sourceLink: {
    color: "#1F3A5F",
    textDecoration: "none",
  },
});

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
  return `${words[rounds] ?? String(rounds)} research round${rounds === 1 ? "" : "s"}.`;
}

function Narrative({ text }: { text: string }) {
  return (
    <Text style={styles.body}>
      {groupCitations(text).map((part, index) =>
        part.type === "citations" ? (
          <Text key={index} style={styles.citation}>
            {part.entries
              .map((entry, entryIndex) => `${entryIndex > 0 ? ", " : ""}${entry.number}${entry.memory ? "†" : ""}`)
              .join("")}
          </Text>
        ) : (
          part.text
        ),
      )}
    </Text>
  );
}

export default function ReportDocument({ data }: { data: ReportData }) {
  return (
    <Document title={data.idea} author="Market Brief" subject="Market research brief">
      <Page size="A4" style={styles.page} wrap>
        <Text style={styles.kicker}>Brief · {longDate(data.generated_at)}</Text>
        <Text style={styles.title}>{data.idea}</Text>
        <Text style={styles.deck}>
          {roundsPhrase(data.rounds)} Every claim links to a source and its quoted excerpt.
        </Text>
        {data.sections.map((section) => (
          <View key={section.id} style={styles.section}>
            <Text style={styles.h2}>{sectionTitle(section)}</Text>
            <Narrative text={section.narrative} />
            {section.contradictions.map((contradiction, index) => (
              <View key={index} style={styles.callout}>
                <Text style={styles.calloutTitle}>SOURCES DISAGREE</Text>
                <Text style={styles.calloutBody}>
                  {contradiction.number_a > 0 &&
                  contradiction.number_b > 0 &&
                  contradiction.number_a !== contradiction.number_b
                    ? `Source ${contradiction.number_a} and source ${contradiction.number_b} disagree. `
                    : ""}
                  {contradiction.reason}
                </Text>
              </View>
            ))}
          </View>
        ))}
        {data.not_pursued.length > 0 && (
          <View style={[styles.section, styles.ruled]}>
            <Text style={styles.h2}>Not pursued</Text>
            <Text style={styles.body}>{data.not_pursued.join(" ")}</Text>
          </View>
        )}
        <View style={[styles.section, styles.ruled]}>
          <Text style={styles.h2}>Sources</Text>
          {data.sources.map((source) => (
            <Text key={source.number} style={styles.sourceItem}>
              {source.number}.{" "}
              <Link src={source.url} style={styles.sourceLink}>
                {source.label}
              </Link>
              , retrieved {shortDate(source.retrieved_at)}
            </Text>
          ))}
        </View>
      </Page>
    </Document>
  );
}
