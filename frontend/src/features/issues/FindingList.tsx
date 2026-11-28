import { ChevronRight, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import { Empty } from "../../components/common/States";
import { SEVERITIES, SeverityBadge } from "../../components/common/Severity";
import { useWorkspace } from "../../pages/workspaceContext";
import type { Finding } from "../../types";

export function FindingList({ kind }: { kind: "quality" | "security" }) {
  const { analysis, openFile, explainAt, config } = useWorkspace();
  const [source, setSource] = useState<"static" | "ai">("static");
  const [severity, setSeverity] = useState("");
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState("");
  const [limit, setLimit] = useState(100);

  const statics = useMemo(() => analysis.findings.filter((f) => f.kind === kind), [analysis, kind]);
  const suggestions = useMemo(() => (analysis.ai.review?.suggestions ?? []).filter((f) => f.kind === kind), [analysis, kind]);
  const all = source === "static" ? statics : suggestions;
  const shown = all.filter((f) => (!severity || f.severity === severity) && (!category || f.category === category) && (!query || `${f.title} ${f.path}`.toLowerCase().includes(query.toLowerCase())));
  const categories = [...new Set(all.map((f) => f.category))].sort();

  const detail = (f: Finding) => (
    <div className="space-y-3 pb-4 pl-4 pr-3 sm:pl-[90px]">
      {f.snippet && <pre className="overflow-x-auto rounded border border-line bg-[#0b0b0b] px-3 py-2 font-mono text-[12px]"><span className="mr-3 select-none text-muted">{f.line}</span>{f.snippet}</pre>}
      <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-[110px_minmax(0,1fr)]">
        <dt className="text-muted">Issue</dt><dd className="text-neutral-300">{f.description}</dd>
        <dt className="text-muted">Why it matters</dt><dd className="text-neutral-300">{f.why}</dd>
        <dt className="text-muted">Suggested fix</dt><dd className="text-neutral-300">{f.fix}</dd>
        <dt className="text-muted">Found by</dt><dd className="text-neutral-300">{f.source === "ai" ? `AI suggestion from ${f.engine}. Unverified.` : `${f.engine === "codeclarity" ? "Built-in rule" : f.engine === "osv" ? "OSV advisory database" : "Semgrep rule"} ${f.rule}, ${f.confidence} confidence${f.confidence === "high" ? " that the pattern is present" : ". Check it in context"}.`}</dd>
      </dl>
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-secondary btn-sm" onClick={() => openFile(f.path, f.line, f.end_line)}>Open in editor</button>
        <button className="btn btn-ghost btn-sm" onClick={() => explainAt(f.path, Math.max(1, f.line - 3), f.end_line + 3)} disabled={!config.ai.configured} title={config.ai.configured ? "" : "AI is not configured"}><Sparkles size={13} />Explain with AI</button>
      </div>
    </div>
  );

  return (
    <div>
      <div role="tablist" aria-label="Finding source" className="flex gap-2">
        {([["static", "Static analysis", statics.length], ["ai", "AI suggestions", suggestions.length]] as const).map(([id, label, n]) => (
          <button key={id} role="tab" aria-selected={source === id} className={`btn btn-sm ${source === id ? "btn-primary" : "btn-secondary"}`} onClick={() => { setSource(id); setCategory(""); setOpen(""); }}>{label} <span className="tabular-nums opacity-60">{n}</span></button>
        ))}
      </div>
      <p className="mt-2 text-[12.5px] text-muted">{source === "static" ? "Patterns detected by rules in your code. A finding is a prompt to check, not proof of a bug." : "Possibilities raised by an AI review of selected files. They are not confirmed."}</p>
      <div className="mt-4 grid gap-2 sm:grid-cols-[minmax(0,1fr)_150px_170px]">
        <input className="field" type="search" placeholder="Filter by title or file" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Filter findings" />
        <select className="field" value={severity} onChange={(e) => setSeverity(e.target.value)} aria-label="Severity"><option value="">All severities</option>{SEVERITIES.map((s) => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}</select>
        <select className="field" value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Category"><option value="">All categories</option>{categories.map((c) => <option key={c}>{c}</option>)}</select>
      </div>
      <ul className="mt-4 border-t border-line">
        {shown.slice(0, limit).map((f) => (
          <li key={f.id} className="border-b border-line">
            <button className="flex w-full items-start gap-3 px-1 py-3 text-left hover:bg-panel" aria-expanded={open === f.id} onClick={() => setOpen(open === f.id ? "" : f.id)}>
              <span className="mt-0.5"><SeverityBadge level={f.severity} /></span>
              <span className="min-w-0 flex-1"><span className="block">{f.title}</span><span className="path text-muted">{f.path}:{f.line}</span></span>
              <span className="mt-0.5 hidden text-[12px] text-muted sm:block">{f.category}</span>
              <ChevronRight size={15} className={`mt-1 shrink-0 text-muted transition-transform ${open === f.id ? "rotate-90" : ""}`} />
            </button>
            {open === f.id && detail(f)}
          </li>
        ))}
      </ul>
      {shown.length > limit && <button className="btn btn-secondary mt-4" onClick={() => setLimit(limit + 200)}>Show more ({shown.length - limit} remaining)</button>}
      {!shown.length && (source === "ai" && !analysis.ai.review && analysis.ai.status === "running"
        ? <Empty title="The AI review is still running">Suggestions appear here as soon as they arrive.</Empty>
        : source === "ai" && !analysis.ai.review
        ? <Empty title="No AI review yet">{config.ai.configured ? "Generate AI insights from the overview to get review suggestions." : "AI is not configured, so no AI review has run."}</Empty>
        : <Empty title={all.length ? "Nothing matches these filters" : source === "static" ? "No findings from the rules that ran" : "The AI review raised nothing here"}>{!all.length && "This does not prove the code is free of problems."}</Empty>)}
    </div>
  );
}
