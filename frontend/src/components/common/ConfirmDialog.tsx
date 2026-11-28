import { useEffect, useRef, type ReactNode } from "react";

interface Props { open: boolean; title: string; children: ReactNode; confirmLabel: string; busy?: boolean; onConfirm: () => void; onCancel: () => void }

export function ConfirmDialog({ open, title, children, confirmLabel, busy, onConfirm, onCancel }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onCancel} className="panel m-auto w-[min(420px,calc(100vw-32px))] p-5 text-fg backdrop:bg-black/70">
      <h2 className="section-title">{title}</h2>
      <div className="mt-2 text-sub">{children}</div>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn btn-ghost" onClick={onCancel} autoFocus>Cancel</button>
        <button className="btn btn-primary" onClick={onConfirm} disabled={busy}>{confirmLabel}</button>
      </div>
    </dialog>
  );
}
