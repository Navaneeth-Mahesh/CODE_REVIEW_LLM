import { Download, Sparkles } from "lucide-react";
import { useState } from "react";
import { Markdown } from "../../components/common/Markdown";
import { ErrorNote, Loading } from "../../components/common/States";
import { useAsync } from "../../hooks/useAsync";
import { useWorkspace } from "../../pages/workspaceContext";
import { getDoc, saveBlob } from "../../services/analysis";

const KINDS = [["readme", "README.md"], ["functions", "Functions"], ["classes", "Classes"], ["api", "API"]] as const;

export default function Documentation() {
  const { project, config } = useWorkspace();
  const [choice, setChoice] = useState<{ kind: string; ai: boolean }>({ kind: "readme", ai: false });
  const doc = useAsync(async () => ({ ...(await getDoc(project.id, choice.kind, choice.ai)), kind: choice.kind }), [project.id, choice.kind, choice.ai]);
  const current = !doc.loading && doc.data?.kind === choice.kind && doc.data.ai === choice.ai ? doc.data : undefined;

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-8">
      <h2 className="display text-[34px]">Documentation</h2>
      <p className="mt-1 text-sub">Generated from the functions, classes and routes found in your code.</p>
      <div className="mt-5 flex flex-wrap items-center gap-2">
        {KINDS.map(([id, label]) => <button key={id} className={`btn btn-sm ${choice.kind === id ? "btn-primary" : "btn-secondary"}`} aria-pressed={choice.kind === id} onClick={() => setChoice({ kind: id, ai: false })}>{label}</button>)}
        <span className="flex-1" />
        {choice.kind === "readme" && <button className="btn btn-secondary btn-sm" disabled={!config.ai.configured || doc.loading} title={config.ai.configured ? "" : "AI is not configured"} onClick={() => (choice.ai ? setChoice({ ...choice, ai: false }) : setChoice({ ...choice, ai: true }))}><Sparkles size={13} />{choice.ai ? "Show static version" : "Write with AI"}</button>}
        <button className="btn btn-secondary btn-sm" disabled={!current} onClick={() => saveBlob(new Blob([current!.markdown], { type: "text/markdown" }), current!.filename)}><Download size={13} />Download</button>
      </div>
      <div className="panel mt-4 p-5 sm:p-7">
        {doc.error && !doc.loading ? <ErrorNote message={doc.error} onRetry={doc.reload} /> : !current ? <Loading label={choice.ai ? "Writing the README" : "Generating"} /> : <Markdown>{current.markdown}</Markdown>}
      </div>
    </div>
  );
}
