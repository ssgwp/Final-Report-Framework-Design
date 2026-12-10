"""
HTTP API + static host for the React hospital-testing UI.

Wraps the same run_experiments / run_from_excel / run_from_csv functions as
the desktop UI (simulation_ui.py) and the CLI scripts -- one simulation
engine, a browser front end so any hospital can try the framework against
its own files.

Usage:
    python start_web.py
    python -m uvicorn web_api:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import asyncio
import gc
import io
import json
import logging
import math
import shutil
import threading
import time
import traceback
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from simulation import config


def _patch_stdio_logging() -> None:
    """Windows consoles (and Cursor's terminal) can raise OSError 22 when
    logging.StreamHandler.flush() runs. Uvicorn then prints a full
    'Logging error' traceback. During a job we redirect stderr into the
    run log, so that traceback showed up in the UI even though the
    simulation itself succeeded. Swallow the flush failure and stop
    logging from dumping handleError() traces."""
    logging.raiseExceptions = False
    if getattr(logging.StreamHandler.flush, "_hybrid_safe", False):
        return

    _flush = logging.StreamHandler.flush
    _emit = logging.StreamHandler.emit

    def flush(self):  # noqa: ANN001
        try:
            _flush(self)
        except OSError:
            pass

    def emit(self, record):  # noqa: ANN001
        try:
            _emit(self, record)
        except OSError:
            pass

    flush._hybrid_safe = True  # type: ignore[attr-defined]
    logging.StreamHandler.flush = flush  # type: ignore[method-assign]
    logging.StreamHandler.emit = emit  # type: ignore[method-assign]


_patch_stdio_logging()

PROJECT_ROOT = Path(__file__).parent
DATA_INPUT_DIR = PROJECT_ROOT / "data_input"
WEB_DIST = PROJECT_ROOT / "web" / "dist"
MAX_UPLOAD_BYTES = 15 * 1024 * 1024

_CONFIG_ATTRS = [
    "N_DOCTORS", "SIM_DURATION_MINUTES", "MEAN_INTERARRIVAL_WALKIN", "BOOKED_FRACTION",
    "CONSULT_MEAN_MINUTES", "CONSULT_SD_MINUTES", "TRIAGE_MIX", "GRACE_PERIOD_MINUTES",
    "SLOT_WINDOW_LENGTH_MINUTES", "TARGET_HOURLY_ARRIVAL_RATE",
    "WALKIN_HOURLY_WEIGHTS", "BASELINE_UNSCHEDULED_BOOKINGS",
    "SLOT_CAPACITY_BUFFER_FACTOR", "DOCTOR_CALL_IN_DELAY_MINUTES",
    "LATE_ARRIVAL_NOISE_SD_MINUTES", "LATE_ARRIVAL_NOISE_CLIP_MINUTES",
    "N_REPLICATIONS",
]

SAMPLE_FILES = {
    "calibrate": {"workbook": DATA_INPUT_DIR / "Calibration_Data_Sample.xlsx"},
    "trace": {"workbook": DATA_INPUT_DIR / "Patient_Log_Sample.xlsx"},
    "csv": {
        "patients": DATA_INPUT_DIR / "patient_input_sample.csv",
        "config": DATA_INPUT_DIR / "hospital_config_sample.csv",
        "historical": DATA_INPUT_DIR / "historical_arrivals_sample.csv",
    },
}

TEMPLATES = [
    {"id": "patient_input_template.csv", "label": "Patient list (CSV)", "mode": "csv"},
    {"id": "hospital_config_template.csv", "label": "Clinic settings (CSV)", "mode": "csv"},
    {"id": "historical_arrivals_template.csv", "label": "Historical arrivals (CSV, optional)", "mode": "csv"},
    {"id": "Calibration_Data_Template.xlsx", "label": "Calibration workbook (Excel)", "mode": "calibrate"},
    {"id": "Patient_Log_Template.xlsx", "label": "Patient log workbook (Excel)", "mode": "trace"},
]


def _capture_config_defaults() -> dict:
    snapshot = {}
    for name in _CONFIG_ATTRS:
        value = getattr(config, name)
        if isinstance(value, dict):
            snapshot[name] = dict(value)
        elif isinstance(value, tuple):
            snapshot[name] = tuple(value)
        else:
            snapshot[name] = value
    return snapshot


def _restore_config(snapshot: dict) -> None:
    for name, value in snapshot.items():
        if isinstance(value, dict):
            setattr(config, name, dict(value))
        elif isinstance(value, tuple):
            setattr(config, name, tuple(value))
        else:
            setattr(config, name, value)


_ORIGINAL_CONFIG = _capture_config_defaults()
_RUN_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()


class QueueWriter:
    def __init__(self, job: dict):
        self._job = job
        self._buffer = ""

    def write(self, text: str) -> int:
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._job["logs"].append(line.replace("\r", ""))
        return len(text)

    def flush(self) -> None:
        if self._buffer:
            self._job["logs"].append(self._buffer.replace("\r", ""))
            self._buffer = ""

    def isatty(self) -> bool:
        return False

    @property
    def encoding(self) -> str:
        return "utf-8"


app = FastAPI(title="Hybrid Scheduling Framework", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _df_records(df: Optional[pd.DataFrame]) -> list:
    if df is None or len(df) == 0:
        return []
    return json.loads(df.to_json(orient="records"))


def _pick(row: dict, *keys: str):
    for key in keys:
        if key in row and row[key] is not None:
            value = row[key]
            if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                continue
            return value
    return None


def _compact_comparison(metrics_df: pd.DataFrame) -> dict:
    out = {}
    for row in _df_records(metrics_df):
        scenario = row.get("scenario")
        if not scenario:
            continue
        out[scenario] = {
            "mean_wait": _pick(row, "mean_wait_mean", "mean_wait"),
            "median_wait": _pick(row, "median_wait_mean", "median_wait"),
            "throughput": _pick(row, "throughput_mean", "throughput"),
            "utilisation": _pick(row, "doctor_utilisation_mean", "doctor_utilisation"),
            "pct_bookings_honoured": _pick(row, "pct_bookings_honoured_mean", "pct_bookings_honoured"),
            "mean_wait_emergency": _pick(row, "mean_wait_emergency_mean", "mean_wait_emergency"),
            "mean_wait_urgent": _pick(row, "mean_wait_urgent_mean", "mean_wait_urgent"),
            "mean_wait_routine": _pick(row, "mean_wait_routine_mean", "mean_wait_routine"),
            "mean_wait_ci_low": _pick(row, "mean_wait_ci_low"),
            "mean_wait_ci_high": _pick(row, "mean_wait_ci_high"),
            "n_replications": _pick(row, "n_replications"),
        }
    return out


def _wait_by_triage(patient_df: pd.DataFrame) -> list:
    if patient_df is None or len(patient_df) == 0 or "triage_level" not in patient_df.columns:
        return []
    grouped = (
        patient_df.groupby(["scenario", "triage_level"], dropna=False)["wait_time"]
        .mean()
        .reset_index()
        .rename(columns={"wait_time": "mean_wait"})
    )
    return _df_records(grouped)


def _wait_histogram(patient_df: pd.DataFrame, bin_width: float = 5.0) -> list:
    if patient_df is None or len(patient_df) == 0:
        return []
    waits = patient_df["wait_time"].dropna()
    if waits.empty:
        return []
    max_wait = float(waits.max())
    n_bins = max(1, int(math.ceil(max_wait / bin_width)) + 1)
    rows = []
    for i in range(n_bins):
        start = i * bin_width
        end = start + bin_width
        row = {"bin_start": start, "bin_end": end, "label": f"{int(start)}–{int(end)}"}
        for scenario, group in patient_df.groupby("scenario"):
            count = int(((group["wait_time"] >= start) & (group["wait_time"] < end)).sum())
            if i == n_bins - 1:
                count = int((group["wait_time"] >= start).sum())
            row[str(scenario)] = count
        rows.append(row)
    return rows


def _apply_form_overrides(fields: dict) -> None:
    mapping = {
        "number_of_doctors": ("N_DOCTORS", int),
        "clinic_duration": ("SIM_DURATION_MINUTES", float),
        "booking_grace_period": ("GRACE_PERIOD_MINUTES", float),
        "time_slot_duration": ("SLOT_WINDOW_LENGTH_MINUTES", float),
        "simulation_replications": ("N_REPLICATIONS", int),
    }
    for form_key, (attr, caster) in mapping.items():
        raw = fields.get(form_key)
        if raw is None or raw == "":
            continue
        setattr(config, attr, caster(raw))


def _write_config_csv(path: Path, fields: dict) -> None:
    defaults = {
        "number_of_doctors": config.N_DOCTORS,
        "clinic_duration": config.SIM_DURATION_MINUTES,
        "booking_grace_period": config.GRACE_PERIOD_MINUTES,
        "time_slot_duration": config.SLOT_WINDOW_LENGTH_MINUTES,
        "simulation_replications": config.N_REPLICATIONS,
    }
    rows = [
        ("number_of_doctors", fields.get("number_of_doctors") or defaults["number_of_doctors"],
         "doctors", "Number of doctors available"),
        ("clinic_duration", fields.get("clinic_duration") or defaults["clinic_duration"],
         "minutes", "Simulation operating period"),
        ("booking_grace_period", fields.get("booking_grace_period") or defaults["booking_grace_period"],
         "minutes", "Maximum late arrival allowed for booked patients"),
        ("time_slot_duration", fields.get("time_slot_duration") or defaults["time_slot_duration"],
         "minutes", "Duration of each appointment window"),
        ("simulation_replications", fields.get("simulation_replications") or defaults["simulation_replications"],
         "runs", "Number of experimental replications"),
    ]
    pd.DataFrame(rows, columns=["parameter", "value", "unit", "description"]).to_csv(path, index=False)


def _build_result(patient_df: pd.DataFrame, metrics_df: pd.DataFrame, kind: str,
                  hospital_name: str, elapsed: float, mode: str) -> dict:
    display = patient_df.head(400) if patient_df is not None else pd.DataFrame()
    return {
        "hospital_name": hospital_name or "Unnamed hospital",
        "mode": mode,
        "kind": kind,
        "elapsed_seconds": round(elapsed, 2),
        "comparison": _compact_comparison(metrics_df),
        "summary_rows": _df_records(metrics_df),
        "wait_by_triage": _wait_by_triage(patient_df),
        "wait_histogram": _wait_histogram(patient_df),
        "patients": _df_records(display),
        "patient_count": 0 if patient_df is None else int(len(patient_df)),
        "n_doctors": int(config.N_DOCTORS),
        "clinic_duration": float(config.SIM_DURATION_MINUTES),
        "grace_period": float(config.GRACE_PERIOD_MINUTES),
        "slot_duration": float(config.SLOT_WINDOW_LENGTH_MINUTES),
        "n_replications": int(config.N_REPLICATIONS) if kind == "summary" else 1,
    }


def _truthy(value: Optional[str]) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _form_fields(
    number_of_doctors: Optional[str],
    clinic_duration: Optional[str],
    booking_grace_period: Optional[str],
    time_slot_duration: Optional[str],
    simulation_replications: Optional[str],
) -> dict:
    return {
        "number_of_doctors": number_of_doctors,
        "clinic_duration": clinic_duration,
        "booking_grace_period": booking_grace_period,
        "time_slot_duration": time_slot_duration,
        "simulation_replications": simulation_replications,
    }


def _workbook_sheet_counts_from_bytes(data: bytes) -> dict:
    """Parse sheet names and row counts from an .xlsx already in memory."""
    with pd.ExcelFile(io.BytesIO(data), engine="openpyxl") as xl:
        counts: dict[str, dict[str, int]] = {}
        for name in xl.sheet_names:
            try:
                counts[name] = {"rows": int(len(xl.parse(name)))}
            except Exception:  # noqa: BLE001
                counts[name] = {"rows": 0}
        return counts


def _workbook_sheet_counts(path: Path) -> dict:
    """Read the .xlsx into memory so openpyxl never keeps a Windows file lock."""
    return _workbook_sheet_counts_from_bytes(Path(path).read_bytes())


def _remove_tree(path: Path) -> None:
    """Delete a temp upload folder. On Windows, openpyxl can keep the file
    mapped briefly after close; retry instead of failing the request."""
    if not path.exists():
        return
    gc.collect()
    for _ in range(10):
        try:
            shutil.rmtree(path)
            return
        except OSError:
            gc.collect()
            time.sleep(0.05)
    shutil.rmtree(path, ignore_errors=True)


async def _read_upload_bytes(upload: Optional[UploadFile], fallback_name: str) -> tuple[Optional[bytes], Optional[str]]:
    if upload is None:
        return None, None
    filename = Path(upload.filename or "").name or fallback_name
    try:
        data = await upload.read()
    finally:
        try:
            await upload.close()
        except Exception:
            pass
    if not data:
        return None, None
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"{filename} is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    return data, filename


async def _save_upload(upload: Optional[UploadFile], dest_dir: Path, fallback_name: str) -> Optional[Path]:
    data, filename = await _read_upload_bytes(upload, fallback_name)
    if not data or not filename:
        return None
    path = dest_dir / filename
    path.write_bytes(data)
    return path


def _job_or_404(job_id: str) -> dict:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, "Unknown job id")
    return job


@app.get("/api/info")
def api_info():
    return {
        "title": "Hybrid Scheduling Framework",
        "defaults": {
            "number_of_doctors": _ORIGINAL_CONFIG["N_DOCTORS"],
            "clinic_duration": _ORIGINAL_CONFIG["SIM_DURATION_MINUTES"],
            "booking_grace_period": _ORIGINAL_CONFIG["GRACE_PERIOD_MINUTES"],
            "time_slot_duration": _ORIGINAL_CONFIG["SLOT_WINDOW_LENGTH_MINUTES"],
            "simulation_replications": _ORIGINAL_CONFIG["N_REPLICATIONS"],
        },
        "templates": TEMPLATES,
        "modes": [
            {
                "id": "csv",
                "label": "Patient list (CSV)",
                "blurb": "Replay one supplied day from three plain CSV files. Best when a hospital can export a patient log.",
            },
            {
                "id": "trace",
                "label": "Patient log (Excel)",
                "blurb": "Replay one supplied day from a Patient Log workbook — same idea as CSV, spreadsheet format.",
            },
            {
                "id": "calibrate",
                "label": "Aggregate stats (Excel)",
                "blurb": "Recalibrate from hourly counts, triage mix, and a doctor roster, then run 30 stochastic days.",
            },
            {
                "id": "auto",
                "label": "Demo (synthetic)",
                "blurb": "No hospital files required. Runs the illustrative defaults so you can see the interface first.",
            },
        ],
    }


@app.get("/api/templates/{filename}")
def api_template(filename: str):
    allowed = {item["id"] for item in TEMPLATES}
    if filename not in allowed:
        raise HTTPException(404, "Unknown template")
    path = DATA_INPUT_DIR / filename
    if not path.exists():
        raise HTTPException(404, f"{filename} is not on disk. Run python data_input/build_templates.py for Excel templates.")
    return FileResponse(path, filename=filename)


@app.post("/api/preview")
async def api_preview(
    mode: str = Form(...),
    use_sample: str = Form("false"),
    patients: Optional[UploadFile] = File(None),
    workbook: Optional[UploadFile] = File(None),
    config_file: Optional[UploadFile] = File(None, alias="config"),
    historical: Optional[UploadFile] = File(None),
):
    from simulation import data_loader

    dest = PROJECT_ROOT / "web_uploads" / f"preview_{uuid.uuid4().hex[:8]}"
    dest.mkdir(parents=True, exist_ok=True)
    issues = []
    files = {}
    try:
        if _truthy(use_sample):
            sample = SAMPLE_FILES.get(mode, {})
            files = {key: str(path.name) for key, path in sample.items() if path.exists()}
            if mode == "csv":
                df = data_loader.read_patient_csv(SAMPLE_FILES["csv"]["patients"])
                cfg = data_loader.read_hospital_config_csv(SAMPLE_FILES["csv"]["config"])
                return {
                    "ok": True,
                    "source": "sample",
                    "files": files,
                    "patients": {"rows": int(len(df)), "columns": list(df.columns), "sample": _df_records(df.head(8))},
                    "config_values": {
                        "number_of_doctors": int(cfg["N_DOCTORS"]),
                        "clinic_duration": cfg["SIM_DURATION_MINUTES"],
                        "booking_grace_period": cfg["GRACE_PERIOD_MINUTES"],
                        "time_slot_duration": cfg["SLOT_WINDOW_LENGTH_MINUTES"],
                        "simulation_replications": int(cfg["N_REPLICATIONS"]),
                    },
                    "issues": issues,
                }
            if mode in {"calibrate", "trace"}:
                workbook_sample = sample.get("workbook")
                if workbook_sample is None or not Path(workbook_sample).exists():
                    raise HTTPException(
                        400,
                        "Sample Excel workbook is missing. Run python data_input/build_templates.py, then try again.",
                    )
                sheets = _workbook_sheet_counts(workbook_sample)
                return {"ok": True, "source": "sample", "files": files, "sheets": sheets, "issues": issues}
            return {"ok": True, "source": "sample", "files": files, "issues": issues}

        patient_path = await _save_upload(patients, dest, "patient_input.csv")
        workbook_bytes, workbook_name = await _read_upload_bytes(workbook, "workbook.xlsx")
        config_path = await _save_upload(config_file, dest, "hospital_config.csv")
        historical_path = await _save_upload(historical, dest, "historical_arrivals.csv")

        payload: dict[str, Any] = {"ok": True, "source": "upload", "files": {}, "issues": issues}

        if patient_path:
            payload["files"]["patients"] = patient_path.name
            try:
                df = data_loader.read_patient_csv(patient_path)
                payload["patients"] = {
                    "rows": int(len(df)),
                    "columns": list(df.columns),
                    "sample": _df_records(df.head(8)),
                }
            except Exception as exc:  # noqa: BLE001
                issues.append(str(exc))

        if config_path:
            payload["files"]["config"] = config_path.name
            try:
                cfg = data_loader.read_hospital_config_csv(config_path)
                payload["config_values"] = {
                    "number_of_doctors": int(cfg["N_DOCTORS"]),
                    "clinic_duration": cfg["SIM_DURATION_MINUTES"],
                    "booking_grace_period": cfg["GRACE_PERIOD_MINUTES"],
                    "time_slot_duration": cfg["SLOT_WINDOW_LENGTH_MINUTES"],
                    "simulation_replications": int(cfg["N_REPLICATIONS"]),
                }
            except Exception as exc:  # noqa: BLE001
                issues.append(str(exc))

        if historical_path:
            payload["files"]["historical"] = historical_path.name
            try:
                hist = data_loader.read_historical_arrivals_csv(historical_path)
                payload["historical"] = {"rows": int(len(hist)), "columns": list(hist.columns)}
            except Exception as exc:  # noqa: BLE001
                issues.append(str(exc))

        if workbook_bytes and workbook_name:
            payload["files"]["workbook"] = workbook_name
            try:
                payload["sheets"] = _workbook_sheet_counts_from_bytes(workbook_bytes)
            except Exception as exc:  # noqa: BLE001
                issues.append(str(exc))
        elif mode in {"calibrate", "trace"}:
            raise HTTPException(400, "Choose an Excel workbook first, or load the built-in sample.")

        payload["ok"] = len(issues) == 0
        return payload
    finally:
        _remove_tree(dest)


def _worker(job: dict) -> None:
    writer = QueueWriter(job)
    start = time.time()
    acquired = _RUN_LOCK.acquire(timeout=2)
    if not acquired:
        job["status"] = "error"
        job["error"] = "Another simulation is already running. Wait for it to finish, then try again."
        return
    try:
        with redirect_stdout(writer), redirect_stderr(writer):
            _restore_config(_ORIGINAL_CONFIG)
            mode = job["mode"]
            paths = job["paths"]
            fields = job["fields"]
            if mode == "auto":
                import run_experiments
                _apply_form_overrides(fields)
                patient_df, _, summary_df = run_experiments.main()
                result = _build_result(patient_df, summary_df, "summary", job["hospital_name"],
                                       time.time() - start, mode)
            elif mode == "calibrate":
                import run_from_excel
                patient_df, _, summary_df = run_from_excel.run_calibrated(str(paths["workbook"]))
                result = _build_result(patient_df, summary_df, "summary", job["hospital_name"],
                                       time.time() - start, mode)
            elif mode == "trace":
                import run_from_excel
                patient_df, replication_df = run_from_excel.run_trace(str(paths["workbook"]))
                result = _build_result(patient_df, replication_df, "single_day", job["hospital_name"],
                                       time.time() - start, mode)
            else:
                import run_from_csv
                cfg_path = Path(job["work_dir"]) / "hospital_config.csv"
                _write_config_csv(cfg_path, fields)
                patient_df, replication_df = run_from_csv.run_csv_replay(
                    str(paths["patients"]), str(cfg_path),
                    str(paths["historical"]) if paths.get("historical") else None)
                result = _build_result(patient_df, replication_df, "single_day", job["hospital_name"],
                                       time.time() - start, mode)
            writer.flush()
            job["result"] = result
            job["patient_csv"] = patient_df.to_csv(index=False)
            job["summary_csv"] = (summary_df if mode in {"auto", "calibrate"} else replication_df).to_csv(index=False)
            job["status"] = "done"
    except Exception as exc:  # noqa: BLE001
        writer.flush()
        job["status"] = "error"
        job["error"] = f"{type(exc).__name__}: {exc}"
        job["traceback"] = traceback.format_exc()
    finally:
        _restore_config(_ORIGINAL_CONFIG)
        _RUN_LOCK.release()
        work_dir = job.get("work_dir")
        if work_dir:
            _remove_tree(Path(work_dir))


@app.post("/api/jobs")
async def api_create_job(
    mode: str = Form(...),
    hospital_name: str = Form(""),
    use_sample: str = Form("false"),
    number_of_doctors: Optional[str] = Form(None),
    clinic_duration: Optional[str] = Form(None),
    booking_grace_period: Optional[str] = Form(None),
    time_slot_duration: Optional[str] = Form(None),
    simulation_replications: Optional[str] = Form(None),
    patients: Optional[UploadFile] = File(None),
    workbook: Optional[UploadFile] = File(None),
    config_file: Optional[UploadFile] = File(None, alias="config"),
    historical: Optional[UploadFile] = File(None),
):
    if mode not in {"auto", "calibrate", "trace", "csv"}:
        raise HTTPException(400, "mode must be auto, calibrate, trace, or csv")

    job_id = uuid.uuid4().hex[:12]
    work_dir = PROJECT_ROOT / "web_uploads" / job_id
    work_dir.mkdir(parents=True, exist_ok=True)
    fields = _form_fields(number_of_doctors, clinic_duration, booking_grace_period,
                          time_slot_duration, simulation_replications)
    sample = _truthy(use_sample)
    paths: dict[str, Optional[Path]] = {"patients": None, "workbook": None, "config": None, "historical": None}

    if sample:
        bundled = SAMPLE_FILES.get(mode, {})
        for key, path in bundled.items():
            if not path.exists():
                raise HTTPException(400, f"Sample file missing: {path.name}")
            paths[key] = path
    else:
        paths["patients"] = await _save_upload(patients, work_dir, "patient_input.csv")
        paths["workbook"] = await _save_upload(workbook, work_dir, "workbook.xlsx")
        paths["config"] = await _save_upload(config_file, work_dir, "hospital_config.csv")
        paths["historical"] = await _save_upload(historical, work_dir, "historical_arrivals.csv")

    if mode in {"calibrate", "trace"} and paths["workbook"] is None:
        raise HTTPException(400, "Upload an Excel workbook, or tick Use sample data.")
    if mode == "csv" and paths["patients"] is None:
        raise HTTPException(400, "Upload patient_input.csv, or tick Use sample data.")

    job = {
        "id": job_id,
        "status": "running",
        "mode": mode,
        "hospital_name": (hospital_name or "").strip() or "Unnamed hospital",
        "logs": [f"=== Starting run: mode={mode} hospital={hospital_name or 'Unnamed hospital'} ==="],
        "result": None,
        "error": None,
        "traceback": None,
        "paths": paths,
        "fields": fields,
        "work_dir": work_dir,
        "patient_csv": None,
        "summary_csv": None,
    }
    with _JOBS_LOCK:
        _JOBS[job_id] = job

    threading.Thread(target=_worker, args=(job,), daemon=True).start()
    return {"job_id": job_id, "status": "running"}


@app.get("/api/jobs/{job_id}")
def api_job_status(job_id: str):
    job = _job_or_404(job_id)
    return {
        "job_id": job_id,
        "status": job["status"],
        "error": job.get("error"),
        "log_count": len(job["logs"]),
    }


@app.get("/api/jobs/{job_id}/events")
async def api_job_events(job_id: str):
    job = _job_or_404(job_id)

    async def generate():
        sent = 0
        try:
            while True:
                logs = job["logs"]
                while sent < len(logs):
                    payload = json.dumps({"type": "log", "line": logs[sent]})
                    yield f"data: {payload}\n\n"
                    sent += 1
                if job["status"] == "done":
                    yield f"data: {json.dumps({'type': 'done'})}\n\n"
                    break
                if job["status"] == "error":
                    yield f"data: {json.dumps({'type': 'error', 'error': job.get('error'), 'traceback': job.get('traceback')})}\n\n"
                    break
                await asyncio.sleep(0.12)
        except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError, GeneratorExit):
            return

    return StreamingResponse(generate(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    })


@app.get("/api/jobs/{job_id}/result")
def api_job_result(job_id: str):
    job = _job_or_404(job_id)
    if job["status"] == "running":
        raise HTTPException(409, "Job is still running")
    if job["status"] == "error":
        raise HTTPException(400, job.get("error") or "Simulation failed")
    return job["result"]


@app.get("/api/jobs/{job_id}/download/{kind}")
def api_job_download(job_id: str, kind: str):
    job = _job_or_404(job_id)
    if job["status"] != "done":
        raise HTTPException(409, "Results are not ready")
    if kind == "summary":
        body = job.get("summary_csv") or ""
        filename = "summary.csv"
    elif kind == "patients":
        body = job.get("patient_csv") or ""
        filename = "patient_level.csv"
    else:
        raise HTTPException(404, "kind must be summary or patients")
    hospital = "".join(ch if ch.isalnum() or ch in "-_ " else "" for ch in job["hospital_name"]).strip().replace(" ", "_")
    download_name = f"{hospital or 'hospital'}_{filename}"
    return StreamingResponse(
        io.BytesIO(body.encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
    )


@app.get("/api/health")
def api_health():
    return {"ok": True}


if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST), html=True), name="spa")
else:
    @app.get("/")
    def api_root_hint():
        return {
            "ok": True,
            "message": "API is running. Build the React UI with `cd web && npm install && npm run build`, "
                       "or start the Vite dev server (`npm run dev` in web/) alongside this API.",
        }
