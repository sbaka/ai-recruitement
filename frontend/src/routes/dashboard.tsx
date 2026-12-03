import {
  CandidateAssessment,
  MatchEvidence,
} from "@/components/candidate-assessment";
import { AutomationWorkspace } from "@/components/automation-workspace";
import { WorkflowDraft } from "@/components/automations";
import { GeneratedMarkdown } from "@/components/generated-markdown";
import { createFileRoute, Outlet, useLocation, useNavigate } from "@tanstack/react-router";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  RiDashboardLine,
  RiBriefcaseLine,
  RiGroupLine,
  RiSettings4Line,
  RiFlaskLine,
  RiArrowRightUpLine,
  RiArrowRightLine,
  RiSearchLine,
  RiCheckLine,
  RiSparklingLine,
  RiFileTextLine,
  RiMailLine,
  RiShieldCheckLine,
  RiCloseLine,
  RiBuildingLine,
  RiLinkedinBoxFill,
  RiPhoneLine,
  RiGlobalLine,
  RiFlagLine,
  RiRefreshLine,
} from "@remixicon/react";
import { api, errorMessage } from "@/lib/api";
import { Toaster, notify } from "@/components/toaster";
import { QueuedReply } from "@/components/queued-reply";
import type { ApplicationScoring } from "@/lib/scoring";
import type { CvInsightsData } from "@/components/candidate-cv-insights";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";

export const Route = createFileRoute("/dashboard")({
  component: () => (
    <Toaster>
      <Dashboard />
    </Toaster>
  ),
});
type Row = {
  hr_flag_reason?: string | null;
  scoring?: ApplicationScoring;
  id: string;
  status: string;
  created_at: number;
  ai_category: string | null;
  match_score: number | null;
  last_error: string | null;
  first_name: string;
  last_name: string;
  email: string;
  job_title: string;
  message_review_status: string;
};
type Message = {
  id: string;
  direction: string;
  type: string;
  subject: string;
  body: string;
  status: string;
  generated_by_ai: boolean;
  created_at: number;
  sent_at: number | null;
};
type AIError = {
  code: string;
  title: string;
  message: string;
  retrying: boolean;
  attempts: number;
  retry_at: number | null;
};
type Detail = Row & {
  cv_insights?: CvInsightsData | null;
  ai_error: AIError | null;
  reply_ai_error: AIError | null;
  insights_status: string;
  insights_ai_error: AIError | null;
  review_status: string;
  reply_status: string;
  message_review: {
    status: string;
    score?: number | null;
    flagged: boolean;
    reason: string | null;
    explanation: string | null;
  };
  cv_name: string;
  message: string;
  portfolio: string | null;
  phone: string;
  opted_out: boolean;
  ai_summary: string | null;
  match_evidence: string | null;
  ai_attempts: number;
  messages: Message[];
};
type Settings = {
  ai_enabled: boolean;
  automation_paused: boolean;
  show_demo_data: boolean;
  ai_mode: string;
};
type Job = {
  id: string;
  title: string;
  description: string;
  requirements: string;
  tags: string;
  status: string;
};
type Knowledge = { about: string; values: string; hiring_process: string };
type Workspace = { jobs: Job[]; knowledge: Knowledge };
type Preview = {
  summary: string;
  match_score: number;
  match_evidence: string;
  reply: string;
};
type Page =
  | "Overview"
  | "Job postings"
  | "Applicants"
  | "Automations"
  | "Simulation"
  | "Company settings";
const statuses: Record<string, string> = {
  saved: "Awaiting review",
  reviewed: "Reviewed",
  drafted: "Reply ready",
  approved: "Reply held",
  sent: "Reply sent",
  open: "Open",
  closed: "Closed",
  failed: "Needs attention",
};
const date = (v: number) =>
  new Date(v * 1000).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
  });
const initials = (r: Row) => (r.first_name[0] ?? "") + (r.last_name[0] ?? "");
function Status({ status }: { status: string }) {
  return (
    <span className={"status status-" + status}>
      <i />
      {statuses[status] ?? status}
    </span>
  );
}

function isLinkedIn(url: string) {
  try {
    const host = new URL(url).hostname.toLowerCase();
    return host === "linkedin.com" || host.endsWith(".linkedin.com");
  } catch {
    return false;
  }
}

function Dashboard() {
  const routerNavigate = useNavigate();
  const pathname = useLocation({select: location => location.pathname});
  const workflowFocused = /^\/dashboard\/automations\/[^/]+/.test(pathname);
  useEffect(() => {
    if (pathname.startsWith("/dashboard/automations")) setPage("Automations");
    else setPage(current => current === "Automations" ? "Overview" : current);
  }, [pathname]);
  const [page, setPage] = useState<Page>(() => window.location.pathname.startsWith("/dashboard/automations") ? "Automations" : "Overview");
  const [rows, setRows] = useState<Row[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [knowledge, setKnowledge] = useState<Knowledge | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [draft, setDraft] = useState({ id: "", text: "" });
  const [offline, setOffline] = useState(false);
  const [loading, setLoading] = useState(true);
  const [connectionError, setConnectionError] = useState("");
  const [detailError, setDetailError] = useState("");
  const [detailRetry, setDetailRetry] = useState(0);
  const selectedRef = useRef(selected);
  selectedRef.current = selected;
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [jobFilter, setJobFilter] = useState("all");
  const [sample, setSample] = useState({
    first_name: "Alex",
    role_id: "frontend-engineer",
    cv_text:
      "Frontend engineer with 5 years of experience building React and TypeScript applications. Experienced in responsive CSS, accessibility, testing and REST APIs.",
  });
  const [preview, setPreview] = useState<Preview | null>(null);
  const [cvOpen, setCVOpen] = useState(false);
  const [cvRetry, setCVRetry] = useState(0);
  const [cvDocument, setCVDocument] = useState<{
    url: string;
    error: string;
    loading: boolean;
  }>({ url: "", error: "", loading: false });
  useEffect(() => setCVOpen(false), [selected]);
  useEffect(() => {
    if (!cvOpen || !selected) {
      setCVDocument({ url: "", error: "", loading: false });
      return;
    }
    let active = true;
    let objectUrl = "";
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 20000);
    setCVDocument({ url: "", error: "", loading: true });
    void (async () => {
      try {
        const response = await fetch(
          "/api/applications/" + selected + "/resume",
          { signal: controller.signal },
        );
        if (!response.ok)
          throw new Error(
            response.status === 404
              ? "This application document is no longer available."
              : response.status === 401 || response.status === 403
                ? "You do not have access to this document."
                : "The document could not be loaded. Please try again.",
          );
        const blob = await response.blob();
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setCVDocument({ url: objectUrl, error: "", loading: false });
      } catch (error) {
        if (active)
          setCVDocument({
            url: "",
            error: controller.signal.aborted
              ? "Loading the CV timed out. Please try again."
              : errorMessage(error),
            loading: false,
          });
      } finally {
        clearTimeout(timer);
      }
    })();
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [cvOpen, selected, cvRetry]);
  const refresh = useCallback(async () => {
    try {
      const [list, config, ws] = await Promise.all([
        api<{ applications: Row[] }>("/applications"),
        api<Settings>("/settings"),
        api<Workspace>("/workspace"),
      ]);
      setRows(list.applications);
      setSettings(config);
      setWorkspace(ws);
      setKnowledge((k) => k ?? ws.knowledge);
      setOffline(false);
    } catch (error) {
      setConnectionError(errorMessage(error));
      setOffline(true);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void refresh();
    const id = setInterval(refresh, 4000);
    return () => clearInterval(id);
  }, [refresh]);
  useEffect(() => {
    if (!selected) {
      setDetail(null);
      return;
    }
    let active = true;
    const load = async () => {
      try {
        const d = await api<Detail>("/applications/" + selected);
        if (active) {
          setDetail(d);
          setDetailError("");
        }
      } catch (error) {
        if (active) setDetailError(errorMessage(error));
      }
    };
    setDetail(null);
    setDetailError("");
    void load();
    const timer = setInterval(load, 4000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [selected, detailRetry]);
  const reply = detail?.messages
    .filter(
      (m) =>
        m.type === "reply" && ["draft", "held", "failed"].includes(m.status),
    )
    .at(-1);
  useEffect(() => {
    if (reply)
      setDraft((d) =>
        d.id === reply.id ? d : { id: reply.id, text: reply.body },
      );
  }, [reply]);
  // Errors raise persistent toasts. They fire when the failure begins, not on
  // every 4s poll, so a dismissed toast stays dismissed until something changes.
  useEffect(() => {
    if (!offline) {
      notify.dismiss("connection");
      return;
    }
    notify.error(connectionError + " Displayed records may be out of date.", {
      id: "connection",
      title: "Backend unreachable",
      action: { label: "Retry", onClick: () => void refresh() },
    });
  }, [offline, connectionError, refresh]);
  useEffect(() => {
    if (!detailError) {
      notify.dismiss("detail");
      return;
    }
    notify.error(
      detailError + (detail ? " Previously loaded information is shown." : ""),
      {
        id: "detail",
        title: "Could not load applicant",
        action: {
          label: "Reload",
          onClick: () => setDetailRetry((v) => v + 1),
        },
      },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the failure itself should raise it
  }, [detailError]);
  // A failure that lands while someone is watching deserves a toast. Opening an applicant that
  // already failed shows it inline instead. Each job reports separately, so a CV-insights
  // problem never reads as a review problem.
  const aiErrorSeen = useRef<{ id: string; sigs: Record<string, string> }>({
    id: "",
    sigs: {},
  });
  useEffect(() => {
    if (!detail) return;
    const failures: [string, AIError | null, string][] = [
      ["review", detail.ai_error, ""],
      ["reply", detail.reply_ai_error, ""],
      ["insights", detail.insights_ai_error, "CV insights: "],
    ];
    const sigs: Record<string, string> = {};
    for (const [kind, failure] of failures)
      sigs[kind] = failure
        ? [failure.code, failure.attempts, failure.retrying].join(":")
        : "";
    const seen = aiErrorSeen.current;
    aiErrorSeen.current = { id: detail.id, sigs };
    if (seen.id !== detail.id) return;
    for (const [kind, failure, prefix] of failures)
      if (failure && seen.sigs[kind] !== sigs[kind])
        notify.error(failure.message, { title: prefix + failure.title });
  }, [detail]);
  async function perform(task: () => Promise<unknown>, success: string) {
    const applicantId = selected;
    setBusy(true);
    try {
      await task();
      notify.success(success);
    } catch (error) {
      notify.error(errorMessage(error));
    } finally {
      await refresh();
      if (applicantId && selectedRef.current === applicantId) {
        try {
          const latest = await api<Detail>("/applications/" + applicantId);
          if (selectedRef.current === applicantId) {
            setDetail(latest);
            setDetailError("");
          }
        } catch (error) {
          if (selectedRef.current === applicantId)
            setDetailError(
              "Could not refresh the application. " + errorMessage(error),
            );
        }
      }
      setBusy(false);
    }
  }
  async function toggleDemoData() {
    if (!settings) return;
    const show = !settings.show_demo_data;
    setSelected(null);
    await perform(
      async () =>
        setSettings(
          await api<Settings>("/settings", "PUT", { show_demo_data: show }),
        ),
      show
        ? "Simulated applicants are visible."
        : "Simulated applicants are hidden. Real applications remain visible.",
    );
  }
  async function navigate(p: Page) {
    await routerNavigate({to: p === "Automations" ? "/dashboard/automations" : "/dashboard"});
    if (p !== "Automations" && window.location.pathname.startsWith("/dashboard/automations")) return;
    setPage(p);
    setSelected(null);
    setSearch("");
    setFilter("all");
    setJobFilter("all");
  }
  function openJob(job: Job) {
    navigate("Applicants");
    setJobFilter(job.title);
  }
  const review = rows.filter((r) => r.status === "drafted").length;
  const waiting = rows.filter((r) => r.status === "saved").length;
  const filtered = rows.filter(
    (r) =>
      (jobFilter === "all" || r.job_title === jobFilter) &&
      (filter === "all" ||
        (filter === "hr_flag"
          ? !!r.hr_flag_reason
          : filter === "message_review"
            ? r.message_review_status === "needs_review"
            : r.status === filter)) &&
      (r.first_name + " " + r.last_name + " " + r.email + " " + r.job_title)
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  const jobs = workspace?.jobs ?? [];
  const nav = [
    { name: "Overview" as Page, icon: RiDashboardLine },
    { name: "Job postings" as Page, icon: RiBriefcaseLine },
    { name: "Applicants" as Page, icon: RiGroupLine },
    { name: "Automations" as Page, icon: RiSettings4Line },
    { name: "Simulation" as Page, icon: RiFlaskLine },
  ];
  const applicantTable = (list: Row[]) => (
    <div className="table-scroll">
      <table className="applicant-table">
        <thead>
          <tr>
            <th>Applicant</th>
            <th>Job posting</th>
            <th>Status</th>
            <th>Application score</th>
            <th>Applied</th>
            <th aria-label="View applicant" />
          </tr>
        </thead>
        <tbody>
          {list.map((r, i) => (
            <tr key={r.id}>
              <td>
                <button className="person" onClick={() => setSelected(r.id)}>
                  <span className={"avatar avatar-" + (i % 4)}>
                    {initials(r)}
                  </span>
                  <span>
                    <strong>
                      {r.first_name} {r.last_name}
                    </strong>
                    <small>{r.email}</small>
                    {r.hr_flag_reason && (
                      <span
                        className="applicant-message-flag"
                        title={r.hr_flag_reason}
                      >
                        <RiFlagLine size={11} />
                        HR review: {r.hr_flag_reason}
                      </span>
                    )}
                    {r.message_review_status === "needs_review" && (
                      <span className="applicant-message-flag">
                        <RiFlagLine size={11} />
                        Message needs review
                      </span>
                    )}
                  </span>
                </button>
              </td>
              <td>{r.job_title}</td>
              <td>
                <Status status={r.status} />
              </td>
              <td>
                <span
                  className={
                    "match " +
                    ((r.scoring?.score ?? 0) >= 75 &&
                    !r.scoring?.message_flagged
                      ? "high"
                      : "")
                  }
                >
                  {r.scoring?.score == null
                    ? "Pending"
                    : r.scoring.score + "/100"}
                </span>
              </td>
              <td className="muted">{date(r.created_at)}</td>
              <td>
                <button
                  className="icon-button"
                  aria-label={"Review " + r.first_name}
                  onClick={() => setSelected(r.id)}
                >
                  <RiArrowRightLine size={17} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!list.length && (
        <div className="empty">
          <RiGroupLine size={30} />
          <h3>{loading ? "Loading applicants…" : "No applicants found"}</h3>
          <p>
            {search || filter !== "all"
              ? "Try another search or clear your filters."
              : "Applications from your careers site will appear here."}
          </p>
        </div>
      )}
    </div>
  );

  return (
    <div
      className={"recruit-app" + (workflowFocused ? " workflow-focused" : "")}
    >
      <aside className="sidebar">
        <a className="brand" href="/dashboard">
          <span className="brand-symbol">
            <RiSparklingLine size={24} />
          </span>
          northstar<span className="brand-period">.</span>
        </a>
        <div className="workspace-label">
          <span className="company-icon">
            <RiBuildingLine size={19} />
          </span>
          <span>
            <strong>OnePeak workspace</strong>
            <small>Recruitment platform</small>
          </span>
        </div>
        <span className="nav-label">WORKSPACE</span>
        <nav aria-label="Main navigation">
          {nav.map(({ name, icon: Icon }) => (
            <button
              key={name}
              className={page === name ? "nav-item active" : "nav-item"}
              onClick={() => navigate(name)}
              title={name}
              aria-current={page === name ? "page" : undefined}
            >
              <Icon size={19} />
              {name}
              {name === "Applicants" && (
                <span className="nav-count">{rows.length}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-note">
            <RiShieldCheckLine size={20} />
            <strong>You're in control</strong>
            <p>
              AI drafts the replies.
              <br />
              Your team makes the decisions.
            </p>
          </div>
          <button
            className={
              page === "Company settings" ? "nav-item active" : "nav-item"
            }
            onClick={() => navigate("Company settings")}
          >
            <RiSettings4Line size={19} />
            Company settings
          </button>
          <div className="workspace-user">
            <span className="user-avatar">HR</span>
            <span>
              <strong>Hiring team</strong>
              <small>Workspace administrator</small>
            </span>
          </div>
        </div>
      </aside>
      <div className="app-main">
        <header className="topbar">
          <div className="breadcrumb">
            Workspace<span>/</span>
            <strong>{page}</strong>
          </div>
          <div className="topbar-right">
            <button
              className="btn secondary demo-toggle"
              aria-pressed={settings?.show_demo_data ?? false}
              disabled={!settings || busy || offline}
              onClick={() => void toggleDemoData()}
            >
              <RiFlaskLine size={16} />
              {settings?.show_demo_data
                ? "Turn off simulated data"
                : "Show simulated data"}
            </button>
            <span className={"connection " + (offline ? "disconnected" : "")}>
              <i />
              {loading
                ? "Connecting"
                : offline
                  ? "Disconnected"
                  : "Backend connected"}
            </span>
            <span className="user-avatar small">HR</span>
          </div>
        </header>
        <main
          className={
            workflowFocused
              ? "dashboard-main workflow-focus-main"
              : page === "Overview"
                ? "dashboard-main overview-main"
                : "dashboard-main"
          }
        >
          <div className="page-heading">
            <div>
              <h1>
                {page === "Overview"
                  ? "Your hiring, at a glance"
                  : page === "Company settings"
                    ? "Company settings"
                    : page}
              </h1>
              <p>
                {page === "Overview"
                  ? "A clear view of your pipeline. A thoughtful experience for every applicant."
                  : page === "Job postings"
                    ? "Manage your open roles and the people behind each application."
                    : page === "Applicants"
                      ? "Review applications, explore experience, and keep the conversation moving."
                      : page === "Automations"
                        ? "Set up conditions and actions, then see why each one ran."
                        : page === "Simulation"
                          ? "Walk through the application flow in a safe testing space."
                          : "Give your recruiting assistant the context it needs."}
              </p>
            </div>
            {page === "Overview" || page === "Job postings" ? (
              <a
                className="btn secondary"
                href="http://localhost:8080"
                target="_blank"
                rel="noreferrer"
              >
                View careers site
                <RiArrowRightUpLine size={17} />
              </a>
            ) : null}
          </div>
          {page === "Overview" && (
            <>
              <div className="overview-strip">
                <button
                  type="button"
                  className="overview-stat"
                  onClick={() => {
                    navigate("Job postings");
                  }}
                >
                  <span className="stat-icon lavender">
                    <RiBriefcaseLine />
                  </span>
                  <span>
                    <small>Open job postings</small>
                    <strong>
                      {jobs.filter((j) => j.status === "open").length}
                      <em>Across your team</em>
                    </strong>
                  </span>
                </button>
                <button
                  type="button"
                  className="overview-stat"
                  onClick={() => {
                    navigate("Applicants");
                  }}
                >
                  <span className="stat-icon blue">
                    <RiGroupLine />
                  </span>
                  <span>
                    <small>Total applicants</small>
                    <strong>
                      {rows.length}
                      <em>All job postings</em>
                    </strong>
                  </span>
                </button>
                <button
                  type="button"
                  className="overview-stat"
                  onClick={() => {
                    navigate("Applicants");
                    setFilter("drafted");
                  }}
                >
                  <span className="stat-icon amber">
                    <RiFileTextLine />
                  </span>
                  <span>
                    <small>Ready for review</small>
                    <strong>
                      {review}
                      <em>Waiting for your approval</em>
                    </strong>
                  </span>
                </button>
                <button
                  type="button"
                  className="overview-stat"
                  onClick={() => {
                    navigate("Applicants");
                    setFilter("sent");
                  }}
                >
                  <span className="stat-icon green">
                    <RiMailLine />
                  </span>
                  <span>
                    <small>Replies sent</small>
                    <strong>
                      {rows.filter((r) => r.status === "sent").length}
                      <em>Personal, human-approved</em>
                    </strong>
                  </span>
                </button>
              </div>
              <div className="section-heading">
                <div>
                  <h2>
                    Open job postings{" "}
                    <span className="heading-count">
                      {jobs.filter((j) => j.status === "open").length}
                    </span>
                  </h2>
                  <p>Find the next addition to your team.</p>
                </div>
                <button
                  className="text-button"
                  onClick={() => navigate("Job postings")}
                >
                  View all postings
                  <RiArrowRightLine size={16} />
                </button>
              </div>
              <div className="job-grid">
                {jobs
                  .filter((j) => j.status === "open")
                  .map((job, i) => (
                    <button
                      key={job.id}
                      className="job-card"
                      onClick={() => openJob(job)}
                    >
                      <div className="job-card-top">
                        <span className={"job-icon tone-" + (i % 3)}>
                          <RiBriefcaseLine size={20} />
                        </span>
                        <span className="status status-sent">
                          <i />
                          Open
                        </span>
                      </div>
                      <h3>{job.title}</h3>
                      <p>
                        {job.tags
                          .split(",")
                          .map((t) => t.charAt(0).toUpperCase() + t.slice(1))
                          .join(" · ")}
                      </p>
                      <div className="job-card-bottom">
                        <span>
                          <RiGroupLine size={16} />
                          <strong>
                            {
                              rows.filter((r) => r.job_title === job.title)
                                .length
                            }
                          </strong>{" "}
                          {rows.filter((r) => r.job_title === job.title)
                            .length === 1
                            ? "applicant"
                            : "applicants"}
                        </span>
                        <span className="job-review-link">
                          View applicants <RiArrowRightLine size={16} />
                        </span>
                      </div>
                    </button>
                  ))}
              </div>
              <section className="panel recent">
                <div className="panel-heading">
                  <div>
                    <h2>Recent applications</h2>
                    <p>Your latest applicants, all in one place.</p>
                  </div>
                  <button
                    className="text-button"
                    onClick={() => navigate("Applicants")}
                  >
                    View all applicants
                    <RiArrowRightLine size={16} />
                  </button>
                </div>
                {applicantTable(rows.slice(0, 5))}
              </section>
              <div className="assistant-banner">
                <span className="assistant-symbol">
                  <RiSparklingLine size={22} />
                </span>
                <div>
                  <h3>A little assistance. A human touch.</h3>
                  <p>
                    Company knowledge shapes every AI draft. Keep it up to date
                    as your team grows.
                  </p>
                </div>
                <button
                  className="text-button"
                  onClick={() => navigate("Company settings")}
                >
                  Edit company knowledge
                  <RiArrowRightLine size={17} />
                </button>
              </div>
            </>
          )}
          {page === "Automations" && (
            <AutomationWorkspace.Provider
              value={{ jobs, applicants: rows, offline }}
            >
              <Outlet />
            </AutomationWorkspace.Provider>
          )}
          {page === "Job postings" && (
            <section className="panel">
              <div className="panel-heading">
                <h2>
                  All job postings{" "}
                  <span className="heading-count">{jobs.length}</span>
                </h2>
                <span className="muted">Synced with your careers form</span>
              </div>
              {jobs.map((job, i) => (
                <article className="job-list-item" key={job.id}>
                  <span className={"job-icon tone-" + (i % 3)}>
                    <RiBriefcaseLine size={22} />
                  </span>
                  <div>
                    <h3>{job.title}</h3>
                    <p>{job.description}</p>
                    <span className="muted">{job.requirements}</span>
                  </div>
                  <div className="job-list-action">
                    <Status status={job.status} />
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busy || offline}
                      onClick={() =>
                        void perform(
                          () =>
                            api(
                              "/workspace/jobs/" + job.id + "/status",
                              "PUT",
                              {
                                status:
                                  job.status === "open" ? "closed" : "open",
                              },
                            ),
                          job.status === "open"
                            ? "Posting closed."
                            : "Posting reopened.",
                        )
                      }
                    >
                      {job.status === "open" ? "Close posting" : "Reopen"}
                    </Button>
                    <span>
                      {rows.filter((r) => r.job_title === job.title).length}{" "}
                      applicants
                    </span>
                    <button
                      className="btn secondary"
                      onClick={() => openJob(job)}
                    >
                      View applicants
                      <RiArrowRightLine size={16} />
                    </button>
                  </div>
                </article>
              ))}
              {!jobs.length && (
                <div className="empty">
                  {loading
                    ? "Loading job postings…"
                    : "No job postings available."}
                </div>
              )}
            </section>
          )}
          {page === "Applicants" && (
            <section className="panel">
              <div className="filter-bar">
                <label className="search">
                  <RiSearchLine size={18} />
                  <input
                    aria-label="Search applicants"
                    placeholder="Search name, email or role…"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </label>
                <select
                  aria-label="Filter by job posting"
                  value={jobFilter}
                  onChange={(e) => setJobFilter(e.target.value)}
                >
                  <option value="all">All job postings</option>
                  {jobs.map((j) => (
                    <option key={j.id}>{j.title}</option>
                  ))}
                </select>
                <select
                  aria-label="Filter by status"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                >
                  <option value="all">All statuses</option>
                  <option value="hr_flag">Flagged for HR review</option>
                  <option value="message_review">Message needs review</option>
                  {Object.entries(statuses)
                    .filter(([v]) => !["open", "closed"].includes(v))
                    .map(([v, l]) => (
                      <option value={v} key={v}>
                        {l}
                      </option>
                    ))}
                </select>
              </div>
              <div className="list-caption">
                {filtered.length}{" "}
                {filtered.length === 1 ? "application" : "applications"}
              </div>
              {applicantTable(filtered)}
            </section>
          )}
          {page === "Company settings" && (
            <div className="settings-layout">
              <section className="panel">
                <div className="panel-heading">
                  <div>
                    <h2>Company knowledge</h2>
                    <p>The source of truth for your recruiting assistant.</p>
                  </div>
                  <RiBuildingLine size={22} />
                </div>
                {knowledge ? (
                  <form
                    className="settings-form"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void perform(async () => {
                        const result = await api<Workspace>(
                          "/workspace/knowledge",
                          "PUT",
                          knowledge,
                        );
                        setWorkspace(result);
                      }, "Company knowledge saved. Future AI drafts will use your updated context.");
                    }}
                  >
                    <label>
                      About your company
                      <span>
                        What you do, where you work, and what applicants should
                        know.
                      </span>
                      <textarea
                        rows={4}
                        maxLength={10000}
                        value={knowledge.about}
                        onChange={(e) =>
                          setKnowledge({ ...knowledge, about: e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Company values
                      <span>
                        The principles that guide your team and candidate
                        experience.
                      </span>
                      <textarea
                        rows={5}
                        maxLength={10000}
                        placeholder="Add your company's values and how they show up in your work…"
                        value={knowledge.values}
                        onChange={(e) =>
                          setKnowledge({ ...knowledge, values: e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Hiring process & communication
                      <span>
                        Steps, timelines, and guidance for applicant replies.
                      </span>
                      <textarea
                        rows={6}
                        maxLength={10000}
                        value={knowledge.hiring_process}
                        onChange={(e) =>
                          setKnowledge({
                            ...knowledge,
                            hiring_process: e.target.value,
                          })
                        }
                      />
                    </label>
                    <div className="form-footer">
                      <span>Changes apply to future drafts.</span>
                      <button
                        className="btn primary"
                        disabled={busy || offline}
                        type="submit"
                      >
                        <RiCheckLine size={17} />
                        {busy ? "Saving…" : "Save changes"}
                      </button>
                    </div>
                  </form>
                ) : (
                  <div className="empty">
                    Company knowledge will appear when the backend connects.
                  </div>
                )}
              </section>
              <aside className="settings-aside">
                <section className="panel">
                  <div className="panel-heading">
                    <h2>AI & sending</h2>
                  </div>
                  <div className="settings-controls">
                    <div className="control-row">
                      <span>
                        <strong>Simulated applicants</strong>
                        <small>Show seeded sample records.</small>
                      </span>
                      <Switch
                        aria-label="Show simulated applicants"
                        disabled={!settings || busy || offline}
                        checked={settings?.show_demo_data ?? false}
                        onCheckedChange={() => void toggleDemoData()}
                      />
                    </div>
                    <div className="control-row">
                      <span>
                        <strong>AI processing</strong>
                        <small>Generate replies for review.</small>
                      </span>
                      <Switch
                        aria-label="AI drafting"
                        disabled={!settings || busy || offline}
                        checked={settings?.ai_enabled ?? false}
                        onCheckedChange={(on) =>
                          void perform(
                            async () =>
                              setSettings(
                                await api<Settings>("/settings", "PUT", {
                                  ai_enabled: on,
                                }),
                              ),
                            on
                              ? "AI drafting enabled."
                              : "AI drafting paused. Applications will still be saved.",
                          )
                        }
                      />
                    </div>
                    <div className="control-row">
                      <span>
                        <strong>Pause sending</strong>
                        <small>Hold all approved replies.</small>
                      </span>
                      <Switch
                        aria-label="Pause sending"
                        disabled={!settings || busy || offline}
                        checked={settings?.automation_paused ?? false}
                        onCheckedChange={(on) =>
                          void perform(
                            async () =>
                              setSettings(
                                await api<Settings>("/settings", "PUT", {
                                  automation_paused: on,
                                }),
                              ),
                            on
                              ? "Sending paused."
                              : "Sending enabled. Held replies need approval again.",
                          )
                        }
                      />
                    </div>
                    <p className="model-note">
                      AI provider{" "}
                      <strong>
                        {settings?.ai_mode === "mock"
                          ? "Built-in mock"
                          : (settings?.ai_mode ?? "Unavailable")}
                      </strong>
                    </p>
                  </div>
                </section>
                <div className="help-note">
                  <RiShieldCheckLine size={22} />
                  <h3>Human approval, always</h3>
                  <p>
                    AI helps with summaries and draft replies. Your team reviews
                    every reply and makes every hiring decision.
                  </p>
                </div>
              </aside>
            </div>
          )}
          {page === "Simulation" && (
            <>
              <div className="simulation-intro">
                <RiFlaskLine size={22} />
                <div>
                  <strong>
                    Test the experience, without contacting anyone.
                  </strong>
                  <p>
                    This isolated preview uses a mock model. It creates no
                    applicant record and sends no email.
                  </p>
                </div>
                <span className="demo-badge">Sandbox</span>
              </div>
              <div className="simulation-grid">
                <section className="panel">
                  <div className="panel-heading">
                    <h2>Sample application</h2>
                  </div>
                  <form
                    className="settings-form"
                    onSubmit={(e) => {
                      e.preventDefault();
                      setPreview(null);
                      void perform(
                        async () =>
                          setPreview(
                            await api<Preview>(
                              "/workspace/simulate",
                              "POST",
                              sample,
                            ),
                          ),
                        "Simulation complete. No application was saved or email sent.",
                      );
                    }}
                  >
                    <label>
                      Applicant first name
                      <input
                        required
                        maxLength={80}
                        value={sample.first_name}
                        onChange={(e) =>
                          setSample({ ...sample, first_name: e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Job posting
                      <select
                        value={sample.role_id}
                        onChange={(e) =>
                          setSample({ ...sample, role_id: e.target.value })
                        }
                      >
                        {jobs.map((j) => (
                          <option value={j.id} key={j.id}>
                            {j.title}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      CV text
                      <span>
                        Paste sample experience to preview the summary and
                        reply.
                      </span>
                      <textarea
                        required
                        rows={8}
                        maxLength={6000}
                        value={sample.cv_text}
                        onChange={(e) =>
                          setSample({ ...sample, cv_text: e.target.value })
                        }
                      />
                    </label>
                    <button
                      className="btn primary"
                      disabled={busy || offline || !jobs.length}
                    >
                      <RiFlaskLine size={18} />
                      {busy ? "Running simulation…" : "Run simulation"}
                    </button>
                  </form>
                </section>
                <section className="panel">
                  <div className="panel-heading">
                    <h2>Preview results</h2>
                    <span className="demo-badge">Mock AI</span>
                  </div>
                  {preview ? (
                    <div className="preview-content">
                      <Status status="drafted" />
                      <h3>CV summary</h3>
                      <GeneratedMarkdown>{preview.summary}</GeneratedMarkdown>
                      <h3>Match evidence · {preview.match_score}%</h3>
                      <MatchEvidence text={preview.match_evidence} />
                      <h3>Draft reply</h3>
                      <div className="preview-reply">{preview.reply}</div>
                    </div>
                  ) : (
                    <div className="empty simulation-empty">
                      <RiSparklingLine size={34} />
                      <h3>See the flow before it goes live</h3>
                      <p>
                        Run a sample application to preview a CV summary, match
                        evidence, and draft reply.
                      </p>
                    </div>
                  )}
                </section>
              </div>
              <section className="simulation-flow">
                <h2>Try the connected application flow</h2>
                <p>
                  Use the careers site to submit a real test application, then
                  review it in Applicants. To demonstrate an AI outage, turn off
                  AI drafting in Company settings. Applications remain saved
                  until drafting resumes.
                </p>
                <div>
                  <a
                    className="btn secondary"
                    href="http://localhost:8080"
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open careers form
                    <RiArrowRightUpLine size={17} />
                  </a>
                  <button
                    className="text-button"
                    onClick={() => navigate("Company settings")}
                  >
                    AI controls
                    <RiArrowRightLine size={17} />
                  </button>
                  <span className="muted">
                    {waiting} applications waiting for AI
                  </span>
                </div>
              </section>
            </>
          )}
          <footer className="dashboard-footer">
            <span>
              OnePeak recruitment workspace <span>·</span>{" "}
              {settings?.show_demo_data
                ? "Simulated applicants visible"
                : "Simulated applicants hidden"}
            </span>
            <span>
              <RiShieldCheckLine size={14} />
              Human-led hiring
            </span>
          </footer>
        </main>
      </div>
      <Dialog
        open={selected !== null}
        onOpenChange={(open) => {
          if (!open) setSelected(null);
        }}
      >
        <DialogContent
          className={"applicant-dialog" + (cvOpen ? " with-cv-preview" : "")}
        >
          {detail ? (
            <>
              <DialogHeader className="candidate-header">
                <span className="avatar candidate-avatar">
                  {initials(detail)}
                </span>
                <div className="candidate-identity">
                  <DialogTitle>
                    {detail.first_name} {detail.last_name}
                  </DialogTitle>
                  <DialogDescription>
                    {detail.job_title} <span>·</span> Applied{" "}
                    {date(detail.created_at)}
                  </DialogDescription>
                  {detail.hr_flag_reason && (
                    <Badge variant="outline">
                      HR review: {detail.hr_flag_reason}
                    </Badge>
                  )}
                  <div
                    className="applicant-header-contacts"
                    role="group"
                    aria-label="Applicant contact links"
                  >
                    <a href={"mailto:" + detail.email}>
                      <RiMailLine size={15} aria-hidden="true" />
                      <span>{detail.email}</span>
                    </a>
                    {detail.phone && (
                      <a href={"tel:" + detail.phone.replace(/[^\d+]/g, "")}>
                        <RiPhoneLine size={15} aria-hidden="true" />
                        <span>{detail.phone}</span>
                      </a>
                    )}
                    {detail.portfolio && (
                      <a
                        href={detail.portfolio}
                        target="_blank"
                        rel="noreferrer noopener"
                      >
                        {isLinkedIn(detail.portfolio) ? (
                          <RiLinkedinBoxFill
                            size={16}
                            className="linkedin-contact-icon"
                            aria-hidden="true"
                          />
                        ) : (
                          <RiGlobalLine size={15} aria-hidden="true" />
                        )}
                        <span>
                          {isLinkedIn(detail.portfolio)
                            ? "LinkedIn"
                            : "Website"}
                        </span>
                        <RiArrowRightUpLine size={12} aria-hidden="true" />
                      </a>
                    )}
                  </div>
                </div>
                <div className="candidate-header-actions">
                  {detail.status !== "drafted" && (
                    <Badge
                      variant="outline"
                      className={"candidate-status status-" + detail.status}
                    >
                      {statuses[detail.status] ?? detail.status}
                    </Badge>
                  )}
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={
                      busy ||
                      offline ||
                      !!detailError ||
                      ["pending", "running"].includes(detail.review_status)
                    }
                    onClick={() =>
                      void perform(
                        () =>
                          api("/applications/" + detail.id + "/review", "POST"),
                        "Candidate review queued. Your reply is unchanged.",
                      )
                    }
                  >
                    <RiRefreshLine
                      size={14}
                      aria-hidden="true"
                      className={
                        ["pending", "running"].includes(detail.review_status)
                          ? "queued-spin"
                          : undefined
                      }
                    />
                    {detail.review_status === "running"
                      ? "Reviewing…"
                      : detail.review_status === "pending"
                        ? "Review queued…"
                        : detail.ai_summary
                          ? "Review again"
                          : "Review candidate"}
                  </Button>
                </div>
              </DialogHeader>
              <div
                className={
                  "candidate-layout" + (cvOpen ? " with-cv-preview" : "")
                }
              >
                <div className="candidate-profile">
                  {detail.opted_out && (
                    <div className="alert error" role="status">
                      This applicant opted out. Sending is blocked.
                    </div>
                  )}
                  <CandidateAssessment
                    key={detail.id}
                    detail={detail}
                    busy={busy || offline || !!detailError}
                    onExtractInsights={() =>
                      void perform(
                        () =>
                          api(
                            "/applications/" + detail.id + "/insights",
                            "POST",
                          ),
                        "CV insights queued. The review and your reply are unchanged.",
                      )
                    }
                  />
                  <footer className="candidate-profile-footer">
                    <button
                      type="button"
                      aria-expanded={cvOpen}
                      className="candidate-document"
                      onClick={() => setCVOpen((open) => !open)}
                    >
                      <RiFileTextLine size={18} aria-hidden="true" />
                      <div>
                        <strong>{detail.cv_name}</strong>
                        <span>
                          Submitted CV · {cvOpen ? "Hide" : "Preview"}
                        </span>
                      </div>
                      <Badge variant="outline">
                        {detail.cv_name.split(".").at(-1)?.toUpperCase() ??
                          "CV"}
                      </Badge>
                    </button>
                    <Button
                      variant="outline"
                      size="sm"
                      className="opt-out-button"
                      disabled={busy || offline || !!detailError}
                      onClick={() =>
                        void perform(
                          () =>
                            api(
                              "/applications/" + detail.id + "/opt-out",
                              "POST",
                              { opted_out: !detail.opted_out },
                            ),
                          detail.opted_out
                            ? "Opt-out removed."
                            : "Applicant opted out. Messages will be held.",
                        )
                      }
                    >
                      {detail.opted_out
                        ? "Remove opt-out"
                        : "Mark as opted out"}
                    </Button>
                  </footer>
                </div>
                {cvOpen && (
                  <section
                    className="candidate-cv-preview"
                    aria-label="CV document preview"
                  >
                    <div className="cv-preview-heading">
                      <div>
                        <h3>CV preview</h3>
                        <p>{detail.cv_name}</p>
                      </div>
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        aria-label="Close CV preview"
                        onClick={() => setCVOpen(false)}
                      >
                        <RiCloseLine size={17} />
                      </Button>
                    </div>
                    <div className="cv-preview-body">
                      {cvDocument.loading ? (
                        <div className="cv-preview-placeholder" role="status">
                          Loading document…
                        </div>
                      ) : cvDocument.error ? (
                        <div className="cv-preview-placeholder" role="alert">
                          <p>{cvDocument.error}</p>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => setCVRetry((v) => v + 1)}
                          >
                            Try again
                          </Button>
                        </div>
                      ) : cvDocument.url &&
                        detail.cv_name.toLowerCase().endsWith(".pdf") ? (
                        <iframe
                          src={cvDocument.url + "#view=FitH"}
                          title={
                            "CV for " +
                            detail.first_name +
                            " " +
                            detail.last_name
                          }
                        />
                      ) : cvDocument.url ? (
                        <div className="cv-preview-placeholder">
                          <p>
                            Preview is available for PDF files. Download this
                            document to read it.
                          </p>
                        </div>
                      ) : null}
                    </div>
                    {cvDocument.url && (
                      <div className="cv-preview-footer">
                        <a
                          href={cvDocument.url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Open in new tab
                          <RiArrowRightUpLine size={14} />
                        </a>
                        <a href={cvDocument.url} download={detail.cv_name}>
                          Download CV
                        </a>
                      </div>
                    )}
                  </section>
                )}
                <aside
                  className="candidate-conversation"
                  aria-labelledby="conversation-title"
                >
                  <div className="conversation-heading">
                    <div>
                      <h3 id="conversation-title">Conversation</h3>
                      <p>All correspondence with {detail.first_name}.</p>
                    </div>
                    <Badge variant="outline">
                      {detail.messages.filter((m) => m.id !== reply?.id).length}{" "}
                      {detail.messages.filter((m) => m.id !== reply?.id)
                        .length === 1
                        ? "message"
                        : "messages"}
                    </Badge>
                  </div>
                  <div className="conversation-history">
                    {detail.messages
                      .filter((m) => m.id !== reply?.id)
                      .map((m) => (
                        <article
                          className={
                            "message-item " +
                            (m.direction === "out" ? "outgoing" : "incoming")
                          }
                          key={m.id}
                        >
                          <div className="message-meta">
                            <span>
                              {m.direction === "out"
                                ? "OnePeak team"
                                : detail.first_name + " " + detail.last_name}
                            </span>
                            <time
                              dateTime={new Date(
                                (m.sent_at ?? m.created_at) * 1000,
                              ).toISOString()}
                            >
                              {date(m.sent_at ?? m.created_at)}
                            </time>
                          </div>
                          <div className="message-bubble">
                            <div className="message-labels">
                              <Badge variant="secondary">
                                {m.type === "ack"
                                  ? "Acknowledgment"
                                  : m.type === "workflow"
                                    ? "Workflow email"
                                    : m.generated_by_ai
                                      ? "AI-assisted reply"
                                      : "Reply"}
                              </Badge>
                              <Badge
                                variant="outline"
                                className={
                                  m.status === "failed" ? "message-failed" : ""
                                }
                              >
                                {m.status}
                              </Badge>
                            </div>
                            {m.subject && <h4>{m.subject}</h4>}
                            <p>{m.body}</p>
                            {m.type === "workflow" &&
                              ["draft", "held", "failed"].includes(
                                m.status,
                              ) && (
                                <WorkflowDraft
                                  message={m}
                                  disabled={busy || offline || !!detailError}
                                  onApprove={(body) =>
                                    void perform(async () => {
                                      const result = await api<{
                                        status: string;
                                        reason?: string;
                                      }>(
                                        "/workflows/messages/" +
                                          m.id +
                                          "/approve",
                                        "POST",
                                        { body },
                                      );
                                      if (result.status !== "sent")
                                        throw new Error(
                                          result.reason ??
                                            "Message was not sent.",
                                        );
                                    }, "Workflow email sent.")
                                  }
                                />
                              )}
                          </div>
                        </article>
                      ))}
                    {["pending", "running"].includes(detail.reply_status) && (
                      <QueuedReply
                        status={
                          detail.reply_status === "running"
                            ? "running"
                            : "pending"
                        }
                        name={detail.first_name}
                      />
                    )}
                    {!detail.messages.filter((m) => m.id !== reply?.id)
                      .length &&
                      !["pending", "running"].includes(detail.reply_status) && (
                        <div className="conversation-empty">
                          <h4>No messages yet</h4>
                          <p>
                            Application acknowledgments and sent replies will
                            appear here.
                          </p>
                        </div>
                      )}
                  </div>
                  <div className="conversation-composer">
                    {detail.reply_ai_error && (
                      <div className="reply-error" role="alert">
                        <strong>
                          Reply generation: {detail.reply_ai_error.title}
                        </strong>
                        <p>{detail.reply_ai_error.message}</p>
                      </div>
                    )}
                    {["pending", "running"].includes(detail.reply_status) && (
                      <p role="status">
                        A reply is queued or being generated. The candidate
                        review is unchanged.
                      </p>
                    )}
                    {reply ? (
                      <>
                        <div className="composer-heading">
                          <h4>Reply for your review</h4>
                          <Badge variant="outline">
                            {reply.status === "held"
                              ? "Held"
                              : reply.status === "failed"
                                ? "Delivery failed"
                                : "Draft"}
                          </Badge>
                        </div>
                        <p>
                          Edit the draft before approving. Nothing is sent
                          automatically.
                        </p>
                        <Textarea
                          aria-label="Reply text"
                          rows={6}
                          maxLength={5000}
                          value={draft.text}
                          onChange={(e) =>
                            setDraft({ ...draft, text: e.target.value })
                          }
                        />
                        <div className="composer-actions">
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={busy || offline || !!detailError}
                            onClick={() =>
                              void perform(
                                () =>
                                  api(
                                    "/applications/" +
                                      detail.id +
                                      "/regenerate",
                                    "POST",
                                  ),
                                "Reply generation queued. Candidate review is unchanged.",
                              )
                            }
                          >
                            Regenerate reply
                          </Button>
                          <Button
                            size="sm"
                            disabled={
                              busy ||
                              offline ||
                              !!detailError ||
                              ["pending", "running"].includes(
                                detail.reply_status,
                              ) ||
                              !draft.text.trim() ||
                              detail.opted_out ||
                              settings?.automation_paused
                            }
                            className="text-white"
                            onClick={() =>
                              void perform(async () => {
                                const result = await api<{
                                  status: string;
                                  reason?: string;
                                }>(
                                  "/applications/" + detail.id + "/approve",
                                  "POST",
                                  { body: draft.text },
                                );
                                if (result.status !== "sent")
                                  throw new Error(
                                    result.reason ??
                                      "The reply was not sent. Refresh this application before retrying.",
                                  );
                              }, "Reply sent.")
                            }
                          >
                            {busy ? "Working…" : "Approve and send"}
                          </Button>
                        </div>
                        {settings?.automation_paused && (
                          <p className="composer-warning">
                            Sending is paused in Company settings.
                          </p>
                        )}
                        {detail.opted_out && (
                          <p className="composer-warning">
                            Applicant opted out. Sending is blocked.
                          </p>
                        )}
                      </>
                    ) : (
                      <div className="reply-generation-empty">
                        <h4>
                          {detail.status === "sent"
                            ? "Reply sent"
                            : "Generate a reply when you are ready"}
                        </h4>
                        <p>
                          {detail.status === "sent"
                            ? "Your approved reply has been sent."
                            : "This generates only an email draft. It does not review the candidate or send a message."}
                        </p>
                        {detail.status !== "sent" && (
                          <Button
                            size="sm"
                            disabled={
                              busy ||
                              offline ||
                              !!detailError ||
                              ["pending", "running"].includes(
                                detail.reply_status,
                              )
                            }
                            onClick={() =>
                              void perform(
                                () =>
                                  api(
                                    "/applications/" +
                                      detail.id +
                                      "/generate-reply",
                                    "POST",
                                  ),
                                "Reply generation queued. Candidate review is unchanged.",
                              )
                            }
                          >
                            {["pending", "running"].includes(
                              detail.reply_status,
                            )
                              ? "Generating reply…"
                              : detail.reply_ai_error
                                ? "Retry reply generation"
                                : "Generate reply"}
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                </aside>
              </div>
            </>
          ) : (
            <DialogHeader className="detail-heading">
              <DialogTitle>
                {detailError
                  ? "Could not load applicant"
                  : "Loading applicant…"}
              </DialogTitle>
              <DialogDescription>
                {detailError || "Fetching the application and conversation."}
              </DialogDescription>
              {detailError && (
                <Button
                  variant="outline"
                  onClick={() => setDetailRetry((v) => v + 1)}
                >
                  Try again
                </Button>
              )}
            </DialogHeader>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
