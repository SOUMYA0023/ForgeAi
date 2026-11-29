"use client";

import { useEffect, useState } from "react";
import { getAccessCode, setAccessCode } from "@/lib/api";

export function useAccessCode() {
  const [code, setCode] = useState<string | null>(null);
  useEffect(() => setCode(getAccessCode()), []);
  return {
    code,
    save: (c: string) => {
      setAccessCode(c);
      setCode(c);
    },
    clear: () => {
      setAccessCode(null);
      setCode(null);
    },
  };
}

export function AccessCodeField({ onSaved }: { onSaved?: () => void }) {
  const { code, save, clear } = useAccessCode();
  const [draft, setDraft] = useState("");
  if (code)
    return (
      <div className="flex items-center gap-3 font-mono text-xs text-ink-2">
        <span>access code stored for this session</span>
        <button type="button" className="underline" onClick={clear}>
          forget
        </button>
      </div>
    );
  return (
    <div className="flex flex-wrap items-end gap-2">
      <label className="flex-1">
        <span className="label">Access code</span>
        <input
          className="input mt-1 font-mono"
          type="password"
          autoComplete="off"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="required to start or steer builds"
        />
      </label>
      <button
        type="button"
        className="btn-ghost"
        disabled={!draft.trim()}
        onClick={() => {
          save(draft.trim());
          setDraft("");
          onSaved?.();
        }}
      >
        Save
      </button>
    </div>
  );
}
