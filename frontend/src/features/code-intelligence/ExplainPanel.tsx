import type { ExplainResult, Reference } from "../../types";
import { ProblemList } from "./Problems";

interface Props { result: ExplainResult; onRef: (r: Reference) => void; onLine: (line: number) => void }

const Block = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section><h3 className="mb-1.5 text-[13px] font-semibold">{title}</h3><div className="text-neutral-300">{children}</div></section>
);
const List = ({ items }: { items: string[] }) => <ul className="list-disc space-y-1 pl-4">{items.map((x, i) => <li key={i}>{x}</li>)}</ul>;

export function ExplainPanel({ result, onRef, onLine }: Props) {
  const x = result.explanation;
  const problems = (x.problems ?? []).map((p) => ({ line: p.line, endLine: p.line, level: p.severity, title: p.title, detail: p.detail, fix: p.fix, source: "ai" as const, origin: "Suggested by AI. Check before relying on it" }));
  return (
    <article className="space-y-5 break-words">
      {problems.length > 0 && <Block title="Possible errors"><ProblemList problems={problems} onPick={onLine} /></Block>}
      <Block title="What it does"><p className="whitespace-pre-line">{x.what}</p></Block>
      {x.why && <Block title="Why it is used"><p>{x.why}</p></Block>}
      {x.steps.length > 0 && (
        <Block title="How it works">
          <ol className="space-y-2.5">{x.steps.map((s, i) => <li key={i} className="flex gap-3"><span className="w-4 shrink-0 text-right tabular-nums text-muted">{i + 1}</span><div>{s.title && <p className="font-medium text-fg">{s.title}</p>}<p>{s.detail}</p></div></li>)}</ol>
        </Block>
      )}
      {x.inputs.length > 0 && <Block title="Input"><List items={x.inputs} /></Block>}
      {x.outputs.length > 0 && <Block title="Output"><List items={x.outputs} /></Block>}
      {(x.time_complexity || x.space_complexity) && (
        <Block title="Estimated complexity">
          {x.time_complexity && <p>Time: {x.time_complexity}</p>}
          {x.space_complexity && <p>Space: {x.space_complexity}</p>}
        </Block>
      )}
      {x.related.length > 0 && (
        <Block title="Related functions">
          <ul className="space-y-1.5">{x.related.map((r, i) => <li key={i}><code className="font-mono text-[12.5px] text-fg">{r.name}</code> {r.relation}{r.path && <> <button className="link-path path" onClick={() => onRef({ path: r.path })}>{r.path}</button></>}</li>)}</ul>
        </Block>
      )}
      {x.concepts.length > 0 && <Block title="Programming concepts"><div className="flex flex-wrap gap-1.5">{x.concepts.map((c, i) => <span key={i} className="chip">{c}</span>)}</div></Block>}
      {x.improvements.length > 0 && <Block title="Possible improvements"><List items={x.improvements} /></Block>}
      {x.caveats.length > 0 && <Block title="Limits of this answer"><List items={x.caveats} /></Block>}
      <footer className="border-t border-line pt-3 text-[12px] text-muted">
        <p>Context sent to {result.model}:</p>
        <ul>{result.references.map((r, i) => <li key={i}><button className="link-path path" onClick={() => onRef(r)}>{r.path}{r.start_line ? `:${r.start_line}-${r.end_line}` : ""}</button></li>)}</ul>
        {result.coverage && <p className="mt-1">{result.coverage}</p>}
        {result.cached && <p className="mt-1">Saved answer from an earlier request.</p>}
      </footer>
    </article>
  );
}
