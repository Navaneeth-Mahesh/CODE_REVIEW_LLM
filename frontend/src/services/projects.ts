import type { AppConfig, FileContent, Project, ProjectListItem, Tree } from "../types";
import { api } from "./api";

export const getConfig = () => api<AppConfig>("/config");
export interface AiTest { ok: boolean; message: string; results: { id: string; label: string; model: string; ok: boolean; message: string }[] }
export const testAi = () => api<AiTest>("/config/test-ai", { method: "POST" });
export const listProjects = () => api<ProjectListItem[]>("/projects");
export const getProject = (id: string) => api<Project>(`/projects/${id}`);
export const deleteProject = (id: string) => api<void>(`/projects/${id}`, { method: "DELETE" });
export const getTree = (id: string) => api<Tree>(`/projects/${id}/tree`);
export const getFile = (id: string, path: string) => api<FileContent>(`/projects/${id}/file?path=${encodeURIComponent(path)}`);
