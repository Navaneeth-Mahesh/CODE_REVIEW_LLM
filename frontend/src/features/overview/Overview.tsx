import { Sparkles } from "lucide-react";
import { useState } from "react";
import { ErrorNote, Spinner } from "../../components/common/States";
import { SEVERITIES, SeverityBadge } from "../../components/common/Severity";
import { useWorkspace } from "../../pages/workspaceContext";
import { regenerateAi } from "../../services/analysis";
import { errorMessage } from "../../services/api";
import { count, date } from "../../utils/format";

const LAYER_LABELS: Record<string, string> = { frontend: "Frontend", component: "Components", api: "API routes", backend: "Backend", service: "Services", model: "Database models", test: "Tests", config: "Configuration", other: "Other" };

export function Section({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="grid gap-x-10 gap-y-3 border-t border-line py-7 md:grid-cols-[180px_minmax(0,1fr)]">
      <div><h2 className="section-title">{title}</h2>{aside && <div className="mt-1 text-[12.5px] text-muted">{aside}</div>}</div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

export default function Overview() {
  const { analysis, project, config, openFile, goTo, reloadAnalysis } = useWorkspace();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { ai, metrics } = analysis;
  const summary = ai.summary;
  const writing = ai.status === "running";

  async function generate() {
    setBusy(true);
    setError("");
    try {
      await regenerateAi(project.id);
      reloadAnalysis();
    } catch (e) {
      setError(errorMessage(e));
    }
    setBusy(false);
  }

  const figures: [string, number, string?][] = [
    ["Files analysed", metrics.files_analysed], ["Functions detected", metrics.functions], ["Classes detected", metrics.classes],
    ["Potential issues", metrics.issues, "issues"], ["Security findings", metrics.security, "security"],
  ];
  const layers = Object.entries(
    analysis.architecture.nodes.reduce<Record<string, string[]>>((all, n) => ((all[n.layer] ??= []).push(n.id), all), {}),
  ).sort((a, b) => b[1].length - a[1].length);
  const bySeverity = SEVERITIES.map((s) => [s, analysis.findings.filter((f) => f.severity === s).length] as const);
  const excluded = Object.entries(analysis.coverage.excluded);

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-8">
      <h2 className="display break-words text-[36px] sm:text-[44px]">{project.name}</h2>
      <p className="mt-1 text-[13px] text-muted">Analysed {date(analysis.generated_at)}</p>

      {summary ? (
        <div className="mt-5 max-w-3xl">
          <p className="text-[16px] leading-relaxed text-neutral-200">{summary.summary}</p>
          <p className="mt-2 text-[12.5px] text-muted">Written by {ai.model} from {ai.coverage?.summary_files.length} of {ai.coverage?.total_files} files plus a project index. Verify important claims.</p>
          {ai.message && <p className="mt-2 text-[13px] text-sub">{ai.message}</p>}
          {writing && <p className="mt-2 flex items-center gap-2 text-[13px] text-sub" role="status"><Spinner size={13} />The AI review is still running.</p>}
        </div>
      ) : writing ? (
        <p className="panel mt-6 flex items-center gap-3 p-5 text-sub" role="status"><Spinner />AI is writing the summary and review. Everything else is ready to use.</p>
      ) : (
        <div className="panel mt-6 flex flex-wrap items-center gap-4 p-5">
          <div className="min-w-0 flex-1 basis-64">
            <p className="font-medium">No AI summary yet</p>
            <p className="text-[13px] text-sub">{config.ai.configured ? ai.message || "Generate a plain-language summary of this project." : "Add an AI key such as GEMINI_API_KEY to backend/.env and restart the backend to enable AI summaries. Everything below comes from static analysis."}</p>
          </div>
          <button className="btn btn-primary" onClick={generate} disabled={busy || !config.ai.configured}>{busy ? <Spinner /> : <Sparkles size={15} />}{busy ? "Generating" : "Generate AI insights"}</button>
        </div>
      )}
      {error && <div className="mt-3"><ErrorNote message={error} onRetry={generate} /></div>}

      <dl className="mt-8 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-5">
        {figures.map(([label, value, target]) => (
          <div key={label} className="relative bg-bg p-4 last:col-span-2 sm:last:col-span-1">
            <dt className="text-[12.5px] text-muted">{label}</dt>
            <dd className="text-[28px] tabular-nums leading-tight">{count(value)}</dd>
            {target && <button className="absolute inset-0 hover:bg-white/5" onClick={() => goTo(target)} aria-label={`Open ${label.toLowerCase()}`} />}
          </div>
        ))}
      </dl>
      <div className="mt-2 mb-8 text-[12.5px] text-muted">{count(metrics.files_total)} files stored, {count(metrics.lines)} lines of code.</div>

      {summary && (
        <>
          <Section title="Purpose"><p className="max-w-2xl text-neutral-300">{summary.purpose}</p></Section>
          <Section title="What it does"><ul className="max-w-2xl list-disc space-y-1 pl-4 text-neutral-300">{summary.what_it_does.map((x) => <li key={x}>{x}</li>)}</ul></Section>
          <Section title="How it works"><p className="max-w-2xl whitespace-pre-line text-neutral-300">{summary.how_it_works}</p></Section>
        </>
      )}

      <Section title="Main components" aside={summary ? "AI description" : "Grouped from file structure"}>
        {summary?.components.length ? (
          <ul className="divide-y divide-line">
            {summary.components.map((c) => (
              <li key={c.name} className="py-3 first:pt-0">
                <p className="font-medium">{c.name}</p><p className="text-sub">{c.description}</p>
                <div className="mt-1 flex flex-wrap gap-x-4">{c.files.map((f) => <button key={f} className="link-path path" onClick={() => openFile(f)}>{f}</button>)}</div>
              </li>
            ))}
          </ul>
        ) : layers.length ? (
          <ul className="divide-y divide-line">
            {layers.map(([layer, files]) => (
              <li key={layer} className="flex flex-wrap gap-x-4 gap-y-1 py-2.5 first:pt-0">
                <span className="w-32 shrink-0">{LAYER_LABELS[layer] ?? layer}</span>
                <span className="flex min-w-0 flex-1 flex-wrap gap-x-4">{files.slice(0, 4).map((f) => <button key={f} className="link-path path" onClick={() => openFile(f)}>{f}</button>)}{files.length > 4 && <span className="text-muted">and {files.length - 4} more</span>}</span>
              </li>
            ))}
          </ul>
        ) : <p className="text-sub">No source components were identified.</p>}
      </Section>

      <Section title="Entry files">
        {analysis.entry_points.length ? (
          <ul className="space-y-2">{analysis.entry_points.map((e) => <li key={e.path}><button className="link-path path" onClick={() => openFile(e.path)}>{e.path}</button><span className="ml-3 text-sub">{e.reason}</span></li>)}</ul>
        ) : <p className="text-sub">No entry point could be established from the code.</p>}
      </Section>

      <Section title="Technologies">
        <div className="flex h-1.5 gap-px overflow-hidden rounded">{analysis.languages.map((l, i) => <div key={l.name} style={{ width: `${l.percent}%`, background: `hsl(0 0% ${Math.max(22, 100 - i * 18)}%)` }} />)}</div>
        <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-1">{analysis.languages.map((l, i) => <li key={l.name} className="flex items-center gap-2"><span className="size-2 rounded-sm" style={{ background: `hsl(0 0% ${Math.max(22, 100 - i * 18)}%)` }} />{l.name}<span className="text-muted">{l.percent}%, {count(l.lines)} lines</span></li>)}</ul>
        <h3 className="mb-2 mt-5 text-[12.5px] text-muted">Frameworks and libraries</h3>
        {analysis.frameworks.length ? <ul className="grid gap-x-8 gap-y-2 sm:grid-cols-2">{analysis.frameworks.map((f) => <li key={f.name}><p>{f.name}</p><p className="text-[12.5px] text-muted">{f.evidence}</p></li>)}</ul> : <p className="text-sub">None detected.</p>}
        {analysis.dependencies.length > 0 && (
          <details className="mt-4 text-sub"><summary>All {analysis.dependencies.length} declared dependencies</summary>
            <ul className="mt-2 grid gap-x-8 sm:grid-cols-2">{analysis.dependencies.map((d, i) => <li key={i} className="path py-0.5">{d.name} <span className="text-muted">{d.version || d.spec}{d.dev ? " (dev)" : ""}</span></li>)}</ul>
          </details>
        )}
      </Section>

      <Section title="Analysis summary">
        <ul className="flex flex-wrap gap-5">{bySeverity.map(([s, n]) => <li key={s} className="flex items-center gap-2"><SeverityBadge level={s} /><span className="tabular-nums">{n}</span></li>)}</ul>
        {ai.review?.improvements.length ? <><h3 className="mb-1 mt-5 text-[12.5px] text-muted">Suggested improvements (AI)</h3><ul className="list-disc space-y-1 pl-4 text-neutral-300">{ai.review.improvements.map((x) => <li key={x}>{x}</li>)}</ul></> : null}
      </Section>

      <Section title="Coverage" aside="What was and was not read">
        <ul className="space-y-1.5 text-sub">
          <li>{analysis.coverage.parsed_files} of {analysis.coverage.stored_files} stored files were parsed for functions and classes.</li>
          <li>{excluded.length ? `Excluded at upload: ${excluded.map(([r, n]) => `${n} ${r}`).join(", ")}.` : "Nothing was excluded at upload."}</li>
          {analysis.coverage.unsupported_files.length > 0 && <li>No parser for: <span className="path">{analysis.coverage.unsupported_files.join(", ")}</span></li>}
          {summary?.caveats.map((c) => <li key={c}>{c}</li>)}
          {analysis.warnings.map((w) => <li key={w} className="text-neutral-300">{w}</li>)}
        </ul>
        {ai.summary && !writing && config.ai.configured && <button className="btn btn-secondary btn-sm mt-4" onClick={generate} disabled={busy}>{busy && <Spinner size={13} />}Retry AI insights</button>}
      </Section>
    </div>
  );
}
