import { createContext, useContext } from "react";
import type { Analysis, AppConfig, Project, Tree } from "../types";

export interface WorkspaceValue {
  project: Project; analysis: Analysis; tree: Tree; config: AppConfig; paths: Set<string>;
  openFile: (path: string, line?: number, endLine?: number) => void;
  explainAt: (path: string, start: number, end: number) => void;
  goTo: (tab: string) => void;
  reloadAnalysis: () => void;
}

export const WorkspaceContext = createContext<WorkspaceValue | null>(null);
export const useWorkspace = () => useContext(WorkspaceContext)!;
