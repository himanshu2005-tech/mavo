import katex from "katex";
import { ActionLog, isActionLog } from "./ActionLog";
import "katex/dist/katex.min.css";
import React, { type ReactNode } from "react";
import { useMemo, useState } from "react";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { escapeLatex, jsonAsReadable, latexCell, normalizeReportMarkup } from "../lib/reportFormat";
import { plainText } from "../lib/plainWords";

/* An agent writes its result as plain text with light markdown. This turns it into a small,
   tidy report: headings, notes, lists, tables, and records ("**Job Title:** ..." lines) shown as
   cards. Source markup is never injected as HTML; links open only on a user click. */

export type Block =
  | { kind: "heading"; level: number; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "callout"; label: string; text: string; items?: string[] }
  | { kind: "stat"; label: string; value: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "records"; records: ReportRecord[] }
  | { kind: "table"; head: string[]; rows: string[][] }
  | { kind: "math"; tex: string }
  | { kind: "rule" };

/* LaTeX: KaTeX turns the TeX into markup itself (trust off, so no links, URLs or HTML from the
   TeX survive), which is the one place a report is given generated markup. */
function tex(source: string, display: boolean): string {
  return katex.renderToString(source, { displayMode: display, throwOnError: false, trust: false, strict: "ignore", output: "htmlAndMathml", maxExpand: 1000, maxSize: 10 });
}

/** A LaTeX tabular as a table: rows split on \\, cells on &, rules (\hline...) dropped. */
function tabular(body: string): Block {
  const inner = body.replace(/^[\s\S]*?\\begin\{tabular\*?\}(\{[^}]*\})?(\{[^}]*\})?/, "").replace(/\\end\{tabular\*?\}[\s\S]*$/, "");
  const rows = inner.split(/\\\\/).map(r => r.replace(/\\(hline|toprule|midrule|bottomrule|cline\{[^}]*\})/g, "").trim()).filter(Boolean)
    .map(r => cellsOf(r).map(c => latexCell(c)));
  return { kind: "table", head: rows[0] ?? [], rows: rows.slice(1) };
}

/** A tabular row's cells: split on &, but not \& or an & inside braces, such as a link's
 *  address (BBC links carry "?at_medium=RSS&at_campaign=rss"). */
export function cellsOf(row: string): string[] {
  const out: string[] = [];
  let depth = 0, start = 0;
  for (let i = 0; i < row.length; i++) {
    const c = row[i];
    if (c === "\\") { i += 1; continue; }
    if (c === "{") depth += 1;
    else if (c === "}") depth = Math.max(0, depth - 1);
    else if (c === "&" && depth === 0) { out.push(row.slice(start, i)); start = i + 1; }
  }
  out.push(row.slice(start));
  return out;
}

/** A table of news or links (a Headline/Title column and a Source, Date or Summary column) reads
 *  better as a list of stories: the headline, its one line, then where and when in small type. */
export function storyColumns(head: string[]) {
  const find = (re: RegExp) => head.findIndex(h => re.test(h.trim()));
  const title = find(/^(headline|title|story|article)s?$/i);
  const summary = find(/^(summary|gist|why it matters|what happened|description)$/i);
  const meta = head.map((_, i) => i).filter(i => i !== title && i !== summary && /^(source|outlet|publisher|site|date|time|when|published)$/i.test(head[i].trim()));
  return title >= 0 && (summary >= 0 || meta.length) ? { title, summary, meta } : null;
}

const MATH_OPEN = /^\s*(\$\$|\\\[|\\begin\{(equation|align|gather|multline|tabular|array|matrix|pmatrix|bmatrix|cases)\*?\})/;

/** A math or table block that starts at line i: the block and the index of its last line. */
function mathBlock(lines: string[], i: number): [Block, number] | null {
  const open = MATH_OPEN.exec(lines[i]);
  if (!open) return null;
  const close = open[1] === "$$" ? "$$" : open[1] === "\\[" ? "\\]" : `\\end{${open[2]}`;
  // The first line counts from after its opening; later lines whole. No close: up to the end.
  const after = lines[i].slice(lines[i].indexOf(open[1]) + open[1].length);
  let j = i;
  if (!after.includes(close)) {
    j = i + 1;
    while (j < lines.length && !lines[j].includes(close)) j += 1;
    j = Math.min(j, lines.length - 1);
  }
  const text = lines.slice(i, j + 1).join("\n");
  if (open[2] === "tabular") return [tabular(text), j];
  const body = open[1] === "$$" ? text.trim().replace(/^\$\$/, "").replace(/\$\$\s*$/, "") : open[1] === "\\[" ? text.trim().replace(/^\\\[/, "").replace(/\\\]\s*$/, "") : text.trim();
  return [{ kind: "math", tex: body.trim() }, j];
}

// Inline math: \( ... \), or $ ... $ only when it really is maths ("$0.15 and $3.40" is money).
const INLINE_MATH = /\\\((.+?)\\\)|\$(?!\s)([^$\n]*?[\\^_{][^$\n]*?)(?<!\s)\$(?!\d)/g;

export interface ReportRecord { title: string; fields: { label: string; value: string }[] }

const CALLOUT = /^(?:\*\*)?(note|please note|warning|heads up|tip)(?:\*\*)?\s*[:\-–]\s*(.*)$/i;
const FIELD = /^\s*(?:[-*•]\s+|\d+[.)]\s+)?(?:\*{1,2}([^*:]{1,48}?):?\*{1,2}:?|([A-Za-z][A-Za-z0-9 /&'’()-]{0,40}?):)\s+(.+?)\s*$/;
const ITEM = /^(\s*)([-*•]|\d+[.)])\s+(.*)$/;
const TITLE_KEYS = /^(title|name|job title|role|subject|company|item|task|event|headline)$/i;

function fieldOf(line: string): { label: string; value: string } | null {
  const m = FIELD.exec(line);
  if (!m) return null;
  const label = (m[1] ?? m[2]).trim();
  return label ? { label, value: m[3].trim() } : null;
}

const isTableLine = (line: string) => /^\s*\|.*\|\s*$/.test(line);
const isDivider = (line: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);
const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());

// A group name on its own line ("**Important**", "FYI:"), or followed by a colon and its content.
const GROUP = /^\s*(?:#{1,4}\s*)?\**\s*(important|needs a reply|needs your reply|fyi|for your information)\s*\**\s*(?::\s*\**\s*(.*?)\s*\**)?\s*$/i;
const NOTHING = /^\(?\s*(none|nothing|n\/a|-)\s*\)?\.?$/i;

/** What a report says, without what only the worker needs: its "Next:" plan, groups with
 *  nothing in them ("Needs a reply: (None)"), and stray markdown ("**" on its own). A group name
 *  ("**Important:**") is a heading, not a warning. */
/** A thinking model's reasoning, or a stray tag of it ("…Tonight (Nov 12):</think>]"), is never
 *  part of a report: also for results saved before Mavo removed them. */
export function withoutThinking(text: string): string {
  return text.replace(/<think(?:ing)?>[\s\S]*?<\/think(?:ing)?>\s*/gi, "").replace(/[ \t]*<\/?think(?:ing)?>\]?/gi, "");
}

export function tidyReport(text: string): string {
  const out: string[] = [];
  for (const line of normalizeReportMarkup(jsonAsReadable(withoutThinking(text))).replace(/\r\n?/g, "\n").split("\n")) {
    if (/^\s*next\s*:/i.test(line)) continue;
    if (/^\s*\*{1,3}\s*$/.test(line)) continue;
    const group = GROUP.exec(line);
    if (group) {
      const rest = group[2] ?? "";
      if (NOTHING.test(rest)) continue;
      const name = group[1].toUpperCase() === "FYI" ? "FYI" : group[1][0].toUpperCase() + group[1].slice(1).toLowerCase();
      out.push(`#### ${name}`);
      if (rest) out.push(rest);
      continue;
    }
    out.push(line);
  }
  // A group with nothing under it (the next line is another group, a note, or the end) goes too.
  const empty = (i: number) => {
    const next = out.slice(i + 1).find(l => l.trim()) ?? "#### ";
    return next.startsWith("#### ") || CALLOUT.test(next.trim());
  };
  return out.filter((line, i) => !(line.startsWith("#### ") && empty(i))).join("\n").trim();
}

// The answer itself, when a report opens with it: "Credits left: $0.50", "Status: Operational".
const STAT = /^\s*(?:\*\*)?([A-Za-z][^:*\n]{1,40}?)(?:\*\*)?\s*:\s*(?:\*\*)?([^*\n]{1,40}?)(?:\*\*)?\s*$/;
const NOT_STAT = /^(note|please note|warning|heads up|tip|next|source|sources|link|url|from|to|subject|date)$/i;

/** The report's opening "Label: value" line, as the answer to show big; null when it is not one
 *  (a long sentence, a link, a note, or the first field of a record). */
export function statOf(line: string): { label: string; value: string } | null {
  // A link ("https://...") or maths ("$$a^2$$") is never an answer to show big.
  if (line.includes("://") || /\b\d{1,2}:\d{2}\b|\$\$|\\\(|\\\[/.test(line)) return null;
  const m = STAT.exec(line);
  // "Aditya · Re: Roadmap" (who · subject) is a heading, not an answer.
  if (!m || NOT_STAT.test(m[1].trim()) || m[1].includes("·")) return null;
  const value = m[2].trim().replace(/\.$/, "");
  if (/https?:\/\//.test(value) || !(/\d/.test(value) || value.split(/\s+/).length <= 3)) return null;
  return { label: m[1].trim(), value };
}

export function parseReport(text: string): Block[] {
  const lines = tidyReport(text).split("\n");
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  const flush = () => { if (paragraph.length) { blocks.push({ kind: "paragraph", text: paragraph.join(" ") }); paragraph = []; } };

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    if (!line.trim()) { flush(); continue; }
    // The answer first, big: only as the report's very first line, never inside a list.
    if (!blocks.length && !paragraph.length && !ITEM.test(line) && statOf(line)) { blocks.push({ kind: "stat", ...statOf(line)! }); continue; }
    const math = mathBlock(lines, i);
    if (math) { flush(); blocks.push(math[0]); i = math[1]; continue; }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) { flush(); blocks.push({ kind: "heading", level: heading[1].length, text: heading[2].replace(/\*\*/g, "") }); continue; }
    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) { flush(); blocks.push({ kind: "rule" }); continue; }

    if (isTableLine(line) && i + 1 < lines.length && isDivider(lines[i + 1])) {
      flush();
      const head = cells(line); const rows: string[][] = [];
      i += 2;
      while (i < lines.length && isTableLine(lines[i])) { rows.push(cells(lines[i])); i += 1; }
      i -= 1;
      blocks.push({ kind: "table", head, rows });
      continue;
    }

    if (ITEM.test(line)) {
      flush();
      // Gather the whole list, each item with the lines indented under it.
      const items: { ordered: boolean; lines: string[] }[] = [];
      while (i < lines.length) {
        const current = lines[i];
        const m = ITEM.exec(current);
        if (m && (items.length === 0 || m[1].length < 2)) { items.push({ ordered: /\d/.test(m[2]), lines: [m[3]] }); }
        else if (!current.trim()) {
          // Blank lines end the list unless the next real line carries on with another item.
          let k = i + 1;
          while (k < lines.length && !lines[k].trim()) k += 1;
          if (k < lines.length && ITEM.test(lines[k]) && (ITEM.exec(lines[k])?.[1].length ?? 0) < 2) { i = k; continue; }
          break;
        } else if (items.length && /^\s+\S/.test(current)) { items[items.length - 1].lines.push(current.trim().replace(/^[-*•]\s+/, "")); }
        else break;
        i += 1;
      }
      i -= 1;
      const records = items.map(item => recordOf(item.lines));
      if (records.length && records.every(Boolean)) blocks.push({ kind: "records", records: records as ReportRecord[] });
      else blocks.push({ kind: "list", ordered: items[0].ordered, items: items.map(item => item.lines.join("\n")) });
      continue;
    }

    const callout = CALLOUT.exec(line.trim());
    if (callout) {
      flush();
      const block: Block = { kind: "callout", label: callout[1].replace(/^./, c => c.toUpperCase()), text: callout[2] };
      // "Please note:" with nothing after the colon introduces the list under it: keep them together.
      if (!block.text.trim()) {
        const items: string[] = [];
        while (i + 1 < lines.length && ITEM.test(lines[i + 1])) { i += 1; items.push(ITEM.exec(lines[i])![3].trim()); }
        if (items.length) block.items = items;
      }
      blocks.push(block);
      continue;
    }
    paragraph.push(line.trim());
  }
  flush();
  return blocks;
}

/** An item is a record when every one of its lines is a "label: value" pair. */
function recordOf(lines: string[]): ReportRecord | null {
  const fields = lines.map(fieldOf);
  if (fields.length < 2 || fields.some(f => !f)) return null;
  const list = fields as { label: string; value: string }[];
  const titleAt = Math.max(0, list.findIndex(f => TITLE_KEYS.test(f.label)));
  const rest = list.filter((_, index) => index !== titleAt);
  return { title: list[titleAt].value, fields: rest };
}

/** **bold**, *italic*, `code`, inline maths and explicitly clicked source links. */
export function inline(text: string): ReactNode[] {
  if (!/\\\(|\$/.test(text)) return markup(text);
  const out: ReactNode[] = [];
  let last = 0; let m: RegExpExecArray | null;
  INLINE_MATH.lastIndex = 0;
  while ((m = INLINE_MATH.exec(text))) {
    if (m.index > last) out.push(...markup(text.slice(last, m.index)));
    out.push(<span key={"m" + m.index} className="report-tex" dangerouslySetInnerHTML={{ __html: tex(m[1] ?? m[2], false) }} />);
    last = INLINE_MATH.lastIndex;
  }
  if (last < text.length) out.push(...markup(text.slice(last)));
  return out;
}

function markup(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const pattern = /\*\*([^*]+)\*\*|\*([^*\s][^*]*?)\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g;
  let last = 0; let n = 0; let m: RegExpExecArray | null;
  while ((m = pattern.exec(text))) {
    if (m.index > last) out.push(plainText(text.slice(last, m.index)));
    if (m[1] !== undefined) out.push(<strong key={n++}>{plainText(m[1])}</strong>);
    else if (m[2] !== undefined) out.push(<em key={n++}>{plainText(m[2])}</em>);
    else if (m[3] !== undefined) out.push(<code key={n++}>{m[3]}</code>);
    else out.push(<ReportLink key={n++} url={m[5]} label={m[4]} />);
    last = pattern.lastIndex;
  }
  if (last < text.length) out.push(plainText(text.slice(last)));
  return out;
}

export function reportLinkUrl(value: string): string | null {
  try {
    if (value.length > 8192 || /[\u0000-\u0020\u007f\\]/.test(value)) return null;
    const url = new URL(value);
    const host = url.hostname.toLowerCase().replace(/\.$/, '');
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password ||
      !host.includes('.') || host === 'localhost' || /\.(?:localhost|local|internal|lan)$/.test(host) ||
      /^127\.|^10\.|^192\.168\.|^169\.254\.|^172\.(?:1[6-9]|2\d|3[01])\.|^0\./.test(host) ||
      host.startsWith('[') || (url.port && !['80','443'].includes(url.port))) return null;
    return url.href;
  } catch { return null; }
}

export function ReportLink({url, label}: {url: string; label: string}) {
  const [error, setError] = useState(false);
  const safe = reportLinkUrl(url);
  if (!safe) return <span className="report-link" title="This link cannot be opened safely">{label}</span>;
  return <><a className="report-link" href={safe} target="_blank" rel="noopener noreferrer" title={safe}
    onClick={async event => {
      if (!isTauri()) return;
      event.preventDefault();
      try { await invoke('open_report_url', {url: safe}); setError(false); }
      catch { setError(true); }
    }}>{label}</a>{error && <small role="status"> Could not open the source. Copy its link and try your browser.</small>}</>;
}

/** A real, safe LaTeX document, generated from the same complete visible report. */
export function reportLatex(text: string): string {
  const body = parseReport(text).map(block => {
    switch (block.kind) {
      case 'heading': return `\\${block.level === 1 ? 'section' : block.level === 2 ? 'subsection' : 'subsubsection'}*{${latexInline(block.text)}}`;
      case 'paragraph': return latexInline(block.text);
      case 'list': return `\\begin{${block.ordered ? 'enumerate' : 'itemize'}}\n${block.items.map(item => '\\item ' + latexInline(item)).join('\n')}\n\\end{${block.ordered ? 'enumerate' : 'itemize'}}`;
      case 'math': return exportMath(block.tex, true);
      case 'rule': return '\\par\\noindent\\rule{\\linewidth}{0.4pt}';
      case 'callout': return `\\textbf{${escapeLatex(block.label)}} ${latexInline(block.text)}\n${(block.items ?? []).map(item => '\\par ' + latexInline(item)).join('\n')}`;
      case 'records': return block.records.map(record => `\\subsection*{${latexInline(record.title)}}\n${record.fields.map(field => `\\noindent\\textbf{${escapeLatex(field.label)}:} ${latexInline(field.value)}\\par`).join('\n')}`).join('\n\n');
      case 'table': return `\\begin{tabular}{${'l'.repeat(Math.max(1, block.head.length))}}\n${[block.head, ...block.rows].map(row => row.map(latexInline).join(' & ') + ' \\\\').join('\n')}\n\\end{tabular}`;
    }
  }).join('\n\n');
  return '\\documentclass{article}\n\\usepackage{amsmath,amssymb}\n\\usepackage[hidelinks]{hyperref}\n\\begin{document}\n' + body + '\n\\end{document}\n';
}

function exportMath(value: string, display: boolean): string {
  const allowed = new Set('frac dfrac tfrac sqrt pm mp neq ne leq geq lt gt times cdot div sum prod int infty partial nabla sin cos tan log ln exp left right text mathrm mathbf mathit operatorname alpha beta gamma delta epsilon theta lambda mu pi rho sigma tau phi omega Gamma Delta Theta Lambda Pi Sigma Phi Omega begin end'.split(' '));
  const unsafe = /\^\^/.test(value) || [...value.matchAll(/\\([A-Za-z]+)/g)].some(m => !allowed.has(m[1])) ||
    [...value.matchAll(/\\(?:begin|end)\{([^}]+)\}/g)].some(m => !/^(?:equation|align|gather|multline|array|matrix|pmatrix|bmatrix|cases)\*?$/.test(m[1]));
  if (unsafe) return `\\texttt{${escapeLatex(value)}}`;
  return /\\begin\{/.test(value) ? value : display ? `\\[${value}\\]` : `\\(${value}\\)`;
}

function latexInline(text: string): string {
  const pattern = /\*\*([^*]+)\*\*|\*([^*\s][^*]*?)\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|\\\((.+?)\\\)|\$(?!\s)([^$\n]*?[\\^_{][^$\n]*?)(?<!\s)\$(?!\d)/g;
  let result = '', at = 0;
  for (const m of text.matchAll(pattern)) {
    result += escapeLatex(text.slice(at, m.index));
    if (m[1] !== undefined) result += `\\textbf{${escapeLatex(m[1])}}`;
    else if (m[2] !== undefined) result += `\\emph{${escapeLatex(m[2])}}`;
    else if (m[3] !== undefined) result += `\\texttt{${escapeLatex(m[3])}}`;
    else if (m[4] !== undefined) {
      const url = reportLinkUrl(m[5]);
      result += url ? `\\href{${escapeLatex(url)}}{${escapeLatex(m[4])}}` : escapeLatex(m[4]);
    } else result += exportMath(m[6] ?? m[7], false);
    at = m.index! + m[0].length;
  }
  return result + escapeLatex(text.slice(at));
}

/** A list item as its own lines (a title, then what is under it), not run together. */
const itemLines = (item: string) => item.split("\n").map((line, n) => <React.Fragment key={n}>{n > 0 && <br />}{inline(line)}</React.Fragment>);
const CAP = { records: 2, items: 3, rows: 4 };
const GIST = { records: 1, items: 2, rows: 3 };
/** "+7 more" opens the rest of that one list, table or set of records, right there; "Show less"
 *  folds it again. It was a label only: the rest could not be read in the alert. */
function More({ hidden, open, onToggle }: { hidden: number; open: boolean; onToggle: () => void }) {
  if (hidden <= 0 && !open) return null;
  return <button type="button" className="report-more" aria-expanded={open} onClick={onToggle}>
    {open ? "Show less" : `+${hidden} more`}</button>;
}

function Blocks({ blocks, compact, gist, truncate }: { blocks: Block[]; compact: boolean; gist: boolean; truncate: boolean }) {
  const cap = gist ? GIST : CAP;
  const [opened, setOpened] = useState<ReadonlySet<number>>(new Set());
  const cut = (index: number) => compact && truncate && !opened.has(index);
  const toggle = (index: number) => setOpened(now => { const next = new Set(now); if (next.has(index)) next.delete(index); else next.add(index); return next; });
  const more = (index: number, hidden: number) => <More hidden={hidden} open={opened.has(index)} onToggle={() => toggle(index)} />;
  return <>{blocks.map((block, index) => {
    switch (block.kind) {
      case "heading": return <h4 key={index} className={"report-h report-h" + Math.min(block.level, 3)}>{inline(block.text)}</h4>;
      case "paragraph": return <p key={index} className={index === 0 ? "report-lead" : undefined}>{inline(block.text)}</p>;
      case "callout": return <aside key={index} className="report-callout" role="note"><b>{block.label}</b><div>{block.text && <span>{inline(block.text)}</span>}{block.items && <ul className="report-list">{block.items.map((item, i) => <li key={i}>{inline(item)}</li>)}</ul>}</div></aside>;
      case "rule": return <hr key={index} />;
      case "stat": return <div key={index} className="report-stat" data-word={/^[\s$₹€£+\-−]*\d/.test(block.value.replace(/\\[a-z]+\{|[{}\\]/g, "")) ? undefined : true}><span>{block.label}</span><b>{inline(block.value)}</b></div>;
      case "math": return <div key={index} className="report-math" dangerouslySetInnerHTML={{ __html: tex(block.tex, true) }} />;
      case "list": {
        const items = cut(index) ? block.items.slice(0, cap.items) : block.items;
        const rest = more(index, block.items.length - items.length);
        return <React.Fragment key={index}>{block.ordered
          ? <ol className="report-list">{items.map((item, i) => <li key={i}>{itemLines(item)}</li>)}</ol>
          : <ul className="report-list">{items.map((item, i) => <li key={i}>{itemLines(item)}</li>)}</ul>}{rest}</React.Fragment>;
      }
      case "records": {
        const records = cut(index) ? block.records.slice(0, cap.records) : block.records;
        return <React.Fragment key={index}><div className="report-records">{records.map((record, i) =>
          <article key={i} className="report-record"><span className="report-index">{i + 1}</span>
            <h5>{inline(record.title)}</h5>
            <dl>{record.fields.map(field => <div key={field.label}><dt>{field.label}</dt><dd>{inline(field.value)}</dd></div>)}</dl></article>)}</div>{more(index, block.records.length - records.length)}</React.Fragment>;
      }
      case "table": {
        const rows = cut(index) ? block.rows.slice(0, cap.rows) : block.rows;
        const story = storyColumns(block.head);
        if (story) return <React.Fragment key={index}><ol className="report-stories">{rows.map((row, r) =>
          <li key={r} className="report-story">
            <h5>{inline(row[story.title] ?? "")}</h5>
            {story.summary >= 0 && row[story.summary] && <p>{inline(row[story.summary])}</p>}
            {story.meta.length > 0 && <small>{story.meta.map(i => row[i]).filter(Boolean).map((m, i) => <React.Fragment key={i}>{i > 0 && <span aria-hidden="true"> · </span>}{inline(m)}</React.Fragment>)}</small>}
          </li>)}</ol>{more(index, block.rows.length - rows.length)}</React.Fragment>;
        return <React.Fragment key={index}><div className="report-table"><table><thead><tr>{block.head.map((h, i) => <th key={i}>{inline(h)}</th>)}</tr></thead>
          <tbody>{rows.map((row, r) => <tr key={r}>{row.map((cell, c) => <td key={c} data-label={block.head[c] ?? ""}>{inline(cell)}</td>)}</tr>)}</tbody></table></div>{more(index, block.rows.length - rows.length)}</React.Fragment>;
      }
    }
  })}</>;
}

/** Compact typography is independent of truncation: scrollable readers retain all items. */
export function Report({ text, compact, digest, truncate = true }: { text: string; compact?: boolean; digest?: boolean; truncate?: boolean }) {
  const all = useMemo(() => parseReport(text), [text]);
  // An agent's own log of what ran: shown as its steps, never re-read as prose or a heading.
  if (isActionLog(text)) return <ActionLog text={text} />;
  // A digest is the gist for a small window: the opening line and the first few items, no notes.
  const blocks = digest ? all.filter(b => b.kind !== "callout" && b.kind !== "heading" && b.kind !== "rule").filter((b, i, kept) => b.kind !== "paragraph" || kept.findIndex(k => k.kind === "paragraph") === i) : all;
  const small = !!compact || !!digest;
  // The maths font only where there is maths: a plain two-line summary was set in a large serif.
  const maths = /\$[^$\n]+\$|\$\$/.test(text);
  return <div className={"report" + (maths ? " report-latex" : "") + (small ? " report-compact" : "")}>
    <Blocks blocks={blocks} compact={small} gist={!!digest} truncate={truncate} /></div>;
}

/** The few words of a long report that fit an alert: its opening line, the first item (a story's
 *  headline, a list's first line, a record's title) and how many items there are in all. */
export function glanceOf(text: string): { lead: string; top: string | null; count: number; long: boolean } {
  const blocks = parseReport(text);
  const lead = blocks.find(b => b.kind === "paragraph" || b.kind === "stat") ?? blocks.find(b => b.kind === "heading");
  const leadText = !lead ? "" : lead.kind === "stat" ? `${lead.label}: ${lead.value}` : "text" in lead ? lead.text : "";
  const items: string[] = [];
  for (const b of blocks) {
    if (b.kind === "list") items.push(...b.items.map(i => i.split("\n")[0]));
    else if (b.kind === "records") items.push(...b.records.map(r => r.title));
    else if (b.kind === "table") { const story = storyColumns(b.head); items.push(...b.rows.map(r => r[story?.title ?? 0] ?? "")); }
  }
  const kept = items.filter(i => i.trim());
  const long = kept.length > 2 || blocks.some(b => b.kind === "table" || b.kind === "heading") || text.length > 320;
  return { lead: leadText, top: kept.find(i => !leadText.includes(i)) ?? null, count: kept.length, long };
}

/** An alert's glance at a long report: one line, the first item, and how many more wait inside. */
export function ReportGlance({ text }: { text: string }) {
  const { lead, top, count } = useMemo(() => glanceOf(text), [text]);
  return <div className="report report-compact report-glance">
    {lead && <p className="glance-lead">{inline(lead)}</p>}
    {top && <p className="glance-top"><span aria-hidden="true">→</span><span>{inline(top)}</span></p>}
    {count > 1 && <p className="glance-count">{count} items in the full report</p>}
  </div>;
}
