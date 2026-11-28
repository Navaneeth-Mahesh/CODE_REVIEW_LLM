import { Check, Sparkles } from "lucide-react";
import { useState } from "react";
import { useWorkspace } from "../../pages/workspaceContext";
import { plural } from "../../utils/format";

export default function Learning() {
  const { project, analysis, tree, openFile, explainAt, goTo, config } = useWorkspace();
  const key = `cc-learning-${project.id}`;
  const [done, setDone] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem(key) ?? "[]"); } catch { return []; } });
  const toggle = (id: string) => {
    const next = done.includes(id) ? done.filter((x) => x !== id) : [...done, id];
    setDone(next);
    try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* progress stays for this visit */ }
  };

  const folders = Object.entries(tree.files.reduce<Record<string, number>>((all, f) => {
    const dir = f.path.includes("/") ? f.path.slice(0, f.path.lastIndexOf("/")) : "(project root)";
    all[dir] = (all[dir] ?? 0) + 1;
    return all;
  }, {})).sort((a, b) => b[1] - a[1]).slice(0, 12);
  const callCount = new Map<string, number>();
  analysis.symbols.forEach((s) => s.calls.forEach((c) => { const n = c.split(".").pop()!; callCount.set(n, (callCount.get(n) ?? 0) + 1); }));
  const functions = analysis.symbols.filter((s) => s.kind === "function" || s.kind === "method")
    .sort((a, b) => (callCount.get(b.name) ?? 0) * 3 + b.complexity - ((callCount.get(a.name) ?? 0) * 3 + a.complexity)).slice(0, 8);
  const edges = analysis.architecture.edges;
  const flows = analysis.entry_points.slice(0, 3).map((entry) => {
    const chain = [entry.path];
    for (;;) {
      const next = edges.find((e) => e.source === chain[chain.length - 1] && !chain.includes(e.target));
      if (!next || chain.length >= 6) return chain;
      chain.push(next.target);
    }
  });
  const link = (path: string, line?: number, label = path) => <button className="link-path path" onClick={() => openFile(path, line)}>{label}</button>;
  const ask = (path: string, start: number, end: number) => config.ai.configured && <button className="btn btn-ghost btn-sm" onClick={() => explainAt(path, start, end)}><Sparkles size={12} />Explain</button>;
  const lines = (path: string) => tree.files.find((f) => f.path === path)?.lines || 1;

  const steps = [
    { id: "project", title: "Understand the project", body: (
      <>
        <p>{analysis.ai.summary?.summary ?? `A project written mainly in ${analysis.languages[0]?.name ?? "no detected language"}${analysis.frameworks.length ? ` using ${analysis.frameworks.map((f) => f.name).join(", ")}` : ""}.`}</p>
        {analysis.ai.summary?.learning_notes.map((n) => <p key={n} className="mt-1">{n}</p>)}
        <button className="btn btn-secondary btn-sm mt-3" onClick={() => goTo("overview")}>Read the overview</button>
      </>) },
    { id: "structure", title: "Understand its folder structure", body: (
      <><p>The folders holding the most files:</p><ul className="mt-2">{folders.map(([dir, n]) => <li key={dir} className="path">{dir} <span className="text-muted">{plural(n, "file")}</span></li>)}</ul></>) },
    { id: "files", title: "Explore important files", body: (
      <ul className="space-y-1">{[...new Set([...analysis.entry_points.map((e) => e.path), ...analysis.important_files])].slice(0, 8).map((p) => (
        <li key={p} className="flex flex-wrap items-center justify-between gap-2"><span>{link(p)} <span className="text-[12.5px] text-muted">{analysis.entry_points.find((e) => e.path === p)?.reason ?? "connected to many other files"}</span></span>{ask(p, 1, lines(p))}</li>))}</ul>) },
    { id: "functions", title: "Understand important functions", body: functions.length ? (
      <ul className="space-y-1">{functions.map((s) => <li key={s.path + s.start_line} className="flex flex-wrap items-center justify-between gap-2"><span>{link(s.path, s.start_line, s.name)} <span className="text-[12.5px] text-muted">in {s.path}</span></span>{ask(s.path, s.start_line, s.end_line)}</li>)}</ul>) : <p>No functions were found.</p> },
    { id: "dsa", title: "Learn algorithms and data structures", body: analysis.dsa.length ? (
      <ul className="space-y-4">{analysis.dsa.map((d) => <li key={d.key}><p className="font-medium text-fg">{d.label} <span className="font-normal text-muted">{plural(d.count, "place")}</span></p><p>{d.description}</p><ul className="mt-1">{d.occurrences.slice(0, 5).map((o, i) => <li key={i}>{link(o.path, o.line, `${o.path}:${o.line}`)} <span className="text-[12.5px] text-muted">{o.evidence}{o.confidence !== "high" && ` (${o.confidence} confidence)`}</span></li>)}</ul></li>)}</ul>) : <p>The detector found no code that clearly uses a listed concept.</p> },
    { id: "flow", title: "Understand the execution flow", body: flows.length ? (
      <><p>Start at an entry point and follow what it loads. This shows file dependencies, not the exact order of calls at run time.</p>
        <ul className="mt-3 space-y-3">{flows.map((chain) => <li key={chain[0]}><ol className="border-l border-line pl-4">{chain.map((p) => <li key={p} className="py-0.5">{link(p)}</li>)}</ol></li>)}</ul>
        {analysis.architecture.edges.some((e) => e.type === "http") && <><p className="mt-3">Requests between parts of the application:</p><ul>{analysis.architecture.edges.filter((e) => e.type === "http").map((e, i) => <li key={i}>{link(e.source, e.line)} to {link(e.target)} <span className="text-[12.5px] text-muted">{e.detail}</span></li>)}</ul></>}
      </>) : <p>No entry point was established, so a flow cannot be traced reliably.</p> },
  ];

  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-8">
      <h2 className="display text-[34px]">Learning mode</h2>
      <p className="mt-1 text-sub">Six steps through this project. {steps.filter((s) => done.includes(s.id)).length} of {steps.length} completed.</p>
      <ol className="mt-8">
        {steps.map((s, i) => (
          <li key={s.id} className="relative flex gap-4 pb-9 before:absolute before:bottom-0 before:left-[13px] before:top-8 before:w-px before:bg-line last:before:hidden">
            <button onClick={() => toggle(s.id)} aria-pressed={done.includes(s.id)} aria-label={`Mark step ${i + 1} complete`} className={`grid size-7 shrink-0 place-items-center rounded-full border text-[12.5px] tabular-nums ${done.includes(s.id) ? "border-white bg-white text-black" : "border-neutral-600 hover:border-white"}`}>{done.includes(s.id) ? <Check size={14} /> : i + 1}</button>
            <div className="min-w-0 flex-1"><h3 className="section-title mb-2 mt-0.5">{s.title}</h3><div className="text-neutral-300">{s.body}</div></div>
          </li>
        ))}
      </ol>
    </div>
  );
}
