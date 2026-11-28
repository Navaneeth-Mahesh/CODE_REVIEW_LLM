import { motion } from "framer-motion";
import { useEffect, useRef } from "react";
import { Mark } from "../components/common/Logo";

export default function Splash({ onDone }: { onDone: () => void }) {
  const done = useRef(onDone);
  done.current = onDone;
  useEffect(() => {
    const quick = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const timer = setTimeout(() => done.current(), quick ? 400 : 1700);
    const key = (e: KeyboardEvent) => (e.key === "Escape" || e.key === "Enter") && done.current();
    window.addEventListener("keydown", key);
    return () => { clearTimeout(timer); window.removeEventListener("keydown", key); };
  }, []);
  return (
    <motion.div className="fixed inset-0 z-50 grid place-items-center overflow-hidden bg-bg" onClick={onDone}
      exit={{ opacity: 0 }} transition={{ duration: 0.45 }} role="status" aria-label="Loading CodeClarity">
      <motion.div className="gridlines absolute -inset-12" initial={{ opacity: 0, x: 0, y: 0 }} animate={{ opacity: 1, x: 24, y: 24 }} transition={{ duration: 2.4, ease: "linear" }} />
      <div className="relative flex flex-col items-center gap-5">
        <Mark size={58} animate />
        <motion.p className="display text-[34px]" initial={{ clipPath: "inset(0 100% 0 0)" }} animate={{ clipPath: "inset(0 0% 0 0)" }} transition={{ delay: 0.55, duration: 0.7, ease: [0.6, 0, 0.2, 1] }}>
          CodeClarity.io
        </motion.p>
        <motion.p className="text-sub" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.05, duration: 0.4 }}>
          Understand every line. See the bigger picture.
        </motion.p>
      </div>
    </motion.div>
  );
}
