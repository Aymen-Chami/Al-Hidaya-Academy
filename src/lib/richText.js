// The formatting an announcement can have, written as text:
//   ## A heading    **bold**    - a bullet    1. a numbered line    [words](https://...)
// backend/app/services/notify/rich_text.py reads it the same way for emails. Keep the two alike.
const LINK = String.raw`\[([^\]\n]+)\]\((https?://[^\s)]+|mailto:[^\s)]+)\)`;
const INLINE = String.raw`\*\*([^\n]+?)\*\*|${LINK}|(https?://[^\s<>"]+)`;
const LINES = [
  ["h", /^##\s+(.+)$/],
  ["ul", /^[-\u2022]\s+(.+)$/],
  ["ol", /^\d{1,3}[.)]\s+(.+)$/],
];

// Pieces of a line: text, { bold: pieces } or { url, words }.
export function parseInline(text) {
  const out = [];
  let at = 0;
  for (const m of text.matchAll(new RegExp(INLINE, "g"))) {
    out.push(text.slice(at, m.index));
    at = m.index + m[0].length;
    if (m[1]) out.push({ bold: parseInline(m[1]) });
    else if (m[3]) out.push({ url: m[3], words: m[2] });
    else {
      const url = m[4].replace(/[.,;:!?)']+$/, ""); // the end of a sentence isn't part of the address
      out.push({ url, words: url }, m[4].slice(url.length));
    }
  }
  out.push(text.slice(at));
  return out.filter((p) => p !== "");
}

// [{ kind: "h" | "p" | "ul" | "ol", lines }]: an empty line ends a paragraph.
export function parseBlocks(text) {
  const blocks = [];
  let fresh = true;
  for (const line of text.replaceAll("\r\n", "\n").split("\n")) {
    if (!line.trim()) {
      fresh = true;
      continue;
    }
    let [kind, content] = ["p", line];
    for (const [name, pattern] of LINES) {
      const m = line.trim().match(pattern);
      if (m) [kind, content] = [name, m[1]];
    }
    const last = blocks.at(-1);
    if (last?.kind === kind && kind !== "h" && !(kind === "p" && fresh)) last.lines.push(content);
    else blocks.push({ kind, lines: [content] });
    fresh = false;
  }
  return blocks;
}

// Just the words, for a short preview.
const words = (pieces) => pieces.map((p) => (typeof p === "string" ? p : p.bold ? words(p.bold) : p.words)).join("");
export const plainText = (text) =>
  parseBlocks(text)
    .map((b) => b.lines.map((l) => words(parseInline(l))).join("\n"))
    .join("\n");
