/** Browser-side filtering. It saves bandwidth and keeps secrets on the device; the server checks again. */
import type { AppConfig } from "../types";

export interface PickedFile { path: string; file: File }
export interface Selection {
  kind: "zip" | "files";
  files: PickedFile[];
  excluded: Record<string, number>;
  examples: { path: string; reason: string }[];
  size: number;
  suggestedName: string;
}

const IGNORED_DIRS = new Set(["node_modules", ".git", ".hg", ".svn", "dist", "build", "out", "target", ".next", ".nuxt", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache", "coverage", ".venv", "venv", "env", "vendor", ".idea", ".vscode", ".gradle", ".terraform", "bin", "obj", "Pods", ".turbo", ".parcel-cache", "__MACOSX", ".ssh", ".aws", ".gnupg", "site-packages"]);
const SECRET = /^(\.env(\..+)?|.+\.env|\.envrc|.+\.(pem|key|p12|pfx|jks|keystore|ppk|der|crt|cer|asc|gpg|kdbx|tfstate|tfvars)|id_(rsa|dsa|ecdsa|ed25519)(\.pub)?|\.npmrc|\.pypirc|\.netrc|\.htpasswd|\.pgpass|\.git-credentials|(credentials?|secrets?)(\.(json|ya?ml|toml|ini|txt|xml|cfg|conf|properties))?|.*service[-_]?account.*\.json|client_secret.*\.json|firebase-adminsdk.*\.json)$/i;
const SAFE_ENV = new Set([".env.example", ".env.sample", ".env.template"]);
const BINARY = /\.(png|jpe?g|gif|webp|ico|bmp|tiff?|svg|psd|mp[34]|mov|avi|wav|ogg|webm|woff2?|ttf|otf|eot|zip|tar|gz|bz2|xz|7z|rar|jar|war|class|exe|dll|so|dylib|a|o|bin|dat|db|sqlite3?|pdf|docx?|xlsx?|pptx?|pyc|pyo|wasm|node|map|min\.js|min\.css|parquet|npy|pkl|h5|onnx|pt)$/i;
const LOCKFILES = new Set(["package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "pipfile.lock", "cargo.lock", "composer.lock", "gemfile.lock", "go.sum", "bun.lock"]);

export const isIgnoredDir = (name: string) => IGNORED_DIRS.has(name) || name.endsWith(".egg-info");

function reasonFor(path: string, size: number, maxKb: number): string | null {
  const parts = path.split("/");
  const name = parts[parts.length - 1];
  if (parts.slice(0, -1).some(isIgnoredDir)) return "ignored directory";
  if (!SAFE_ENV.has(name.toLowerCase()) && SECRET.test(name)) return "sensitive file";
  if (BINARY.test(name)) return "unsupported or binary file type";
  const limit = LOCKFILES.has(name.toLowerCase()) ? 4096 : maxKb;
  if (size > limit * 1024) return "file too large";
  return null;
}

export function buildSelection(items: PickedFile[], config: AppConfig, preExcluded: Record<string, number> = {}): Selection {
  const maxBytes = config.limits.max_upload_mb * 1024 * 1024;
  if (!items.length) {
    throw new Error(Object.keys(preExcluded).length ? "Every file in that folder is in an excluded directory." : "No files were selected.");
  }
  const zips = items.filter((i) => /\.zip$/i.test(i.path));
  if (zips.length && items.length === 1) {
    const { file } = zips[0];
    if (file.size > maxBytes) throw new Error(`The ZIP is larger than the ${config.limits.max_upload_mb} MB upload limit.`);
    return { kind: "zip", files: items, excluded: {}, examples: [], size: file.size, suggestedName: file.name.replace(/\.zip$/i, "") };
  }
  const excluded: Record<string, number> = { ...preExcluded };
  const examples: Selection["examples"] = [];
  const kept: PickedFile[] = [];
  for (const item of items) {
    const reason = reasonFor(item.path, item.file.size, config.limits.max_file_kb);
    if (reason) {
      excluded[reason] = (excluded[reason] ?? 0) + 1;
      if (reason !== "ignored directory" && examples.length < 8) examples.push({ path: item.path, reason });
    } else kept.push(item);
  }
  if (!kept.length) throw new Error("None of those files can be analysed. Dependencies, secrets, binaries and oversized files are excluded.");
  if (kept.length > config.limits.max_files) throw new Error(`That is ${kept.length} files. The limit is ${config.limits.max_files}. Choose a smaller folder.`);
  const size = kept.reduce((total, k) => total + k.file.size, 0);
  if (size > maxBytes) throw new Error(`The selected files exceed the ${config.limits.max_upload_mb} MB upload limit.`);
  const roots = new Set(kept.map((k) => (k.path.includes("/") ? k.path.split("/")[0] : "")));
  const root = roots.size === 1 ? [...roots][0] : "";
  return { kind: "files", files: kept, excluded, examples, size, suggestedName: root || (kept.length === 1 ? kept[0].path : "My project") };
}

export const fromFileList = (list: FileList | File[]): PickedFile[] =>
  Array.from(list, (file) => ({ file, path: file.webkitRelativePath || file.name }));

/** Reads dropped folders, skipping excluded directories without opening them. */
export async function fromDrop(data: DataTransfer): Promise<{ items: PickedFile[]; excluded: Record<string, number> }> {
  const entries = Array.from(data.items).map((i) => i.webkitGetAsEntry?.()).filter(Boolean) as FileSystemEntry[];
  if (!entries.length) return { items: fromFileList(data.files), excluded: {} };
  const items: PickedFile[] = [];
  let skipped = 0;
  async function visit(entry: FileSystemEntry): Promise<void> {
    if (items.length > 20000) throw new Error("That folder has too many files. Upload a ZIP of the source instead.");
    if (entry.isFile) {
      const file = await new Promise<File>((ok, fail) => (entry as FileSystemFileEntry).file(ok, fail));
      items.push({ file, path: entry.fullPath.replace(/^\//, "") });
      return;
    }
    if (isIgnoredDir(entry.name)) { skipped += 1; return; }
    const reader = (entry as FileSystemDirectoryEntry).createReader();
    for (;;) {
      const batch = await new Promise<FileSystemEntry[]>((ok, fail) => reader.readEntries(ok, fail));
      if (!batch.length) break;
      for (const child of batch) await visit(child);
    }
  }
  for (const entry of entries) await visit(entry);
  return { items, excluded: skipped ? { "ignored directory": skipped } : {} };
}
