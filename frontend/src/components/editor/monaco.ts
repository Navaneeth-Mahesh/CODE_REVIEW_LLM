/** Monaco is bundled locally (no CDN) with only syntax highlighting and editor features. */
import { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor/editor.js";
import EditorWorker from "monaco-editor/editor/editor.worker.js?worker";
import "monaco-editor/features/register.all.js";
import "monaco-editor/languages/definitions/register.all.js";

self.MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco: monaco as never });

monaco.editor.defineTheme("clarity", {
  base: "vs-dark",
  inherit: false,
  rules: [
    { token: "", foreground: "d4d4d8" },
    { token: "keyword", foreground: "ffffff", fontStyle: "bold" },
    { token: "string", foreground: "a8a8a8" },
    { token: "number", foreground: "ececec" },
    { token: "comment", foreground: "6b6b73", fontStyle: "italic" },
    { token: "type", foreground: "f4f4f5" },
    { token: "delimiter", foreground: "85858c" },
    { token: "tag", foreground: "ffffff" },
    { token: "attribute.name", foreground: "bdbdc2" },
    { token: "attribute.value", foreground: "a8a8a8" },
  ],
  colors: {
    "editor.background": "#0b0b0b", "editor.foreground": "#d4d4d8",
    "editorLineNumber.foreground": "#4a4a50", "editorLineNumber.activeForeground": "#ffffff",
    "editor.selectionBackground": "#ffffff30", "editor.inactiveSelectionBackground": "#ffffff1c",
    "editor.lineHighlightBackground": "#ffffff08", "editor.lineHighlightBorder": "#00000000",
    "editorCursor.foreground": "#ffffff", "editorIndentGuide.background1": "#1f1f1f",
    "editorWidget.background": "#141414", "editorWidget.border": "#262626",
    "editorError.foreground": "#ff4d4f", "editorWarning.foreground": "#d9a21b",
    "editorOverviewRuler.errorForeground": "#ff4d4f", "editorOverviewRuler.warningForeground": "#d9a21b",
    "editorHoverWidget.background": "#141414", "editorHoverWidget.border": "#333333", "editorHoverWidget.foreground": "#d4d4d8",
    "editorBracketMatch.background": "#ffffff1a", "editorBracketMatch.border": "#555555",
    "editorBracketHighlight.foreground1": "#8a8a90", "editorBracketHighlight.foreground2": "#8a8a90", "editorBracketHighlight.foreground3": "#8a8a90",
    "scrollbarSlider.background": "#ffffff18", "focusBorder": "#555555",
    "editor.findMatchBackground": "#ffffff45", "editor.findMatchHighlightBackground": "#ffffff22",
    "diffEditor.insertedTextBackground": "#ffffff22", "diffEditor.removedTextBackground": "#ffffff0f",
    "diffEditor.insertedLineBackground": "#ffffff12", "diffEditor.removedLineBackground": "#ffffff07",
  },
});

export const editorOptions = {
  readOnly: true, domReadOnly: true, minimap: { enabled: false }, fontSize: 12.5, lineHeight: 20,
  fontFamily: "'Geist Mono Variable', ui-monospace, Menlo, monospace", scrollBeyondLastLine: false,
  automaticLayout: true, padding: { top: 12, bottom: 12 }, renderLineHighlight: "line" as const,
  bracketPairColorization: { enabled: false }, unicodeHighlight: { ambiguousCharacters: true },
  links: false, stickyScroll: { enabled: false }, fixedOverflowWidgets: true,
  renderValidationDecorations: "on" as const, // show problem underlines even though the editor is read-only
};

export { monaco };
