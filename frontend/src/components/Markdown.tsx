import type { ReactElement } from "react";

const LONG_CHARS = 400;
const LONG_LINES = 6;

/** Bold, links and simple lists, drawn as elements (never as raw HTML), so a message cannot inject markup. */
export function Markdown({ text }: { text: string }) {
  const lines = text.split("\n");
  const blocks: ReactElement[] = [];
  let items: string[] = [];
  const flush = (at: number) => {
    if (items.length === 0) return;
    blocks.push(
      <ul key={`l${at}`} className="ml-4 list-disc">
        {items.map((item, i) => (
          <li key={i}>{inline(item)}</li>
        ))}
      </ul>,
    );
    items = [];
  };
  lines.forEach((line, i) => {
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    if (bullet) {
      items.push(bullet[1]);
      return;
    }
    flush(i);
    blocks.push(<div key={`p${i}`}>{line.trim() === "" ? <br /> : inline(line.replace(/^#{1,6}\s+/, ""))}</div>);
  });
  flush(lines.length);
  return <>{blocks}</>;
}

function inline(text: string): (string | ReactElement)[] {
  const out: (string | ReactElement)[] = [];
  const pattern = /\*\*([^*]+)\*\*|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) out.push(text.slice(last, match.index));
    out.push(
      match[1] !== undefined ? (
        <strong key={match.index}>{match[1]}</strong>
      ) : (
        <a key={match.index} href={match[3]} target="_blank" rel="noreferrer" className="text-cyan underline">
          {match[2]}
        </a>
      ),
    );
    last = pattern.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

/** The first part of a long message, or the whole when it is short. */
export function preview(text: string): { short: string; long: boolean } {
  const lines = text.split("\n");
  if (text.length <= LONG_CHARS && lines.length <= LONG_LINES) return { short: text, long: false };
  const cut = lines.slice(0, LONG_LINES).join("\n").slice(0, LONG_CHARS);
  return { short: `${cut.trimEnd()}...`, long: true };
}

