import type { AiInsights, Analysis, ExplainKind, ExplainResult, ImproveResult, StatusResponse } from "../types";
import { api, toApiError } from "./api";

export const startAnalysis = (id: string) => api(`/projects/${id}/analysis`, { method: "POST" });
export const getStatus = (id: string) => api<StatusResponse>(`/projects/${id}/analysis/status`);
export const getAnalysis = (id: string) => api<Analysis>(`/projects/${id}/analysis`);
export const regenerateAi = (id: string) => api<AiInsights>(`/projects/${id}/analysis/ai`, { method: "POST" });

export interface ExplainBody { kind: ExplainKind; path: string; start_line?: number; end_line?: number; symbol?: string; selected_text?: string; beginner?: boolean }
export const explain = (id: string, body: ExplainBody, signal?: AbortSignal) =>
  api<ExplainResult>(`/projects/${id}/explain`, { method: "POST", json: body, signal });
export const improve = (id: string, body: { path: string; start_line: number; end_line: number; goal: string }, signal?: AbortSignal) =>
  api<ImproveResult>(`/projects/${id}/improve`, { method: "POST", json: body, signal });

export const getDoc = (id: string, kind: string, ai = false) =>
  api<{ filename: string; markdown: string; ai: boolean }>(`/projects/${id}/docs/${kind}${ai ? "?ai=true" : ""}`);

export async function downloadReport(id: string) {
  const response = await fetch(`/api/projects/${id}/report.pdf`);
  if (!response.ok) throw await toApiError(response);
  const name = /filename="([^"]+)"/.exec(response.headers.get("content-disposition") ?? "")?.[1] ?? "report.pdf";
  saveBlob(await response.blob(), name);
}

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
