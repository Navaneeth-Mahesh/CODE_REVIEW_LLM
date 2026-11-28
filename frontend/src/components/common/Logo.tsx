import { motion } from "framer-motion";

export function Mark({ size = 22, animate = false }: { size?: number; animate?: boolean }) {
  const draw = (delay: number) => animate
    ? { initial: { pathLength: 0, opacity: 0 }, animate: { pathLength: 1, opacity: 1 }, transition: { delay, duration: 0.6, ease: "easeInOut" as const } }
    : {};
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true">
      <motion.path d="M11 6 3.5 16 11 26" stroke="#fff" strokeWidth="2.4" {...draw(0)} />
      <motion.path d="M21 6l7.500 10L21 26" stroke="#fff" strokeWidth="2.4" {...draw(0.1)} />
      <motion.path d="M16 11.600 20.400 16 16 20.400 11.600 16Z" fill="#fff"
        {...(animate ? { initial: { opacity: 0, scale: 0.4 }, animate: { opacity: 1, scale: 1 }, transition: { delay: 0.55, duration: 0.35 } } : {})} />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="inline-flex items-center gap-2.5 text-[15px] font-semibold tracking-tight">
      <Mark />
      <span>CodeClarity<span className="text-muted">.io</span></span>
    </span>
  );
}
