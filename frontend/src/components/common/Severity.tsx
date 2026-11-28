import type { Severity } from "../../types";

// Monochrome severity: weight of ink carries the ranking, and the word is always shown.
const STYLE: Record<Severity, string> = {
  critical: "bg-white text-black border-white font-semibold",
  high: "border-white text-white font-medium",
  medium: "border-neutral-500 text-neutral-200",
  low: "border-neutral-700 text-sub",
  info: "border-dashed border-neutral-700 text-muted",
};
export const SEVERITIES: Severity[] = ["critical", "high", "medium", "low", "info"];

export function SeverityBadge({ level }: { level: Severity }) {
  return <span className={`inline-block w-[66px] shrink-0 rounded border py-px text-center text-[11px] capitalize ${STYLE[level]}`}>{level}</span>;
}
