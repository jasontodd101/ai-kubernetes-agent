import { getSupabase } from "./supabase";
import type { ClusterContext, HistoryItem, InvestigationResult } from "../types/investigation";

const base = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

async function headers() {
  const { data } = await getSupabase()!.auth.getSession();
  if (!data.session) throw new Error("Please sign in again.");
  return { Authorization: `Bearer ${data.session.access_token}`, "Content-Type": "application/json" };
}

async function check(response: Response) {
  if (response.ok) return;
  if (response.status === 401) throw new Error("Session expired. Please sign in again.");
  const body = await response.json().catch(() => null);
  throw new Error(typeof body?.detail === "string" ? body.detail : `API error (${response.status})`);
}

export async function getHistory(): Promise<HistoryItem[]> {
  const response = await fetch(`${base}/history`, { headers: await headers(), cache: "no-store" });
  await check(response);
  return response.json();
}

export async function getClusters(): Promise<ClusterContext[]> {
  const response = await fetch(`${base}/clusters`, { headers: await headers(), cache: "no-store" });
  await check(response);
  return response.json();
}

export async function investigate(context: string, namespace: string, onStep: (step: string) => void, signal: AbortSignal) {
  const response = await fetch(`${base}/investigate/stream`, {
    method: "POST", headers: await headers(), body: JSON.stringify({ context, namespace: namespace || null }), signal,
  });
  await check(response);
  if (!response.body) throw new Error("Empty investigation response.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: InvestigationResult | null = null;
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let boundary: number;
      while ((boundary = buffer.indexOf("\n\n")) !== -1) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const event = frame.split("\n").find(line => line.startsWith("event: "))?.slice(7);
        const data = frame.split("\n").find(line => line.startsWith("data: "))?.slice(6);
        if (!event || !data) continue;
        const payload = JSON.parse(data);
        if (event === "progress") onStep(payload.step);
        if (event === "error") throw new Error(payload.message || "Investigation failed.");
        if (event === "result") result = payload as InvestigationResult;
      }
      if (done) break;
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
  if (!result) throw new Error("Investigation ended without a result.");
  return result;
}
