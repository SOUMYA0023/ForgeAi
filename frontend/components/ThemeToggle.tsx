"use client";

import { useEffect, useState } from "react";

export function ThemeToggle() {
  const [theme, setTheme] = useState<"day" | "night">("day");
  useEffect(() => {
    setTheme((document.documentElement.dataset.theme as "day" | "night") || "day");
  }, []);
  const toggle = () => {
    const next = theme === "day" ? "night" : "day";
    setTheme(next);
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("forge.theme", next);
    } catch {
      /* ignore */
    }
  };
  return (
    <button onClick={toggle} className="border border-rule px-2 py-1 font-mono text-[11px] text-ink-2 hover:border-ink hover:text-ink" aria-label={`Switch to ${theme === "day" ? "night shift" : "day shift"} theme`}>
      {theme === "day" ? "NIGHT SHIFT" : "DAY SHIFT"}
    </button>
  );
}
