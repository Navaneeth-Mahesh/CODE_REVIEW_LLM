import { Check, Copy, FileCode2, Sparkles, Wand2, X } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { CodeSelection } from "../../components/editor/CodeEditor";
import { Empty, ErrorNote, Loading, Spinner } from "../../components/common/States";
import { FileTree } from "../../components/explorer/FileTree";
import { useAsync } from "../../hooks/useAsync";
import { useMediaQuery } from "../../hooks/useMediaQuery";
import { useWorkspace } from "../../pages/workspaceContext";
import { explain, improve } from "../../services/analysis";
import { errorMessage } from "../../services/api";
import { getFile } from "../../services/projects";
import type { CodeSymbol, ExplainKind, ExplainResult, ImproveResult } from "../../types";
import { bytes, plural } from "../../utils/format";
import { problemsFor } from "../../utils/problems";
import { ExplainPanel } from "./ExplainPanel";
import { Facts } from "./Facts";
import { ProblemStrip } from "./Problems";

const CodeEditor = lazy(() => import("../../components/editor/CodeEditor"));
const DiffView = lazy(() => import("../../components/editor/DiffView"));

const LENSES: [ExplainKind, string][] = [
  ["selection", "Explain"], ["algorithm", "Algorithm"], ["dsa", "DSA concepts"], ["flow", "Execution flow"], ["complexity", "Time and space complexity"], ["dependencies", "Dependencies"],
];

interface Scope { start?: number; end?: number; label: string; type: "selection" | "symbol" | "file"; name?: string }

export default function CodeWorkbench({ mode }: { mode: "explorer" | "intelligence" }) {
  const { project, tree, analysis, config, openFile, explainAt } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const wide = useMediaQuery("(min-width: 1100px)");
  const requested = params.get("file") ?? "";
  const remembered = useRef<string>("");
  const fallback = analysis.entry_points[0]?.path ?? analysis.important_files[0] ?? tree.files[0]?.path ?? "";
  let path = requested || remembered.current || fallback;
  if (requested) remembered.current = requested;
  const known = tree.files.some((f) => f.path === path);
  if (!requested && !known) path = fallback;

  const file = useAsync(() => getFile(project.id, path), [project.id, path]);
  const current = file.data?.path === path ? file.data : undefined;
  const [selection, setSelection] = useState<CodeSelection | null>(null);
  const [symbol, setSymbol] = useState<CodeSymbol>();
  const [pane, setPane] = useState<"files" | "code" | "panel">("code");
  const [beginner, setBeginner] = useState(false);
  const [lens, setLens] = useState<ExplainKind>("selection");
  const [view, setView] = useState<"ai" | "facts" | "improve">(config.ai.configured ? "ai" : "facts");
  const [result, setResult] = useState<ExplainResult>();
  const [improved, setImproved] = useState<ImproveResult>();
  const [goal, setGoal] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [showDiff, setShowDiff] = useState(false);
  const [copied, setCopied] = useState(false);
  const request = useRef<AbortController | null>(null);
  const retry = useRef<() => void>(() => {});

  const line = Number(params.get("line")) || 0;
  const endLine = Number(params.get("end")) || line;
  const highlight = useMemo(() => {
    if (symbol && symbol.path === path) return { start: symbol.start_line, end: symbol.end_line };
    return line ? { start: line, end: Math.max(line, endLine) } : null;
  }, [symbol, path, line, endLine]);

  const problems = useMemo(() => problemsFor(path, analysis, result), [path, analysis, result]);
  const [reveal, setReveal] = useState<{ line: number } | null>(null);
  const jump = (target: number) => { setShowDiff(false); setReveal({ line: target }); if (!wide) setPane("code"); };

  // Switching file discards results that belong to the previous one.
  useEffect(() => {
    request.current?.abort();
    setResult(undefined); setImproved(undefined); setError(""); setBusy(""); setSymbol(undefined); setSelection(null); setShowDiff(false); setReveal(null);
  }, [path]);
  useEffect(() => () => request.current?.abort(), []);

  const scope: Scope = selection ? { type: "selection", start: selection.start, end: selection.end, label: selection.start === selection.end ? `Selected line ${selection.start}` : `Selected lines ${selection.start} to ${selection.end}` }
    : symbol ? { type: "symbol", start: symbol.start_line, end: symbol.end_line, name: symbol.name, label: `${symbol.kind} ${symbol.name}` }
    : highlight ? { type: "symbol", ...highlight, label: highlight.start === highlight.end ? `Line ${highlight.start}` : `Lines ${highlight.start} to ${highlight.end}` }
    : { type: "file", label: "Entire file" };

  const run = useCallback(async (body: Parameters<typeof explain>[1]) => {
    request.current?.abort();
    const controller = (request.current = new AbortController());
    retry.current = () => void run(body);
    setView("ai"); setPane("panel"); setBusy("explain"); setError(""); setResult(undefined);
    try {
      const answer = await explain(project.id, body, controller.signal);
      if (!controller.signal.aborted) { setResult(answer); setBusy(""); }
    } catch (e) {
      if (!controller.signal.aborted) { setError(errorMessage(e)); setBusy(""); }
    }
  }, [project.id]);

  function explainScope(kind: ExplainKind = lens, target: Scope = scope, text = selection?.text) {
    let effective = kind;
    if (kind === "selection") effective = target.type === "file" ? "file" : target.type === "selection" ? "selection" : symbol?.kind === "class" ? "class" : target.name ? "function" : "selection";
    void run({ kind: effective, path, start_line: target.start, end_line: target.end, symbol: target.name, beginner,
      selected_text: target.type === "selection" ? text : undefined });
  }

  // Arriving from "Explain Selection" elsewhere starts the request once the file is loaded.
  const autorun = params.get("run");
  useEffect(() => {
    if (!autorun || !current || mode !== "intelligence") return;
    setParams((p) => { p.delete("run"); return p; }, { replace: true });
    void run({ kind: "selection", path, start_line: line, end_line: endLine, beginner });
  }, [autorun, current, mode]);

  async function runImprove() {
    request.current?.abort();
    const controller = (request.current = new AbortController());
    retry.current = () => void runImprove();
    setBusy("improve"); setError(""); setImproved(undefined);
    const total = current!.lines || 1;
    try {
      const answer = await improve(project.id, { path, start_line: scope.start ?? 1, end_line: scope.end ?? total, goal }, controller.signal);
      if (!controller.signal.aborted) { setImproved(answer); setShowDiff(true); setBusy(""); }
    } catch (e) {
      if (!controller.signal.aborted) { setError(errorMessage(e)); setBusy(""); }
    }
  }

  const open = (next: string) => { remembered.current = next; setParams({ file: next }); setPane("code"); };
  if (!tree.files.length) return <Empty title="This project has no files" />;

  const filePane = <FileTree files={tree.files} selected={path} onOpen={open} entries={new Set(analysis.entry_points.map((e) => e.path))} important={new Set(analysis.important_files.slice(0, 8))} />;
  const isEntry = analysis.entry_points.find((e) => e.path === path);

  const codePane = (
    <div className="flex h-full min-h-0 flex-col bg-[#0b0b0b]">
      <div className="flex min-h-10 flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-3 py-1.5">
        <span className="path min-w-0" data-testid="file-path">{path}</span>
        {isEntry && <span className="chip" title={isEntry.reason}>Entry point</span>}
        {current && <span className="text-[12px] text-muted">{current.language || current.category}, {plural(current.lines, "line")}, {bytes(current.size)}</span>}
        {mode === "explorer" && current && (
          <button className="btn btn-secondary btn-sm ml-auto" onClick={() => selection ? explainAt(path, selection.start, selection.end) : explainAt(path, 1, current.lines || 1)}>
            <Sparkles size={13} />{selection ? "Explain Selection" : "Explain this file"}
          </button>
        )}
      </div>
      {showDiff && improved ? (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="flex items-center justify-between border-b border-line px-3 py-1.5 text-[12.5px] text-sub">
            <span>Original compared with the suggestion, lines {improved.start_line} to {improved.end_line}. Your file is unchanged.</span>
            <button className="btn btn-ghost btn-sm" onClick={() => setShowDiff(false)}><X size={13} />Close</button>
          </div>
          <div className="min-h-0 flex-1"><Suspense fallback={<Loading />}><DiffView path={path} language={current?.language ?? ""} original={improved.original_code} modified={improved.improvement.suggested_code} /></Suspense></div>
        </div>
      ) : (
        <div className="min-h-0 flex-1">
          {file.error ? <div className="p-4"><ErrorNote message={file.error} onRetry={file.reload} /></div>
            : !current ? <Loading label="Loading file" />
            : <Suspense fallback={<Loading label="Loading editor" />}>
                <CodeEditor path={current.path} language={current.language} content={current.content} highlight={highlight} problems={problems} reveal={reveal} onSelect={setSelection}
                  onExplain={(s) => mode === "explorer" ? explainAt(path, s.start, s.end)
                    : explainScope("selection", { type: "selection", start: s.start, end: s.end, label: "" }, s.text)} />
              </Suspense>}
        </div>
      )}
      {current && !showDiff && <ProblemStrip key={path} problems={problems} onPick={jump} />}
    </div>
  );

  const aiOff = !config.ai.configured;
  const panel = (
    <div className="flex h-full min-h-0 flex-col">
      <div role="tablist" className="flex gap-4 border-b border-line px-4">
        {([["ai", "Explain"], ["improve", "Improve"], ["facts", "Code facts"]] as const).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={view === id} onClick={() => setView(id)} className={`border-b py-2 text-[13px] ${view === id ? "border-white" : "border-transparent text-muted hover:text-fg"}`}>{label}</button>
        ))}
      </div>
      {view !== "facts" && (
        <div className="space-y-2.5 border-b border-line p-4">
          <p className="flex items-center justify-between gap-2 text-[13px]"><span className="min-w-0 truncate"><span className="text-muted">Target: </span>{scope.label}</span>
            {(symbol || line > 0) && !selection && <button className="link-path shrink-0 text-[12px]" onClick={() => { setSymbol(undefined); setParams({ file: path }); }}>Use entire file</button>}
          </p>
          {view === "ai" ? (
            <>
              <select className="field" value={lens} onChange={(e) => setLens(e.target.value as ExplainKind)} aria-label="Type of explanation">{LENSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              <div className="flex items-center justify-between gap-3">
                <label className="flex items-center gap-2 text-[13px] text-sub"><input type="checkbox" className="accent-white" checked={beginner} onChange={(e) => setBeginner(e.target.checked)} />Explain for a beginner</label>
                <button className="btn btn-primary" onClick={() => explainScope()} disabled={aiOff || !current || busy !== ""}><Sparkles size={14} />{lens !== "selection" ? "Analyse" : scope.type === "file" ? "Explain file" : scope.type === "selection" ? "Explain Selection" : "Explain"}</button>
              </div>
            </>
          ) : (
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void runImprove(); }}>
              <input className="field" value={goal} onChange={(e) => setGoal(e.target.value)} maxLength={600} placeholder="Goal, for example: easier to read" aria-label="Improvement goal" />
              <button className="btn btn-primary" disabled={aiOff || !current || busy !== ""}><Wand2 size={14} />Improve</button>
            </form>
          )}
          {aiOff && <p className="text-[12.5px] text-muted">AI is not configured. Add an AI key such as GEMINI_API_KEY to backend/.env and restart the backend. Code facts and error marks work without it.</p>}
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-auto p-4" aria-live="polite">
        {view === "facts" ? <Facts path={path} symbol={symbol} onPick={(s) => { setSymbol(s); setShowDiff(false); if (!wide) setPane("code"); }} />
          : busy ? <div className="flex flex-col items-center gap-3 py-10 text-sub"><Spinner size={20} />{busy === "explain" ? "Reading the code and its context" : "Drafting an improvement"}<button className="btn btn-ghost btn-sm" onClick={() => { request.current?.abort(); setBusy(""); }}>Cancel</button></div>
          : error ? <ErrorNote message={error} onRetry={() => retry.current()} />
          : view === "ai" ? (result ? <ExplainPanel result={result} onRef={(r) => openFile(r.path, r.start_line, r.end_line)} onLine={jump} />
              : <Empty icon={<FileCode2 size={22} />} title="Choose what to understand">Select lines in the editor, pick a function under Code facts, or explain the whole file.</Empty>)
          : improved ? (
              <div className="space-y-4 text-neutral-300">
                <div className="flex gap-2">
                  <button className="btn btn-secondary btn-sm" onClick={() => { setShowDiff(true); setPane("code"); }}>Compare code</button>
                  <button className="btn btn-secondary btn-sm" onClick={() => navigator.clipboard.writeText(improved.improvement.suggested_code).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }, () => setError("The browser blocked clipboard access."))}>{copied ? <Check size={13} /> : <Copy size={13} />}{copied ? "Copied" : "Copy suggestion"}</button>
                </div>
                {([["Changes", improved.improvement.changes], ["Advantages", improved.improvement.advantages], ["Disadvantages", improved.improvement.disadvantages], ["Check before using", improved.improvement.caveats]] as const).map(([title, items]) => items.length > 0 && <section key={title}><h3 className="mb-1 text-[13px] font-semibold text-fg">{title}</h3><ul className="list-disc space-y-1 pl-4">{items.map((x, i) => <li key={i}>{x}</li>)}</ul></section>)}
                <p className="text-[12px] text-muted">Suggested by {improved.model}. It has not been run or tested. Your files are not modified.</p>
              </div>
            ) : <Empty icon={<Wand2 size={22} />} title="Ask for a better version">The suggestion is shown beside the original. Nothing is overwritten.</Empty>}
      </div>
    </div>
  );

  if (wide) {
    return (
      <div className={`grid h-full ${mode === "intelligence" ? "grid-cols-[220px_minmax(0,1fr)_360px]" : "grid-cols-[270px_minmax(0,1fr)]"}`}>
        <div className="min-h-0 border-r border-line">{filePane}</div>
        {codePane}
        {mode === "intelligence" && <div className="min-h-0 border-l border-line">{panel}</div>}
      </div>
    );
  }
  const panes = [["files", "Files"], ["code", "Code"], ...(mode === "intelligence" ? [["panel", "Analysis"]] : [])] as ["files" | "code" | "panel", string][];
  const active = mode === "explorer" && pane === "panel" ? "code" : pane;
  return (
    <div className="flex h-full flex-col">
      <div className="flex gap-1 border-b border-line p-1.5">{panes.map(([id, label]) => <button key={id} className={`btn btn-sm flex-1 ${active === id ? "btn-primary" : "btn-ghost"}`} onClick={() => setPane(id)} aria-pressed={active === id}>{label}</button>)}</div>
      <div className="relative min-h-0 flex-1">
        <div className={active === "files" ? "h-full" : "hidden"}>{filePane}</div>
        <div className={active === "code" ? "h-full" : "hidden"}>{codePane}</div>
        {mode === "intelligence" && <div className={active === "panel" ? "h-full" : "hidden"}>{panel}</div>}
      </div>
    </div>
  );
}
