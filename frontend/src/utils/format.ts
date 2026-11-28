export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
export const count = (n: number) => n.toLocaleString("en-US");
export const plural = (n: number, word: string, many = `${word}s`) => `${count(n)} ${n === 1 ? word : many}`;
export const date = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

export function monacoLanguage(path: string, language: string): string {
  const name = path.toLowerCase().split("/").pop() ?? "";
  if (name.startsWith("dockerfile")) return "dockerfile";
  const ext = name.split(".").pop() ?? "";
  const byExt: Record<string, string> = { json: "javascript", md: "markdown", mdx: "markdown", yml: "yaml", yaml: "yaml", xml: "xml", toml: "ini", ini: "ini", cfg: "ini", sh: "shell", bash: "shell", ps1: "powershell", vue: "html", svelte: "html", h: "cpp", hpp: "cpp", prisma: "ini", gql: "graphql", graphql: "graphql", proto: "protobuf" };
  if (byExt[ext]) return byExt[ext];
  const byLanguage: Record<string, string> = { "C#": "csharp", "C++": "cpp", C: "c" };
  return byLanguage[language] ?? (language ? language.toLowerCase() : "plaintext");
}
