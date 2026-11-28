import { Component, lazy, Suspense, type ReactNode } from "react";
import { Mark } from "../common/Logo";

const OrbScene = lazy(() => import("./OrbScene"));

function webgl() {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("webgl2"));
  } catch {
    return false;
  }
}
const supported = webgl();

const Fallback = () => (
  <div className="grid h-full place-items-center">
    <div className="grid size-32 place-items-center rounded-full border border-neutral-700 bg-card"><Mark size={44} /></div>
  </div>
);

class Guard extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? <Fallback /> : this.props.children; }
}

export function Assistant({ className = "" }: { className?: string }) {
  return (
    <div className={className} role="img" aria-label="CodeClarity assistant, a floating geometric orb">
      {supported ? <Guard><Suspense fallback={<div />}><OrbScene /></Suspense></Guard> : <Fallback />}
    </div>
  );
}
