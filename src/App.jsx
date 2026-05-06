import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  BarChart3,
  CheckCircle2,
  CircleDollarSign,
  Clock3,
  DatabaseZap,
  Download,
  FileText,
  FileJson,
  FileSpreadsheet,
  Filter,
  Loader2,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import { estimateJob, generateReport, getJob, getJobStatus, uploadLogFile } from "./api.js";

const MAX_FILE_BYTES = 5 * 1024 * 1024;
const DEFAULT_COST_PER_GB = 2.76;

const CATEGORY_META = {
  "High-Value": {
    label: "High-Value",
    shortLabel: "High",
    color: "#168A4A",
    soft: "#E8F7EE",
    icon: ShieldAlert,
  },
  "Low-Value": {
    label: "Low-Value",
    shortLabel: "Low",
    color: "#B7791F",
    soft: "#FFF4D6",
    icon: BarChart3,
  },
  Noise: {
    label: "Noise",
    shortLabel: "Noise",
    color: "#C2413B",
    soft: "#FFE8E5",
    icon: DatabaseZap,
  },
};

const FILTERS = [
  { key: "all", label: "All rows" },
  { key: "high", label: "High-Value" },
  { key: "low", label: "Low-Value" },
  { key: "noise", label: "Noise" },
];

const EXPORT_FILTERS = [
  { key: "all", label: "All rows" },
  { key: "high", label: "High-value only" },
  { key: "clean", label: "Noise excluded" },
];

const DEMO_LOGS = `timestamp,source,severity,event,message,status
2026-05-05T13:01:05Z,auth-service,high,failed_login,"Failed login for admin from new ASN after 9 attempts",401
2026-05-05T13:02:11Z,edge-firewall,critical,blocked_connection,"Firewall deny from suspicious IP targeting /wp-admin",403
2026-05-05T13:03:00Z,kubelet,debug,health_check,"Readiness probe returned ok for payments-api",200
2026-05-05T13:04:18Z,cloudwatch,info,metrics_scrape,"Routine metrics polling completed",200
2026-05-05T13:05:42Z,endpoint-edr,high,process_start,"Suspicious powershell command spawned by Office document",0
2026-05-05T13:07:22Z,backup-worker,info,backup_complete,"Nightly snapshot completed for inventory database",200
2026-05-05T13:09:31Z,identity,warning,mfa_challenge,"MFA challenge retry for contractor account",200
2026-05-05T13:12:57Z,api-gateway,trace,heartbeat,"Keepalive ping from internal load balancer",200`;

function sleep(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(Number.isFinite(value) ? value : 0);
}

function formatNumber(value) {
  return new Intl.NumberFormat("en-US").format(value || 0);
}

function normalizeResultFilter(result, filter) {
  if (filter === "all") return true;
  if (filter === "high") return result.classification === "High-Value";
  if (filter === "low") return result.classification === "Low-Value";
  if (filter === "noise") return result.classification === "Noise";
  if (filter === "clean") return result.classification !== "Noise";
  return true;
}

function resultSearchText(result) {
  return [
    result.classification,
    result.explanation,
    ...(result.signals || []),
    JSON.stringify(result.original || {}),
  ]
    .join(" ")
    .toLowerCase();
}

function compactRow(row) {
  const preferred = ["timestamp", "time", "source", "service", "severity", "level", "event", "message", "status"];
  const entries = Object.entries(row || {});
  const selected = preferred
    .filter((key) => row?.[key])
    .map((key) => [key, row[key]])
    .concat(entries.filter(([key]) => !preferred.includes(key)).slice(0, 3));

  return selected.slice(0, 6);
}

function exportRow(result) {
  return {
    ...(result.original || {}),
    classification: result.classification,
    explanation: result.explanation,
    confidence_score: result.confidence_score,
  };
}

function csvEscape(value) {
  const text = String(value ?? "");
  if (/[",\n\r]/.test(text)) {
    return `"${text.replace(/"/g, '""')}"`;
  }
  return text;
}

function toCsv(rows) {
  const headers = [];
  rows.forEach((row) => {
    Object.keys(row).forEach((key) => {
      if (!headers.includes(key)) headers.push(key);
    });
  });
  const lines = [headers.map(csvEscape).join(",")];
  rows.forEach((row) => {
    lines.push(headers.map((key) => csvEscape(row[key])).join(","));
  });
  return lines.join("\n");
}

function downloadFile(filename, content, type) {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function calculateEstimate(summary, monthlyVolumeGb, costPerGb) {
  const reducibleRatio = Math.max(0, Math.min(1, (summary?.reducible_percentage || 0) / 100));
  const monthlyCurrent = Math.max(0, monthlyVolumeGb || 0) * Math.max(0, costPerGb || DEFAULT_COST_PER_GB);
  const monthlySavings = monthlyCurrent * reducibleRatio;
  return {
    monthly_current: monthlyCurrent,
    monthly_savings: monthlySavings,
    monthly_after: monthlyCurrent - monthlySavings,
    annual_savings: monthlySavings * 12,
  };
}

function SortButton({ active, direction, children, onClick }) {
  return (
    <button className="sort-button" type="button" onClick={onClick}>
      <span>{children}</span>
      <span className={active ? "sort-indicator active" : "sort-indicator"}>{direction === "asc" ? "↑" : "↓"}</span>
    </button>
  );
}

function SummaryCard({ icon: Icon, label, value, detail, tone }) {
  return (
    <article className="summary-card" data-tone={tone}>
      <div className="summary-icon" aria-hidden="true">
        <Icon size={18} />
      </div>
      <div>
        <p>{label}</p>
        <strong>{value}</strong>
        <span>{detail}</span>
      </div>
    </article>
  );
}

function DonutChart({ summary }) {
  const total = summary?.total_rows || 0;
  const counts = summary?.counts || {};
  const high = total ? (counts["High-Value"] / total) * 100 : 0;
  const low = total ? (counts["Low-Value"] / total) * 100 : 0;
  const noise = total ? (counts.Noise / total) * 100 : 0;
  const background = `conic-gradient(${CATEGORY_META["High-Value"].color} 0 ${high}%, ${CATEGORY_META["Low-Value"].color} ${high}% ${
    high + low
  }%, ${CATEGORY_META.Noise.color} ${high + low}% ${high + low + noise}%, #E5E7EB 0)`;

  return (
    <div className="chart-wrap">
      <div className="donut" style={{ background }} aria-label="Log classification distribution">
        <div>
          <strong>{summary?.reducible_percentage || 0}%</strong>
          <span>reducible</span>
        </div>
      </div>
      <div className="legend">
        {Object.entries(CATEGORY_META).map(([category, meta]) => (
          <div key={category}>
            <span style={{ background: meta.color }} />
            <p>{meta.label}</p>
            <strong>{formatNumber(counts[category] || 0)}</strong>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function App() {
  const fileInputRef = useRef(null);
  const [view, setView] = useState("upload");
  const [job, setJob] = useState(null);
  const [processing, setProcessing] = useState(null);
  const [error, setError] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [exportFilter, setExportFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState({ key: "row_index", direction: "asc" });
  const [monthlyVolumeGb, setMonthlyVolumeGb] = useState(100);
  const [costPerGb, setCostPerGb] = useState(DEFAULT_COST_PER_GB);
  const [serverEstimate, setServerEstimate] = useState(null);
  const [report, setReport] = useState(null);
  const [reportLoading, setReportLoading] = useState(false);
  const [reportError, setReportError] = useState("");

  const summary = job?.summary;
  const localEstimate = useMemo(
    () => calculateEstimate(summary, monthlyVolumeGb, costPerGb),
    [summary, monthlyVolumeGb, costPerGb],
  );
  const estimate = serverEstimate || localEstimate;

  const filteredResults = useMemo(() => {
    const searchNeedle = search.trim().toLowerCase();
    const base = (job?.results || []).filter((result) => normalizeResultFilter(result, categoryFilter));
    const searched = searchNeedle ? base.filter((result) => resultSearchText(result).includes(searchNeedle)) : base;
    const sorted = [...searched].sort((a, b) => {
      const direction = sort.direction === "asc" ? 1 : -1;
      const aValue = a[sort.key] ?? "";
      const bValue = b[sort.key] ?? "";
      if (typeof aValue === "number" && typeof bValue === "number") {
        return (aValue - bValue) * direction;
      }
      return String(aValue).localeCompare(String(bValue)) * direction;
    });
    return sorted;
  }, [categoryFilter, job?.results, search, sort]);

  useEffect(() => {
    if (!job?.job_id || !summary) return;

    let isCurrent = true;
    estimateJob(job.job_id, { monthly_volume_gb: monthlyVolumeGb, cost_per_gb: costPerGb })
      .then((payload) => {
        if (isCurrent) setServerEstimate(payload);
      })
      .catch(() => {
        if (isCurrent) setServerEstimate(null);
      });

    return () => {
      isCurrent = false;
    };
  }, [costPerGb, job?.job_id, monthlyVolumeGb, summary]);

  useEffect(() => {
    setReport(null);
    setReportError("");
  }, [costPerGb, job?.job_id, monthlyVolumeGb]);

  function updateSort(key) {
    setSort((current) => {
      if (current.key !== key) return { key, direction: "desc" };
      return { key, direction: current.direction === "asc" ? "desc" : "asc" };
    });
  }

  async function finishWithJob(nextJob) {
    const totalRows = nextJob.rows_total || nextJob.results?.length || 0;
    const steps = Math.min(12, Math.max(4, totalRows));
    for (let step = 1; step <= steps; step += 1) {
      setProcessing({
        jobId: nextJob.job_id,
        status: "processing",
        rowsProcessed: Math.ceil((totalRows * step) / steps),
        rowsTotal: totalRows,
      });
      await sleep(55);
    }
    setJob(nextJob);
    setView("dashboard");
    setProcessing(null);
    setCategoryFilter("all");
    setSearch("");
    setReport(null);
    setReportError("");
  }

  async function pollJob(jobId, rowsTotal) {
    for (let attempt = 0; attempt < 90; attempt += 1) {
      const status = await getJobStatus(jobId);
      setProcessing({
        jobId,
        status: status.status,
        rowsProcessed: status.rows_processed || 0,
        rowsTotal: status.rows_total || rowsTotal,
      });

      if (status.status === "complete") {
        const completedJob = await getJob(jobId);
        setJob(completedJob);
        setView("dashboard");
        setProcessing(null);
        setReport(null);
        setReportError("");
        return;
      }

      if (status.status === "error") {
        throw new Error(status.error || "Classification failed.");
      }

      await sleep(900);
    }

    throw new Error("The job is taking longer than expected. Try a smaller file.");
  }

  async function handleFile(file) {
    if (!file) return;
    setError("");

    const isSupported = /\.(csv|json)$/i.test(file.name);
    if (!isSupported) {
      setError("Upload a CSV or JSON file.");
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setError("File must be 5MB or smaller.");
      return;
    }

    setView("processing");
    setProcessing({ status: "uploading", rowsProcessed: 0, rowsTotal: 0 });

    try {
      const content = await file.text();
      const response = await uploadLogFile({
        filename: file.name,
        content,
        sizeBytes: file.size,
      });

      if (response.job) {
        await finishWithJob(response.job);
      } else {
        setProcessing({
          jobId: response.job_id,
          status: response.status,
          rowsProcessed: 0,
          rowsTotal: response.rows_total,
        });
        await pollJob(response.job_id, response.rows_total);
      }
    } catch (uploadError) {
      setError(uploadError.message || "Upload failed.");
      setView("upload");
      setProcessing(null);
    }
  }

  function handleDrop(event) {
    event.preventDefault();
    setIsDragging(false);
    handleFile(event.dataTransfer.files?.[0]);
  }

  function handleDemo() {
    const demoFile = new File([DEMO_LOGS], "sample-security-logs.csv", { type: "text/csv" });
    handleFile(demoFile);
  }

  function handleExport(format) {
    if (!job) return;
    const rows = (job.results || []).filter((result) => normalizeResultFilter(result, exportFilter)).map(exportRow);
    const basename = `${job.filename.replace(/\.[^.]+$/, "")}-${exportFilter}`;

    if (format === "json") {
      downloadFile(`${basename}.json`, JSON.stringify(rows, null, 2), "application/json");
      return;
    }

    downloadFile(`${basename}.csv`, toCsv(rows), "text/csv");
  }

  async function handleGenerateReport() {
    if (!job || reportLoading) return;
    setReportLoading(true);
    setReportError("");

    try {
      const nextReport = await generateReport({
        job,
        monthly_volume_gb: monthlyVolumeGb,
        cost_per_gb: costPerGb,
      });
      setReport(nextReport);
    } catch (generationError) {
      setReportError(generationError.message || "Report generation failed.");
    } finally {
      setReportLoading(false);
    }
  }

  function handleReportDownload() {
    if (!report?.report || !job) return;
    const basename = job.filename.replace(/\.[^.]+$/, "");
    downloadFile(`${basename}-siem-report.md`, report.report, "text/markdown");
  }

  const progressPercent = processing?.rowsTotal
    ? Math.round((processing.rowsProcessed / processing.rowsTotal) * 100)
    : processing?.status === "uploading"
      ? 12
      : 0;

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Smart Log Noise Reducer">
          <span className="brand-mark" aria-hidden="true">
            <ShieldCheck size={19} />
          </span>
          <span>Smart Log Noise Reducer</span>
        </a>
      </header>

      <main className="workspace">
        {view === "upload" && (
          <section className="upload-layout" aria-labelledby="upload-title">
            <div className="upload-copy">
              <p className="eyebrow">Security telemetry triage</p>
              <h1 id="upload-title">Find the logs worth sending to your SIEM.</h1>
              <p>
                Upload sample telemetry and review classified rows, explanations, export-ready subsets, and projected
                ingestion savings.
              </p>
              <div className="metric-row" aria-label="Application targets">
                <span>CSV / JSON</span>
                <span>5MB files</span>
                <span>$2.76 default per GB</span>
              </div>
            </div>

            <div className="upload-stack">
              <div
                className={isDragging ? "dropzone dragging" : "dropzone"}
                onDragEnter={(event) => {
                  event.preventDefault();
                  setIsDragging(true);
                }}
                onDragOver={(event) => event.preventDefault()}
                onDragLeave={() => setIsDragging(false)}
                onDrop={handleDrop}
              >
                <UploadCloud size={34} aria-hidden="true" />
                <strong>Upload logs</strong>
                <span>CSV or JSON, max 5MB</span>
                <div className="dropzone-actions">
                  <button className="primary-button" type="button" onClick={() => fileInputRef.current?.click()}>
                    <UploadCloud size={17} aria-hidden="true" />
                    Choose file
                  </button>
                  <button className="secondary-button" type="button" onClick={handleDemo}>
                    <DatabaseZap size={17} aria-hidden="true" />
                    Load sample
                  </button>
                </div>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".csv,.json,application/json,text/csv"
                  onChange={(event) => handleFile(event.target.files?.[0])}
                />
              </div>

              {error && (
                <div className="error-banner" role="alert">
                  <AlertCircle size={18} aria-hidden="true" />
                  {error}
                </div>
              )}
            </div>
          </section>
        )}

        {view === "processing" && (
          <section className="processing-panel" aria-live="polite">
            <div className="spinner">
              <Loader2 size={28} aria-hidden="true" />
            </div>
            <p className="eyebrow">Classification job</p>
            <h1>{processing?.status === "uploading" ? "Parsing upload" : "Classifying log rows"}</h1>
            <div className="progress-track">
              <span style={{ width: `${Math.max(8, Math.min(100, progressPercent))}%` }} />
            </div>
            <p className="progress-copy">
              {formatNumber(processing?.rowsProcessed || 0)} / {formatNumber(processing?.rowsTotal || 0)} rows
              processed
            </p>
          </section>
        )}

        {view === "dashboard" && job && (
          <>
            <section className="dashboard-header">
              <div>
                <p className="eyebrow">Dashboard</p>
                <h1>{job.filename}</h1>
                <p>
                  {formatNumber(job.rows_total)} rows classified in {job.duration_ms}ms
                </p>
              </div>
              <button className="secondary-button" type="button" onClick={() => setView("upload")}>
                <UploadCloud size={17} aria-hidden="true" />
                New upload
              </button>
            </section>

            <section className="summary-grid" aria-label="Classification summary">
              <SummaryCard
                icon={CheckCircle2}
                label="Total rows"
                value={formatNumber(summary.total_rows)}
                detail={`${summary.reducible_percentage}% reducible`}
                tone="neutral"
              />
              {Object.entries(CATEGORY_META).map(([category, meta]) => (
                <SummaryCard
                  key={category}
                  icon={meta.icon}
                  label={meta.label}
                  value={formatNumber(summary.counts[category] || 0)}
                  detail={`${summary.distribution[category]?.percentage || 0}% of upload`}
                  tone={meta.shortLabel.toLowerCase()}
                />
              ))}
              <SummaryCard
                icon={CircleDollarSign}
                label="Annual savings"
                value={formatCurrency(estimate.annual_savings)}
                detail={`${formatCurrency(estimate.monthly_savings)} monthly`}
                tone="money"
              />
            </section>

            <section className="dashboard-grid">
              <article className="panel">
                <div className="panel-heading">
                  <div>
                    <p className="eyebrow">Distribution</p>
                    <h2>Signal mix</h2>
                  </div>
                  <Filter size={18} aria-hidden="true" />
                </div>
                <DonutChart summary={summary} />
              </article>

              <article className="panel">
                <div className="panel-heading">
                  <div>
                    <p className="eyebrow">Estimator</p>
                    <h2>SIEM spend impact</h2>
                  </div>
                  <CircleDollarSign size={18} aria-hidden="true" />
                </div>
                <div className="cost-grid">
                  <label>
                    Monthly volume (GB)
                    <input
                      type="number"
                      min="0"
                      step="1"
                      value={monthlyVolumeGb}
                      onChange={(event) => setMonthlyVolumeGb(Number(event.target.value))}
                    />
                  </label>
                  <label>
                    Cost per GB
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      value={costPerGb}
                      onChange={(event) => setCostPerGb(Number(event.target.value))}
                    />
                  </label>
                </div>
                <div className="savings-stack">
                  <div>
                    <span>Current monthly</span>
                    <strong>{formatCurrency(estimate.monthly_current)}</strong>
                  </div>
                  <div>
                    <span>Projected monthly</span>
                    <strong>{formatCurrency(estimate.monthly_after)}</strong>
                  </div>
                  <div className="savings-highlight">
                    <span>Projected annual savings</span>
                    <strong>{formatCurrency(estimate.annual_savings)}</strong>
                  </div>
                </div>
              </article>
            </section>

            <section className="report-panel">
              <div className="panel-heading report-heading">
                <div>
                  <p className="eyebrow">LLM report</p>
                  <h2>SIEM optimization summary</h2>
                </div>
                <div className="report-actions">
                  {report?.report && (
                    <button className="secondary-button" type="button" onClick={handleReportDownload}>
                      <Download size={17} aria-hidden="true" />
                      Markdown
                    </button>
                  )}
                  <button className="primary-button" type="button" onClick={handleGenerateReport} disabled={reportLoading}>
                    {reportLoading ? (
                      <Loader2 className="button-spinner" size={17} aria-hidden="true" />
                    ) : (
                      <Sparkles size={17} aria-hidden="true" />
                    )}
                    {reportLoading ? "Generating" : "Generate report"}
                  </button>
                </div>
              </div>

              {reportError && (
                <div className="error-banner" role="alert">
                  <AlertCircle size={18} aria-hidden="true" />
                  {reportError}
                </div>
              )}

              {report?.warning && (
                <div className="report-warning" role="status">
                  <AlertCircle size={17} aria-hidden="true" />
                  {report.warning}
                </div>
              )}

              {report?.report ? (
                <>
                  <div className="report-meta">
                    <span>
                      <FileText size={15} aria-hidden="true" />
                      {report.source === "gemini" ? report.model : "Fallback report"}
                    </span>
                    <span>{new Date(report.generated_at).toLocaleString()}</span>
                  </div>
                  <article className="report-body">{report.report}</article>
                </>
              ) : (
                <div className="report-empty">
                  <FileText size={20} aria-hidden="true" />
                  <span>Generate an executive report from the classified rows and cost estimate.</span>
                </div>
              )}
            </section>

            <section className="table-panel">
              <div className="table-toolbar">
                <div>
                  <p className="eyebrow">Classified rows</p>
                  <h2>Review and export</h2>
                </div>
                <div className="toolbar-actions">
                  <label className="search-box">
                    <Search size={17} aria-hidden="true" />
                    <input
                      type="search"
                      placeholder="Search logs"
                      value={search}
                      onChange={(event) => setSearch(event.target.value)}
                    />
                  </label>
                  <select value={exportFilter} onChange={(event) => setExportFilter(event.target.value)}>
                    {EXPORT_FILTERS.map((item) => (
                      <option key={item.key} value={item.key}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                  <button className="icon-button" type="button" onClick={() => handleExport("csv")} title="Export CSV">
                    <FileSpreadsheet size={18} aria-hidden="true" />
                  </button>
                  <button className="icon-button" type="button" onClick={() => handleExport("json")} title="Export JSON">
                    <FileJson size={18} aria-hidden="true" />
                  </button>
                </div>
              </div>

              <div className="filter-tabs" role="tablist" aria-label="Category filters">
                {FILTERS.map((filter) => (
                  <button
                    key={filter.key}
                    type="button"
                    className={categoryFilter === filter.key ? "active" : ""}
                    onClick={() => setCategoryFilter(filter.key)}
                  >
                    {filter.label}
                  </button>
                ))}
              </div>

              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>
                        <SortButton
                          active={sort.key === "row_index"}
                          direction={sort.direction}
                          onClick={() => updateSort("row_index")}
                        >
                          Row
                        </SortButton>
                      </th>
                      <th>
                        <SortButton
                          active={sort.key === "classification"}
                          direction={sort.direction}
                          onClick={() => updateSort("classification")}
                        >
                          Classification
                        </SortButton>
                      </th>
                      <th>Explanation</th>
                      <th>
                        <SortButton
                          active={sort.key === "confidence_score"}
                          direction={sort.direction}
                          onClick={() => updateSort("confidence_score")}
                        >
                          Confidence
                        </SortButton>
                      </th>
                      <th>Original log</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredResults.map((result) => {
                      const meta = CATEGORY_META[result.classification];
                      return (
                        <tr key={result.row_index}>
                          <td>{result.row_index + 1}</td>
                          <td>
                            <span
                              className="category-pill"
                              style={{ color: meta.color, background: meta.soft }}
                            >
                              {result.classification}
                            </span>
                          </td>
                          <td>{result.explanation}</td>
                          <td>
                            <strong>{Math.round(result.confidence_score * 100)}%</strong>
                          </td>
                          <td>
                            <div className="log-fields">
                              {compactRow(result.original).map(([key, value]) => (
                                <span key={`${result.row_index}-${key}`}>
                                  <b>{key}</b>
                                  {String(value)}
                                </span>
                              ))}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {!filteredResults.length && (
                <div className="empty-state">
                  <Clock3 size={18} aria-hidden="true" />
                  No rows match the current filter.
                </div>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
