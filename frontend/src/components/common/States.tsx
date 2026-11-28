import { AlertTriangle, LoaderCircle, RotateCcw } from "lucide-react";
import type { ReactNode } from "react";

export const Spinner = ({ size = 16 }: { size?: number }) => <LoaderCircle size={size} className="animate-spin" aria-hidden="true" />;

export function Loading({ label = "Loading" }: { label?: string }) {
  return <div role="status" className="flex items-center justify-center gap-3 p-10 text-sub"><Spinner />{label}</div>;
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-start gap-3 rounded-lg border border-neutral-500 bg-card p-4">
      <AlertTriangle size={17} className="mt-0.5 shrink-0" />
      <p className="min-w-0 flex-1 basis-52 break-words">{message}</p>
      {onRetry && <button className="btn btn-secondary btn-sm" onClick={onRetry}><RotateCcw size={13} />Try again</button>}
    </div>
  );
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      {icon && <div className="mb-3 text-muted">{icon}</div>}
      <h3 className="section-title">{title}</h3>
      {children && <div className="mt-1.5 max-w-md text-sub">{children}</div>}
    </div>
  );
}
