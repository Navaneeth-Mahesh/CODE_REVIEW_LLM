import { ChevronDown, ChevronUp } from "lucide-react";
import { useState } from "react";
import type { CodeProblem } from "../../utils/problems";
import { plural } from "../../utils/format";

interface Props { problems: CodeProblem[]; onPick: (line: number) => void }

export function ProblemList({ problems, onPick }: Props) {
  return (
    <ul className="space-y-1">
      {problems.map((p, i) => (
        <li key={`${p.line}-${p.title}-${i}`}>
          <button className={`problem-row problem-${p.level}`} onClick={() => onPick(p.line)}>
            <span className="flex items-baseline gap-2"><span className="path shrink-0 text-muted">Line {p.line}</span><span className="text-fg">{p.title}</span></span>
            {p.detail && <span className="block text-[12.5px] text-sub">{p.detail}</span>}
            {p.fix && <span className="block text-[12.5px] text-sub">Fix: {p.fix}</span>}
            <span className="block text-[11.5px] text-muted">{p.level === "error" ? "Error" : "Warning"}. {p.origin}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Collapsible strip under the editor. */
export function ProblemStrip({ problems, onPick }: Props) {
  const [open, setOpen] = useState(false);
  const errors = problems.filter((p) => p.level === "error").length;
  const warnings = problems.length - errors;
  return (
    <section className="border-t border-line" data-testid="problems">
      <button className="flex w-full items-center gap-3 px-3 py-1.5 text-[12.5px] text-sub hover:bg-panel disabled:hover:bg-transparent" onClick={() => setOpen(!open)} disabled={!problems.length} aria-expanded={open}>
        {errors > 0 && <span className="flex items-center gap-1.5 text-fg"><span className="size-2 rounded-sm bg-error" />{plural(errors, "error")}</span>}
        {warnings > 0 && <span className="flex items-center gap-1.5"><span className="size-2 rounded-sm bg-warning" />{plural(warnings, "warning")}</span>}
        {!problems.length ? <span>No problems detected in this file by the checks that ran</span> : <span className="ml-auto flex items-center gap-1">{open ? "Hide" : "Show"}{open ? <ChevronDown size={13} /> : <ChevronUp size={13} />}</span>}
      </button>
      {open && problems.length > 0 && <div className="max-h-48 overflow-auto px-2 pb-2"><ProblemList problems={problems} onPick={onPick} /></div>}
    </section>
  );
}
