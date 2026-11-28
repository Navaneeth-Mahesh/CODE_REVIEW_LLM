import { Maximize, Minus, Plus, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Empty } from "../../components/common/States";
import { useWorkspace } from "../../pages/workspaceContext";
import type { ArchNode } from "../../types";
import { count } from "../../utils/format";

const LAYERS: [string, string][] = [
  ["frontend", "Frontend"], ["component", "Components"], ["api", "API routes"], ["backend", "Backend"], ["service", "Services"],
  ["model", "Database models"], ["other", "Other"], ["test", "Tests"], ["config", "Config"],
];
const W = 190, H = 46, GAP_X = 90, GAP_Y = 16, TOP = 44, PAGE = 90;

export default function Architecture() {
  const { analysis, openFile } = useWorkspace();
  const { nodes, edges, external, models, routes } = analysis.architecture;
  const [selected, setSelected] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [view, setView] = useState({ x: 20, y: 10, k: 1 });
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);

  const layout = useMemo(() => {
    const visible = showAll ? nodes : nodes.slice(0, PAGE);
    const columns = LAYERS.map(([key, label]) => ({ key, label, items: visible.filter((n) => n.layer === key) })).filter((c) => c.items.length);
    const position = new Map<string, { x: number; y: number }>();
    columns.forEach((c, i) => {
      c.items.sort((a, b) => a.id.localeCompare(b.id));
      c.items.forEach((n, j) => position.set(n.id, { x: i * (W + GAP_X), y: TOP + j * (H + GAP_Y) }));
    });
    const width = Math.max(W, columns.length * (W + GAP_X) - GAP_X);
    const height = TOP + Math.max(1, ...columns.map((c) => c.items.length)) * (H + GAP_Y);
    return { columns, position, width, height, shown: visible.length };
  }, [nodes, showAll]);

  const fit = () => {
    const box = svg.current?.getBoundingClientRect();
    if (!box?.width) return;
    const k = Math.max(box.width < 700 ? 0.75 : 0.55, Math.min(1.1, (box.width - 40) / layout.width, (box.height - 20) / layout.height));
    setView({ k, x: Math.max(20, (box.width - layout.width * k) / 2), y: Math.max(14, (box.height - layout.height * k) / 2) });
  };
  // Refit when the layout changes or the canvas is resized, for example by the details panel.
  useEffect(() => {
    const observer = new ResizeObserver(fit);
    observer.observe(svg.current!);
    fit();
    return () => observer.disconnect();
  }, [layout]);

  const zoom = (factor: number, cx?: number, cy?: number) => setView((v) => {
    const box = svg.current!.getBoundingClientRect();
    const px = cx ?? box.width / 2, py = cy ?? box.height / 2;
    const k = Math.min(2.5, Math.max(0.25, v.k * factor));
    return { k, x: px - ((px - v.x) * k) / v.k, y: py - ((py - v.y) * k) / v.k };
  });

  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const box = el.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey) zoom(Math.exp(-e.deltaY * 0.01), e.clientX - box.left, e.clientY - box.top);
      else setView((v) => ({ ...v, x: v.x - e.deltaX, y: v.y - e.deltaY }));
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  if (!nodes.length) return <Empty title="Nothing to map">No source files with detectable structure were found.</Empty>;

  const node: ArchNode | undefined = nodes.find((n) => n.id === selected);
  const linked = new Set(edges.filter((e) => e.source === selected || e.target === selected).flatMap((e) => [e.source, e.target]));
  const drawn = edges.filter((e) => layout.position.has(e.source) && layout.position.has(e.target));
  const curve = (s: string, t: string) => {
    const a = layout.position.get(s)!, b = layout.position.get(t)!;
    if (a.x === b.x) {
      const x = a.x + W, bend = 28 + Math.min(40, Math.abs(b.y - a.y) / 6);
      return `M${x},${a.y + H / 2} C${x + bend},${a.y + H / 2} ${x + bend},${b.y + H / 2} ${x},${b.y + H / 2}`;
    }
    const forward = a.x < b.x;
    const x1 = a.x + (forward ? W : 0), x2 = b.x + (forward ? 0 : W), mid = (x1 + x2) / 2;
    return `M${x1},${a.y + H / 2} C${mid},${a.y + H / 2} ${mid},${b.y + H / 2} ${x2},${b.y + H / 2}`;
  };

  return (
    <div className="relative flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-line px-4 py-2 text-[12.5px] text-sub">
        <span>{layout.shown} of {nodes.length} files, {drawn.length} relationships</span>
        <span className="flex items-center gap-2"><svg width="26" height="6"><path d="M0 3h22" stroke="#999" /><path d="M20 0l6 3-6 3z" fill="#999" /></svg>import</span>
        <span className="flex items-center gap-2"><svg width="26" height="6"><path d="M0 3h22" stroke="#fff" strokeDasharray="4 3" /><path d="M20 0l6 3-6 3z" fill="#fff" /></svg>HTTP call matched to a route</span>
        {nodes.length > PAGE && <button className="link-path" onClick={() => setShowAll(!showAll)}>{showAll ? "Show most connected only" : "Show all files"}</button>}
        <div className="ml-auto flex">
          <button className="btn btn-ghost btn-sm" onClick={() => zoom(1.25)} aria-label="Zoom in"><Plus size={14} /></button>
          <button className="btn btn-ghost btn-sm" onClick={() => zoom(0.8)} aria-label="Zoom out"><Minus size={14} /></button>
          <button className="btn btn-ghost btn-sm" onClick={fit} aria-label="Fit to screen"><Maximize size={13} /></button>
        </div>
      </div>
      <div className="relative flex min-h-0 flex-1">
        <svg ref={svg} className="h-full min-w-0 flex-1 cursor-grab touch-none select-none active:cursor-grabbing" aria-label="Project architecture map"
          onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, moved: false }; }}
          onPointerMove={(e) => {
            const d = drag.current;
            if (!d || !e.buttons) return;
            const dx = e.clientX - d.x, dy = e.clientY - d.y;
            if (!d.moved && Math.hypot(dx, dy) < 4) return;
            if (!d.moved) e.currentTarget.setPointerCapture(e.pointerId);
            drag.current = { x: e.clientX, y: e.clientY, moved: true };
            setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }));
          }}
          onClick={() => { if (!drag.current?.moved) setSelected(""); }}>
          <defs>
            <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 8 4 0 8z" fill="context-stroke" /></marker>
          </defs>
          <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
            {layout.columns.map((c, i) => <text key={c.key} x={i * (W + GAP_X)} y={18} fill="#a1a1aa" fontSize="13" fontWeight="500">{c.label}</text>)}
            {drawn.map((e, i) => {
              const hot = selected && (e.source === selected || e.target === selected);
              return <path key={i} d={curve(e.source, e.target)} fill="none" stroke={hot ? "#fff" : e.type === "http" ? "#bbb" : "#555"} strokeWidth={hot ? 1.6 : 1}
                strokeDasharray={e.type === "http" ? "5 4" : undefined} opacity={selected && !hot ? 0.15 : 1} markerEnd="url(#arrow)"><title>{`${e.source} ${e.detail} (${e.certainty})`}</title></path>;
            })}
            {layout.columns.flatMap((c) => c.items).map((n) => {
              const p = layout.position.get(n.id)!;
              const active = selected === n.id;
              const dim = selected && !active && !linked.has(n.id);
              return (
                <g key={n.id} transform={`translate(${p.x},${p.y})`} role="button" tabIndex={0} aria-label={`${n.id}, ${n.layer}`} opacity={dim ? 0.3 : 1} className="cursor-pointer outline-none [&:focus-visible>rect]:stroke-white"
                  onClick={(e) => { e.stopPropagation(); if (!drag.current?.moved) setSelected(n.id); }} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setSelected(n.id))}>
                  <title>{n.id}</title>
                  <rect width={W} height={H} rx="6" fill={active ? "#fff" : "#141414"} stroke={active || n.entry ? "#fff" : "#303030"} />
                  <text x="12" y="19" fontSize="12.5" fill={active ? "#000" : "#fff"}>{n.label.length > 25 ? `${n.label.slice(0, 24)}…` : n.label}</text>
                  <text x="12" y="35" fontSize="10.5" fill={active ? "#333" : "#71717a"}>{[n.entry && "entry", n.routes.length && `${n.routes.length} routes`, n.models.length && `${n.models.length} models`].filter(Boolean).join(", ") || `${n.lines} lines`}</text>
                </g>
              );
            })}
          </g>
        </svg>
        {!drawn.length && <p className="pointer-events-none absolute inset-x-0 bottom-3 text-center text-[13px] text-muted">No connections could be established from the source, so none are drawn.</p>}
        {node && (
          <aside className="absolute inset-x-0 bottom-0 max-h-[65%] overflow-auto border-t border-line bg-panel p-4 md:static md:max-h-none md:w-80 md:shrink-0 md:border-l md:border-t-0">
            <div className="flex items-start justify-between gap-2"><h2 className="path !text-[13px]">{node.id}</h2><button className="btn btn-ghost btn-sm" onClick={() => setSelected("")} aria-label="Close details"><X size={14} /></button></div>
            <p className="mt-1 text-sub">{LAYERS.find((l) => l[0] === node.layer)?.[1]}, {node.language || "no language"}, {count(node.lines)} lines{node.issues > 0 && `, ${node.issues} findings`}</p>
            <button className="btn btn-primary btn-sm mt-3" onClick={() => openFile(node.id)}>Open file</button>
            {node.routes.length > 0 && <Detail title="API routes">{node.routes.map((r, i) => <li key={i}><button className="link-path path" onClick={() => openFile(r.path, r.line)}>{r.method} {r.route}</button></li>)}</Detail>}
            {node.models.length > 0 && <Detail title="Data models">{models.filter((m) => m.path === node.id).map((m) => <li key={m.name}>{m.name} <span className="text-muted">{m.orm}</span></li>)}</Detail>}
            {node.symbols.length > 0 && <Detail title="Defines">{node.symbols.map((s, i) => <li key={i} className="path">{s}</li>)}</Detail>}
            {(["source", "target"] as const).map((end) => {
              const list = edges.filter((e) => e[end] === node.id);
              const other = end === "source" ? "target" : "source";
              return list.length > 0 && <Detail key={end} title={end === "source" ? "Depends on" : "Used by"}>{list.map((e, i) => <li key={i}><button className="link-path path" onClick={() => setSelected(e[other])}>{e[other]}</button><p className="text-[11.5px] text-muted">{e.detail} ({e.certainty}, line {e.line})</p></li>)}</Detail>;
            })}
          </aside>
        )}
      </div>
      {(external.length > 0 || routes.length > 0) && (
        <details className="max-h-44 overflow-auto border-t border-line px-4 py-2 text-[13px] text-sub">
          <summary>External dependencies and route list</summary>
          <p className="mt-2 flex flex-wrap gap-1.5">{external.map((x) => <span key={x.name} className="chip path">{x.name}<span className="text-muted">{x.count}</span></span>)}</p>
          <ul className="mt-3">{routes.map((r, i) => <li key={i}><button className="link-path path" onClick={() => openFile(r.path, r.line)}>{r.method} {r.route}</button> <span className="path text-muted">{r.path}</span></li>)}</ul>
        </details>
      )}
    </div>
  );
}

function Detail({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="mt-4"><h3 className="mb-1 text-[13px] font-semibold">{title}</h3><ul className="space-y-1">{children}</ul></section>;
}
