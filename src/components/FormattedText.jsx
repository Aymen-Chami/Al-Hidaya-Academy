// Shows text with the announcement formatting (see lib/richText.js). It builds elements, never raw HTML,
// so nothing anyone types can do more than that.
import { Fragment } from "react";
import { parseBlocks, parseInline } from "../lib/richText";

const Inline = ({ pieces }) =>
  pieces.map((p, i) =>
    typeof p === "string" ? (
      p
    ) : p.bold ? (
      <strong key={i}>
        <Inline pieces={p.bold} />
      </strong>
    ) : (
      <a key={i} href={p.url} target="_blank" rel="noopener noreferrer">
        {p.words}
      </a>
    ),
  );

export default function FormattedText({ text }) {
  return (
    <div className="formatted">
      {parseBlocks(text).map(({ kind, lines }, i) => {
        if (kind === "h") {
          return (
            <h3 key={i} dir="auto">
              <Inline pieces={parseInline(lines[0])} />
            </h3>
          );
        }
        if (kind === "p") {
          return (
            <p key={i} dir="auto">
              {lines.map((line, n) => (
                <Fragment key={n}>
                  {n > 0 && <br />}
                  <Inline pieces={parseInline(line)} />
                </Fragment>
              ))}
            </p>
          );
        }
        const List = kind;
        return (
          <List key={i}>
            {lines.map((line, n) => (
              <li key={n} dir="auto">
                <Inline pieces={parseInline(line)} />
              </li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
