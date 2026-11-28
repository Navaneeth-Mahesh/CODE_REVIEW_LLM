import { Bot, Bug, Code2, FileText, FolderTree, GraduationCap, LayoutDashboard, Settings, ShieldCheck, Waypoints } from "lucide-react";

export const TABS = [
  { id: "overview", nav: "Project Overview", tab: "Overview", icon: LayoutDashboard },
  { id: "explorer", nav: "Project Explorer", tab: "Explorer", icon: FolderTree },
  { id: "intelligence", nav: "Code Intelligence", tab: "Code Intelligence", icon: Code2 },
  { id: "issues", nav: "Issues & Bugs", tab: "Issues & Bugs", icon: Bug },
  { id: "security", nav: "Security Analysis", tab: "Security", icon: ShieldCheck },
  { id: "architecture", nav: "Architecture Map", tab: "Architecture", icon: Waypoints },
  { id: "ask", nav: "Ask CodeClarity", tab: "Ask CodeClarity", icon: Bot },
] as const;

export const EXTRA = [
  { id: "learn", nav: "Learning Mode", icon: GraduationCap },
  { id: "docs", nav: "Documentation", icon: FileText },
  { id: "settings", nav: "Settings", icon: Settings },
] as const;
