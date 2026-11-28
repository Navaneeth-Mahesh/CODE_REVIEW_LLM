import { Download, Menu, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, NavLink, useNavigate, useParams } from "react-router-dom";
import { Sidebar } from "../components/layout/Sidebar";
import { EXTRA, TABS } from "../components/layout/nav";
import { Empty, ErrorNote, Loading, Spinner } from "../components/common/States";
import Architecture from "../features/architecture/Architecture";
import Chat from "../features/chat/Chat";
import CodeWorkbench from "../features/code-intelligence/CodeWorkbench";
import Documentation from "../features/documentation/Documentation";
import Issues from "../features/issues/Issues";
import Learning from "../features/learning/Learning";
import Overview from "../features/overview/Overview";
import Security from "../features/security/Security";
import Settings from "../features/settings/Settings";
import { useAsync } from "../hooks/useAsync";
import { downloadReport, getAnalysis } from "../services/analysis";
import type { Analysis } from "../types";
import { errorMessage } from "../services/api";
import { getConfig, getProject, getTree } from "../services/projects";
import { WorkspaceContext, type WorkspaceValue } from "./workspaceContext";

export default function Workspace() {
  const { projectId = "", tab = "overview" } = useParams();
  const navigate = useNavigate();
  const [menu, setMenu] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  const base = useAsync(async () => {
    const config = await getConfig();
    const project = await getProject(projectId);
    if (!project.has_analysis) return { config, project };
    const [analysis, tree] = await Promise.all([getAnalysis(projectId), getTree(projectId)]);
    return { config, project, analysis, tree };
  }, [projectId]);

  useEffect(() => setMenu(false), [tab]);

  const data = base.data?.project.id === projectId ? base.data : undefined;

  // Static results open at once; keep fetching while the AI insights are still being written.
  const [update, setUpdate] = useState<{ base: Analysis; analysis: Analysis }>();
  const analysis = update && update.base === data?.analysis ? update.analysis : data?.analysis;
  useEffect(() => {
    const first = data?.analysis;
    if (!first || analysis?.ai.status !== "running") return;
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      const next = await getAnalysis(projectId).catch(() => undefined);
      if (!live) return;
      if (next) setUpdate({ base: first, analysis: next });
      timer = setTimeout(poll, 1500);
    };
    timer = setTimeout(poll, 1000);
    return () => { live = false; clearTimeout(timer); };
  }, [data?.analysis, analysis?.ai.status, projectId]);

  const value = useMemo<WorkspaceValue | null>(() => {
    if (!data || !analysis || !data.tree) return null;
    const go = (target: string, query: Record<string, string> = {}) => {
      const search = new URLSearchParams(query).toString();
      navigate(`/projects/${projectId}/workspace/${target}${search ? `?${search}` : ""}`);
    };
    return {
      project: data.project, analysis, tree: data.tree, config: data.config,
      paths: new Set(data.tree.files.map((f) => f.path)),
      openFile: (path, line, endLine) => go("explorer", { file: path, ...(line ? { line: String(line) } : {}), ...(endLine ? { end: String(endLine) } : {}) }),
      explainAt: (path, start, end) => go("intelligence", { file: path, line: String(start), end: String(end), run: String(Date.now()) }),
      goTo: (target) => go(target),
      reloadAnalysis: base.reload,
    };
  }, [data, analysis, navigate, projectId, base.reload]);

  if (base.error) {
    return <main className="mx-auto max-w-lg px-4 py-24"><ErrorNote message={base.error} onRetry={base.reload} /><p className="mt-4 text-center"><Link className="link-path" to="/">Back to all projects</Link></p></main>;
  }
  if (!data) return <Loading label="Opening workspace" />;
  if (!value) return <Navigate to={`/projects/${projectId}`} replace />;

  const known = [...TABS, ...EXTRA].some((t) => t.id === tab);
  const findings = value.analysis.findings;
  const counts = { issues: findings.filter((f) => f.kind === "quality").length, security: findings.filter((f) => f.kind === "security").length };
  const sidebar = <Sidebar projectId={projectId} counts={counts} onNavigate={() => setMenu(false)} />;
  const full = ["explorer", "intelligence", "architecture", "ask"].includes(tab);

  async function exportPdf() {
    setExporting(true);
    setExportError("");
    try { await downloadReport(projectId); } catch (e) { setExportError(errorMessage(e)); }
    setExporting(false);
  }

  return (
    <WorkspaceContext.Provider value={value}>
      <div className="flex h-dvh overflow-hidden">
        <aside className="hidden w-56 shrink-0 border-r border-line lg:block">{sidebar}</aside>
        {menu && (
          <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-label="Navigation">
            <div className="absolute inset-0 bg-black/70" onClick={() => setMenu(false)} />
            <div className="absolute inset-y-0 left-0 w-64 border-r border-line">{sidebar}</div>
            <button className="btn btn-secondary absolute left-[268px] top-3 !px-2.5" onClick={() => setMenu(false)} aria-label="Close menu"><X size={16} /></button>
          </div>
        )}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="border-b border-line">
            <div className="flex h-12 items-center gap-3 px-3 sm:px-5">
              <button className="btn btn-ghost !px-2 lg:hidden" onClick={() => setMenu(true)} aria-label="Open menu"><Menu size={18} /></button>
              <h1 className="min-w-0 truncate font-medium">{value.project.name}</h1>
              <button className="btn btn-secondary btn-sm ml-auto" onClick={exportPdf} disabled={exporting}>{exporting ? <Spinner size={13} /> : <Download size={13} />}<span>Export PDF</span></button>
            </div>
            <nav aria-label="Sections" className="flex gap-5 overflow-x-auto px-4 [scrollbar-width:none] sm:px-5">
              {TABS.map((t) => (
                <NavLink key={t.id} to={`/projects/${projectId}/workspace/${t.id}`} ref={(el) => { if (el && t.id === tab && el.parentElement) { const p = el.parentElement; if (el.offsetLeft < p.scrollLeft || el.offsetLeft + el.offsetWidth > p.scrollLeft + p.clientWidth) p.scrollLeft = el.offsetLeft - 16; } }}
                  className={`whitespace-nowrap border-b py-2 text-[13px] transition-colors ${tab === t.id || (tab === "overview" && t.id === "overview") ? "border-white text-fg" : "border-transparent text-muted hover:text-fg"}`}>
                  {t.tab}
                </NavLink>
              ))}
            </nav>
          </header>
          {exportError && <div className="p-3"><ErrorNote message={exportError} onRetry={exportPdf} /></div>}
          <main className={`min-h-0 flex-1 ${full ? "overflow-hidden" : "overflow-auto"}`}>
            {!known ? <Empty title="This section does not exist"><button className="link-path" onClick={() => value.goTo("overview")}>Go to the overview</button></Empty>
              : tab === "overview" ? <Overview />
              : tab === "explorer" || tab === "intelligence" ? <CodeWorkbench key={projectId} mode={tab} />
              : tab === "issues" ? <Issues key="issues" />
              : tab === "security" ? <Security />
              : tab === "architecture" ? <Architecture />
              : tab === "ask" ? <Chat key={projectId} />
              : tab === "learn" ? <Learning />
              : tab === "docs" ? <Documentation />
              : <Settings />}
          </main>
        </div>
      </div>
    </WorkspaceContext.Provider>
  );
}
