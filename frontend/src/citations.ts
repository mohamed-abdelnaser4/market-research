export interface CitationEntry {
  number: number;
  memory: boolean;
}

export type CitationPart =
  | { type: "text"; text: string }
  | { type: "citations"; entries: CitationEntry[] };

export function groupCitations(text: string): CitationPart[] {
  const parts = text.split(/(\[\d+†?\]†?)/g);
  const result: CitationPart[] = [];
  let group: CitationEntry[] = [];
  let pendingSpace = "";
  const flush = () => {
    if (group.length > 0) {
      result.push({ type: "citations", entries: group });
      group = [];
    }
  };
  for (const part of parts) {
    const match = part.match(/^\[(\d+)†?\]†?$/);
    if (match) {
      pendingSpace = "";
      const number = Number(match[1]);
      if (!group.some((entry) => entry.number === number)) {
        group.push({ number, memory: part.includes("†") });
      }
      continue;
    }
    if (group.length > 0 && part.trim() === "") {
      pendingSpace = part;
      continue;
    }
    flush();
    const textPart = pendingSpace + part;
    pendingSpace = "";
    if (textPart) {
      result.push({ type: "text", text: textPart });
    }
  }
  flush();
  return result;
}
