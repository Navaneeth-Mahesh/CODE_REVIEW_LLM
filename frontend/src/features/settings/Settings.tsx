import { Trash2 } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ConfirmDialog } from "../../components/common/ConfirmDialog";
import { ErrorNote, Spinner } from "../../components/common/States";
import { useWorkspace } from "../../pages/workspaceContext";
import { startAnalysis } from "../../services/analysis";
import { errorMessage } from "../../services/api";
import { deleteProject, testAi, type AiTest } from "../../services/projects";
import { bytes, date } from "../../utils/format";
import { Section } from "../overview/Overview";

export default function Settings() {
  const { project, config } = useWorkspace();
  const navigate = useNavigate();
  const [test, setTest] = useState<AiTest>();
  const [testing, setTesting] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function check() {
    setTesting(true); setTest(undefined);
    try { setTest(await testAi()); } catch (e) { setTest({ ok: false, message: errorMessage(e), results: [] }); }
    setTesting(false);
  }
  async function act(action: () => Promise<unknown>, to: string) {
    setBusy(true); setError("");
    try { await action(); navigate(to); } catch (e) { setError(errorMessage(e)); setBusy(false); setConfirm(false); }
  }
  const row = (label: string, value: React.ReactNode) => <div className="grid gap-x-4 py-1.5 sm:grid-cols-[170px_minmax(0,1fr)]"><dt className="text-muted">{label}</dt><dd className="min-w-0 break-words">{value}</dd></div>;

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-8">
      <h2 className="display mb-6 text-[34px]">Settings</h2>
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}
      <Section title="AI providers" aside={config.ai.providers.length > 1 ? "Working together" : undefined}>
        {config.ai.providers.length ? (
          <ul className="divide-y divide-line border-y border-line">
            {config.ai.providers.map((p) => {
              const result = test?.results.find((r) => r.id === p.id);
              return (
                <li key={p.id} className="py-2">
                  <p className="flex flex-wrap items-baseline gap-x-3"><span className="font-medium">{p.label}</span><span className="path text-muted">{p.model}</span>{p.cooling_seconds > 0 && <span className="text-[12px] text-sub">Paused after an error, {p.cooling_seconds}s left</span>}</p>
                  {result && <p role="status" className={`mt-1 border-l-[3px] pl-2 text-[13px] ${result.ok ? "border-white text-sub" : "border-error text-fg"}`}>{result.ok ? "Success. " : "Failed. "}{result.message}</p>}
                </li>
              );
            })}
          </ul>
        ) : <p>No AI key is configured.</p>}
        <p className="mt-2 max-w-xl text-sub">Keys are set in <span className="path">backend/.env</span>: GEMINI_API_KEY, GROQ_API_KEY, MISTRAL_API_KEY, OPENROUTER_API_KEY, NVIDIA_API_KEY or CEREBRAS_API_KEY. Add as many as you have, then restart the backend. Keys are never sent to the browser.</p>
        {config.ai.configured && <button className="btn btn-secondary mt-3" onClick={check} disabled={testing}>{testing && <Spinner />}Test connections</button>}
        {test && <p role="status" className="mt-2">{test.results.length > 1 ? "" : test.ok ? "Success. " : "Failed. "}{test.message}</p>}
      </Section>
      <Section title="This project">
        <dl>{row("Name", project.name)}{row("Uploaded", date(project.created_at))}{row("Deleted automatically", project.expires_at ? date(project.expires_at) : "Never")}{row("Stored size", bytes(project.meta.size))}{row("Source", project.meta.source === "zip" ? "ZIP archive" : "Files and folders")}</dl>
        <button className="btn btn-secondary mt-3" disabled={busy} onClick={() => act(() => startAnalysis(project.id), `/projects/${project.id}`)}>Analyse again</button>
      </Section>
      <Section title="Privacy and limits">
        <ul className="max-w-xl list-disc space-y-1 pl-4 text-sub">
          <li>Uploaded code is parsed but never executed.</li>
          <li>Files are stored in the server’s {config.database} database and are visible only to this browser session. Clearing cookies removes your access.</li>
          <li>AI features send excerpts with detected secrets redacted to {config.ai.configured ? config.ai.provider : "the AI providers you configure"}. Detection cannot catch every secret. Some free tiers may use submitted text to improve their models.</li>
          <li>{config.osv_enabled ? "Dependency names and versions are sent to osv.dev to look up vulnerabilities." : "Dependency vulnerability lookup is turned off."}</li>
          <li>Semgrep is {config.semgrep_available ? "installed" : "not installed; built-in rules are used"}.</li>
          <li>Limits: {config.limits.max_upload_mb} MB per upload, {config.limits.max_files} files, {config.limits.max_file_kb} KB per source file.</li>
        </ul>
      </Section>
      <Section title="Delete project" aside="This cannot be undone">
        <p className="mb-3 text-sub">Removes the files, analysis, AI answers and chat history from the server.</p>
        <button className="btn btn-primary" onClick={() => setConfirm(true)}><Trash2 size={15} />Delete project</button>
      </Section>
      <ConfirmDialog open={confirm} title="Delete this project?" confirmLabel="Delete project" busy={busy} onCancel={() => setConfirm(false)} onConfirm={() => act(() => deleteProject(project.id), "/")}>“{project.name}” will be permanently removed.</ConfirmDialog>
    </div>
  );
}
