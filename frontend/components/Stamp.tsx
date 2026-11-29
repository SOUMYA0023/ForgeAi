"use client";

import { AnimatePresence, motion } from "framer-motion";
import type { StampKind } from "@/lib/format";

const COLORS: Record<StampKind, string> = {
  production: "text-signal border-signal",
  input: "text-caution border-caution",
  passed: "text-pass border-pass",
  limited: "text-caution border-caution",
  rejected: "text-fail border-fail",
  failed: "text-fail border-fail",
  queued: "text-ink-2 border-ink-2",
};

export function Stamp({ kind, text, size = "md" }: { kind: StampKind; text: string; size?: "sm" | "md" | "lg" }) {
  const sz = size === "lg" ? "text-lg px-3 py-1.5 border-[3px]" : size === "sm" ? "text-[10px] px-1.5 py-0.5 border" : "text-xs px-2 py-1 border-2";
  return (
    <AnimatePresence mode="wait">
      <motion.span
        key={text}
        initial={{ scale: 1.08, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ duration: 0.12, ease: "easeOut" }}
        className={`inline-block -rotate-2 whitespace-nowrap font-display font-extrabold uppercase tracking-[0.06em] ${sz} ${COLORS[kind]}`}
        style={{ fontVariationSettings: '"wdth" 125' }}
        role="status"
      >
        {text}
      </motion.span>
    </AnimatePresence>
  );
}
