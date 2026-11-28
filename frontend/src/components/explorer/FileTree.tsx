import { Braces, ChevronRight, Database, File, FileCode2, FileCog, FileJson, FileText, Folder, FolderOpen, Hash, Play, Search, SquareTerminal } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { TreeFile } from "../../types";

interface Node { name: string; path: string; file?: TreeFile; children: Map<string, Node> }

function build(files: TreeFile[]): Node {
  const root: Node = { name: "", path: "", children: new Map() };
  for (const file of files) {
    let node = root;
    const parts = file.path.split("/");
    parts.forEach((name, i) => {
      const key = i === parts.length - 1 ? `f:${name}` : `d:${name}`;
      if (!node.children.has(key)) node.children.set(key, { name, path: parts.slice(0, i + 1).join("/"), children: new Map() });
      node = node.children.get(key)!;
    });
    node.file = file;
  }
  return root;
}

export function FileIcon({ path }: { path: string }) {
  const ext = path.split(".").pop()!.toLowerCase();
  const Icon = ["py", "js", "jsx", "ts", "tsx", "java", "c", "cpp", "cc", "h", "go", "rs", "rb", "php", "cs", "swift", "kt", "html", "vue", "svelte"].includes(ext) ? FileCode2
    : ext === "json" ? FileJson : ["md", "mdx", "txt", "rst"].includes(ext) ? FileText : ["css", "scss", "sass", "less"].includes(ext) ? Hash
    : ["sql", "prisma"].includes(ext) ? Database : ["sh", "bash", "ps1"].includes(ext) ? SquareTerminal
    : ["yml", "yaml", "toml", "ini", "cfg", "xml"].includes(ext) ? FileCog : ["graphql", "proto"].includes(ext) ? Braces : File;
  return <Icon size={14} className="shrink-0 text-sub" aria-hidden="true" />;
}

interface Props { files: TreeFile[]; selected: string; onOpen: (path: string) => void; entries: Set<string>; important: Set<string> }

export function FileTree({ files, selected, onOpen, entries, important }: Props) {
  const root = useMemo(() => build(files), [files]);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<Set<string>>(() => new Set(files.length < 60 ? files.flatMap((f) => parents(f.path)) : [...root.children.values()].filter((n) => !n.file).map((n) => n.path)));

  useEffect(() => { if (selected) setOpen((s) => new Set([...s, ...parents(selected)])); }, [selected]);

  const matches = query.trim() ? files.filter((f) => f.path.toLowerCase().includes(query.trim().toLowerCase())) : null;

  const row = (file: TreeFile, label: string, depth: number) => (
    <button key={file.path} onClick={() => onOpen(file.path)} title={file.path} aria-current={selected === file.path ? "true" : undefined}
      className={`tree-row flex w-full items-center gap-2 py-1 pr-2 text-left text-[13px] ${selected === file.path ? "!bg-white !text-black [&_svg]:!text-black" : important.has(file.path) || entries.has(file.path) ? "text-fg" : "text-sub"}`}
      style={{ paddingLeft: 10 + depth * 14 }}>
      <FileIcon path={file.path} />
      <span className="truncate">{label}</span>
      {entries.has(file.path) ? <Play size={10} className="ml-auto shrink-0 fill-current" aria-label="Entry point" />
        : important.has(file.path) ? <span className="ml-auto size-1.5 shrink-0 rounded-full bg-current" title="Important file" /> : null}
    </button>
  );

  const render = (node: Node, depth: number): React.ReactNode =>
    [...node.children.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([key, child]) => {
      if (child.file) return row(child.file, child.name, depth + 1);
      const expanded = open.has(child.path);
      return (
        <div key={key}>
          <button className="tree-row flex w-full items-center gap-1.5 py-1 pr-2 text-left text-[13px]" style={{ paddingLeft: 6 + depth * 14 }} aria-expanded={expanded}
            onClick={() => setOpen((s) => { const next = new Set(s); if (!next.delete(child.path)) next.add(child.path); return next; })}>
            <ChevronRight size={13} className={`shrink-0 text-muted transition-transform ${expanded ? "rotate-90" : ""}`} />
            {expanded ? <FolderOpen size={14} className="shrink-0" /> : <Folder size={14} className="shrink-0" />}
            <span className="truncate">{child.name}</span>
          </button>
          {expanded && render(child, depth + 1)}
        </div>
      );
    });

  return (
    <div className="flex h-full min-h-0 flex-col">
      <label className="relative m-2 block">
        <Search size={13} className="absolute left-2.5 top-2.5 text-muted" />
        <input className="field !h-8 !pl-8" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search files" aria-label="Search files" />
      </label>
      <div className="min-h-0 flex-1 overflow-auto pb-3">
        {matches ? (matches.length ? matches.slice(0, 300).map((f) => row(f, f.path, 0)) : <p className="px-3 py-4 text-muted">No file matches “{query}”.</p>) : render(root, 0)}
      </div>
      <p className="flex gap-4 border-t border-line px-3 py-2 text-[11.5px] text-muted">
        <span className="flex items-center gap-1.5"><Play size={9} className="fill-current" />Entry point</span>
        <span className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-current" />Important</span>
      </p>
    </div>
  );
}

function parents(path: string) {
  const parts = path.split("/").slice(0, -1);
  return parts.map((_, i) => parts.slice(0, i + 1).join("/"));
}
