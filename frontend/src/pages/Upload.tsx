import { Archive, FileUp, FolderUp, ShieldCheck, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ErrorNote } from "../components/common/States";
import { errorMessage, upload } from "../services/api";
import type { AppConfig, Project } from "../types";
import { buildSelection, fromDrop, fromFileList, type Selection } from "../utils/files";
import { bytes, plural } from "../utils/format";

export default function Upload({ config }: { config: AppConfig }) {
  const navigate = useNavigate();
  const [selection, setSelection] = useState<Selection | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [progress, setProgress] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);
  const folderInput = useRef<HTMLInputElement>(null);
  const filesInput = useRef<HTMLInputElement>(null);
  const zipInput = useRef<HTMLInputElement>(null);
  const abort = useRef<AbortController | null>(null);
  const canPickFolders = "webkitdirectory" in document.createElement("input");
  const busy = progress !== null;

  const choose = useCallback((build: () => Selection) => {
    setError("");
    try {
      const next = build();
      setSelection(next);
      setName(next.suggestedName.slice(0, 120));
    } catch (e) {
      setSelection(null);
      setError(errorMessage(e));
    }
  }, []);

  useEffect(() => () => abort.current?.abort(), []);

  // Dropping outside the target must not make the browser open the file.
  useEffect(() => {
    const stop = (e: Event) => e.preventDefault();
    window.addEventListener("dragover", stop);
    window.addEventListener("drop", stop);
    return () => { window.removeEventListener("dragover", stop); window.removeEventListener("drop", stop); };
  }, []);

  async function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    if (busy) return;
    try {
      const { items, excluded } = await fromDrop(event.dataTransfer);
      choose(() => buildSelection(items, config, excluded));
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  function picked(input: HTMLInputElement) {
    if (input.files?.length) {
      const items = fromFileList(input.files);
      choose(() => buildSelection(items, config));
    }
    input.value = "";
  }

  async function submit() {
    if (!selection) return;
    setError("");
    setProgress(0);
    const form = new FormData();
    form.append("name", name.trim() || selection.suggestedName);
    if (selection.kind === "zip") form.append("archive", selection.files[0].file);
    else {
      selection.files.forEach((f) => form.append("files", f.file, f.file.name));
      form.append("paths", JSON.stringify(selection.files.map((f) => f.path)));
      form.append("client_excluded", JSON.stringify(selection.excluded));
    }
    abort.current = new AbortController();
    try {
      const project = await upload<Project>("/projects", form, setProgress, abort.current.signal);
      navigate(`/projects/${project.id}`);
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError(errorMessage(e));
      setProgress(null);
    }
  }

  const excluded = Object.entries(selection?.excluded ?? {});

  return (
    <section aria-label="Import a project" className="w-full">
      <div onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setDragging(false)} onDrop={drop}
        className={`rounded-xl border border-dashed p-4 transition-colors sm:p-6 ${dragging ? "border-white bg-card" : "border-neutral-800"}`}>
        {!selection ? (
          <div className="flex flex-col items-center gap-4">
            <div className="grid w-full gap-3 sm:grid-cols-2">
              <button className="btn btn-primary btn-lg" onClick={() => folderInput.current!.click()} disabled={!canPickFolders}><FolderUp size={17} />Import folder</button>
              <button className="btn btn-secondary btn-lg" onClick={() => filesInput.current!.click()}><FileUp size={17} />Import files</button>
            </div>
            <p className="text-center text-sub">
              {dragging ? "Drop to add these files" : "Or drag a folder, files or a ZIP here."}{" "}
              <button className="link-path inline-flex items-center gap-1.5" onClick={() => zipInput.current!.click()}><Archive size={13} />Upload a ZIP</button>
            </p>
            {!canPickFolders && <p className="text-center text-[13px] text-muted">This browser cannot select folders. Upload the project as a ZIP instead.</p>}
          </div>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-4 text-left">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-medium">{selection.kind === "zip" ? selection.files[0].file.name : `${plural(selection.files.length, "file")} ready to upload`}</p>
                <p className="text-[13px] text-sub">{bytes(selection.size)}{selection.kind === "zip" && ". Contents are checked and filtered on the server."}</p>
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => { abort.current?.abort(); setSelection(null); setProgress(null); }} aria-label={busy ? "Cancel upload" : "Clear selection"}><X size={15} /></button>
            </div>
            {excluded.length > 0 && (
              <details className="text-[13px] text-sub">
                <summary>Left out: {excluded.map(([reason, n]) => `${n} ${reason}`).join(", ")}</summary>
                <ul className="mt-2 space-y-0.5">{selection.examples.map((x) => <li key={x.path}><span className="path">{x.path}</span> <span className="text-muted">{x.reason}</span></li>)}</ul>
              </details>
            )}
            <label className="block">
              <span className="mb-1.5 block text-[13px] text-sub">Project name</span>
              <input className="field" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required disabled={busy} />
            </label>
            {busy ? (
              <div role="progressbar" aria-valuenow={Math.round(progress * 100)} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
                <div className="h-1 overflow-hidden rounded bg-line"><div className="h-full bg-white transition-[width]" style={{ width: `${progress * 100}%` }} /></div>
                <p className="mt-2 text-[13px] text-sub">{progress < 1 ? `Uploading, ${Math.round(progress * 100)}%` : "Upload received. Checking and storing files"}</p>
              </div>
            ) : (
              <button className="btn btn-primary btn-lg w-full" type="submit">Upload project</button>
            )}
          </form>
        )}
        <input ref={folderInput} type="file" className="hidden" multiple {...{ webkitdirectory: "" }} onChange={(e) => picked(e.target)} data-testid="folder-input" />
        <input ref={filesInput} type="file" className="hidden" multiple onChange={(e) => picked(e.target)} data-testid="files-input" />
        <input ref={zipInput} type="file" className="hidden" accept=".zip,application/zip" onChange={(e) => picked(e.target)} data-testid="zip-input" />
      </div>
      {error && <div className="mt-3 text-left"><ErrorNote message={error} /></div>}
      <p className="mt-4 flex items-start justify-center gap-2 text-[12.5px] leading-relaxed text-muted">
        <ShieldCheck size={15} className="mt-0.5 shrink-0" />
        <span>
          Environment files, keys, credentials, dependencies and binaries are excluded from analysis. Your code is never run.
          {config.retention_hours > 0 && ` Projects are deleted after ${config.retention_hours} hours.`}
          {config.ai.configured ? ` AI features send redacted code excerpts to ${config.ai.provider}.` : ""}
        </span>
      </p>
    </section>
  );
}
