import { Check, Circle, Minus, X } from "lucide-react";
import type { Stage } from "../../types";
import { Spinner } from "../common/States";

export function StageList({ stages }: { stages: Stage[] }) {
  return (
    <ol className="divide-y divide-line">
      {stages.map((s, i) => (
        <li key={s.key} className={`flex gap-4 py-3 ${s.status === "pending" ? "text-muted" : ""}`} aria-current={s.status === "running" ? "step" : undefined}>
          <span className="w-5 shrink-0 text-right tabular-nums text-muted">{i + 1}</span>
          <div className="min-w-0 flex-1">
            <p className={s.status === "running" ? "font-medium" : ""}>{s.label}</p>
            {(s.detail || (s.status === "running" && s.total > 0)) && (
              <p className="text-[12.5px] text-sub">{s.status === "running" && s.total ? `${s.done} of ${s.total} files` : s.detail}</p>
            )}
          </div>
          <span className="mt-1" title={s.status}>
            {s.status === "done" && <Check size={15} />}
            {s.status === "running" && <Spinner size={15} />}
            {s.status === "failed" && <X size={15} />}
            {s.status === "skipped" && <Minus size={15} className="text-muted" />}
            {s.status === "pending" && <Circle size={9} className="m-[3px]" />}
            <span className="sr-only">{s.status}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
