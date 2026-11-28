import { useWorkspace } from "../../pages/workspaceContext";
import { FindingList } from "../issues/FindingList";

export default function Security() {
  const { analysis } = useWorkspace();
  const tools: [string, { status: string; detail: string }][] = [
    ["Built-in security and secret rules", { status: "completed", detail: "Injection, secrets, unsafe deserialisation, authentication and configuration patterns." }],
    ["Semgrep", analysis.tools.semgrep], ["Dependency vulnerabilities", analysis.tools.osv],
  ];
  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-8">
      <h2 className="display mb-4 text-[34px]">Security analysis</h2>
      <ul className="mb-7 divide-y divide-line border-y border-line">
        {tools.map(([name, t]) => (
          <li key={name} className="grid gap-x-4 gap-y-0.5 py-2.5 sm:grid-cols-[230px_90px_minmax(0,1fr)]">
            <span>{name}</span><span className={t.status === "completed" ? "text-fg" : "text-muted"}>{t.status === "completed" ? "Ran" : t.status === "skipped" ? "Skipped" : "Not run"}</span><span className="text-sub">{t.detail}</span>
          </li>
        ))}
      </ul>
      <FindingList kind="security" />
    </div>
  );
}
