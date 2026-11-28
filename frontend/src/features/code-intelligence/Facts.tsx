import { useWorkspace } from "../../pages/workspaceContext";
import type { CodeSymbol } from "../../types";

/** What static analysis knows about the current file. Needs no AI key. */
export function Facts({ path, symbol, onPick }: { path: string; symbol?: CodeSymbol; onPick: (s: CodeSymbol) => void }) {
  const { analysis, openFile } = useWorkspace();
  const symbols = analysis.symbols.filter((s) => s.path === path).sort((a, b) => a.start_line - b.start_line);
  const dsa = analysis.dsa.flatMap((d) => d.occurrences.filter((o) => o.path === path).map((o) => ({ ...o, label: d.label })));
  const edges = analysis.architecture.edges;
  const uses = [...new Set(edges.filter((e) => e.source === path).map((e) => e.target))];
  const usedBy = [...new Set(edges.filter((e) => e.target === path).map((e) => e.source))];
  const callers = symbol ? analysis.symbols.filter((s) => s !== symbol && s.calls.some((c) => c.split(".").pop() === symbol.name)) : [];
  const files = (list: string[]) => list.length ? <ul>{list.map((f) => <li key={f}><button className="link-path path" onClick={() => openFile(f)}>{f}</button></li>)}</ul> : <p className="text-muted">None found.</p>;

  return (
    <div className="space-y-5">
      <p className="text-[12.5px] text-muted">Read directly from the source by static analysis.</p>
      {symbol && (
        <section>
          <h3 className="mb-1 break-words font-mono text-[13px]">{symbol.name}</h3>
          <p className="text-sub">{symbol.kind}, lines {symbol.start_line} to {symbol.end_line}{symbol.recursive && ", recursive"}</p>
          {(symbol.kind === "function" || symbol.kind === "method") && <p className="text-sub">Cyclomatic complexity {symbol.complexity}, deepest loop nesting {symbol.loop_depth}</p>}
          {symbol.doc && <p className="mt-2 whitespace-pre-line text-neutral-300">{symbol.doc}</p>}
          {symbol.calls.length > 0 && <p className="mt-2 text-sub">Calls: <span className="path text-neutral-300">{symbol.calls.join(", ")}</span></p>}
          {callers.length > 0 && <div className="mt-2 text-sub">Calls with this name appear in:<ul>{callers.slice(0, 12).map((c) => <li key={c.path + c.start_line}><button className="link-path path" onClick={() => openFile(c.path, c.start_line, c.end_line)}>{c.name} in {c.path}</button></li>)}</ul></div>}
        </section>
      )}
      <section>
        <h3 className="mb-1.5 text-[13px] font-semibold">Functions and classes</h3>
        {symbols.length ? (
          <ul>{symbols.map((s) => <li key={`${s.name}${s.start_line}`}><button onClick={() => onPick(s)} aria-pressed={symbol === s} className={`tree-row flex w-full items-baseline gap-2 rounded px-1.5 py-1 text-left ${symbol === s ? "bg-[#1f1f1f]" : ""} ${s.parent ? "pl-5" : ""}`}><span className="truncate font-mono text-[12.5px]">{s.name}</span><span className="ml-auto shrink-0 text-[11.5px] text-muted">{s.kind} :{s.start_line}</span></button></li>)}</ul>
        ) : <p className="text-muted">None found in this file.</p>}
      </section>
      <section>
        <h3 className="mb-1.5 text-[13px] font-semibold">Data structures and algorithms</h3>
        {dsa.length ? <ul className="space-y-1.5">{dsa.map((d, i) => <li key={i}><button className="link-path" onClick={() => openFile(path, d.line)}>{d.label}, line {d.line}</button><p className="text-[12.5px] text-muted">{d.evidence}{d.confidence !== "high" && ` (${d.confidence} confidence)`}</p></li>)}</ul> : <p className="text-muted">No supported pattern found.</p>}
      </section>
      <section className="text-sub"><h3 className="mb-1.5 text-[13px] font-semibold text-fg">This file depends on</h3>{files(uses)}</section>
      <section className="text-sub"><h3 className="mb-1.5 text-[13px] font-semibold text-fg">Used by</h3>{files(usedBy)}</section>
    </div>
  );
}
