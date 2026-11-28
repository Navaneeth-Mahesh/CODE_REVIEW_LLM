import { ArrowLeft } from "lucide-react";
import { Link, NavLink } from "react-router-dom";
import { Logo } from "../common/Logo";
import { EXTRA, TABS } from "./nav";

export function Sidebar({ projectId, counts, onNavigate }: { projectId: string; counts: Record<string, number>; onNavigate?: () => void }) {
  const item = (entry: (typeof TABS)[number] | (typeof EXTRA)[number]) => (
    <NavLink key={entry.id} to={`/projects/${projectId}/workspace/${entry.id}`} onClick={onNavigate}
      className={({ isActive }) => `flex items-center gap-2.5 rounded-md px-2.5 py-1.5 transition-colors ${isActive ? "bg-[#1c1c1c] text-fg" : "text-sub hover:bg-[#161616] hover:text-fg"}`}>
      <entry.icon size={15} />
      <span>{entry.nav}</span>
      {counts[entry.id] > 0 && <span className="ml-auto text-[11.5px] tabular-nums text-muted">{counts[entry.id]}</span>}
    </NavLink>
  );
  return (
    <div className="flex h-full flex-col bg-panel">
      <Link to="/" className="px-4 py-4"><Logo /></Link>
      <nav aria-label="Workspace" className="flex-1 overflow-auto px-2">
        {TABS.map(item)}
        <div className="my-3 border-t border-line" />
        {EXTRA.map(item)}
      </nav>
      <Link to="/" onClick={onNavigate} className="flex items-center gap-2.5 border-t border-line px-4 py-3 text-sub hover:text-fg"><ArrowLeft size={15} />All projects</Link>
    </div>
  );
}
