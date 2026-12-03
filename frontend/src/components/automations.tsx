import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { Link, useBlocker, useNavigate } from "@tanstack/react-router";
import {
  RiAddLine,
  RiArrowLeftLine,
  RiSaveLine,
  RiFlaskLine,
  RiCheckLine,
  RiCloseLine,
} from "@remixicon/react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { api, errorMessage } from "@/lib/api";
import { notify } from "@/components/toaster";
import { WorkflowBuilder } from "./workflow-builder";
import { AutomationWorkspace } from "./automation-workspace";
import {
  fields,
  fresh,
  condition,
  action,
  timestamp,
  type Workflow,
  type LogEntry,
  type Run,
} from "./workflow-types";
import "./automations.css";

type SavedWorkflow = Workflow & { id: string };

type LogComparison = {
  field?: string;
  operator?: string;
  value?: unknown;
  actual?: unknown;
  matched?: boolean;
};

const stepTitles: Record<string, string> = {
  condition: "Check conditions",
  send_email: "Create an email",
  flag_for_review: "Flag for HR review",
  close_posting: "Close job posting",
  call_webhook: "Call a webhook",
};

function humanize(value: string) {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function statusTone(status: string) {
  if (status === "failed") return "failed";
  if (status.startsWith("would_")) return "preview";
  if (status === "skipped") return "skipped";
  return "ok";
}

function formatValue(value: unknown) {
  if (value === null || value === undefined) return "none";
  if (typeof value === "boolean") return value ? "yes" : "no";
  return String(value);
}

function Log({ entries }: { entries: LogEntry[] }) {
  return (
    <ol className="workflow-log">
      {entries.map((entry, index) => {
        const tone = statusTone(entry.status);
        const depth = entry.step ? entry.step.split(".").length > 1 : false;
        const comparisons = Array.isArray(entry.comparisons)
          ? (entry.comparisons as LogComparison[])
          : [];
        const detail = [
          entry.reason,
          entry.error,
          entry.status_code ? "HTTP " + entry.status_code : "",
        ]
          .filter(Boolean)
          .join(" · ");
        return (
          <li
            key={entry.step ?? "interrupted-" + index}
            className={
              "workflow-log-step is-" + tone + (depth ? " is-nested" : "")
            }
          >
            <span className="workflow-log-dot" aria-hidden="true" />
            <div className="workflow-log-head">
              <strong>
                {stepTitles[entry.type ?? ""] ??
                  humanize(entry.type ?? "Interrupted")}
              </strong>
              {entry.step && (
                <span className="workflow-log-path">Step {entry.step}</span>
              )}
              {entry.type === "condition" && entry.branch && (
                <span className="workflow-chip is-branch">
                  {entry.branch === "else" ? "Else path" : "Then path"}
                </span>
              )}
              <span className={"workflow-chip is-" + tone}>
                {humanize(entry.status)}
              </span>
            </div>
            {detail && <p className="workflow-log-detail">{detail}</p>}
            {comparisons.length > 0 && (
              <ul className="workflow-checks">
                {comparisons.map((c, i) => (
                  <li
                    // biome-ignore lint/suspicious/noArrayIndexKey: comparisons have no stable id.
                    key={i}
                    className={c.matched ? "is-match" : "is-miss"}
                  >
                    {c.matched ? (
                      <RiCheckLine size={14} aria-label="Matched" />
                    ) : (
                      <RiCloseLine size={14} aria-label="Not matched" />
                    )}
                    <span className="workflow-check-rule">
                      {fields[c.field ?? ""] ?? humanize(c.field ?? "Field")}{" "}
                      <em>{c.operator}</em> {formatValue(c.value)}
                    </span>
                    <span className="workflow-check-actual">
                      Actual: <b>{formatValue(c.actual)}</b>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <details className="workflow-raw">
              <summary>Raw data</summary>
              <pre>{JSON.stringify(entry, null, 2)}</pre>
            </details>
          </li>
        );
      })}
    </ol>
  );
}

function SimulationSummary({
  status,
  entries,
}: {
  status: string;
  entries: LogEntry[];
}) {
  const tone = statusTone(status);
  const outcomes = entries
    .filter((e) => e.type && e.type !== "condition")
    .map((e) => stepTitles[e.type ?? ""] ?? humanize(e.type ?? ""));
  return (
    <header className={"workflow-sim-summary is-" + tone}>
      <span className="workflow-sim-icon" aria-hidden="true">
        {tone === "failed" ? (
          <RiCloseLine size={18} />
        ) : (
          <RiCheckLine size={18} />
        )}
      </span>
      <div>
        <h4>Simulation {status.replaceAll("_", " ")}</h4>
        <p>
          {entries.length} {entries.length === 1 ? "step" : "steps"} evaluated
          {outcomes.length
            ? ". Would run: " + outcomes.join(", ").toLowerCase() + "."
            : ". No actions would run."}
        </p>
      </div>
      <span className="workflow-chip is-preview">Nothing was sent</span>
    </header>
  );
}

function exampleWorkflow(jobId: string | null): Workflow {
  return {
    ...fresh(),
    name: "Invite qualified candidates",
    job_posting_id: jobId,
    definition: {
      steps: [
        {
          ...condition(),
          // biome-ignore lint/suspicious/noThenProperty: This array is a workflow branch in the API schema, not a promise method.
          then: [action("send_email")],
          else: [
            {
              ...action("flag_for_review"),
              reason: "Application score is below 70. Please review.",
            },
          ],
        },
        {
          ...condition(),
          if: {
            mode: "all",
            comparisons: [
              {
                field: "qualified_count",
                operator: ">=",
                value: 5,
                threshold: 70,
              },
            ],
          },
          // biome-ignore lint/suspicious/noThenProperty: This array is a workflow branch in the API schema, not a promise method.
          then: [action("close_posting")],
        },
      ],
    },
  };
}

export function WorkflowList() {
  const { jobs, offline } = useContext(AutomationWorkspace);
  const navigate = useNavigate();
  const [workflows, setWorkflows] = useState<SavedWorkflow[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      const result = await api<{ workflows: SavedWorkflow[] }>("/workflows");
      setWorkflows(result.workflows);
      setError("");
      setLoaded(true);
    } catch (e) {
      setError(errorMessage(e));
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = setInterval(load, 4000);
    return () => clearInterval(timer);
  }, [load]);
  return (
    <section className="panel workflow-list">
      <div className="panel-heading">
        <div>
          <h2>
            Workflows <span className="heading-count">{workflows.length}</span>
          </h2>
          <p>
            Choose a workflow to edit its nodes, inspect runs, or simulate an
            application.
          </p>
        </div>
        <div className="workflow-toolbar">
          <Button
            variant="outline"
            disabled={offline}
            onClick={() =>
              void navigate({
                to: "/dashboard/automations/$workflowId",
                params: { workflowId: "new" },
                search: { example: true },
              })
            }
          >
            Start from example
          </Button>
          <Button
            disabled={offline}
            onClick={() =>
              void navigate({
                to: "/dashboard/automations/$workflowId",
                params: { workflowId: "new" },
                search: { example: false },
              })
            }
          >
            <RiAddLine size={16} />
            New workflow
          </Button>
        </div>
      </div>
      {error && (
        <div role="alert" className="workflow-error">
          {error}{" "}
          <Button variant="outline" size="sm" onClick={() => void load()}>
            Reload workflows
          </Button>
        </div>
      )}
      {!workflows.length ? (
        <div className="empty">
          <h3>
            {loaded ? "Build your first automation" : "Loading workflows…"}
          </h3>
          <p>
            Start with an empty workflow or use the example to invite qualified
            candidates and flag lower scores for review.
          </p>
        </div>
      ) : (
        <div className="table-scroll">
          <table className="applicant-table">
            <thead>
              <tr>
                <th>Workflow</th>
                <th>Job posting</th>
                <th>Trigger</th>
                <th>Last run</th>
                <th>Runs</th>
                <th>Enabled</th>
              </tr>
            </thead>
            <tbody>
              {workflows.map((wf) => (
                <tr key={wf.id}>
                  <td>
                    <Link
                      className="workflow-name"
                      to="/dashboard/automations/$workflowId"
                      params={{ workflowId: wf.id }}
                      search={{ example: false }}
                    >
                      {wf.name}
                    </Link>
                  </td>
                  <td>
                    {jobs.find((j) => j.id === wf.job_posting_id)?.title ??
                      "All postings"}
                  </td>
                  <td>
                    {wf.trigger === "review_completed"
                      ? "Review completed"
                      : "Application received"}
                  </td>
                  <td>
                    {wf.last_run ? timestamp(wf.last_run) : "No runs yet"}
                  </td>
                  <td>{wf.run_count ?? 0}</td>
                  <td>
                    <Switch
                      aria-label={"Enable " + wf.name}
                      checked={wf.enabled}
                      disabled={busy || offline}
                      onCheckedChange={(enabled) => {
                        setBusy(true);
                        void api("/workflows/" + wf.id, "PUT", {
                          name: wf.name,
                          enabled,
                          job_posting_id: wf.job_posting_id,
                          trigger: wf.trigger,
                          definition: wf.definition,
                        })
                          .then(load)
                          .catch((e) => notify.error(errorMessage(e)))
                          .finally(() => setBusy(false));
                      }}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function WorkflowEditor({
  workflowId,
  example = false,
}: {
  workflowId: string;
  example?: boolean;
}) {
  const { jobs, applicants, offline } = useContext(AutomationWorkspace);
  const navigate = useNavigate();
  const isNew = workflowId === "new";
  const [editor, setEditor] = useState<Workflow | null>(
    isNew && !example ? fresh : null,
  );
  const [dirty, setDirty] = useState(false);
  const dirtyRef = useRef(false);
  const initialized = useRef(false);
  const [tab, setTab] = useState("editor");
  const [runs, setRuns] = useState<Run[]>([]);
  const [error, setError] = useState("");
  const [runsError, setRunsError] = useState("");
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState(false);
  const [testId, setTestId] = useState("");
  const [preview, setPreview] = useState<{
    status: string;
    log: LogEntry[];
  } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  useBlocker({
    shouldBlockFn: () =>
      dirtyRef.current &&
      !window.confirm("Discard your unsaved workflow changes?"),
    enableBeforeUnload: () => dirtyRef.current,
  });
  const defaultJobId = jobs[0]?.id;
  useEffect(() => {
    if (isNew) {
      if (example && defaultJobId && !initialized.current) {
        setEditor(exampleWorkflow(defaultJobId));
        setDirty(true);
        dirtyRef.current = true;
        initialized.current = true;
      }
      return;
    }
  }, [isNew, example, defaultJobId]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: The retry counter intentionally requests a fresh copy after a load failure.
  useEffect(() => {
    if (isNew) return;
    let active = true;
    void api<Workflow>("/workflows/" + workflowId)
      .then((wf) => {
        if (active) {
          setEditor(wf);
          setError("");
        }
      })
      .catch((e) => {
        if (active) setError(errorMessage(e));
      });
    return () => {
      active = false;
    };
  }, [workflowId, isNew, retry]);
  // Refresh run history independently; it never replaces the in-progress editor.
  const loadRuns = useCallback(async () => {
    if (isNew) return;
    try {
      const result = await api<{ runs: Run[] }>(
        "/workflows/" + workflowId + "/runs",
      );
      setRuns(result.runs);
      setRunsError("");
    } catch (e) {
      setRunsError(errorMessage(e));
    }
  }, [workflowId, isNew]);
  useEffect(() => {
    void loadRuns();
    const timer = setInterval(loadRuns, 4000);
    return () => clearInterval(timer);
  }, [loadRuns]);
  const change = (next: Workflow) => {
    setEditor(next);
    setDirty(true);
    dirtyRef.current = true;
    setPreview(null);
  };
  const save = async () => {
    if (!editor) return;
    setBusy(true);
    try {
      const saved = await api<SavedWorkflow>(
        editor.id ? "/workflows/" + editor.id : "/workflows",
        editor.id ? "PUT" : "POST",
        {
          name: editor.name,
          enabled: editor.enabled,
          job_posting_id: editor.job_posting_id,
          trigger: editor.trigger,
          definition: editor.definition,
        },
      );
      setEditor(saved);
      setDirty(false);
      dirtyRef.current = false;
      setPreview(null);
      notify.success("Workflow saved.");
      if (isNew)
        await navigate({
          to: "/dashboard/automations/$workflowId",
          params: { workflowId: saved.id },
          search: { example: false },
          replace: true,
        });
    } catch (e) {
      notify.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const simulate = async () => {
    if (!editor?.id) return;
    setBusy(true);
    setPreview(null);
    try {
      setPreview(
        await api("/workflows/" + editor.id + "/dry-run", "POST", {
          application_id: testId,
        }),
      );
    } catch (e) {
      notify.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="automations workflow-editor-page">
      <div className="workflow-page-toolbar">
        <Link className="workflow-back" to="/dashboard/automations">
          <RiArrowLeftLine size={16} />
          Back to workflows
        </Link>
        {editor && (
          <label className="workflow-title-field">
            <span className="sr-only">Workflow name</span>
            <input
              form="workflow-editor-form"
              required
              maxLength={120}
              value={editor.name}
              placeholder="Untitled workflow"
              disabled={busy || offline || tab !== "editor"}
              onChange={(e) => change({ ...editor, name: e.target.value })}
            />
          </label>
        )}
        <div className="workflow-toolbar">
          <span className="muted">
            {dirty
              ? "Unsaved changes"
              : editor?.id
                ? "All changes saved"
                : "Not saved yet"}
          </span>
          {editor && (
            <label className="workflow-enabled" htmlFor="workflow-enabled">
              <Switch
                id="workflow-enabled"
                checked={editor.enabled}
                disabled={busy || offline}
                onCheckedChange={(enabled) => change({ ...editor, enabled })}
              />
              Enabled
            </label>
          )}
          <Button
            type="submit"
            form="workflow-editor-form"
            disabled={
              busy ||
              offline ||
              !editor?.name.trim() ||
              !editor.definition.steps.length ||
              tab !== "editor"
            }
          >
            <RiSaveLine size={16} />
            {busy ? "Working…" : "Save workflow"}
          </Button>
        </div>
      </div>
      {error && (
        <div role="alert" className="workflow-error">
          {error}{" "}
          <Button
            size="sm"
            variant="outline"
            onClick={() => setRetry((v) => v + 1)}
          >
            Reload workflow
          </Button>
        </div>
      )}
      {!editor ? (
        <div className="panel empty">
          {error ? "This workflow could not be loaded." : "Loading workflow…"}
        </div>
      ) : (
        <section className="panel workflow-editor">
          <Tabs
            value={tab}
            onValueChange={(value) => setTab(String(value))}
            className="workflow-page-tabs"
          >
            <TabsList>
              <TabsTrigger value="editor">Editor</TabsTrigger>
              <TabsTrigger value="runs">
                Runs <span className="heading-count">{runs.length}</span>
              </TabsTrigger>
              <TabsTrigger value="simulate">
                <RiFlaskLine size={15} />
                Simulate
              </TabsTrigger>
            </TabsList>
            <TabsContent value="editor">
              <form
                id="workflow-editor-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  void save();
                }}
              >
                <fieldset disabled={busy || offline}>
                  <WorkflowBuilder
                    workflow={editor}
                    jobs={jobs}
                    onChange={change}
                    disabled={busy || offline}
                  />
                  {editor.id && (
                    <div className="workflow-delete">
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() => setConfirmDelete(true)}
                      >
                        Delete workflow
                      </Button>
                      {confirmDelete && (
                        <>
                          <p>
                            Delete this workflow? Previous runs stay in the
                            audit log.
                          </p>
                          <Button
                            type="button"
                            variant="destructive"
                            onClick={() => {
                              setBusy(true);
                              void api("/workflows/" + editor.id, "DELETE")
                                .then(async () => {
                                  dirtyRef.current = false;
                                  setDirty(false);
                                  await navigate({
                                    to: "/dashboard/automations",
                                  });
                                })
                                .catch((e) => notify.error(errorMessage(e)))
                                .finally(() => setBusy(false));
                            }}
                          >
                            Delete workflow permanently
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            onClick={() => setConfirmDelete(false)}
                          >
                            Cancel
                          </Button>
                        </>
                      )}
                    </div>
                  )}
                </fieldset>
              </form>
            </TabsContent>
            <TabsContent value="runs">
              <div className="workflow-section-heading">
                <h3>Run history</h3>
                <p>
                  Each run records its branches and actions. Failed actions are
                  not retried automatically.
                </p>
              </div>
              {runsError && (
                <div className="workflow-error" role="alert">
                  {runsError}{" "}
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void loadRuns()}
                  >
                    Reload runs
                  </Button>
                </div>
              )}
              {!runs.length ? (
                <div className="empty">
                  {isNew
                    ? "Save this workflow to start recording future runs."
                    : "No runs yet. This workflow will run on future matching events."}
                </div>
              ) : (
                <div className="workflow-runs">
                  {runs.map((run) => (
                    <details key={run.id}>
                      <summary>
                        <strong>{run.applicant_name}</strong>
                        <span
                          className={
                            run.status === "failed" ? "workflow-warning" : ""
                          }
                        >
                          {run.status}
                        </span>
                        <time>{timestamp(run.started_at)}</time>
                      </summary>
                      <Log entries={run.log} />
                    </details>
                  ))}
                </div>
              )}
            </TabsContent>
            <TabsContent value="simulate">
              <div className="workflow-test">
                <div>
                  <h3>Simulate this workflow</h3>
                  <p>
                    Evaluate the saved workflow against an existing application.
                    No email is sent, no application is flagged, no posting is
                    closed, and no webhook is called.
                  </p>
                </div>
                {(dirty || isNew) && (
                  <p className="workflow-warning">
                    Save your workflow in the Editor tab before simulating it.
                  </p>
                )}
                <div className="workflow-toolbar">
                  <label>
                    Application
                    <select
                      aria-label="Application"
                      value={testId}
                      onChange={(e) => {
                        setTestId(e.target.value);
                        setPreview(null);
                      }}
                    >
                      <option value="">Choose an application…</option>
                      {applicants
                        .filter(
                          (a) =>
                            !editor.job_posting_id ||
                            a.job_title ===
                              jobs.find((j) => j.id === editor.job_posting_id)
                                ?.title,
                        )
                        .map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.first_name} {a.last_name} · {a.job_title}
                          </option>
                        ))}
                    </select>
                  </label>
                  <Button
                    variant="outline"
                    disabled={isNew || dirty || !testId || busy || offline}
                    onClick={() => void simulate()}
                  >
                    <RiFlaskLine size={16} />
                    {busy ? "Simulating…" : "Run simulation"}
                  </Button>
                </div>
                {preview && (
                  <section
                    aria-live="polite"
                    className="workflow-simulation-result"
                  >
                    <SimulationSummary
                      status={preview.status}
                      entries={preview.log}
                    />
                    <Log entries={preview.log} />
                  </section>
                )}
              </div>
            </TabsContent>
          </Tabs>
        </section>
      )}
    </div>
  );
}

export function WorkflowDraft({
  message,
  disabled,
  onApprove,
}: {
  message: { id: string; body: string; status: string };
  disabled: boolean;
  onApprove: (body: string) => void;
}) {
  const [body, setBody] = useState(message.body);
  return (
    <div className="workflow-draft">
      <label>
        Workflow email for approval
        <textarea
          aria-label="Workflow email body"
          rows={4}
          maxLength={5000}
          value={body}
          onChange={(e) => setBody(e.target.value)}
        />
      </label>
      <Button
        size="sm"
        disabled={disabled || !body.trim()}
        onClick={() => onApprove(body)}
      >
        Approve and send this email
      </Button>
    </div>
  );
}
