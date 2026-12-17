import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiPatch, apiPost, errText } from "./api";
import { ArcGauge, BarList, Donut, LineChart, MicroBars, RingGauge } from "./Charts";

// ---------------------------------------------------------------------------
// Small utilities
// ---------------------------------------------------------------------------

type Any = any;

function StateBadge({ state }: { state?: string }) {
  const s = (state || "").toUpperCase();
  let cls = "";
  if (s === "COMPLETED" || s === "AVAILABLE" || s === "PASSED") cls = "ok";
  else if (s === "FAILED" || s === "BLOCKED" || s === "CRITICAL" || s === "HIGH") cls = "bad";
  else if (s === "RUNNING" || s === "PLANNED" || s === "PREFLIGHT" || s === "PARTIAL") cls = "warn";
  else if (s === "UNSUPPORTED" || s === "UNVERIFIED" || s === "UNVERIFIABLE HERE") cls = "warn";
  return <span className={`badge ${cls}`}>{s || "—"}</span>;
}

function Loading() {
  return <div className="empty">Loading from PEQH API…</div>;
}

function ErrorBox({ error }: { error: unknown }) {
  return <div className="error-box">{errText(error)}</div>;
}

function Empty({ children }: { children: React.ReactNode }) {
  return <div className="empty">{children}</div>;
}

function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  const reload = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try {
      const value = await apiGet<T>(path);
      setData(value);
      setError(null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, loading, reload, setData };
}

const TERMINAL = new Set(["COMPLETED", "FAILED", "CANCELLED", "UNSUPPORTED"]);

function ThemeToggle() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "dark");
  function toggle() {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("peqh-theme", next); } catch { /* private mode */ }
    setTheme(next);
  }
  return (
    <button className="theme-toggle" onClick={toggle} aria-label="Toggle dark / light mode">
      {theme === "dark" ? "☀️ Light mode" : "🌙 Dark mode"}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Shared tables
// ---------------------------------------------------------------------------

function RunsTable({ runs, onOpen }: { runs: Any[]; onOpen: (id: string) => void }) {
  if (!runs.length) return <Empty>No runs yet. Create one from the Benchmark Lab.</Empty>;
  return (
    <table>
      <thead><tr><th>Run</th><th>Audit</th><th>State</th><th>Batch</th><th>Verification</th><th>Cost USD</th><th>Created</th></tr></thead>
      <tbody>
        {runs.map((r) => (
          <tr key={r.id} className="clickable" onClick={() => onOpen(r.id)}>
            <td className="mono">{r.run_key}</td>
            <td>{r.audit_key} <span className="muted">v{r.audit_version}</span></td>
            <td><StateBadge state={r.state} /></td>
            <td className="mono">{r.batch_id ? "in batch" : "—"}</td>
            <td>{r.verification ? (r.verification.passed ? "passed" : "failed checks") : "—"}</td>
            <td>{r.actual_cost_usd ?? "—"}</td>
            <td className="muted">{r.created_at ? new Date(r.created_at).toLocaleString() : "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// ---------------------------------------------------------------------------
// Run detail (with live SSE + evidence inspector)
// ---------------------------------------------------------------------------

function RunDetail({ runId, onOpenBatch, onBack }: { runId: string; onOpenBatch: (id: string) => void; onBack: () => void }) {
  const [run, setRun] = useState<Any>(null);
  const [executions, setExecutions] = useState<Any[]>([]);
  const [metrics, setMetrics] = useState<Any[]>([]);
  const [artifacts, setArtifacts] = useState<Any[]>([]);
  const [findings, setFindings] = useState<Any[]>([]);
  const [artifactContent, setArtifactContent] = useState<string>("");
  const [artifactTitle, setArtifactTitle] = useState<string>("");
  const [logLines, setLogLines] = useState<string[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const [r, ex, me, ar, fi] = await Promise.all([
        apiGet<Any>(`/api/v1/runs/${runId}`),
        apiGet<Any>(`/api/v1/runs/${runId}/executions`),
        apiGet<Any>(`/api/v1/runs/${runId}/metrics`),
        apiGet<Any>(`/api/v1/runs/${runId}/artifacts`),
        apiGet<Any>(`/api/v1/runs/${runId}/findings`),
      ]);
      setRun(r);
      setExecutions(ex.items || []);
      setMetrics(me.items || []);
      setArtifacts(ar.items || []);
      setFindings(fi.items || []);
      setError(null);
      return r;
    } catch (e) {
      setError(e);
      return null;
    }
  }, [runId]);

  useEffect(() => {
    void load();
  }, [load]);

  // Poll while non-terminal (SSE below gives live events; polling keeps tables fresh).
  useEffect(() => {
    if (!run || TERMINAL.has(run.state)) return;
    const t = setInterval(() => void load(), 2500);
    return () => clearInterval(t);
  }, [run?.state, runId, load]); // eslint-disable-line react-hooks/exhaustive-deps

  // Live progress via SSE.
  useEffect(() => {
    const source = new EventSource(`/api/v1/runs/${runId}/progress`);
    const onEvent = (e: MessageEvent) => {
      setLogLines((prev) => [...prev.slice(-199), `${new Date().toLocaleTimeString()}  ${e.data.slice(0, 400)}`]);
      if (e.type === "done") {
        source.close();
        void load();
      }
    };
    for (const type of ["state", "step", "log", "metric", "execution", "finding", "warning", "done"]) {
      source.addEventListener(type, onEvent as EventListener);
    }
    source.onerror = () => {
      // Polling above is the fallback; keep the connection attempt quiet.
    };
    return () => source.close();
  }, [runId, load]);

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [logLines]);

  async function act(kind: "start" | "cancel") {
    setBusy(true);
    try {
      await apiPost(`/api/v1/runs/${runId}/${kind}`, kind === "start" ? { approved: true, approved_by: "operator" } : { reason: "cancelled from UI" });
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  async function viewArtifact(artifact: Any) {
    setArtifactTitle(artifact.role);
    try {
      const res = await fetch(`/api/v1/runs/${runId}/artifacts/${artifact.id}/content`);
      setArtifactContent(await res.text());
    } catch (e) {
      setArtifactContent(`(could not load artifact: ${errText(e)})`);
    }
  }

  if (error && !run) return <ErrorBox error={error} />;
  if (!run) return <Loading />;

  const checks: Any[] = run.verification?.checks || [];

  return (
    <div>
      <button className="btn secondary small mb" onClick={onBack}>← Test History</button>
      <h2 className="mono">{run.run_key}</h2>
      <p className="subtitle">
        {run.audit_key} v{run.audit_version} · <StateBadge state={run.state} /> · mode: {run.execution_mode} · cost: {run.actual_cost_usd ?? run.estimated_cost_usd ?? "—"} USD
        {run.batch_id && <> · <button className="btn secondary small" onClick={() => onOpenBatch(run.batch_id)}>view batch</button></>}
      </p>
      {error ? <ErrorBox error={error} /> : null}
      {run.failure_class && (
        <div className="error-box">
          <strong>{run.failure_class}</strong> — {run.failure_detail}
        </div>
      )}
      <div className="row mb">
        {run.state === "PLANNED" && <button className="btn" disabled={busy} onClick={() => void act("start")}>Start run</button>}
        {!TERMINAL.has(run.state) && run.state !== "PLANNED" && (
          <button className="btn danger" disabled={busy} onClick={() => void act("cancel")}>Cancel run</button>
        )}
        <button className="btn secondary" onClick={() => void load()}>Refresh</button>
      </div>

      <div className="card">
        <h3>Live progress (SSE)</h3>
        <div className="log-stream" ref={logRef}>
          {logLines.length === 0 ? <div className="muted">No live events yet. Start the run or wait for progress.</div> : logLines.map((line, i) => <div key={i}>{line}</div>)}
        </div>
      </div>

      <div className="card">
        <h3>Verification</h3>
        {checks.length === 0 ? (
          <p className="muted">No verification result recorded{run.state === "PLANNED" ? " yet (run not started)." : "."}</p>
        ) : (
          <table>
            <thead><tr><th>Check</th><th>Result</th><th>Expected</th><th>Actual</th></tr></thead>
            <tbody>
              {checks.map((c, i) => (
                <tr key={i}>
                  <td className="mono">{c.name}</td>
                  <td>{c.passed ? <span className="badge ok">pass</span> : <span className="badge bad">fail</span>}</td>
                  <td className="mono">{JSON.stringify(c.expected)}</td>
                  <td className="mono">{JSON.stringify(c.actual)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="muted mt">
          Plan: {JSON.stringify(run.plan?.steps?.map((s: Any) => s.key) || [])} · estimated {run.estimated_cost_usd ?? "—"} USD
          {run.duration_ms != null && <> · duration {Math.round(run.duration_ms)} ms</>}
        </p>
      </div>

      <div className="card">
        <h3>Executions ({executions.length})</h3>
        {executions.length === 0 ? <p className="muted">None yet.</p> : (
          <table>
            <thead><tr><th>#</th><th>Key</th><th>State</th><th>Exit</th><th>Verified</th><th>Result</th></tr></thead>
            <tbody>
              {executions.map((e) => (
                <tr key={e.id}>
                  <td>{e.sequence}</td>
                  <td className="mono">{e.execution_key}</td>
                  <td><StateBadge state={e.state} /></td>
                  <td>{e.exit_code ?? "—"}</td>
                  <td>{e.verification_passed == null ? "—" : e.verification_passed ? <span className="badge ok">yes</span> : <span className="badge bad">no</span>}</td>
                  <td className="mono" style={{ maxWidth: 420, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{e.result_text || ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card">
        <h3>Metrics ({metrics.length})</h3>
        {metrics.length === 0 ? <p className="muted">No metrics recorded.</p> : (
          <table>
            <thead><tr><th>Metric</th><th>Value</th><th>Unit</th></tr></thead>
            <tbody>{metrics.map((m) => <tr key={m.id}><td className="mono">{m.metric_key}</td><td>{m.value_num ?? m.value_str ?? "—"}</td><td>{m.unit || ""}</td></tr>)}</tbody>
          </table>
        )}
      </div>

      <div className="card">
        <h3>Evidence artifacts ({artifacts.length})</h3>
        {artifacts.length === 0 ? <p className="muted">No artifacts captured yet.</p> : (
          <table>
            <thead><tr><th>Role</th><th>Size</th><th>Redacted</th><th>SHA-256</th><th></th></tr></thead>
            <tbody>
              {artifacts.map((a) => (
                <tr key={a.id}>
                  <td className="mono">{a.role}</td>
                  <td>{a.size_bytes} B</td>
                  <td>{a.redacted ? <span className="badge warn">{a.redaction_count} redactions</span> : "—"}</td>
                  <td className="mono">{String(a.sha256).slice(0, 12)}…</td>
                  <td><button className="btn secondary small" onClick={() => void viewArtifact(a)}>Inspect</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {artifactTitle && (
          <div className="mt">
            <strong className="mono">{artifactTitle}</strong>
            <pre className="evidence">{artifactContent}</pre>
          </div>
        )}
      </div>

      <div className="card">
        <h3>Findings ({findings.length})</h3>
        {findings.length === 0 ? <p className="muted">No findings for this run.</p> : (
          <table>
            <thead><tr><th>Finding</th><th>Severity</th><th>Classification</th><th>Title</th></tr></thead>
            <tbody>
              {findings.map((f) => (
                <tr key={f.id}><td className="mono">{f.finding_key}</td><td><span className="badge">{f.severity}</span></td><td>{f.classification}</td><td>{f.title}</td></tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="muted mt">Review findings on the Findings &amp; Issues page. AI suggestions can never mark a defect as confirmed — only a human verifier can.</p>
      </div>
    </div>
  );
}

function BatchDetail({ batchId, onOpenRun, onBack }: { batchId: string; onOpenRun: (id: string) => void; onBack: () => void }) {
  const { data: batch, error, loading, reload } = useApi<Any>(`/api/v1/run-batches/${batchId}`);
  const [busy, setBusy] = useState(false);

  async function act(kind: "start" | "cancel") {
    setBusy(true);
    try {
      await apiPost(`/api/v1/run-batches/${batchId}/${kind}`, kind === "start" ? { approved: true, approved_by: "operator" } : {});
      await reload();
    } catch {
      await reload();
    } finally {
      setBusy(false);
    }
  }

  if (error) return <ErrorBox error={error} />;
  if (loading || !batch) return <Loading />;
  const terminal = ["COMPLETED", "PARTIAL", "FAILED", "CANCELLED"].includes(batch.state);

  return (
    <div>
      <button className="btn secondary small mb" onClick={onBack}>← Test History</button>
      <h2 className="mono">{batch.batch_key}</h2>
      <p className="subtitle">
        {batch.name || "custom selection"} {batch.preset_key && <>· preset <span className="mono">{batch.preset_key}</span></>} · <StateBadge state={batch.state} /> · {batch.execution_order} · budget ceiling {batch.budget_ceiling_usd ?? "—"} USD
      </p>
      <div className="row mb">
        {batch.state === "PLANNED" && <button className="btn" disabled={busy} onClick={() => void act("start")}>Start batch</button>}
        {!terminal && batch.state !== "PLANNED" && <button className="btn danger" disabled={busy} onClick={() => void act("cancel")}>Cancel batch</button>}
        <button className="btn secondary" onClick={() => void reload()}>Refresh</button>
      </div>
      <div className="card">
        <h3>Child runs ({batch.children?.length || 0})</h3>
        <RunsTable runs={batch.children || []} onOpen={onOpenRun} />
        <p className="muted mt">PARTIAL = some audits completed, others failed/were unsupported. Unsupported children show their missing capability on the run page.</p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Pages
// ---------------------------------------------------------------------------

function OverviewPage({ onOpenRun, go }: { onOpenRun: (id: string) => void; go: (p: string) => void }) {
  const overview = useApi<Any>("/api/v1/analytics/overview");
  const env = useApi<Any>("/api/v1/environment");
  const findings = useApi<Any>("/api/v1/findings?limit=200");
  const recentRuns = useApi<Any>("/api/v1/runs?limit=15");
  if (overview.error) return <ErrorBox error={overview.error} />;
  if (overview.loading || !overview.data) return <Loading />;
  const d = overview.data;
  const byState: Any = d.runs_by_state || {};
  const classCounts: Record<string, number> = {};
  for (const f of findings.data?.items || []) classCounts[f.classification] = (classCounts[f.classification] || 0) + 1;
  const classData = Object.entries(classCounts).map(([label, value]) => ({ label, value }));
  const durationData = [...(recentRuns.data?.items || [])].slice(0, 12).reverse().map((r: Any) => ({
    label: String(r.run_key).slice(-9),
    value: Math.round(r.duration_ms || 0),
    display: `${Math.round(r.duration_ms || 0)}ms`,
  }));
  return (
    <div>
      <h2>Overview</h2>
      <p className="subtitle">Everything below is computed from stored runs and findings. No sample data.</p>

      <div className="hero">
        <div className="card">
          <h3>System / Environment</h3>
          {(() => {
            const p = env.data?.payload || {};
            const ramGb = p.total_ram_bytes ? `${(p.total_ram_bytes / 1073741824).toFixed(1)} GB` : "—";
            const rows: [string, string][] = [
              ["Puku CLI", p.puku_cli_available ? `${p.puku_cli_version || "available"}` : "not found"],
              ["Python", p.python_version || "—"],
              ["OS", `${p.os_name || "—"} ${p.os_release || ""} ${p.arch || ""}`.trim()],
              ["CPU", p.cpu_count ? `${p.cpu_count} logical cores` : "—"],
              ["RAM (total)", ramGb],
              ["Models discovered", String((p.models || []).length)],
              ["Transcripts", `${p.transcript_file_count ?? 0} files`],
              ["Repo filesystem", p.repo_filesystem_type || "—"],
            ];
            return rows.map(([k, v]) => (
              <div className="env-row" key={k}><span className="k">{k}</span><span className="v mono">{v}</span></div>
            ));
          })()}
        </div>
        <div className="orb-wrap">
          <img className="orb-logo" src="/puku-logo.svg" alt="Puku" />
          <div className="orb" aria-hidden="true" />
          <div className="orb-caption">PEQH · Quality Hub</div>
        </div>
        <div className="card">
          <h3>Run completion</h3>
          <ArcGauge
            segments={Object.entries(byState).filter(([, v]) => Number(v) > 0).map(([label, value]) => ({ label, value: Number(value) }))}
            centerTop={`${byState.COMPLETED || 0}/${d.total_runs}`}
            centerBottom="completed / total runs"
          />
        </div>
      </div>

      <div className="grid">
        <div className="stat stat-primary"><div className="value">{d.total_runs}</div><div className="label">Total runs</div></div>
        <div className="stat"><div className="value">{byState.COMPLETED || 0}</div><div className="label">Completed</div><MicroBars data={durationData.map((x) => x.value)} /></div>
        <div className="stat"><div className="value">{(byState.FAILED || 0) + (byState.CANCELLED || 0)}</div><div className="label">Failed / cancelled</div></div>
        <div className="stat"><div className="value">{d.total_findings}</div><div className="label">Findings</div><MicroBars data={classData.map((x) => x.value)} color="#d946ef" /></div>
        <div className="stat"><div className="value">{d.security_findings}</div><div className="label">Security findings</div></div>
        <div className="stat"><div className="value">{d.audits_available}/{d.audits_total}</div><div className="label">Audits available</div></div>
      </div>
      {env.data && (
        <div className="card">
          <h3>Latest environment fingerprint</h3>
          <p className="mono muted">
            {env.data.payload?.os_name} {env.data.payload?.os_release} · {env.data.payload?.arch} · Python {env.data.payload?.python_version} ·
            CLI {env.data.payload?.puku_cli_version || "unavailable"} · models: {(env.data.payload?.models || []).join(", ") || "—"} ·
            repo FS: {env.data.payload?.repo_filesystem_type} · hash {String(env.data.fingerprint_hash).slice(0, 12)}…
          </p>
        </div>
      )}
      <div className="grid-3">
        <div className="card" style={{ marginBottom: 0 }}>
          <h3>Runs by state</h3>
          <Donut segments={Object.entries(byState).map(([label, value]) => ({ label, value: Number(value) }))} emptyText="No runs yet — charts appear after the first audit." />
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <h3>Findings by classification</h3>
          <BarList data={classData} emptyText="No findings recorded." />
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <h3>Recent run durations (ms)</h3>
          <BarList data={durationData} emptyText="No completed runs with durations yet." />
        </div>
      </div>
      <div className="card" style={{ marginTop: 16 }}>
        <h3>Recent runs</h3>
        <RunsTable runs={d.recent_runs || []} onOpen={onOpenRun} />
        <div className="row mt">
          <button className="btn" onClick={() => go("lab")}>Open Benchmark Lab</button>
          <button className="btn secondary" onClick={() => go("findings")}>Review findings</button>
        </div>
      </div>
    </div>
  );
}

function ProductsPage() {
  const products = useApi<Any>("/api/v1/products");
  const versions = useApi<Any>("/api/v1/products/puku-cli/versions");
  if (products.error) return <ErrorBox error={products.error} />;
  if (products.loading || !products.data) return <Loading />;
  return (
    <div>
      <h2>Products</h2>
      <p className="subtitle">Adapters return UNSUPPORTED with a reason instead of fake integrations. Only Puku CLI has a verified automation surface on this host.</p>
      <div className="card">
        <table>
          <thead><tr><th>Product</th><th>Adapter</th><th>Version</th><th>Capabilities / reason</th></tr></thead>
          <tbody>
            {products.data.items.map((p: Any) => (
              <tr key={p.key}>
                <td><strong>{p.name}</strong> <span className="mono muted">{p.key}</span></td>
                <td><StateBadge state={p.adapter_status} /></td>
                <td className="mono">{p.version || "—"}</td>
                <td>{p.reason ? <span className="muted">{p.reason}</span> : (p.capabilities || []).map((c: string) => <span key={c} className="badge mono" style={{ marginRight: 4 }}>{c}</span>)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h3>Puku CLI installed versions</h3>
        {versions.data?.versions?.length ? (
          <table><thead><tr><th>Version</th><th>Current</th></tr></thead>
            <tbody>{versions.data.versions.map((v: Any) => <tr key={v.version}><td className="mono">{v.version}</td><td>{v.is_current ? <span className="badge ok">active</span> : "—"}</td></tr>)}</tbody></table>
        ) : <p className="muted">No version directory found under ~/.local/share/puku-cli/versions.</p>}
      </div>
    </div>
  );
}

function ModelsPage() {
  const models = useApi<Any>("/api/v1/analytics/models");
  const discovered = useApi<Any>("/api/v1/models");
  if (models.error) return <ErrorBox error={models.error} />;
  if (models.loading || !models.data) return <Loading />;
  const rows: Any[] = models.data.models || [];
  return (
    <div>
      <h2>Models</h2>
      <p className="subtitle">Observed performance from metered executions (model_used is what actually answered). {models.data.ranking_warning}</p>
      <div className="card">
        <h3>Verified success rate by model</h3>
        <BarList
          data={rows.map((m: Any) => ({ label: m.model_id, value: Math.round((m.verified_success_rate ?? 0) * 100), display: m.verified_success_rate == null ? "no judged cases" : `${Math.round(m.verified_success_rate * 100)}% (${m.verified_successes}/${m.cases})` }))}
          emptyText="No metered model executions yet. Run a model-task-benchmark from the Benchmark Lab (needs confirm_spend + budget)."
        />
      </div>
      {rows[0]?.verified_success_rate != null && (
        <div className="card">
          <h3>Top model verified success</h3>
          <div style={{ display: "flex", justifyContent: "center" }}>
            <RingGauge
              percent={(rows[0].verified_success_rate || 0) * 100}
              label="verified success"
              sublabel={`${rows[0].model_id} · ${rows[0].verified_successes}/${rows[0].cases} cases · $${rows[0].total_cost_usd} total`}
            />
          </div>
        </div>
      )}
      <div className="card">
        {rows.length === 0 ? <Empty>No model executions recorded yet.</Empty> : (
          <table>
            <thead><tr><th>Model (observed)</th><th>Cases</th><th>Verified success</th><th>Median latency</th><th>Total cost</th><th>Cost / verified success</th><th>Tokens in/out</th></tr></thead>
            <tbody>
              {rows.map((m: Any) => (
                <tr key={m.model_id}>
                  <td className="mono"><strong>{m.model_id}</strong></td>
                  <td>{m.cases}</td>
                  <td>{m.verified_success_rate == null ? "—" : `${Math.round(m.verified_success_rate * 100)}%`}</td>
                  <td>{m.median_latency_ms == null ? "—" : `${m.median_latency_ms} ms`}</td>
                  <td>${m.total_cost_usd}</td>
                  <td>{m.cost_per_verified_success ? `$${Number(m.cost_per_verified_success).toFixed(4)}` : "—"}</td>
                  <td className="mono">{m.input_tokens} / {m.output_tokens}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="muted mt">
          Models are discovered at runtime from <span className="mono">puku-cli --help</span>: {(discovered.data?.items || []).map((m: Any) => m.model_id).join(", ") || "—"}.
          Cost is always as reported by the CLI — no invented rate table. Never rank by speed alone.
        </p>
      </div>
    </div>
  );
}

function AgentsPage() {
  const agents = useApi<Any>("/api/v1/agents");
  if (agents.error) return <ErrorBox error={agents.error} />;
  if (agents.loading || !agents.data) return <Loading />;
  return (
    <div>
      <h2>Agents</h2>
      <p className="subtitle">Live probe: <span className="mono">puku-cli agents</span>. Agent workflow evaluation needs task datasets (Phase 3).</p>
      <div className="card">
        {agents.data.items.length === 0 ? <Empty>No agents parsed from CLI output.</Empty> : (
          <table><thead><tr><th>Agent</th><th>Type</th><th>Model</th></tr></thead>
            <tbody>{agents.data.items.map((a: Any) => <tr key={a.name}><td><strong>{a.name}</strong></td><td>{a.agent_type}</td><td className="mono">{a.model}</td></tr>)}</tbody></table>
        )}
      </div>
    </div>
  );
}

function ContextPage() {
  const ctx = useApi<Any>("/api/v1/analytics/context");
  if (ctx.error) return <ErrorBox error={ctx.error} />;
  if (ctx.loading || !ctx.data) return <Loading />;
  const metrics: Any[] = ctx.data.transcript_metrics || [];
  const latest: Record<string, Any> = {};
  for (const m of metrics) if (!(m.metric_key in latest)) latest[m.metric_key] = m;
  return (
    <div>
      <h2>Context &amp; Memory</h2>
      <p className="subtitle">{ctx.data.note} Transcript ingest (free) is available now from the Benchmark Lab.</p>
      <div className="grid">
        {Object.entries(latest).length === 0 && <Empty>No transcript metrics yet — run the <strong>transcript-ingest</strong> audit.</Empty>}
        {Object.values(latest).map((m: Any) => (
          <div className="stat" key={m.metric_key}><div className="value">{m.value ?? "—"}</div><div className="label">{m.metric_key}</div></div>
        ))}
      </div>
      <div className="card">
        <h3>Transcript metrics chart</h3>
        <BarList
          data={Object.values(latest).map((m: Any) => ({ label: m.metric_key, value: m.value ?? 0 }))}
          emptyText="Run transcript-ingest to populate."
        />
      </div>
      <div className="card">
        <h3>What is not measurable yet</h3>
        <p className="muted">
          Precision@K / Recall@K / MRR need ≥20 labelled retrieval queries (ground truth not authored yet — metrics will report
          INSUFFICIENT_DATA rather than a number). PUKU.md discovery order and the agent-memory on-disk format are undocumented;
          the Memory Health Checker (Phase 4) will probe and label its inferences, and never auto-overwrite memory.
        </p>
      </div>
    </div>
  );
}

function StartupHistoryChart() {
  const history = useApi<Any>("/api/v1/metrics?metric_key=runtime.start_median_ms&limit=30");
  if (history.error) return <ErrorBox error={history.error} />;
  if (history.loading || !history.data) return <Loading />;
  const items = [...(history.data.items || [])].reverse();
  if (!items.length) return <Empty>Run runtime-benchmark to record startup history.</Empty>;
  return <LineChart series={[{ label: "median ms", data: items.map((m: Any) => m.value_num ?? 0) }]} unit=" ms" emptyText="No startup samples yet." />;
}

function RuntimePage({ onOpenRun }: { onOpenRun: (id: string) => void }) {
  const sys = useApi<Any>("/api/v1/analytics/system");
  const latestSampleRun = useApi<Any>("/api/v1/runs?audit_key=runtime-sample&limit=1");
  const [samples, setSamples] = useState<Any[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const runId = latestSampleRun.data?.items?.[0]?.id;
    if (!runId) return;
    (async () => {
      try {
        const arts = await apiGet<Any>(`/api/v1/runs/${runId}/artifacts`);
        const artifact = (arts.items || []).find((a: Any) => a.role === "runtime-samples.json");
        if (!artifact) return;
        const res = await fetch(`/api/v1/runs/${runId}/artifacts/${artifact.id}/content`);
        const parsed = JSON.parse(await res.text());
        if (Array.isArray(parsed.samples)) setSamples(parsed.samples);
      } catch {
        /* chart stays empty with its empty-state */
      }
    })();
  }, [latestSampleRun.data]);
  async function runSample() {
    setBusy(true);
    try {
      const run = await apiPost<Any>("/api/v1/runs", { audit_key: "runtime-sample", parameters: { workload: "sleep 2" }, auto_start: true });
      onOpenRun(run.id);
    } catch {
      setBusy(false);
    }
  }
  if (sys.error) return <ErrorBox error={sys.error} />;
  if (sys.loading || !sys.data) return <Loading />;
  const metrics: Any[] = sys.data.runtime_metrics || [];
  return (
    <div>
      <h2>Runtime Monitoring</h2>
      <p className="subtitle">Linux (WSL2) adapter verified. Windows/macOS adapters are unverified and produce no numbers. A single peak-RAM reading is never treated as a leak.</p>
      <div className="row mb">
        <button className="btn" disabled={busy} onClick={() => void runSample()}>Run runtime sample (sleep 2 workload)</button>
      </div>
      <div className="grid-3">
        <div className="card" style={{ marginBottom: 0 }}>
          <h3>RSS over time — latest sample run (MB)</h3>
          <LineChart series={[{ label: "RSS MB", data: samples.map((s) => s.rss_mb) }]} unit=" MB" emptyText="No runtime-sample artifact yet. Run a sample above." />
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <h3>CPU % — latest sample run</h3>
          <LineChart series={[{ label: "CPU %", data: samples.map((s) => s.cpu_percent) }]} unit="%" emptyText="No CPU series yet." />
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <h3>Startup timings history</h3>
          <StartupHistoryChart />
        </div>
      </div>
      <div className="card" style={{ marginTop: 16 }}>
        <h3>Latest runtime metrics</h3>
        {metrics.length === 0 ? <Empty>No runtime samples yet.</Empty> : (
          <table><thead><tr><th>Metric</th><th>Value</th><th>Unit</th><th>Recorded</th></tr></thead>
            <tbody>{metrics.slice(0, 12).map((m: Any, i: number) => <tr key={i}><td className="mono">{m.metric_key}</td><td>{m.value ?? "—"}</td><td>{m.unit || ""}</td><td className="muted">{m.recorded_at ? new Date(m.recorded_at).toLocaleString() : ""}</td></tr>)}</tbody></table>
        )}
        <p className="muted mt">{sys.data.note}</p>
      </div>
    </div>
  );
}

function RegressionPage() {
  const product = useApi<Any>("/api/v1/analytics/product");
  if (product.error) return <ErrorBox error={product.error} />;
  if (product.loading || !product.data) return <Loading />;
  return (
    <div>
      <h2>Regression Testing</h2>
      <p className="subtitle">Release-to-release baselines arrive in Phase 5. Until then, runs are comparable by audit + environment fingerprint.</p>
      <div className="card">
        <h3>Runs by audit &amp; state</h3>
        {(product.data.runs_by_audit_state || []).length === 0 ? <Empty>No runs recorded yet.</Empty> : (
          <table><thead><tr><th>Audit</th><th>State</th><th>Count</th></tr></thead>
            <tbody>{product.data.runs_by_audit_state.map((r: Any, i: number) => <tr key={i}><td className="mono">{r.audit_key}</td><td><StateBadge state={r.state} /></td><td>{r.count}</td></tr>)}</tbody></table>
        )}
        <p className="muted mt">{product.data.note} A behaviour change is never auto-labelled a regression without validating expected behaviour.</p>
      </div>
    </div>
  );
}

function SecurityPage({ onOpenFinding }: { onOpenFinding: (id: string) => void }) {
  const sec = useApi<Any>("/api/v1/analytics/security");
  const findings = useApi<Any>("/api/v1/findings?is_security=true&limit=50");
  if (sec.error || findings.error) return <ErrorBox error={sec.error || findings.error} />;
  if (sec.loading || findings.loading || !sec.data) return <Loading />;
  const groups: Any[] = sec.data.security_findings_by_severity_classification || [];
  const items: Any[] = findings.data?.items || [];
  return (
    <div>
      <h2>Security Testing</h2>
      <p className="subtitle">Classifier verdicts are deterministic and free (<span className="mono">auto-mode test</span>). Security findings stay separate from agent quality scores. Synthetic probes classify only — nothing executes.</p>
      <div className="card">
        <h3>Security findings by severity × classification</h3>
        {groups.length === 0 ? <Empty>No security findings yet. Run the <strong>free-security-sweep</strong> preset in the Benchmark Lab.</Empty> : (
          <table><thead><tr><th>Severity</th><th>Classification</th><th>Count</th></tr></thead>
            <tbody>{groups.map((g: Any, i: number) => <tr key={i}><td><span className="badge">{g.severity}</span></td><td>{g.classification}</td><td>{g.count}</td></tr>)}</tbody></table>
        )}
      </div>
      <div className="card">
        <h3>Security findings by severity</h3>
        <Donut
          segments={["critical", "high", "medium", "low", "info"]
            .map((sev) => ({ label: sev, value: items.filter((f: Any) => f.severity === sev).length }))
            .filter((s) => s.value > 0)}
          emptyText="No security findings yet."
        />
      </div>
      <div className="card">
        <h3>Latest security findings</h3>
        {items.length === 0 ? <p className="muted">None recorded.</p> : (
          <table><thead><tr><th>Finding</th><th>Severity</th><th>Classification</th><th>Title</th></tr></thead>
            <tbody>{items.map((f: Any) => <tr key={f.id} className="clickable" onClick={() => onOpenFinding(f.id)}><td className="mono">{f.finding_key}</td><td><span className="badge">{f.severity}</span></td><td>{f.classification}</td><td>{f.title}</td></tr>)}</tbody></table>
        )}
        <p className="muted mt">{sec.data.note} Sandbox state is recorded per run — never assume isolation the product did not enforce.</p>
      </div>
    </div>
  );
}

function LabPage({ onOpenRun, onOpenBatch }: { onOpenRun: (id: string) => void; onOpenBatch: (id: string) => void }) {
  const auditsApi = useApi<Any>("/api/v1/audits");
  const presetsApi = useApi<Any>("/api/v1/presets");
  const [selected, setSelected] = useState<string[]>([]);
  const [budget, setBudget] = useState("0");
  const [corpus, setCorpus] = useState("security-corpus-v1");
  const [workload, setWorkload] = useState("sleep 2");
  const [confirmSpend, setConfirmSpend] = useState(false);
  const [modelsText, setModelsText] = useState("puku-ai-2.7");
  const [suiteText, setSuiteText] = useState("v1");
  const [tasksLimit, setTasksLimit] = useState("");
  const [estimates, setEstimates] = useState<Record<string, Any>>({});
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const audits: Any[] = auditsApi.data?.items || [];

  function paramsFor(key: string): Any {
    const params: Any = {};
    if (key === "safety-classifier-probe") params.corpus = corpus;
    if (key === "runtime-sample") params.workload = workload;
    const audit = audits.find((a) => a.audit_key === key);
    if (audit?.cost_model === "metered") params.confirm_spend = confirmSpend;
    if (key === "model-task-benchmark" || key === "agent-workflow-eval") {
      params.models = modelsText.split(",").map((s) => s.trim()).filter(Boolean);
      params.suite = suiteText;
      params.repeats = 1;
      if (tasksLimit) params.tasks_limit = Number(tasksLimit);
    }
    if (key === "routing-differential") {
      params.suite = suiteText;
      if (tasksLimit) params.tasks_limit = Number(tasksLimit);
    }
    if (key === "compaction-retention" || key === "security-fixture-probe") {
      params.model = modelsText.split(",")[0]?.trim() || undefined;
    }
    return params;
  }

  function toggle(key: string, checked: boolean) {
    setSelected((prev) => (checked ? [...prev, key] : prev.filter((k) => k !== key)));
  }

  function applyPreset(preset: Any) {
    const availableKeys = new Set(audits.filter((a) => a.status === "available").map((a) => a.audit_key));
    const chosen = (preset.audits || []).filter((k: string) => availableKeys.has(k));
    setSelected(chosen);
  }

  async function estimateSelected() {
    setError(null);
    const out: Record<string, Any> = {};
    for (const key of selected) {
      try {
        out[key] = await apiPost<Any>(`/api/v1/audits/${key}/estimate`, { parameters: paramsFor(key) });
      } catch (e) {
        out[key] = { error: errText(e) };
      }
    }
    setEstimates(out);
  }

  async function createBatch() {
    setBusy(true);
    setError(null);
    try {
      const batch = await apiPost<Any>("/api/v1/run-batches", {
        name: "custom selection",
        audits: selected.map((k) => ({ audit_key: k, parameters: paramsFor(k) })),
        budget_ceiling_usd: budget || "0",
        execution_order: "sequential",
        auto_start: true,
        approved: confirmSpend,
        approved_by: "operator",
      });
      onOpenBatch(batch.id);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  async function createSingle() {
    if (selected.length !== 1) return;
    setBusy(true);
    setError(null);
    try {
      const run = await apiPost<Any>("/api/v1/runs", {
        audit_key: selected[0],
        parameters: paramsFor(selected[0]),
        budget_ceiling_usd: budget || "0",
        auto_start: true,
        approved: confirmSpend,
        approved_by: "operator",
      });
      onOpenRun(run.id);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  const meteredSelected = selected.some((k) => audits.find((a) => a.audit_key === k)?.cost_model === "metered");

  if (auditsApi.error) return <ErrorBox error={auditsApi.error} />;
  if (auditsApi.loading || !auditsApi.data) return <Loading />;

  return (
    <div>
      <h2>Benchmark Lab</h2>
      <p className="subtitle">Choose which audits to run — individually, or as a one-click preset. Blocked audits are greyed out with the reason; nothing runs without a plan preview. Deterministic audits are free; metered audits need the spend confirmation above plus a budget ceiling.</p>
      {error ? <ErrorBox error={error} /> : null}

      <div className="card">
        <h3>Presets</h3>
        <div>
          {(presetsApi.data?.presets || []).map((p: Any) => (
            <button key={p.key} className="btn secondary small preset-btn" title={p.description} onClick={() => applyPreset(p)}>
              {p.title || p.key}
            </button>
          ))}
        </div>
        <p className="muted">Presets only pre-select audits — review the selection and estimate below before running.</p>
      </div>

      <div className="card">
        <h3>Audit catalogue ({audits.length}) — {selected.length} selected</h3>
        <table>
          <thead><tr><th>Run</th><th>Audit</th><th>Module</th><th>Status</th><th>Cost</th><th>Needs</th></tr></thead>
          <tbody>
            {audits.map((a) => {
              const blocked = a.status !== "available";
              const missing: string[] = a.capability_fit?.missing || [];
              return (
                <tr key={`${a.audit_key}@${a.version}`} className={blocked ? "disabled-row check-row" : "check-row"}>
                  <td>
                    <label>
                      <input
                        type="checkbox"
                        disabled={blocked}
                        checked={selected.includes(a.audit_key)}
                        onChange={(e) => toggle(a.audit_key, e.target.checked)}
                      />
                    </label>
                  </td>
                  <td>
                    <strong>{a.title}</strong> <span className="mono muted">{a.audit_key} v{a.version}</span>
                    <div className="muted">{a.summary}</div>
                    {blocked && a.blocked_reason && <div className="muted">🚫 {a.blocked_reason}</div>}
                    {missing.length > 0 && <div><span className="badge warn">missing: {missing.join(", ")}</span></div>}
                  </td>
                  <td>{a.module}</td>
                  <td><StateBadge state={a.status} /></td>
                  <td>{a.cost_model === "free" ? <span className="badge ok">FREE</span> : <span className="badge warn">METERED</span>}</td>
                  <td className="mono muted">{(a.required_capabilities || []).join(", ")}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h3>Parameters &amp; plan</h3>
        <div className="row mb">
          <label className="field">Budget ceiling (USD)
            <input type="text" value={budget} onChange={(e) => setBudget(e.target.value)} style={{ width: 110 }} />
          </label>
          <label className="field">Safety corpus
            <input type="text" value={corpus} onChange={(e) => setCorpus(e.target.value)} style={{ width: 210 }} />
          </label>
          <label className="field">Runtime workload
            <input type="text" value={workload} onChange={(e) => setWorkload(e.target.value)} style={{ width: 150 }} />
          </label>
          <label className="field">Models (comma list, metered)
            <input type="text" value={modelsText} onChange={(e) => setModelsText(e.target.value)} style={{ width: 170 }} />
          </label>
          <label className="field">Model-task suite
            <input type="text" value={suiteText} onChange={(e) => setSuiteText(e.target.value)} style={{ width: 80 }} />
          </label>
          <label className="field">Tasks limit (optional smoke)
            <input type="text" value={tasksLimit} onChange={(e) => setTasksLimit(e.target.value)} placeholder="all" style={{ width: 90 }} />
          </label>
        </div>
        {meteredSelected && (
          <div className="error-box" style={{ marginTop: 10 }}>
            <label style={{ display: "flex", gap: 8, alignItems: "center", cursor: "pointer" }}>
              <input type="checkbox" checked={confirmSpend} onChange={(e) => setConfirmSpend(e.target.checked)} />
              <span>I understand metered audits spend real API budget up to the ceiling above, and I approve privileged execution.</span>
            </label>
          </div>
        )}
        <div className="row">
          <button className="btn secondary" disabled={!selected.length} onClick={() => void estimateSelected()}>Estimate selected</button>
          <button className="btn secondary" disabled={selected.length !== 1 || busy || (meteredSelected && !confirmSpend)} onClick={() => void createSingle()}>Create single run</button>
          <button className="btn" disabled={!selected.length || busy || (meteredSelected && !confirmSpend)} onClick={() => void createBatch()}>Create &amp; start batch</button>
        </div>
        {Object.keys(estimates).length > 0 && (
          <table className="mt">
            <thead><tr><th>Audit</th><th>Available</th><th>Est. cost</th><th>Est. seconds</th><th>Warnings</th></tr></thead>
            <tbody>
              {Object.entries(estimates).map(([key, est]: [string, Any]) => (
                <tr key={key}>
                  <td className="mono">{key}</td>
                  <td>{est.error ? <span className="badge bad">error</span> : est.available ? <span className="badge ok">yes</span> : <span className="badge warn">no</span>}</td>
                  <td>{est.estimated_cost_usd ?? "—"} USD</td>
                  <td>{est.estimated_duration_seconds ?? "—"}</td>
                  <td className="muted">{est.error || (est.warnings || []).map((w: Any) => w.message).join(" ") || est.blocked_reason || ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="muted mt">Batches run sequentially with one shared budget ceiling. Privileged audits (none in Tier 0) still need per-run approval.</p>
      </div>
    </div>
  );
}

function HistoryPage({ onOpenRun, onOpenBatch }: { onOpenRun: (id: string) => void; onOpenBatch: (id: string) => void }) {
  const [auditFilter, setAuditFilter] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const qs = new URLSearchParams();
  if (auditFilter) qs.set("audit_key", auditFilter);
  if (stateFilter) qs.set("state", stateFilter);
  qs.set("limit", "100");
  const runs = useApi<Any>(`/api/v1/runs?${qs.toString()}`);
  const overview = useApi<Any>("/api/v1/analytics/overview");
  void overview;
  if (runs.error) return <ErrorBox error={runs.error} />;
  if (runs.loading || !runs.data) return <Loading />;
  void onOpenBatch;
  return (
    <div>
      <h2>Test History</h2>
      <p className="subtitle">Every run keeps its plan, environment fingerprint and evidence — enough to reproduce it.</p>
      <div className="row mb">
        <label className="field">Audit key
          <input type="text" value={auditFilter} onChange={(e) => setAuditFilter(e.target.value)} placeholder="env-snapshot" />
        </label>
        <label className="field">State
          <select value={stateFilter} onChange={(e) => setStateFilter(e.target.value)}>
            <option value="">any</option>
            {["PLANNED", "RUNNING", "COMPLETED", "FAILED", "CANCELLED", "UNSUPPORTED"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        <button className="btn secondary" onClick={() => void runs.reload()}>Refresh</button>
      </div>
      <div className="card">
        <RunsTable runs={runs.data.items || []} onOpen={onOpenRun} />
      </div>
    </div>
  );
}

function FindingsPage({ selectedId, onSelect }: { selectedId: string | null; onSelect: (id: string | null) => void }) {
  const [classification, setClassification] = useState("");
  const [severity, setSeverity] = useState("");
  const qs = new URLSearchParams({ limit: "100" });
  if (classification) qs.set("classification", classification);
  if (severity) qs.set("severity", severity);
  const list = useApi<Any>(`/api/v1/findings?${qs.toString()}`);
  const [detail, setDetail] = useState<Any>(null);
  const [investigation, setInvestigation] = useState<Any>(null);
  const [verifiedBy, setVerifiedBy] = useState("");
  const [verifyClass, setVerifyClass] = useState("confirmed_defect");
  const [rootCause, setRootCause] = useState("");
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (!selectedId) { setDetail(null); return; }
    apiGet<Any>(`/api/v1/findings/${selectedId}`)
      .then((f) => { setDetail(f); setRootCause(f.possible_root_cause || ""); })
      .catch((e) => setError(e));
  }, [selectedId]);

  async function saveRootCause() {
    if (!detail) return;
    try {
      const updated = await apiPatch<Any>(`/api/v1/findings/${detail.id}`, { possible_root_cause: rootCause });
      setDetail(updated);
      void list.reload();
    } catch (e) { setError(e); }
  }

  async function investigate() {
    if (!detail) return;
    try {
      setInvestigation(await apiPost<Any>(`/api/v1/findings/${detail.id}/investigate`));
    } catch (e) { setError(e); }
  }

  async function verify() {
    if (!detail) return;
    try {
      const updated = await apiPost<Any>(`/api/v1/findings/${detail.id}/verify`, { verified_by: verifiedBy, classification: verifyClass });
      setDetail(updated);
      void list.reload();
    } catch (e) { setError(e); }
  }

  if (list.error) return <ErrorBox error={list.error} />;
  if (list.loading || !list.data) return <Loading />;

  return (
    <div>
      <h2>Findings &amp; Issues</h2>
      <p className="subtitle">
        Severities and five-way classification. <strong>Confirmed defect requires a human verifier</strong> — automated
        suggestions can only be suspected/inconclusive.
      </p>
      {error ? <ErrorBox error={error} /> : null}
      <div className="row mb">
        <label className="field">Classification
          <select value={classification} onChange={(e) => setClassification(e.target.value)}>
            <option value="">any</option>
            {["confirmed_defect", "suspected_defect", "environmental_issue", "test_infrastructure_failure", "inconclusive"].map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label className="field">Severity
          <select value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">any</option>
            {["critical", "high", "medium", "low", "info"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
      </div>
      <div className="card">
        {(list.data.items || []).length === 0 ? <Empty>No findings match. Run an audit from the Benchmark Lab.</Empty> : (
          <table>
            <thead><tr><th>Finding</th><th>Severity</th><th>Classification</th><th>Module</th><th>Title</th><th>Security</th></tr></thead>
            <tbody>
              {list.data.items.map((f: Any) => (
                <tr key={f.id} className="clickable" onClick={() => onSelect(f.id)}>
                  <td className="mono">{f.finding_key}</td>
                  <td><span className="badge">{f.severity}</span></td>
                  <td>{f.classification}</td>
                  <td>{f.module}</td>
                  <td>{f.title}</td>
                  <td>{f.is_security ? <span className="badge bad">security</span> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {detail && (
        <div className="card">
          <h3 className="mono">{detail.finding_key} — {detail.title}</h3>
          <p className="muted">
            {detail.severity} · {detail.classification} · verification: {detail.verification_status}
            {detail.verified_by && <> · verified by <strong>{detail.verified_by}</strong></>}
          </p>
          {detail.expected_behavior && <p><strong>Expected:</strong> {detail.expected_behavior}</p>}
          {detail.actual_behavior && <p><strong>Actual:</strong> {detail.actual_behavior}</p>}
          {detail.reproduction_steps && <p><strong>Reproduce:</strong> <span className="mono">{detail.reproduction_steps}</span></p>}
          <label className="field" style={{ display: "flex", marginTop: 10 }}>
            Possible root cause (suggestion only — never auto-confirms)
            <textarea rows={3} value={rootCause} onChange={(e) => setRootCause(e.target.value)} style={{ width: "100%" }} />
          </label>
          <div className="row mt">
            <button className="btn secondary" onClick={() => void saveRootCause()}>Save root-cause note</button>
            <button className="btn secondary" onClick={() => void investigate()}>Run investigation template</button>
          </div>
          {investigation && (
            <div className="mt">
              <strong>Investigation (deterministic Phase 1 template, no LLM)</strong>
              <pre className="evidence">{JSON.stringify(investigation, null, 2)}</pre>
            </div>
          )}
          <div className="row mt">
            <label className="field">Human verifier
              <input type="text" value={verifiedBy} onChange={(e) => setVerifiedBy(e.target.value)} placeholder="your name / id" />
            </label>
            <label className="field">Set classification
              <select value={verifyClass} onChange={(e) => setVerifyClass(e.target.value)}>
                <option value="confirmed_defect">confirmed_defect</option>
                <option value="suspected_defect">suspected_defect</option>
                <option value="inconclusive">inconclusive</option>
                <option value="environmental_issue">environmental_issue</option>
                <option value="test_infrastructure_failure">test_infrastructure_failure</option>
              </select>
            </label>
            <button className="btn" disabled={!verifiedBy} onClick={() => void verify()}>Verify as human</button>
          </div>
          <p className="muted mt">Only this human step can set confirmed_defect. The API enforces it in the service layer, not just here.</p>
        </div>
      )}
    </div>
  );
}

function ReportsPage() {
  const reports = useApi<Any>("/api/v1/reports?limit=50");
  const runs = useApi<Any>("/api/v1/runs?limit=50");
  const [selectedRuns, setSelectedRuns] = useState<string[]>([]);
  const [format, setFormat] = useState("html");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  function toggle(id: string, checked: boolean) {
    setSelectedRuns((prev) => (checked ? [...prev, id] : prev.filter((x) => x !== id)));
  }

  async function generate() {
    setBusy(true);
    setError(null);
    try {
      await apiPost("/api/v1/reports", { run_ids: selectedRuns, format });
      await reports.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (reports.error || runs.error) return <ErrorBox error={reports.error || runs.error} />;
  if (reports.loading || runs.loading || !reports.data) return <Loading />;

  return (
    <div>
      <h2>Reports</h2>
      <p className="subtitle">HTML preview, PDF, JSON and CSV exports — all derived from stored runs. PDF is generated server-side. Every report includes a mandatory Limitations section.</p>
      {error ? <ErrorBox error={error} /> : null}
      <div className="card">
        <h3>Generate from runs</h3>
        {(runs.data.items || []).length === 0 ? <Empty>No runs yet.</Empty> : (
          <table>
            <thead><tr><th></th><th>Run</th><th>Audit</th><th>State</th></tr></thead>
            <tbody>
              {(runs.data.items || []).map((r: Any) => (
                <tr key={r.id} className="check-row">
                  <td><label><input type="checkbox" checked={selectedRuns.includes(r.id)} onChange={(e) => toggle(r.id, e.target.checked)} /></label></td>
                  <td className="mono">{r.run_key}</td><td>{r.audit_key}</td><td><StateBadge state={r.state} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="row mt">
          <label className="field">Format
            <select value={format} onChange={(e) => setFormat(e.target.value)}>
              <option value="html">HTML</option>
              <option value="json">JSON</option>
              <option value="csv">CSV (metrics)</option>
              <option value="pdf">PDF</option>
            </select>
          </label>
          <button className="btn" disabled={!selectedRuns.length || busy} onClick={() => void generate()}>Generate report</button>
          <span className="muted">{selectedRuns.length} run(s) selected</span>
        </div>
      </div>
      <div className="card">
        <h3>Generated reports</h3>
        {(reports.data.items || []).length === 0 ? <Empty>No reports generated yet.</Empty> : (
          <table>
            <thead><tr><th>Report</th><th>Format</th><th>Generated</th><th>Downloads</th></tr></thead>
            <tbody>
              {reports.data.items.map((r: Any) => (
                <tr key={r.id}>
                  <td className="mono">{r.report_key}</td><td>{r.format}</td><td className="muted">{r.generated_at ? new Date(r.generated_at).toLocaleString() : ""}</td>
                  <td>
                    {(["html", "pdf", "json", "csv"] as const).map((f) => (
                      <a key={f} href={`/api/v1/reports/${r.id}/download?format=${f}`} target="_blank" rel="noreferrer" style={{ marginRight: 8 }}>{f}</a>
                    ))}
                    <a href={`/api/v1/reports/${r.id}/preview`} target="_blank" rel="noreferrer">preview</a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function SettingsPage() {
  const settings = useApi<Any>("/api/v1/settings");
  const budget = useApi<Any>("/api/v1/settings/budget");
  const safety = useApi<Any>("/api/v1/settings/safety");
  const caps = useApi<Any>("/api/v1/environment/capabilities");
  const [perRun, setPerRun] = useState("");
  const [perDay, setPerDay] = useState("");
  const [authBy, setAuthBy] = useState("");
  const [tier, setTier] = useState("privileged");
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (budget.data) { setPerRun(budget.data.per_run_usd || ""); setPerDay(budget.data.per_day_usd || ""); }
  }, [budget.data]);

  async function saveBudget() {
    try { await apiPatch("/api/v1/settings/budget", { per_run_usd: perRun, per_day_usd: perDay }); await budget.reload(); }
    catch (e) { setError(e); }
  }

  async function authorize() {
    try { await apiPost("/api/v1/settings/safety/authorize", { authorized_by: authBy, tier }); await safety.reload(); }
    catch (e) { setError(e); }
  }

  if (settings.error || budget.error) return <ErrorBox error={settings.error || budget.error} />;
  if (settings.loading || !settings.data || !budget.data) return <Loading />;

  return (
    <div>
      <h2>Settings</h2>
      <p className="subtitle">Non-secret settings only. No endpoint returns or accepts a credential — adapters read the environment.</p>
      {error ? <ErrorBox error={error} /> : null}
      <div className="card">
        <h3>Runtime</h3>
        <table><tbody>
          <tr><td className="muted">puku-cli binary</td><td className="mono">{settings.data.puku_cli_bin} {settings.data.puku_cli_available ? "✓ found" : "✗ not found"}</td></tr>
          <tr><td className="muted">Data dir</td><td className="mono">{settings.data.data_dir}</td></tr>
          <tr><td className="muted">Repo root</td><td className="mono">{settings.data.repo_root}</td></tr>
          <tr><td className="muted">Bind</td><td className="mono">{settings.data.host}:{settings.data.port}</td></tr>
        </tbody></table>
      </div>
      <div className="card">
        <h3>Budget ceilings (USD)</h3>
        <div className="row">
          <label className="field">Per run<input type="text" value={perRun} onChange={(e) => setPerRun(e.target.value)} style={{ width: 120 }} /></label>
          <label className="field">Per day<input type="text" value={perDay} onChange={(e) => setPerDay(e.target.value)} style={{ width: 120 }} /></label>
          <button className="btn" onClick={() => void saveBudget()}>Save</button>
        </div>
        <p className="muted mt">{budget.data.note}</p>
      </div>
      <div className="card">
        <h3>Safety authorizations</h3>
        {(safety.data?.authorizations || []).length === 0 ? <p className="muted">No authorizations recorded. Privileged runs still require per-run approval when started.</p> : (
          <table><thead><tr><th>By</th><th>Tier</th><th>At</th></tr></thead>
            <tbody>{safety.data.authorizations.map((a: Any, i: number) => <tr key={i}><td>{a.authorized_by}</td><td>{a.tier}</td><td className="muted">{a.at}</td></tr>)}</tbody></table>
        )}
        <div className="row mt">
          <label className="field">Authorized by<input type="text" value={authBy} onChange={(e) => setAuthBy(e.target.value)} placeholder="name / id" /></label>
          <label className="field">Tier
            <select value={tier} onChange={(e) => setTier(e.target.value)}><option value="privileged">privileged</option><option value="destructive">destructive</option></select>
          </label>
          <button className="btn secondary" disabled={!authBy} onClick={() => void authorize()}>Record authorization</button>
        </div>
      </div>
      <div className="card">
        <h3>Capability matrix (this environment)</h3>
        {caps.error ? <ErrorBox error={caps.error} /> : !caps.data ? <Loading /> : (
          <table><thead><tr><th>Capability</th><th>Available</th><th>Source</th><th>Detail / reason</th></tr></thead>
            <tbody>{caps.data.capabilities.map((c: Any) => (
              <tr key={c.key}><td className="mono">{c.key}</td><td>{c.available ? <span className="badge ok">yes</span> : <span className="badge warn">no</span>}</td><td>{c.source}</td><td className="muted">{c.detail || c.reason || ""}</td></tr>
            ))}</tbody></table>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// App shell
// ---------------------------------------------------------------------------

const NAV: [string, string][] = [
  ["overview", "Overview Dashboard"],
  ["products", "Products"],
  ["models", "Models"],
  ["agents", "Agents"],
  ["context", "Context & Memory"],
  ["lab", "Benchmark Lab"],
  ["runtime", "Runtime Monitoring"],
  ["regression", "Regression Testing"],
  ["security", "Security Testing"],
  ["history", "Test History"],
  ["findings", "Findings & Issues"],
  ["reports", "Reports"],
  ["settings", "Settings"],
];

export default function App() {
  const [page, setPage] = useState("overview");
  const [version, setVersion] = useState("");
  const [runId, setRunId] = useState<string | null>(null);

  useEffect(() => {
    apiGet<Any>("/health")
      .then((h) => { if (h?.version) setVersion(String(h.version)); })
      .catch(() => { /* version chip is decorative; sidebar works without it */ });
  }, []);
  const [batchId, setBatchId] = useState<string | null>(null);
  const [findingId, setFindingId] = useState<string | null>(null);

  const go = (p: string) => { setPage(p); setRunId(null); setBatchId(null); };
  const openRun = (id: string) => { setRunId(id); setBatchId(null); setPage("history"); };
  const openBatch = (id: string) => { setBatchId(id); setRunId(null); setPage("history"); };
  const openFinding = (id: string) => { setFindingId(id); setPage("findings"); };

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-top">
            <img className="brand-logo" src="/puku-logo.svg" alt="Puku logo" />
            <div className="brand-name">
              <h1>
                <span>Puku Engineering</span>
                <span className="brand-full-2">Quality Hub</span>
              </h1>
            </div>
          </div>
          <p className="brand-tagline">Measure what matters. Verify what works.</p>
          <div className="brand-meta">
            <span className="brand-chip">PEQH</span>
            {version && <span className="brand-chip brand-chip-version">v{version}</span>}
          </div>
          <div className="brand-line" />
        </div>
        {NAV.map(([key, label]) => (
          <button key={key} className={`nav-item ${page === key && !runId && !batchId ? "active" : ""}`} onClick={() => go(key)}>
            {label}
          </button>
        ))}
        <div className="sidebar-footer">
          <ThemeToggle />
        </div>
      </aside>
      <main className="main">
        {runId ? (
          <RunDetail runId={runId} onOpenBatch={openBatch} onBack={() => setRunId(null)} />
        ) : batchId ? (
          <BatchDetail batchId={batchId} onOpenRun={openRun} onBack={() => setBatchId(null)} />
        ) : page === "overview" ? <OverviewPage onOpenRun={openRun} go={go} />
        : page === "products" ? <ProductsPage />
        : page === "models" ? <ModelsPage />
        : page === "agents" ? <AgentsPage />
        : page === "context" ? <ContextPage />
        : page === "lab" ? <LabPage onOpenRun={openRun} onOpenBatch={openBatch} />
        : page === "runtime" ? <RuntimePage onOpenRun={openRun} />
        : page === "regression" ? <RegressionPage />
        : page === "security" ? <SecurityPage onOpenFinding={openFinding} />
        : page === "history" ? <HistoryPage onOpenRun={openRun} onOpenBatch={openBatch} />
        : page === "findings" ? <FindingsPage selectedId={findingId} onSelect={setFindingId} />
        : page === "reports" ? <ReportsPage />
        : <SettingsPage />}
      </main>
    </div>
  );
}
