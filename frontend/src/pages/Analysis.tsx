import { ArrowLeft, Play, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { StageList } from "../components/analysis/StageList";
import { Assistant } from "../components/assistant/Assistant";
import { Logo } from "../components/common/Logo";
import { Empty, ErrorNote, Loading, Spinner } from "../components/common/States";
import { useAsync } from "../hooks/useAsync";
import { getStatus, startAnalysis } from "../services/analysis";
import { errorMessage } from "../services/api";
import { getProject } from "../services/projects";
import type { StatusResponse } from "../types";
import { bytes, count } from "../utils/format";

export default function Analysis() {
  const { projectId = "" } = useParams();
  const navigate = useNavigate();
  const project = useAsync(() => getProject(projectId), [projectId]);
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setStatus(await getStatus(projectId));
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    }
  }, [projectId]);

  useEffect(() => { void refresh(); }, [refresh]);

  const running = status?.status === "running";
  useEffect(() => {
    if (!running) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      await refresh();
      if (live) timer = setTimeout(poll, 600);
    };
    timer = setTimeout(poll, 300);
    return () => { live = false; clearTimeout(timer); };
  }, [running, refresh]);

  async function start() {
    setStarting(true);
    setError("");
    try {
      await startAnalysis(projectId);
    } catch (e) {
      setError(errorMessage(e));
    }
    await refresh();
    setStarting(false);
  }

  if (project.error) {
    return <Shell><Empty title={project.status === 404 ? "Project not found" : "Could not open the project"}><p className="mb-4">{project.error}</p><Link to="/" className="btn btn-primary">Upload a project</Link></Empty></Shell>;
  }
  if (!project.data) return <Shell><Loading label="Loading project" /></Shell>;

  const meta = project.data.meta;
  const state = status?.status;
  const finished = state === "completed" || state === "completed_with_warnings";
  const progress = status?.progress;
  const resultsReady = running && Boolean(progress?.results_ready);
  const facts: [string, string][] = [
    ["Files", count(meta.files)], ["Folders", count(meta.folders)], ["Upload size", bytes(meta.size)], ["Lines of code", count(meta.lines)],
  ];
  const excluded = Object.entries(meta.excluded_counts);

  return (
    <Shell>
      <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:gap-16">
        <div>
          <h1 className="display break-words text-[40px] sm:text-[48px]">{project.data.name}</h1>
          <dl className="mt-6 grid grid-cols-2 border-t border-line">
            {facts.map(([label, value]) => (
              <div key={label} className="border-b border-line py-3">
                <dt className="text-[12.5px] text-muted">{label}</dt>
                <dd className="text-[22px] tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <h2 className="mb-2 mt-6 text-[12.5px] text-muted">Detected languages</h2>
          <div className="flex flex-wrap gap-1.5">{meta.languages.length ? meta.languages.map((l) => <span key={l.name} className="chip">{l.name}<span className="text-muted">{l.percent}%</span></span>) : <span className="text-sub">No programming languages found</span>}</div>
          <h2 className="mb-2 mt-5 text-[12.5px] text-muted">Detected frameworks</h2>
          <div className="flex flex-wrap gap-1.5">{meta.frameworks.length ? meta.frameworks.map((f) => <span key={f.name} className="chip" title={f.evidence}>{f.name}</span>) : <span className="text-sub">None detected from manifests or imports</span>}</div>
          {excluded.length > 0 && (
            <details className="mt-5 text-[13px] text-sub">
              <summary>Excluded from analysis: {excluded.map(([r, n]) => `${n} ${r}`).join(", ")}</summary>
              <ul className="mt-2 max-h-48 space-y-0.5 overflow-auto">{meta.excluded.map((x) => <li key={x.path}><span className="path">{x.path}</span> <span className="text-muted">{x.reason}</span></li>)}</ul>
            </details>
          )}
          <div className="mt-7 flex flex-wrap gap-2">
            {(state === "idle" || state === "failed") && (
              <button className="btn btn-primary btn-lg" onClick={start} disabled={starting}>
                {starting ? <Spinner /> : state === "failed" ? <RotateCcw size={16} /> : <Play size={16} />}
                {state === "failed" ? "Retry analysis" : "Start analysis"}
              </button>
            )}
            {finished && (
              <>
                <button className="btn btn-primary btn-lg" onClick={() => navigate(`/projects/${projectId}/workspace`)}>Open workspace</button>
                <button className="btn btn-ghost btn-lg" onClick={start} disabled={starting}><RotateCcw size={15} />Analyse again</button>
              </>
            )}
            {resultsReady && <button className="btn btn-primary btn-lg" onClick={() => navigate(`/projects/${projectId}/workspace`)}>Open workspace</button>}
            {running && <p className="flex items-center gap-2.5 text-sub" role="status"><Spinner />{resultsReady ? "Results are ready. AI insights are still being written." : "Analysing your project"}</p>}
          </div>
        </div>
        <div>
          {error && <div className="mb-4"><ErrorNote message={error} onRetry={refresh} /></div>}
          {!status ? !error && <Loading /> : state === "idle" ? (
            <div className="flex h-full min-h-72 flex-col items-center justify-center text-center">
              <Assistant className="h-64 w-full" />
              <p className="max-w-xs text-sub">Ready when you are. Analysis reads your files and builds the report.</p>
            </div>
          ) : (
            <>
              <div className="mb-2 flex items-baseline justify-between">
                <h2 className="section-title">{running ? "In progress" : state === "failed" ? "Analysis failed" : "Analysis complete"}</h2>
                <span className="tabular-nums text-sub">{progress!.completed} of {progress!.total} stages</span>
              </div>
              <div className="h-px bg-line" role="progressbar" aria-valuemin={0} aria-valuemax={progress!.total} aria-valuenow={progress!.completed}>
                <div className="h-px bg-white transition-[width] duration-500" style={{ width: `${(progress!.completed / progress!.total) * 100}%` }} />
              </div>
              {progress!.error && <div className="mt-3"><ErrorNote message={progress!.error} /></div>}
              <StageList stages={progress!.stages} />
              {finished && progress!.warnings.length > 0 && (
                <div className="mt-3 rounded-lg border border-line p-4 text-[13px] text-sub">
                  <p className="font-medium text-fg">Finished with notes</p>
                  <ul className="mt-1 list-disc pl-4">{progress!.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh">
      <header className="flex items-center justify-between border-b border-line px-5 py-3.5 sm:px-8">
        <Link to="/"><Logo /></Link>
        <Link to="/" className="btn btn-ghost btn-sm"><ArrowLeft size={14} />All projects</Link>
      </header>
      <main className="mx-auto max-w-5xl px-5 py-10 sm:px-8">{children}</main>
    </div>
  );
}
