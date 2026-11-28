import type { ChatMessage, Reference } from "../types";
import { ApiError, api, toApiError } from "./api";

export const getHistory = (id: string) => api<ChatMessage[]>(`/projects/${id}/chat`);
export const clearHistory = (id: string) => api<void>(`/projects/${id}/chat`, { method: "DELETE" });

interface Handlers {
  onRefs: (references: Reference[], coverage: string) => void;
  onDelta: (text: string) => void;
}

/** Reads the server-sent event stream. Resolves only when the server confirms completion. */
export async function askQuestion(id: string, message: string, focusPath: string, handlers: Handlers, signal: AbortSignal) {
  const response = await fetch(`/api/projects/${id}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, focus_path: focusPath }),
    signal,
  });
  if (!response.ok || !response.body) throw await toApiError(response);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let split: number;
    while ((split = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, split);
      buffer = buffer.slice(split + 2);
      const event = /^event: (.*)$/m.exec(block)?.[1];
      const data = JSON.parse(/^data: (.*)$/m.exec(block)?.[1] ?? "{}");
      if (event === "refs") handlers.onRefs(data.references, data.coverage);
      else if (event === "delta") handlers.onDelta(data.text);
      else if (event === "error") throw new ApiError(data.message, 502);
      else if (event === "done") return;
    }
  }
  throw new ApiError("The connection closed before the answer finished.", 0);
}
