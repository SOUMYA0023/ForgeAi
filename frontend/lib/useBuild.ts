"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, API_URL, type ArtifactResp, type BuildDetail, type BuildEvent } from "./api";

export function useBuild(id: string) {
  return useQuery({
    queryKey: ["build", id],
    queryFn: () => api<BuildDetail>(`/api/v1/builds/${id}`),
    refetchInterval: (q) => (q.state.data && ["completed", "failed"].includes(q.state.data.status) ? false : 4000),
  });
}

export function useArtifact<T = unknown>(id: string, kind: string, enabled = true) {
  return useQuery({
    queryKey: ["artifact", id, kind],
    queryFn: () => api<ArtifactResp<T>>(`/api/v1/builds/${id}/artifacts/${kind}`),
    enabled,
    retry: 0,
  });
}

/** Live build events over SSE. Replays history from the DB on (re)connect via Last-Event-ID / after=. */
export function useBuildEvents(id: string, active: boolean) {
  const [events, setEvents] = useState<BuildEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const lastId = useRef(0);
  const qc = useQueryClient();

  useEffect(() => {
    let cancelled = false;
    api<BuildEvent[]>(`/api/v1/builds/${id}/events/history`).then((hist) => {
      if (cancelled) return;
      lastId.current = hist.length ? hist[hist.length - 1].id : 0;
      setEvents(hist);
    }).catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [id]);

  useEffect(() => {
    if (!active) return;
    let es: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | null = null;
    let closed = false;
    const connect = () => {
      es = new EventSource(`${API_URL}/api/v1/builds/${id}/events?after=${lastId.current}`);
      es.onopen = () => setConnected(true);
      es.addEventListener("build_event", (msg) => {
        const ev = JSON.parse((msg as MessageEvent).data) as BuildEvent;
        if (ev.id <= lastId.current) return;
        lastId.current = ev.id;
        setEvents((cur) => [...cur, ev]);
        if (["stage", "build", "score", "needs_input", "iteration"].includes(ev.kind)) {
          qc.invalidateQueries({ queryKey: ["build", id] });
          qc.invalidateQueries({ queryKey: ["artifact", id] });
          qc.invalidateQueries({ queryKey: ["evals", id] });
        }
      });
      es.addEventListener("end", () => {
        closed = true;
        es?.close();
        setConnected(false);
        qc.invalidateQueries({ queryKey: ["build", id] });
      });
      es.onerror = () => {
        setConnected(false);
        es?.close();
        if (!closed) retry = setTimeout(connect, 3000);
      };
    };
    connect();
    return () => {
      closed = true;
      es?.close();
      if (retry) clearTimeout(retry);
    };
  }, [id, active, qc]);

  return { events, connected };
}
