import { ArrowUp, Square, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ConfirmDialog } from "../../components/common/ConfirmDialog";
import { Mark } from "../../components/common/Logo";
import { Markdown } from "../../components/common/Markdown";
import { ErrorNote, Loading, Spinner } from "../../components/common/States";
import { useWorkspace } from "../../pages/workspaceContext";
import { errorMessage } from "../../services/api";
import { askQuestion, clearHistory, getHistory } from "../../services/chat";
import type { ChatMessage, Reference } from "../../types";

const SUGGESTIONS = [
  "What does this project do?", "Explain the authentication system.", "Which file handles API requests?", "Where is the database connected?",
  "What DSA concepts are used?", "How can I improve this project?", "Explain how the frontend communicates with the backend.",
];

export default function Chat() {
  const { project, config, openFile, paths, analysis } = useWorkspace();
  const [messages, setMessages] = useState<ChatMessage[] | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [failed, setFailed] = useState("");
  const [confirm, setConfirm] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);

  const load = () => getHistory(project.id).then((m) => { setMessages(m); setError(""); }, (e) => setError(errorMessage(e)));
  useEffect(() => { void load(); return () => controller.current?.abort(); }, [project.id]);
  useEffect(() => { if (pinned.current) scroller.current?.scrollTo({ top: scroller.current.scrollHeight }); }, [messages]);

  async function ask(question: string) {
    const text = question.trim();
    if (!text || busy || !config.ai.configured || !messages) return;
    setBusy(true); setError(""); setFailed(""); setInput(""); pinned.current = true;
    const before = messages;
    let answer: ChatMessage = { role: "assistant", content: "", references: [], pending: true };
    const push = (patch: Partial<ChatMessage>) => {
      answer = { ...answer, ...patch };
      setMessages([...before, { role: "user", content: text, references: [] }, answer]);
    };
    push({});
    const abort = (controller.current = new AbortController());
    try {
      await askQuestion(project.id, text, "", {
        onRefs: (references: Reference[], coverage) => push({ references, coverage }),
        onDelta: (chunk) => push({ content: answer.content + chunk }),
      }, abort.signal);
      push({ pending: false });
    } catch (e) {
      // Unfinished answers are not saved on the server, so they are removed here too.
      setMessages(before);
      setFailed(text);
      setError(abort.signal.aborted ? "Stopped. The unfinished answer was not saved." : errorMessage(e));
    }
    setBusy(false);
  }

  async function clear() {
    setConfirm(false);
    try { await clearHistory(project.id); setMessages([]); setError(""); } catch (e) { setError(errorMessage(e)); }
  }

  const suggestions = analysis.symbols[0] ? [...SUGGESTIONS, `Explain the ${analysis.symbols[0].name} ${analysis.symbols[0].kind} like I’m a beginner.`] : SUGGESTIONS;

  return (
    <div className="flex h-full flex-col">
      <div ref={scroller} className="min-h-0 flex-1 overflow-auto" onScroll={(e) => { const el = e.currentTarget; pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60; }}>
        <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
          {!messages ? (error ? <ErrorNote message={error} onRetry={load} /> : <Loading label="Loading conversation" />) : messages.length === 0 ? (
            <div className="pt-4 sm:pt-12">
              <Mark size={34} />
              <h2 className="display mt-4 text-[36px]">Ask about {project.name}</h2>
              <p className="mt-2 max-w-md text-sub">Answers are based on excerpts retrieved from your project, with the files listed under each reply.</p>
              <ul className="mt-7 grid gap-2 sm:grid-cols-2">
                {suggestions.map((s) => <li key={s}><button className="panel h-full w-full px-3.5 py-2.5 text-left text-neutral-300 transition-colors hover:border-neutral-500 disabled:opacity-50" disabled={!config.ai.configured} onClick={() => ask(s)}>{s}</button></li>)}
              </ul>
            </div>
          ) : (
            <ol className="space-y-7" aria-live="polite">
              {messages.map((m, i) => m.role === "user" ? (
                <li key={m.id ?? `u${i}`} className="ml-auto w-fit max-w-[85%] whitespace-pre-wrap break-words rounded-lg bg-white px-3.5 py-2 text-black">{m.content}</li>
              ) : (
                <li key={m.id ?? `a${i}`} className="flex gap-3">
                  <span className="mt-1 shrink-0"><Mark size={18} /></span>
                  <div className="min-w-0 flex-1">
                    {m.content ? <Markdown paths={paths} onPath={openFile}>{m.content}</Markdown> : <p className="flex items-center gap-2 text-sub"><Spinner />{m.references.length ? "Writing the answer" : "Finding relevant code"}</p>}
                    {m.references.length > 0 && (
                      <details className="mt-3 text-[12.5px] text-muted">
                        <summary>Context from {new Set(m.references.map((r) => r.path)).size} files. {m.coverage}</summary>
                        <ul className="mt-1">{m.references.map((r, j) => <li key={j}><button className="link-path path" onClick={() => openFile(r.path, r.start_line, r.end_line)}>{r.path}{r.start_line ? `:${r.start_line}-${r.end_line}` : ""}</button></li>)}</ul>
                      </details>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          )}
          {messages && error && <div className="mt-5"><ErrorNote message={error} onRetry={failed ? () => ask(failed) : undefined} /></div>}
        </div>
      </div>
      <div className="border-t border-line p-3">
        <form className="mx-auto flex max-w-3xl items-end gap-2" onSubmit={(e) => { e.preventDefault(); void ask(input); }}>
          {messages && messages.length > 0 && !busy && <button type="button" className="btn btn-ghost !h-11" onClick={() => setConfirm(true)} aria-label="Clear chat history"><Trash2 size={15} /></button>}
          <textarea className="field !h-11 max-h-40 min-h-11 resize-none py-2.5 [field-sizing:content]" rows={1} value={input} maxLength={4000} disabled={!config.ai.configured}
            placeholder={config.ai.configured ? "Ask a question about this project" : "AI is not configured"} aria-label="Your question"
            onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void ask(input); } }} />
          {busy ? <button type="button" className="btn btn-secondary !h-11 !w-11 !px-0" onClick={() => controller.current?.abort()} aria-label="Stop answering"><Square size={13} className="fill-current" /></button>
            : <button className="btn btn-primary !h-11 !w-11 !px-0" disabled={!input.trim() || !config.ai.configured} aria-label="Send question"><ArrowUp size={17} /></button>}
        </form>
        {!config.ai.configured && <p className="mt-2 text-center text-[12.5px] text-muted">To use chat, add an AI key such as GEMINI_API_KEY to backend/.env and restart the backend.</p>}
      </div>
      <ConfirmDialog open={confirm} title="Clear this conversation?" confirmLabel="Clear history" onConfirm={clear} onCancel={() => setConfirm(false)}>All messages for this project will be deleted.</ConfirmDialog>
    </div>
  );
}
