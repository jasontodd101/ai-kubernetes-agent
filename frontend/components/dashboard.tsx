"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Session } from "@supabase/supabase-js";
import { getSupabase } from "../services/supabase";
import { getClusters, getHistory, investigate } from "../services/api";
import type { ClusterContext, HistoryItem, InvestigationResult } from "../types/investigation";

const steps = [
  ["pods", "Checking pods"], ["logs", "Reading logs"], ["events", "Analyzing events"],
  ["deployments", "Inspecting deployments"], ["network", "Checking networking"],
  ["ai", "AI reasoning"], ["history", "Saving history"],
];

export default function Dashboard() {
  const [session, setSession] = useState<Session | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [clusters, setClusters] = useState<ClusterContext[]>([]);
  const [context, setContext] = useState("");
  const [namespace, setNamespace] = useState("default");
  const [step, setStep] = useState("");
  const [result, setResult] = useState<InvestigationResult | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const controller = useRef<AbortController | null>(null);
  const supabase = getSupabase();

  useEffect(() => {
    if (!supabase) { setLoaded(true); return; }
    let active = true;
    supabase.auth.getSession().then(({ data }) => {
      if (active) { setSession(data.session); setLoaded(true); }
    }).catch(() => { if (active) { setNotice("Unable to load session."); setLoaded(true); } });
    const { data } = supabase.auth.onAuthStateChange((_event, next) => {
      if (active) { setSession(next); setLoaded(true); }
    });
    return () => { active = false; data.subscription.unsubscribe(); controller.current?.abort(); };
  }, [supabase]);

  const userId = session?.user.id;
  useEffect(() => {
    let active = true;
    setClusters([]);
    setContext("");
    setHistory([]);
    setResult(null);
    setStep("");
    if (userId) getClusters().then(rows => {
      if (active) {
        setClusters(rows);
        setContext(rows.find(row => row.current && row.context)?.context || "");
      }
    }).catch(error => { if (active) setNotice(error.message); });
    if (userId) getHistory().then(rows => { if (active) setHistory(rows); })
      .catch(error => { if (active) setNotice(error.message); });
    return () => { active = false; };
  }, [userId]);

  async function login(event: FormEvent, signup: boolean) {
    event.preventDefault();
    if (!supabase) return;
    setBusy(true); setNotice("");
    try {
      const { error, data } = signup
        ? await supabase.auth.signUp({ email, password })
        : await supabase.auth.signInWithPassword({ email, password });
      if (error) throw error;
      if (signup && !data.session) setNotice("Check your email to confirm your account, then sign in.");
      setPassword("");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Sign in failed."); }
    finally { setBusy(false); }
  }

  async function run() {
    setBusy(true); setNotice(""); setResult(null); setStep("");
    const abort = new AbortController();
    controller.current = abort;
    const timer = window.setTimeout(() => abort.abort(), 600000);
    try {
      const data = await investigate(context, namespace.trim(), setStep, abort.signal);
      setResult(data);
      setStep("done");
      if (data.history_error) setNotice(data.history_error);
      try { setHistory(await getHistory()); } catch (error) {
        setNotice(error instanceof Error ? error.message : "Unable to refresh history.");
      }
    } catch (error) {
      setNotice(abort.signal.aborted ? "Investigation timed out or was cancelled." :
        error instanceof Error ? error.message : "Investigation failed.");
      setStep("");
    } finally { window.clearTimeout(timer); setBusy(false); controller.current = null; }
  }

  const card = "rounded-xl border border-slate-700 bg-slate-900 p-6";
  const input = "rounded-lg border border-slate-600 bg-slate-950 px-3 py-2 text-slate-100";
  const button = "rounded-lg bg-sky-400 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50";
  return (
    <main className="min-h-screen bg-slate-950 px-5 py-10 text-slate-100">
      <div className="mx-auto max-w-5xl space-y-6">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div><p className="text-sm text-sky-400">Kubernetes troubleshooting</p>
            <h1 className="text-3xl font-bold">AI Kubernetes Agent</h1></div>
          {session && <button className="rounded-lg border border-slate-600 px-4 py-2"
            onClick={async () => { controller.current?.abort(); await supabase?.auth.signOut(); setNotice(""); }}>
            Sign out</button>}
        </header>
        {notice && <p role="alert" className="rounded-lg bg-amber-950 p-3 text-amber-200">{notice}</p>}
        {!supabase ? <section className={card}>Configure Supabase in frontend/.env.local to enable sign in.</section>
          : !loaded ? <p>Loading session…</p>
          : !session ? <form className={`${card} mx-auto max-w-md space-y-4`} onSubmit={e => login(e, false)}>
            <h2 className="text-xl font-semibold">Sign in</h2>
            <label className="grid gap-1">Email<input className={input} type="email" required value={email} onChange={e => setEmail(e.target.value)} /></label>
            <label className="grid gap-1">Password<input className={input} type="password" required minLength={6} value={password} onChange={e => setPassword(e.target.value)} /></label>
            <div className="flex gap-3"><button className={button} disabled={busy}>Sign in</button>
              <button type="button" disabled={busy} className="underline" onClick={e => {
                if (e.currentTarget.form?.reportValidity()) login(e, true);
              }}>Create account</button></div>
          </form> : <>
            <section className={card}>
              <h2 className="text-xl font-semibold">Investigation dashboard</h2>
              <p className="mt-1 text-sm text-slate-400">Signed in as {session.user.email}</p>
              <div className="mt-4">
                <h3 className="font-semibold">Select a Kubernetes cluster</h3>
                <div className="mt-2 flex flex-wrap gap-2">
                  {clusters.map((row, i) => <button key={row.context || `unconfigured-${i}`}
                    disabled={busy || !row.context} onClick={() => setContext(row.context || "")}
                    className={`rounded-lg border px-3 py-2 text-sm disabled:opacity-50 ${context === row.context ? "border-sky-400 bg-sky-950" : "border-slate-600"}`}>
                    {row.cluster} {row.context ? `· ${row.context}` : "· no context"}{row.current ? " (current)" : ""}
                  </button>)}
                  {!clusters.length && <p className="text-sm text-slate-400">No kubeconfig contexts loaded.</p>}
                </div>
              </div>
              <div className="mt-4 flex flex-wrap items-end gap-3">
                <label className="grid gap-1 text-sm">Namespace
                  <input className={input} value={namespace} onChange={e => setNamespace(e.target.value)}
                    placeholder="All namespaces" disabled={busy} /></label>
                <button className={button} disabled={busy || !context} onClick={run}>{busy ? "Investigating…" : "Investigate Cluster"}</button>
              </div>
              {(busy || step === "done") && <div className="mt-5" aria-live="polite">
                <h3 className="font-semibold">Investigation progress</h3>
                <ul className="mt-2 space-y-1 text-sm text-slate-300">{steps.map(([id, label], i) => {
                  const current = step === "done" ? steps.length : steps.findIndex(([key]) => key === step);
                  return <li key={id}>{i < current ? "✓" : i === current ? "◉" : "○"} {label}</li>;
                })}</ul>
              </div>}
            </section>
            {result && <section className={`${card} space-y-3`}>
              <h2 className="text-xl font-semibold">Diagnosis</h2>
              {result.no_issues_detected && <p className="text-emerald-300">No issues detected in the collected evidence. Cluster appears healthy.</p>}
              {result.diagnosis ? <>
                <p><strong>Root cause</strong> · {result.diagnosis.root_cause}</p>
                <p><strong>Explanation</strong> · {result.diagnosis.explanation}</p>
                <p><strong>Suggested fix</strong> · {result.diagnosis.fix}</p>
                <p><strong>Prevention</strong> · {result.diagnosis.prevention}</p>
                <p><strong>Confidence</strong> · {result.diagnosis.confidence}% — {result.diagnosis.confidence_reason}</p>
                {result.diagnosis.kubectl_commands.map((command, i) => <pre key={i} className="overflow-auto rounded bg-slate-950 p-3 text-sm">{command}</pre>)}
                <p className="text-xs text-slate-400">Review suggested commands before running them.</p>
              </> : <p>{result.diagnosis_error || "No diagnosis returned."}</p>}
              {result.status === "partial" && <p className="text-amber-300">Investigation returned partial results. Some checks or services were unavailable.</p>}
            </section>}
            <section className={card}>
              <h2 className="text-xl font-semibold">Recent investigations</h2>
              {history.length ? <div className="overflow-x-auto"><table className="mt-3 w-full text-left text-sm">
                <thead className="text-slate-400"><tr>{["Time", "Namespace", "Root cause", "Confidence", "Status"].map(x => <th key={x} className="p-2">{x}</th>)}</tr></thead>
                <tbody>{history.map(row => <tr key={row.id} className="border-t border-slate-700">
                  <td className="p-2">{new Date(row.created_at).toLocaleString()}</td><td className="p-2">{row.namespace}</td>
                  <td className="p-2">{row.root_cause || "—"}</td><td className="p-2">{row.confidence == null ? "—" : row.confidence + "%"}</td>
                  <td className="p-2">{row.status}</td></tr>)}</tbody></table></div>
                : <p className="mt-2 text-slate-400">No investigations yet.</p>}
            </section>
          </>}
      </div>
    </main>
  );
}
