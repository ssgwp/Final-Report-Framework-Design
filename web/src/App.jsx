import { useEffect, useMemo, useRef, useState } from "react";
import {
  downloadUrl,
  fetchInfo,
  fetchResult,
  previewFiles,
  startJob,
  subscribeJob,
  templateUrl,
} from "./api";
import { ComparisonCharts, HistogramChart, TriageChart } from "./Charts";
import { applyTheme, getThemePref, saveThemePref, subscribeSystemTheme } from "./theme";

const EMPTY_FORM = {
  number_of_doctors: "",
  clinic_duration: "",
  booking_grace_period: "",
  time_slot_duration: "",
  simulation_replications: "",
};

const MODE_ICONS = {
  csv: (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M7 4h8l4 4v12a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z" />
      <path d="M15 4v4h4M8 13h8M8 16h5" />
    </svg>
  ),
  trace: (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M5 7h9M5 12h9M5 17h6" />
      <circle cx="17.5" cy="16.5" r="2.5" />
      <path d="M17.5 15v1.5l1 0.7" />
    </svg>
  ),
  calibrate: (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M5 5h14v14H5z" />
      <path d="M5 10h14M10 5v14M14 5v14" />
    </svg>
  ),
  auto: (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="8" />
      <path d="M10.2 8.8 16.2 12l-6 3.2z" />
    </svg>
  ),
};

function fmt(value, digits = 1) {
  if (value == null || Number.isNaN(Number(value))) return "—";
  return Number(value).toFixed(digits);
}

function fmtPct(value) {
  if (value == null || Number.isNaN(Number(value))) return "—";
  return `${(Number(value) * 100).toFixed(1)}%`;
}

function delta(hybrid, baseline, lowerIsBetter) {
  if (hybrid == null || baseline == null) return null;
  const d = Number(hybrid) - Number(baseline);
  if (Number.isNaN(d)) return null;
  const better = lowerIsBetter ? d < -1e-9 : d > 1e-9;
  const worse = lowerIsBetter ? d > 1e-9 : d < -1e-9;
  return { d, better, worse };
}

function acceptsFile(accept, file) {
  if (!accept || !file) return true;
  const parts = accept.split(",").map((item) => item.trim().toLowerCase());
  const name = file.name.toLowerCase();
  const type = (file.type || "").toLowerCase();
  return parts.some((part) => {
    if (part.startsWith(".")) return name.endsWith(part);
    return type === part;
  });
}

function IconCheck() {
  return (
    <svg className="icon-inline" viewBox="0 0 16 16" aria-hidden="true">
      <path d="M3.2 8.3 6.4 11.4 12.8 4.6" />
    </svg>
  );
}

function ThemeSwitch({ pref, onPref }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);
  const options = [
    {
      id: "light",
      label: "Light",
      icon: (
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 3v2M12 19v2M5 12H3M21 12h-2M6.2 6.2l1.4 1.4M16.4 16.4l1.4 1.4M6.2 17.8l1.4-1.4M16.4 7.6l1.4-1.4" />
        </svg>
      ),
    },
    {
      id: "system",
      label: "System",
      icon: (
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <rect x="4" y="5" width="16" height="11" rx="2" />
          <path d="M8 19h8M12 16v3" />
        </svg>
      ),
    },
    {
      id: "dark",
      label: "Dark",
      icon: (
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M17 13.5A7 7 0 0 1 10.5 4 7.2 7.2 0 1 0 19 14.2 7 7 0 0 1 17 13.5z" />
        </svg>
      ),
    },
  ];
  const current = options.find((option) => option.id === pref) || options[1];

  useEffect(() => {
    if (!open) return undefined;
    function onPointer(event) {
      if (!rootRef.current?.contains(event.target)) setOpen(false);
    }
    function onKey(event) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div className={`theme-switch ${open ? "is-open" : ""}`} ref={rootRef}>
      <button
        type="button"
        className="theme-switch-trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Colour theme: ${current.label}. Change theme`}
        title={`${current.label} theme`}
        onClick={() => setOpen((value) => !value)}
      >
        {current.icon}
        <span className="theme-switch-caret" aria-hidden="true" />
      </button>
      {open && (
        <div className="theme-menu" role="menu" aria-label="Colour theme">
          {options.map((option) => (
            <button
              key={option.id}
              type="button"
              role="menuitemradio"
              aria-checked={pref === option.id}
              className={pref === option.id ? "active" : ""}
              onClick={() => {
                onPref(option.id);
                setOpen(false);
              }}
            >
              {option.icon}
              <span>{option.label}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function FileField({ label, hint, accept, file, onFile, optional, disabled }) {
  const id = label.toLowerCase().replace(/\s+/g, "-");
  const inputRef = useRef(null);
  const [drag, setDrag] = useState(false);
  const [reject, setReject] = useState("");

  function takeFile(next) {
    if (!next) {
      if (inputRef.current) inputRef.current.value = "";
      setReject("");
      onFile(null);
      return;
    }
    if (!acceptsFile(accept, next)) {
      const wantsExcel = (accept || "").includes(".xlsx");
      setReject(
        wantsExcel
          ? "Use an .xlsx Excel workbook (not .xls or another file type)."
          : "That file type is not accepted here.",
      );
      if (inputRef.current) inputRef.current.value = "";
      return;
    }
    setReject("");
    onFile(next);
  }

  return (
    <div className={`file-field ${disabled ? "is-disabled" : ""}`}>
      <label className="file-field-label" htmlFor={id}>
        {label}
        {optional && <em>optional</em>}
      </label>
      <div
        className={`file-field-box ${file ? "has-file" : ""} ${drag ? "is-drag" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          if (!disabled) setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDrag(false);
          if (!disabled) takeFile(event.dataTransfer.files?.[0] || null);
        }}
      >
        <input
          id={id}
          ref={inputRef}
          type="file"
          accept={accept}
          disabled={disabled}
          onChange={(event) => takeFile(event.target.files?.[0] || null)}
        />
        <span className={file ? "file-name has-file" : "file-name"}>
          {file ? (
            <>
              <IconCheck />
              {file.name}
            </>
          ) : drag ? (
            "Drop file to attach"
          ) : (
            "Choose or drop a file"
          )}
        </span>
        {file && (
          <button
            type="button"
            className="file-clear"
            aria-label={`Remove ${label}`}
            disabled={disabled}
            onMouseDown={(event) => event.preventDefault()}
            onClick={(event) => {
              event.preventDefault();
              event.stopPropagation();
              takeFile(null);
            }}
          >
            Remove
          </button>
        )}
      </div>
      {hint && <span className="file-hint" title={hint}>{hint}</span>}
      {reject && (
        <span className="file-reject" role="alert">
          {reject}
        </span>
      )}
    </div>
  );
}

function Kpi({ label, hybrid, baseline, format = fmt, lowerIsBetter, unit, ciLow, ciHigh }) {
  const change = delta(hybrid, baseline, lowerIsBetter);
  const tone = change?.better ? "better" : change?.worse ? "worse" : "";
  return (
    <article className={`kpi ${tone}`}>
      <h3>{label}</h3>
      <p className="kpi-hybrid">
        {format(hybrid)}
        {unit && <span className="kpi-unit">{unit}</span>}
      </p>
      {ciLow != null && ciHigh != null && (
        <p className="kpi-ci">95% CI {format(ciLow)}–{format(ciHigh)}</p>
      )}
      <p className="kpi-baseline">
        FCFS {format(baseline)}
        {unit ? ` ${unit}` : ""}
      </p>
      {change && (
        <p className={`kpi-delta ${tone}`}>
          {change.d > 0 ? "+" : ""}
          {format(change.d)} vs FCFS
        </p>
      )}
    </article>
  );
}

function Insight({ comparison, kind }) {
  const hybrid = comparison?.hybrid || {};
  const baseline = comparison?.baseline || {};
  const wait = delta(hybrid.mean_wait, baseline.mean_wait, true);
  const util = delta(hybrid.utilisation, baseline.utilisation, false);
  const thru = delta(hybrid.throughput, baseline.throughput, false);
  if (!wait) return null;

  let headline;
  const minutes = fmt(Math.abs(wait.d));
  if (wait.better) {
    headline = `Hybrid reduced mean waiting time by ${minutes} minutes versus first-come-first-served.`;
  } else if (wait.worse) {
    headline = `Hybrid mean waiting time was ${minutes} minutes higher than first-come-first-served.`;
  } else {
    headline = "Mean waiting time was essentially unchanged versus first-come-first-served.";
  }

  const extras = [];
  if (util) extras.push(`${util.better ? "higher" : util.worse ? "lower" : "similar"} utilisation`);
  if (thru) extras.push(`${thru.better ? "higher" : thru.worse ? "lower" : "similar"} throughput`);

  return (
    <aside className={`insight ${wait.better ? "better" : wait.worse ? "worse" : ""}`}>
      <p className="insight-kicker">Head-to-head</p>
      <p className="insight-title">{headline}</p>
      {extras.length > 0 && (
        <p className="insight-meta">{kind === "summary" ? "Each policy run on its own simulated patients" : "Same patient list under both policies"} · {extras.join(" · ")}</p>
      )}
    </aside>
  );
}

function StatusDot({ status }) {
  return <span className={`status-dot status-${status}`} aria-hidden="true" />;
}

function triageClass(level) {
  const key = String(level || "").toUpperCase();
  if (key.includes("EMERGENCY")) return "triage-emergency";
  if (key.includes("URGENT")) return "triage-urgent";
  if (key.includes("ROUTINE")) return "triage-routine";
  return "triage-none";
}

export default function App() {
  const [info, setInfo] = useState(null);
  const [hospitalName, setHospitalName] = useState("");
  const [mode, setMode] = useState("csv");
  const [useSample, setUseSample] = useState(false);
  const [files, setFiles] = useState({ patients: null, workbook: null, config: null, historical: null });
  const [form, setForm] = useState(EMPTY_FORM);
  const [preview, setPreview] = useState(null);
  const [previewing, setPreviewing] = useState(false);
  const [status, setStatus] = useState("ready");
  const [logs, setLogs] = useState([]);
  const [result, setResult] = useState(null);
  const [jobId, setJobId] = useState(null);
  const [error, setError] = useState("");
  const [patientFilter, setPatientFilter] = useState("hybrid");
  const [query, setQuery] = useState("");
  const [logOpen, setLogOpen] = useState(true);
  const [themePref, setThemePref] = useState(getThemePref);
  const [page, setPage] = useState(() => (window.location.hash.replace(/^#\/?/, "") === "results" ? "results" : "setup"));
  const logRef = useRef(null);
  const unsubscribeRef = useRef(null);

  function goPage(next) {
    setPage(next);
    const hash = next === "results" ? "#/results" : "#/setup";
    if (window.location.hash !== hash) window.location.hash = hash;
  }

  useEffect(() => {
    applyTheme(themePref);
    saveThemePref(themePref);
    if (themePref !== "system") return undefined;
    return subscribeSystemTheme(() => applyTheme("system"));
  }, [themePref]);

  useEffect(() => {
    fetchInfo()
      .then((data) => {
        setInfo(data);
        setForm({
          number_of_doctors: String(data.defaults.number_of_doctors),
          clinic_duration: String(data.defaults.clinic_duration),
          booking_grace_period: String(data.defaults.booking_grace_period),
          time_slot_duration: String(data.defaults.time_slot_duration),
          simulation_replications: String(data.defaults.simulation_replications),
        });
      })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [logs, logOpen]);

  useEffect(() => {
    if (!info || useSample) return;
    if (!files.patients && !files.workbook && !files.config && !files.historical) return;
    runPreview(false);
  }, [files.patients, files.workbook, files.config, files.historical, mode, info, useSample]);

  useEffect(() => () => unsubscribeRef.current?.(), []);

  useEffect(() => {
    const onHash = () => {
      const next = window.location.hash.replace(/^#\/?/, "") === "results" ? "results" : "setup";
      setPage(next);
    };
    window.addEventListener("hashchange", onHash);
    if (!window.location.hash) window.location.hash = "#/setup";
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const needsWorkbook = mode === "calibrate" || mode === "trace";
  const needsPatients = mode === "csv";
  const showClinicForm = mode === "csv" || mode === "auto";
  const running = status === "running";

  function setFile(key, file) {
    setUseSample(false);
    setFiles((current) => ({ ...current, [key]: file }));
    setPreview(null);
  }

  function onMode(next) {
    if (running) return;
    setMode(next);
    setUseSample(false);
    setFiles({ patients: null, workbook: null, config: null, historical: null });
    setPreview(null);
    setResult(null);
    setError("");
    setStatus("ready");
  }

  async function runPreview(nextUseSample = useSample) {
    if (!info) {
      setError("The app is still connecting to the server. Wait a moment, then try Preview again.");
      return;
    }
    if (!nextUseSample) {
      if (needsWorkbook && !files.workbook) {
        setError("Choose an Excel workbook first, or load the built-in sample.");
        return;
      }
      if (needsPatients && !files.patients && !files.config && !files.historical) {
        setError("Choose a patient_input.csv first, or load the built-in sample.");
        return;
      }
    }
    const body = new FormData();
    body.append("mode", mode);
    body.append("use_sample", nextUseSample ? "true" : "false");
    if (!nextUseSample) {
      if (files.patients) body.append("patients", files.patients);
      if (files.workbook) body.append("workbook", files.workbook);
      if (files.config) body.append("config", files.config);
      if (files.historical) body.append("historical", files.historical);
    }
    setPreviewing(true);
    try {
      const data = await previewFiles(body);
      setPreview(data);
      if (data.config_values) {
        const loaded = {};
        for (const [key, value] of Object.entries(data.config_values)) {
          loaded[key] = String(value);
        }
        setForm((current) => ({ ...current, ...loaded }));
      }
      if (data.issues?.length) setError(data.issues.join(" "));
      else setError("");
    } catch (err) {
      setPreview(null);
      setError(err.message);
    } finally {
      setPreviewing(false);
    }
  }

  function loadSample() {
    if (running) return;
    setUseSample(true);
    setFiles({ patients: null, workbook: null, config: null, historical: null });
    setResult(null);
    runPreview(true);
  }

  async function onRun() {
    setError("");
    setResult(null);
    setLogs([]);
    unsubscribeRef.current?.();

    if (!useSample) {
      if (needsWorkbook && !files.workbook) {
        setError("Choose an Excel workbook, or load the built-in sample.");
        return;
      }
      if (needsPatients && !files.patients) {
        setError("Choose a patient_input.csv, or load the built-in sample.");
        return;
      }
    }

    const body = new FormData();
    body.append("mode", mode);
    body.append("hospital_name", hospitalName);
    body.append("use_sample", useSample ? "true" : "false");
    Object.entries(form).forEach(([key, value]) => body.append(key, value));
    if (!useSample) {
      if (files.patients) body.append("patients", files.patients);
      if (files.workbook) body.append("workbook", files.workbook);
      if (files.config) body.append("config", files.config);
      if (files.historical) body.append("historical", files.historical);
    }

    setStatus("running");
    setLogOpen(true);
    goPage("results");
    try {
      const { job_id: id } = await startJob(body);
      setJobId(id);
      unsubscribeRef.current = subscribeJob(id, {
        onLog: (line) => setLogs((current) => [...current, line]),
        onDone: async () => {
          try {
            const payload = await fetchResult(id);
            setResult(payload);
            setStatus("done");
          } catch (err) {
            setError(err.message);
            setStatus("error");
          }
        },
        onError: (message, traceback) => {
          setError(message);
          if (traceback) setLogs((current) => [...current, traceback]);
          setStatus("error");
        },
      });
    } catch (err) {
      setError(err.message);
      setStatus("error");
    }
  }

  const patients = useMemo(() => {
    if (!result?.patients) return [];
    return result.patients.filter((row) => {
      if (patientFilter !== "all" && row.scenario !== patientFilter) return false;
      if (!query) return true;
      const hay = `${row.patient_id} ${row.triage_level || ""} ${row.queue_type || ""}`.toLowerCase();
      return hay.includes(query.toLowerCase());
    });
  }, [result, patientFilter, query]);

  const comparison = result?.comparison || {};
  const templates = (info?.templates || []).filter(
    (item) => item.mode === mode || (mode === "auto" && item.mode === "csv"),
  );
  const clinicLabel = hospitalName.trim() || result?.hospital_name || "Untitled clinic";

  return (
    <div className="app">
      <a className="skip" href="#/results">Skip to results</a>
      <header className="topbar">
        <div className="topbar-brand">
          <span className="logo" aria-hidden="true">
            <svg viewBox="0 0 32 32">
              <rect width="32" height="32" rx="8" />
              <path d="M14 7h4v6h6v4h-6v6h-4v-6H8v-4h6z" />
            </svg>
          </span>
          <div>
            <p className="brand-kicker">Dissertation simulation</p>
            <h1>Hybrid scheduling framework</h1>
          </div>
        </div>
        <nav className="topbar-nav" aria-label="Pages">
          <button
            type="button"
            className={page === "setup" ? "active" : ""}
            aria-current={page === "setup" ? "page" : undefined}
            onClick={() => goPage("setup")}
          >
            Hospital data
          </button>
          <button
            type="button"
            className={page === "results" ? "active" : ""}
            aria-current={page === "results" ? "page" : undefined}
            onClick={() => goPage("results")}
            disabled={status === "ready" && !result}
          >
            Results
          </button>
        </nav>
        <div className="topbar-actions">
          <ThemeSwitch pref={themePref} onPref={setThemePref} />
          <div className="topbar-meta">
            <p className="topbar-status">
              <StatusDot status={status} />
              {status === "ready" && "Ready to compare"}
              {status === "running" && "Simulation running"}
              {status === "done" && "Comparison complete"}
              {status === "error" && "Run failed"}
            </p>
            <p className="topbar-note">Hybrid vs FCFS · same SimPy engine as the desktop runner</p>
          </div>
        </div>
      </header>

      <div className={`page page-${page}`}>
        <main className="layout">
          {page === "setup" && (
          <section className="panel setup" aria-labelledby="setup-title">
            <div className="setup-scroll">
            <div className="panel-head">
              <p className="eyebrow">Setup</p>
              <h2 id="setup-title">Hospital data</h2>
              <p className="panel-lede">
                Upload a clinic day — or generate a synthetic demo — then run the comparison. Results open on the next
                page.
              </p>
            </div>

            <div className="step">
              <h3>
                <span>1</span>
                Clinic
              </h3>
              <label className="field">
                <span>Hospital or clinic name</span>
                <input
                  value={hospitalName}
                  disabled={running}
                  onChange={(event) => setHospitalName(event.target.value)}
                  placeholder="e.g. Teaching Hospital Karapitiya OPD"
                />
              </label>
            </div>

            <div className="step">
              <h3>
                <span>2</span>
                How will you provide the day?
              </h3>
              <div className="mode-grid">
                {(info?.modes || []).map((item) => (
                  <button
                    type="button"
                    key={item.id}
                    className={mode === item.id ? "mode-card active" : "mode-card"}
                    onClick={() => onMode(item.id)}
                    disabled={running}
                    aria-pressed={mode === item.id}
                  >
                    <span className="mode-icon">{MODE_ICONS[item.id]}</span>
                    <span className="mode-copy">
                      <strong>{item.label}</strong>
                      <span>{item.blurb}</span>
                    </span>
                  </button>
                ))}
              </div>

              <div className="sample-row">
                <button type="button" className="ghost" onClick={loadSample} disabled={running || mode === "auto"}>
                  Load built-in sample
                </button>
                {useSample && mode !== "auto" && (
                  <span className="pill">
                    <IconCheck />
                    Using sample files
                  </span>
                )}
                {mode === "auto" && (
                  <span className="hint">Demo mode generates patients from the clinic settings below. No file required.</span>
                )}
              </div>
            </div>

            {(needsPatients || needsWorkbook) && !useSample && (
              <div className="step">
                <h3>
                  <span>3</span>
                  Files
                </h3>
                {needsPatients && (
                  <div className="uploads">
                    <FileField
                      label="Patient list"
                      accept=".csv,text/csv"
                      file={files.patients}
                      disabled={running}
                      onFile={(file) => setFile("patients", file)}
                      hint="Required columns: patient_id, arrival_time, has_booking, appointment_time, check_in_time, triage_level, service_time."
                    />
                    <FileField
                      label="Clinic settings CSV"
                      accept=".csv,text/csv"
                      file={files.config}
                      disabled={running}
                      onFile={(file) => setFile("config", file)}
                      optional
                      hint="If you skip this, the clinic settings form is used instead."
                    />
                    <FileField
                      label="Historical arrivals"
                      accept=".csv,text/csv"
                      file={files.historical}
                      disabled={running}
                      onFile={(file) => setFile("historical", file)}
                      optional
                      hint="30-minute bins for the forecasting pipeline. Not required for replay."
                    />
                    <button type="button" className="ghost" onClick={() => runPreview(false)} disabled={running || previewing}>
                      {previewing ? "Previewing…" : "Preview files"}
                    </button>
                    {error && needsPatients && (
                      <p className="error" role="alert">
                        {error}
                      </p>
                    )}
                  </div>
                )}
                {needsWorkbook && (
                  <div className="uploads">
                    <FileField
                      label="Excel workbook"
                      accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                      file={files.workbook}
                      disabled={running}
                      onFile={(file) => setFile("workbook", file)}
                      hint={
                        mode === "calibrate"
                          ? "Calibration_Data workbook: hourly arrivals, triage mix, consultation times, bookings, doctors."
                          : "Patient_Log workbook: one row per patient plus the doctor roster."
                      }
                    />
                    <button type="button" className="ghost" onClick={() => runPreview(false)} disabled={running || previewing}>
                      {previewing ? "Previewing…" : "Preview workbook"}
                    </button>
                    {error && needsWorkbook && (
                      <p className="error" role="alert">
                        {error}
                      </p>
                    )}
                  </div>
                )}
              </div>
            )}

            {preview?.patients && (
              <p className="preview-line">
                <IconCheck />
                {preview.patients.rows} patients · {preview.patients.columns.length} columns
                {preview.config_values ? " · clinic settings loaded into the form" : ""}
              </p>
            )}
            {preview?.sheets && (
              <div className="preview-line preview-sheets">
                <p>
                  <IconCheck />
                  Workbook read successfully
                  {preview.files?.workbook ? ` · ${preview.files.workbook}` : ""}
                </p>
                <ul>
                  {Object.entries(preview.sheets).map(([name, meta]) => (
                    <li key={name}>
                      <strong>{name}</strong>
                      <span>{meta.rows} row{meta.rows === 1 ? "" : "s"}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {showClinicForm && (
              <div className="step">
                <h3>
                  <span>{useSample || mode === "auto" ? "3" : "4"}</span>
                  Clinic settings
                </h3>
                <div className="form-grid">
                  {[
                    ["number_of_doctors", "Doctors"],
                    ["clinic_duration", "Day length (min)"],
                    ["booking_grace_period", "Grace period (min)"],
                    ["time_slot_duration", "Slot length (min)"],
                    ["simulation_replications", mode === "auto" ? "Replications" : "Replications (supplied day)"],
                  ].map(([key, label]) => (
                    <label key={key} className="field">
                      <span>{label}</span>
                      <input
                        type="number"
                        min="1"
                        value={form[key]}
                        disabled={running}
                        onChange={(event) => setForm((current) => ({ ...current, [key]: event.target.value }))}
                      />
                    </label>
                  ))}
                </div>
                {mode === "csv" && (
                  <p className="hint">
                    CSV replay always uses this one supplied day. Replications is stored for consistency with Auto mode;
                    it does not repeat the day.
                  </p>
                )}
              </div>
            )}

            {templates.length > 0 && mode !== "auto" && (
              <div className="templates">
                <p>Blank templates</p>
                <div>
                  {templates.map((item) => (
                    <a key={item.id} href={templateUrl(item.id)}>
                      {item.label}
                    </a>
                  ))}
                </div>
              </div>
            )}
            </div>

            <div className="run-wrap">
              <button type="button" className="run" onClick={onRun} disabled={running || !info}>
                {running && <span className="spinner" aria-hidden="true" />}
                {running ? "Running simulation…" : "Run hybrid vs FCFS"}
              </button>
              <p className="run-note">
                A single supplied day usually finishes in a few seconds. Calibration mode runs many replications and takes longer.
              </p>
              {error && (
                <p className="error" role="alert">
                  {error}
                </p>
              )}
            </div>
          </section>
          )}

          {page === "results" && (
          <section className="panel results" id="results" aria-labelledby="results-title">
            {running && (
              <div className="progress" aria-hidden="true">
                <span />
              </div>
            )}
            <div className="results-head">
              <div>
                <p className={`status status-${status}`}>
                  <StatusDot status={status} />
                  {status === "ready" && "Ready"}
                  {status === "running" && "Running"}
                  {status === "done" && `Done in ${fmt(result?.elapsed_seconds, 2)} s`}
                  {status === "error" && "Failed"}
                </p>
                <h2 id="results-title">{result ? result.hospital_name || clinicLabel : "Results"}</h2>
                {result && (
                  <p className="hint">
                    {result.kind === "summary"
                      ? `Mean across ${result.n_replications} replications, with 95% confidence intervals where shown.`
                      : "Single day from the supplied patient list, replayed under each policy. No confidence interval."}
                    {" "}
                    {result.n_doctors} doctors · {fmt(result.clinic_duration, 0)}-minute day
                  </p>
                )}
              </div>
              {jobId && result && (
                <div className="downloads">
                  <button type="button" className="ghost" onClick={() => goPage("setup")}>
                    Edit hospital data
                  </button>
                  <a href={downloadUrl(jobId, "summary")}>Summary CSV</a>
                  <a href={downloadUrl(jobId, "patients")}>Patient CSV</a>
                </div>
              )}
              {!result && (
                <div className="downloads">
                  <button type="button" className="ghost" onClick={() => goPage("setup")}>
                    Back to hospital data
                  </button>
                </div>
              )}
            </div>

            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}

            {!result && (
              <div className="empty">
                <div className="empty-visual" aria-hidden="true">
                  <span>1</span>
                  <span>2</span>
                  <span>3</span>
                </div>
                <p className="empty-title">
                  {running ? "Replaying the clinic day under both policies" : "No comparison yet"}
                </p>
                <p>
                  {running
                    ? "The same engine as the command-line runners is executing in the background. The process log below streams live."
                    : "Fill in hospital data on the previous page, then run hybrid versus first-come-first-served. This page shows the comparison when the run finishes."}
                </p>
              </div>
            )}

            {result && (
              <>
                <Insight comparison={comparison} kind={result?.kind} />
                <div className="kpi-row">
                  <Kpi
                    label="Mean wait"
                    hybrid={comparison.hybrid?.mean_wait}
                    baseline={comparison.baseline?.mean_wait}
                    unit="min"
                    lowerIsBetter
                    ciLow={comparison.hybrid?.mean_wait_ci_low}
                    ciHigh={comparison.hybrid?.mean_wait_ci_high}
                  />
                  <Kpi
                    label="Doctor utilisation"
                    hybrid={comparison.hybrid?.utilisation}
                    baseline={comparison.baseline?.utilisation}
                    format={fmtPct}
                  />
                  <Kpi
                    label="Throughput"
                    hybrid={comparison.hybrid?.throughput}
                    baseline={comparison.baseline?.throughput}
                    format={(value) => fmt(value, 0)}
                    unit="pts"
                  />
                  <Kpi
                    label="Bookings honoured"
                    hybrid={comparison.hybrid?.pct_bookings_honoured}
                    baseline={comparison.baseline?.pct_bookings_honoured}
                    format={fmtPct}
                  />
                </div>
                <ComparisonCharts comparison={comparison} />
                <div className="chart-row">
                  <TriageChart rows={result.wait_by_triage} />
                </div>
                <HistogramChart rows={result.wait_histogram} />

                <div className="table-toolbar">
                  <h3>Patient-level results</h3>
                  <div>
                    <select value={patientFilter} onChange={(event) => setPatientFilter(event.target.value)}>
                      <option value="hybrid">Hybrid</option>
                      <option value="baseline">FCFS baseline</option>
                      <option value="all">Both</option>
                    </select>
                    <input
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      placeholder="Search id, triage, queue"
                    />
                  </div>
                </div>
                <p className="hint">
                  Showing {patients.length} of {result.patient_count} stored rows
                  {result.patient_count > result.patients.length
                    ? " (first 400 in the table — download CSV for the full set)"
                    : ""}
                  .
                </p>
                <div className="table-wrap">
                  {patients.length === 0 ? (
                    <p className="table-empty">No patients match this filter.</p>
                  ) : (
                    <table>
                      <thead>
                        <tr>
                          <th>Scenario</th>
                          <th>Patient</th>
                          <th>Triage</th>
                          <th>Queue</th>
                          <th>Arrive</th>
                          <th>Wait</th>
                          <th>Booked</th>
                          <th>Forfeit</th>
                        </tr>
                      </thead>
                      <tbody>
                        {patients.slice(0, 120).map((row, index) => (
                          <tr key={`${row.scenario}-${row.patient_id}-${index}`}>
                            <td>
                              <span className={`chip scenario-${row.scenario}`}>
                                {row.scenario === "hybrid" ? "Hybrid" : "FCFS"}
                              </span>
                            </td>
                            <td>{row.patient_id}</td>
                            <td>
                              <span className={`chip ${triageClass(row.triage_level)}`}>
                                {row.triage_level || "—"}
                              </span>
                            </td>
                            <td>{row.queue_type || "—"}</td>
                            <td>{fmt(row.arrival_time)}</td>
                            <td>{fmt(row.wait_time)}</td>
                            <td>{row.has_booking ? "Yes" : "No"}</td>
                            <td>
                              <span className={row.booking_forfeited ? "forfeit-yes" : ""}>
                                {row.booking_forfeited ? "Yes" : "No"}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              </>
            )}

            <div className={`log-block ${logOpen ? "open" : ""}`}>
              <button
                type="button"
                className="log-toggle"
                onClick={() => setLogOpen((open) => !open)}
                aria-expanded={logOpen}
              >
                <h3>Process log</h3>
                <span>
                  {logs.length ? `${logs.length} lines` : "Idle"}
                  {running && " · live"}
                </span>
              </button>
              {logOpen && (
                <pre ref={logRef} aria-live="polite">
                  {logs.length ? logs.join("\n") : "Log output appears here once a run starts."}
                </pre>
              )}
            </div>
          </section>
          )}
        </main>

        <footer className="footer">
          <p>
            Research interface for comparing hybrid outpatient scheduling with first-come-first-served. Sample files are
            synthetic. This is not a clinical decision system.
          </p>
        </footer>
      </div>
    </div>
  );
}
