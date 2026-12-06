// FILE: frontend/components/Markdown.tsx | SMALL, SAFE MARKDOWN FOR ASSISTANT ANSWERS
// Renders what language models write (paragraphs, **bold**, *italic*, `code`, links, nested - / 1. lists, | tables |,
// headings) as React elements. No HTML from the text is ever injected, so an answer cannot run script or change the
// page. Used by Amanat; anything it does not recognise is shown as plain text.
import { Fragment, type ReactNode } from 'react';

const ITEM = /^\s*([-*•]|\d+[.)])\s+/;
const indent = (l: string) => (l.match(/^\s*/)?.[0] ?? '').replace(/\t/g, '    ').length;

function inline(text: string, key = 0): ReactNode[] {
  const out: ReactNode[] = [];
  const rx = /(\*\*([^*]+)\*\*|\*([^*\s][^*]*)\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\))/g;
  let last = 0, m: RegExpExecArray | null, k = key;
  while ((m = rx.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[2]) out.push(<strong key={k++}>{m[2]}</strong>);
    else if (m[3]) out.push(<em key={k++}>{m[3]}</em>);
    else if (m[4]) out.push(<code key={k++}>{m[4]}</code>);
    else if (m[5]) out.push(<a key={k++} href={m[6]} target="_blank" rel="noopener noreferrer">{m[5]}</a>);
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function list(lines: string[], start: number, base: number): [ReactNode, number] {
  const ordered = /^\s*\d/.test(lines[start]);
  const items: ReactNode[][] = [];
  let i = start;
  while (i < lines.length) {
    const l = lines[i];
    if (l.trim() === '') {           // a blank line inside a list continues it if the next line is an item
      if (i + 1 < lines.length && ITEM.test(lines[i + 1]) && indent(lines[i + 1]) >= base) { i++; continue; }
      break;
    }
    if (!ITEM.test(l) || indent(l) < base) break;
    if (indent(l) > base && items.length) {
      const [sub, next] = list(lines, i, indent(l));
      items[items.length - 1].push(<Fragment key={`s${i}`}>{sub}</Fragment>);
      i = next;
      continue;
    }
    items.push([<Fragment key={`t${i}`}>{inline(l.replace(ITEM, ''))}</Fragment>]);
    i++;
  }
  const lis = items.map((c, n) => <li key={n}>{c}</li>);
  return [ordered ? <ol key={`l${start}`}>{lis}</ol> : <ul key={`l${start}`}>{lis}</ul>, i];
}

export default function Markdown({ text, className }: { text: string; className?: string }) {
  const lines = text.replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (l.trim() === '') { i++; continue; }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(l)) { blocks.push(<hr key={i} />); i++; continue; }
    const h = l.match(/^\s*#{1,4}\s+(.*)$/);
    if (h) { blocks.push(<p key={i}><strong>{inline(h[1])}</strong></p>); i++; continue; }
    if (/^\s*\|.*\|\s*$/.test(l) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const cells = (r: string) => r.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
      const head = cells(l);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
      blocks.push(
        <table key={`t${i}`}><thead><tr>{head.map((c, n) => <th key={n}>{inline(c)}</th>)}</tr></thead>
          <tbody>{rows.map((r, n) => <tr key={n}>{r.map((c, m) => <td key={m}>{inline(c)}</td>)}</tr>)}</tbody></table>);
      continue;
    }
    if (ITEM.test(l)) { const [node, next] = list(lines, i, indent(l)); blocks.push(node); i = next; continue; }
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() !== '' && !ITEM.test(lines[i]) && !/^\s*\|/.test(lines[i])
      && !/^\s*#{1,4}\s/.test(lines[i]) && !/^\s*(-{3,}|\*{3,})\s*$/.test(lines[i])) para.push(lines[i++]);
    blocks.push(<p key={`p${i}`}>{para.map((x, n) => <Fragment key={n}>{n > 0 && <br />}{inline(x)}</Fragment>)}</p>);
  }
  return <div className={className} dir="auto">{blocks}</div>;
}
