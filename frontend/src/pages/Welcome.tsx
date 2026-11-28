import { Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Assistant } from "../components/assistant/Assistant";
import { ConfirmDialog } from "../components/common/ConfirmDialog";
import { Logo } from "../components/common/Logo";
import { ErrorNote, Loading } from "../components/common/States";
import { useAsync } from "../hooks/useAsync";
import { errorMessage } from "../services/api";
import { deleteProject, getConfig, listProjects } from "../services/projects";
import type { ProjectListItem } from "../types";
import { date, plural } from "../utils/format";
import Upload from "./Upload";

export default function Welcome() {
  // Config first: it creates the session cookie that the project list depends on.
  const state = useAsync(async () => {
    const config = await getConfig();
    return { config, projects: await listProjects() };
  }, []);
  const [removing, setRemoving] = useState<ProjectListItem | null>(null);
  const [removeError, setRemoveError] = useState("");

  async function remove() {
    if (!removing) return;
    try {
      await deleteProject(removing.id);
      state.reload();
    } catch (e) {
      setRemoveError(errorMessage(e));
    }
    setRemoving(null);
  }

  return (
    <div className="relative min-h-dvh overflow-hidden">
      <div className="gridlines pointer-events-none absolute inset-x-0 top-0 h-[760px]" />
      <header className="relative flex items-center justify-between px-5 py-4 sm:px-8">
        <Logo />
        {state.data && <span className="text-[13px] text-muted">{state.data.config.ai.configured ? state.data.config.ai.model : "AI not configured"}</span>}
      </header>
      <main className="relative mx-auto flex max-w-xl flex-col items-center px-4 pb-16 text-center">
        <h1 className="display mt-4 text-[42px] sm:mt-6 sm:text-[60px]">Let’s understand your code.</h1>
        <p className="mt-3 max-w-md text-[15px] text-sub">Upload your project. Discover how it works. Understand every line with AI.</p>
        <Assistant className="my-1 h-[230px] w-full sm:h-[290px]" />
        {state.data ? <Upload config={state.data.config} /> : state.error ? <ErrorNote message={state.error} onRetry={state.reload} /> : <Loading label="Connecting" />}
        {state.data && !state.data.config.ai.configured && (
          <p className="mt-3 text-[12.5px] text-muted">AI explanations need an AI key, such as <code className="font-mono">GEMINI_API_KEY</code>, in <code className="font-mono">backend/.env</code>. Static analysis works without it.</p>
        )}
        {state.data && state.data.projects.length > 0 && (
          <section className="mt-12 w-full text-left">
            <h2 className="section-title mb-2">Your projects</h2>
            {removeError && <ErrorNote message={removeError} />}
            <ul className="divide-y divide-line border-y border-line">
              {state.data.projects.map((p) => (
                <li key={p.id} className="flex items-center gap-3">
                  <Link to={p.has_analysis ? `/projects/${p.id}/workspace` : `/projects/${p.id}`} className="min-w-0 flex-1 py-3 hover:underline">
                    <p className="truncate font-medium">{p.name}</p>
                    <p className="text-[12.5px] text-muted">{plural(p.files, "file")}, uploaded {date(p.created_at)}</p>
                  </Link>
                  <button className="btn btn-ghost btn-sm" onClick={() => setRemoving(p)} aria-label={`Delete ${p.name}`}><Trash2 size={14} /></button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </main>
      <ConfirmDialog open={!!removing} title="Delete this project?" confirmLabel="Delete project" onConfirm={remove} onCancel={() => setRemoving(null)}>
        “{removing?.name}”, its analysis and chat history will be permanently removed.
      </ConfirmDialog>
    </div>
  );
}
