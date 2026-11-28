import type { Analysis, ExplainResult, Finding } from "../types";

/** Something to mark in the editor with a coloured bar. */
export interface CodeProblem {
  line: number; endLine: number; level: "error" | "warning";
  title: string; detail: string; fix: string;
  source: "static" | "ai"; origin: string;
}

const ERRORS = new Set<Finding["severity"]>(["critical", "high", "medium"]);

function fromFinding(f: Finding): CodeProblem {
  const ai = f.source === "ai";
  return {
    line: f.line, endLine: Math.max(f.line, f.end_line || f.line), level: ERRORS.has(f.severity) ? "error" : "warning",
    title: f.title, detail: f.description, fix: f.fix, source: f.source,
    origin: ai ? `AI review, unverified (${f.engine})` : `Static analysis, ${f.severity}`,
  };
}

/** Rule findings, AI review suggestions and problems from the current explanation, for one file. */
export function problemsFor(path: string, analysis: Analysis, explained?: ExplainResult): CodeProblem[] {
  const found = [...analysis.findings, ...(analysis.ai.review?.suggestions ?? [])].filter((f) => f.path === path).map(fromFinding);
  if (explained?.path === path) {
    for (const p of explained.explanation.problems ?? []) {
      if (found.some((f) => f.line === p.line && f.title.toLowerCase() === p.title.toLowerCase())) continue;
      found.push({ line: p.line, endLine: p.line, level: p.severity, title: p.title, detail: p.detail, fix: p.fix, source: "ai", origin: `AI explanation, unverified (${explained.model})` });
    }
  }
  return found.sort((a, b) => a.line - b.line || (a.level === b.level ? 0 : a.level === "error" ? -1 : 1));
}
