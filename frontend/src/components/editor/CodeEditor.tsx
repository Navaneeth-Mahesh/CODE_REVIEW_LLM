import Editor from "@monaco-editor/react";
import { useEffect, useRef, useState } from "react";
import { monacoLanguage } from "../../utils/format";
import type { CodeProblem } from "../../utils/problems";
import { Loading } from "../common/States";
import { editorOptions, monaco } from "./monaco";

export interface CodeSelection { start: number; end: number; text: string }
interface Props {
  path: string; language: string; content: string;
  highlight?: { start: number; end: number } | null;
  problems?: CodeProblem[];
  /** Scroll to a line; a new object scrolls again. */
  reveal?: { line: number } | null;
  onSelect: (selection: CodeSelection | null) => void;
  onExplain: (selection: CodeSelection) => void;
}

function readSelection(editor: monaco.editor.ICodeEditor): CodeSelection | null {
  const range = editor.getSelection();
  const model = editor.getModel();
  if (!range || !model || range.isEmpty()) return null;
  // A selection ending at column 1 does not include that final line.
  const end = range.endColumn === 1 && range.endLineNumber > range.startLineNumber ? range.endLineNumber - 1 : range.endLineNumber;
  const text = model.getValueInRange(range);
  return text.trim() ? { start: range.startLineNumber, end, text } : null;
}

const COLOURS = { error: "#ff4d4f", warning: "#d9a21b" };

/** Red (or amber) bar, tinted line, underline, hover text and a mark in the scrollbar. */
function showProblems(editor: monaco.editor.IStandaloneCodeEditor, problems: CodeProblem[]) {
  const model = editor.getModel();
  if (!model) return () => {};
  const last = model.getLineCount();
  const valid = problems.filter((p) => p.line >= 1 && p.line <= last);
  const decorations = editor.createDecorationsCollection(
    // Errors are added last so their colour wins where both mark a line.
    [...valid].sort((a, b) => (a.level === "error" ? 1 : 0) - (b.level === "error" ? 1 : 0)).map((p) => ({
      range: new monaco.Range(p.line, 1, Math.min(p.endLine, p.line + 30, last), 1),
      options: {
        isWholeLine: true, className: `cc-${p.level}-line`, linesDecorationsClassName: `cc-${p.level}-bar`,
        overviewRuler: { color: COLOURS[p.level], position: monaco.editor.OverviewRulerLane.Full },
        zIndex: p.level === "error" ? 2 : 1,
      },
    })),
  );
  monaco.editor.setModelMarkers(model, "codeclarity", valid.map((p) => ({
    startLineNumber: p.line, endLineNumber: p.line,
    startColumn: model.getLineFirstNonWhitespaceColumn(p.line) || 1, endColumn: model.getLineMaxColumn(p.line),
    severity: p.level === "error" ? monaco.MarkerSeverity.Error : monaco.MarkerSeverity.Warning,
    message: [p.title, p.detail, p.fix && `Fix: ${p.fix}`].filter(Boolean).join("\n"), source: p.origin,
  })));
  return () => {
    decorations.clear();
    if (!model.isDisposed()) monaco.editor.setModelMarkers(model, "codeclarity", []);
  };
}

export default function CodeEditor({ path, language, content, highlight, problems, reveal, onSelect, onExplain }: Props) {
  const [editor, setEditor] = useState<monaco.editor.IStandaloneCodeEditor | null>(null);
  const callbacks = useRef({ onSelect, onExplain });
  callbacks.current = { onSelect, onExplain };

  useEffect(() => {
    if (!editor) return;
    const node = Object.assign(document.createElement("button"), { className: "explain-widget", textContent: "Explain Selection", type: "button" });
    let position: monaco.editor.IContentWidgetPosition | null = null;
    const widget: monaco.editor.IContentWidget = { getId: () => "cc.explain", getDomNode: () => node, getPosition: () => position, allowEditorOverflow: true };
    const explain = () => { const s = readSelection(editor); if (s) callbacks.current.onExplain(s); };
    node.onmousedown = (e) => { e.preventDefault(); e.stopPropagation(); };
    node.onclick = explain;
    editor.addContentWidget(widget);
    const listener = editor.onDidChangeCursorSelection(() => {
      const selection = readSelection(editor);
      const range = editor.getSelection()!;
      position = selection ? { position: range.getPosition(), preference: [monaco.editor.ContentWidgetPositionPreference.BELOW, monaco.editor.ContentWidgetPositionPreference.ABOVE] } : null;
      editor.layoutContentWidget(widget);
      callbacks.current.onSelect(selection);
    });
    const action = editor.addAction({ id: "cc.explainSelection", label: "Explain Selection", contextMenuGroupId: "navigation", contextMenuOrder: 0,
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyE], run: explain });
    return () => { listener.dispose(); action.dispose(); editor.removeContentWidget(widget); };
  }, [editor]);

  useEffect(() => {
    if (!editor || !highlight) return;
    const marks = editor.createDecorationsCollection([
      { range: new monaco.Range(highlight.start, 1, highlight.end, 1), options: { isWholeLine: true, className: "cc-highlight", linesDecorationsClassName: "cc-highlight-bar" } },
    ]);
    editor.revealRangeInCenterIfOutsideViewport(new monaco.Range(highlight.start, 1, Math.min(highlight.end, highlight.start + 15), 1));
    return () => marks.clear();
  }, [editor, highlight?.start, highlight?.end, content]);

  useEffect(() => { callbacks.current.onSelect(null); editor?.setScrollTop(0); }, [path, editor]);

  useEffect(() => (editor && problems ? showProblems(editor, problems) : undefined), [editor, problems, content, path]);

  useEffect(() => {
    if (!editor || !reveal) return;
    editor.revealLineInCenter(reveal.line);
    editor.setPosition({ lineNumber: reveal.line, column: 1 });
  }, [editor, reveal]);

  return (
    <Editor path={path} value={content} language={monacoLanguage(path, language)} theme="clarity" options={editorOptions}
      loading={<Loading label="Loading editor" />} onMount={(instance) => setEditor(instance as unknown as monaco.editor.IStandaloneCodeEditor)} />
  );
}
