"""
Desktop UI (Tkinter, Python standard library only -- no extra install) for
choosing between the synthetic (simulation/config.py) simulation and the two
Excel-driven input modes (simulation/data_loader.py, run_from_excel.py),
running it, and watching progress and results without touching the command
line.

Usage:
    python simulation_ui.py
"""

import gc
import queue
import threading
import time
import traceback
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import pandas as pd

from simulation import config

# matplotlib (and its TkAgg backend) is imported lazily, after a splash
# window is already on screen -- see _load_matplotlib(). On a fresh
# environment this import alone can take several seconds (building its font
# cache, plus Windows Defender / antivirus scanning newly-touched DLLs), and
# it would otherwise run at module load time, before any window exists --
# meaning nothing appears on screen and the app looks frozen or missing.
plt = None
FigureCanvasTkAgg = None


def _load_matplotlib():
    global plt, FigureCanvasTkAgg
    if plt is not None:
        return
    import matplotlib
    matplotlib.use("TkAgg")
    import matplotlib.pyplot as _plt
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg as _FigureCanvasTkAgg
    plt = _plt
    FigureCanvasTkAgg = _FigureCanvasTkAgg


PROJECT_ROOT = Path(__file__).parent
DATA_INPUT_DIR = PROJECT_ROOT / "data_input"

_CONFIG_ATTRS = [
    "N_DOCTORS", "SIM_DURATION_MINUTES", "MEAN_INTERARRIVAL_WALKIN", "BOOKED_FRACTION",
    "CONSULT_MEAN_MINUTES", "CONSULT_SD_MINUTES", "TRIAGE_MIX", "GRACE_PERIOD_MINUTES",
    "SLOT_WINDOW_LENGTH_MINUTES", "TARGET_HOURLY_ARRIVAL_RATE",
    "WALKIN_HOURLY_WEIGHTS", "BASELINE_UNSCHEDULED_BOOKINGS",
    "SLOT_CAPACITY_BUFFER_FACTOR", "DOCTOR_CALL_IN_DELAY_MINUTES",
    "LATE_ARRIVAL_NOISE_SD_MINUTES", "LATE_ARRIVAL_NOISE_CLIP_MINUTES",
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
    """Resets simulation.config to a known-good snapshot before every run.
    Without this, running Calibrate then Auto in the same UI session would
    silently leave Auto using the previous run's calibrated values, since
    every module reads config.XXX live rather than at import time."""
    for name, value in snapshot.items():
        if isinstance(value, dict):
            setattr(config, name, dict(value))
        elif isinstance(value, tuple):
            setattr(config, name, tuple(value))
        else:
            setattr(config, name, value)


_ORIGINAL_CONFIG = _capture_config_defaults()

# Shared palette -- the same tokens used in generate_plots.py's charts and
# the web results dashboard, so all three deliverables read as one system.
BG = "#f4f6f8"
SURFACE = "#ffffff"
SURFACE_ALT = "#eef1f4"
BORDER = "#d8dee3"
TEXT = "#1b2430"
TEXT_SECONDARY = "#52606d"
TEXT_MUTED = "#8896a3"
ACCENT = "#1b5fad"
ACCENT_HOVER = "#164d8c"
ACCENT_SOFT = "#e5edf8"
BASELINE = "#b5651d"
GOOD = "#23794f"
GOOD_SOFT = "#e5f2ea"
BAD = "#b53a2c"
BAD_SOFT = "#fbeae8"

_STATUS_STYLES = {
    "neutral": (SURFACE_ALT, TEXT_SECONDARY),
    "running": (ACCENT_SOFT, ACCENT),
    "done": (GOOD_SOFT, GOOD),
    "error": (BAD_SOFT, BAD),
}

FONT_UI = ("Segoe UI", 10)
FONT_UI_BOLD = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI Semibold", 15)
FONT_SUBTITLE = ("Segoe UI", 9)
FONT_SECTION = ("Segoe UI", 10, "bold")
FONT_MONO = ("Consolas", 9)

# Results-table column labels: results_df columns come straight out of
# metrics.py (aggregate_replication / summarise_across_replications) as
# machine-friendly names like "mean_wait_emergency_ci_low" -- readable for
# code, not for a table header. _pretty_column() turns each into a short,
# human label instead of showing the raw column name verbatim.
_METRIC_LABELS = {
    "scenario": "Scenario",
    "n_replications": "Replications",
    "replication": "Day #",
    "rep": "Day #",
    "throughput": "Throughput",
    "mean_wait": "Mean wait (min)",
    "median_wait": "Median wait (min)",
    "doctor_utilisation": "Utilisation",
    "mean_wait_emergency": "Wait – Emergency (min)",
    "mean_wait_urgent": "Wait – Urgent (min)",
    "mean_wait_routine": "Wait – Routine (min)",
    "mean_wait_priority": "Wait – Priority queue (min)",
    "mean_wait_time_slot": "Wait – Time-slot queue (min)",
    "mean_wait_fcfs": "Wait – FCFS queue (min)",
    "pct_bookings_honoured": "Bookings honoured",
}

_STAT_SUFFIX_LABELS = [
    ("_ci_low", "95% CI low"),
    ("_ci_high", "95% CI high"),
    ("_std", "SD"),
    ("_mean", None),  # the primary value column for this metric -- shown without a qualifier
]


def _pretty_column(col: str) -> str:
    for suffix, stat_label in _STAT_SUFFIX_LABELS:
        if col.endswith(suffix):
            base = col[: -len(suffix)]
            base_label = _METRIC_LABELS.get(base, base.replace("_", " ").title())
            return base_label if stat_label is None else f"{base_label} – {stat_label}"
    return _METRIC_LABELS.get(col, col.replace("_", " ").title())


def _format_result_cell(val):
    """Show a dash for missing metrics (e.g. baseline has no time-slot queue)
    instead of the raw pandas 'nan' that reads as empty/broken data."""
    if val is None:
        return "—"
    try:
        if pd.isna(val):
            return "—"
    except (TypeError, ValueError):
        pass
    if isinstance(val, float):
        return f"{val:.3f}"
    return val


class QueueWriter:
    """File-like object: each write() is pushed onto a queue as a ('log', text)
    message, so print()/stderr output from the simulation code (which runs on
    a background thread) can be safely rendered on the Tk main thread."""

    def __init__(self, msg_queue: "queue.Queue"):
        self._queue = msg_queue
        self._buffer = ""

    def write(self, text: str) -> int:
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._queue.put(("log", line))
        return len(text)

    def flush(self) -> None:
        if self._buffer:
            self._queue.put(("log", self._buffer))
            self._buffer = ""


class SimulationUI(tk.Tk):
    MODES = [
        ("auto", "Auto (synthetic, config.py defaults)"),
        ("calibrate", "Manual sheet — Calibration workbook (Excel)"),
        ("trace", "Manual sheet — Patient Log (Excel, exact replay)"),
        ("csv", "Manual sheet — patient_input.csv (CSV, exact replay)"),
    ]

    def __init__(self):
        super().__init__()
        self.title("Hybrid Scheduling Framework — Simulation Runner")
        self.geometry("1100x800")
        self.minsize(900, 640)
        self.configure(bg=BG)
        self._maximize()

        self.mode_var = tk.StringVar(value="auto")
        self.file_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="Loading matplotlib…")
        self.csv_config_var = tk.StringVar(value="")
        self.csv_historical_var = tk.StringVar(value="")

        self._queue: "queue.Queue" = queue.Queue()
        self._worker_thread = None
        self._canvas = None
        self._poll_after_id = None
        self._csv_config_path = None
        self._csv_historical_path = None

        self._configure_style()
        self._build_layout()
        self._on_mode_change()
        self._set_status("Loading matplotlib…", "neutral")
        self.run_btn.state(["disabled"])  # re-enabled by main() once matplotlib has loaded
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _maximize(self):
        try:
            self.state("zoomed")  # Windows, and most X11 window managers
        except tk.TclError:
            # Fallback for window managers that don't support the 'zoomed'
            # state (e.g. some Linux WMs) -- size the window to fill the screen.
            w, h = self.winfo_screenwidth(), self.winfo_screenheight()
            self.geometry(f"{w}x{h}+0+0")

    # ------------------------------------------------------------ style ----
    def _configure_style(self):
        """'clam' is the only built-in ttk theme that actually honours colour
        overrides on Windows -- the native themes (vista/winnative) render
        via the OS theme engine and mostly ignore style.configure(), which is
        why the stock app looked like unstyled Tk regardless of what was set."""
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure(".", background=BG, foreground=TEXT, font=FONT_UI)
        style.configure("TFrame", background=BG)
        style.configure("Header.TFrame", background=ACCENT)
        style.configure("Card.TFrame", background=SURFACE)

        style.configure("TLabel", background=BG, foreground=TEXT, font=FONT_UI)
        style.configure("Muted.TLabel", background=BG, foreground=TEXT_MUTED, font=FONT_SUBTITLE)
        style.configure("Card.TLabel", background=SURFACE, foreground=TEXT, font=FONT_UI)
        style.configure("CardMuted.TLabel", background=SURFACE, foreground=TEXT_MUTED, font=FONT_SUBTITLE)
        style.configure("Header.TLabel", background=ACCENT, foreground="#ffffff", font=FONT_TITLE)
        style.configure("HeaderSub.TLabel", background=ACCENT, foreground="#d7e6f7", font=FONT_SUBTITLE)
        style.configure("SectionTitle.TLabel", background=BG, foreground=TEXT, font=FONT_SECTION)

        style.configure("Card.TLabelframe", background=SURFACE, bordercolor=BORDER,
                         relief="solid", borderwidth=1)
        style.configure("Card.TLabelframe.Label", background=SURFACE, foreground=TEXT_SECONDARY,
                         font=FONT_SECTION)

        style.configure("TRadiobutton", background=SURFACE, foreground=TEXT, font=FONT_UI, padding=(2, 5))
        style.map("TRadiobutton", background=[("active", SURFACE)], foreground=[("disabled", TEXT_MUTED)])

        style.configure("TEntry", fieldbackground=SURFACE, foreground=TEXT, bordercolor=BORDER,
                         lightcolor=BORDER, darkcolor=BORDER, relief="flat", padding=7)
        style.map("TEntry", fieldbackground=[("readonly", SURFACE_ALT)])

        style.configure("TButton", font=FONT_UI, padding=(12, 7), relief="flat",
                         background=SURFACE_ALT, foreground=TEXT, bordercolor=BORDER)
        style.map("TButton",
                  background=[("disabled", SURFACE_ALT), ("pressed", BORDER), ("active", "#e2e7eb")],
                  foreground=[("disabled", TEXT_MUTED)])

        style.configure("Accent.TButton", font=FONT_UI_BOLD, padding=(16, 9), relief="flat",
                         background=ACCENT, foreground="#ffffff")
        style.map("Accent.TButton",
                  background=[("disabled", "#a9c2df"), ("pressed", ACCENT_HOVER), ("active", ACCENT_HOVER)],
                  foreground=[("disabled", "#eef4fb")])

        # Tabs are plain tk.Label widgets (see _select_tab), not ttk.Notebook --
        # every ttk theme bakes in its own selected-tab sizing convention that
        # isn't fully overridable via style options, so no TNotebook style here.

        style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=TEXT,
                         rowheight=27, font=FONT_MONO, borderwidth=0)
        style.configure("Treeview.Heading", background=SURFACE_ALT, foreground=TEXT_SECONDARY,
                         font=("Segoe UI", 9, "bold"), relief="flat", padding=(6, 6))
        style.map("Treeview.Heading", background=[("active", "#e2e7eb")])
        style.map("Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", TEXT)])

        style.configure("TProgressbar", background=ACCENT, troughcolor=SURFACE_ALT,
                         bordercolor=SURFACE_ALT, lightcolor=ACCENT, darkcolor=ACCENT, thickness=6)

        style.configure("Vertical.TScrollbar", background=SURFACE_ALT, troughcolor=SURFACE,
                         bordercolor=SURFACE, arrowcolor=TEXT_MUTED, relief="flat")
        style.configure("Horizontal.TScrollbar", background=SURFACE_ALT, troughcolor=SURFACE,
                         bordercolor=SURFACE, arrowcolor=TEXT_MUTED, relief="flat")

    def _on_close(self):
        """Runs on the window-close button, and from main()'s KeyboardInterrupt
        handler. A still-running background worker is a daemon thread and gets
        killed with the process -- safe, since results/*.csv are only written
        after a run fully completes, so there's nothing to leave half-written.

        Two things need to happen *before* destroy(), or Tcl complains loudly
        once they next try to touch a widget that no longer exists:
        - stop Tk's own pending timers (the indeterminate progressbar's
          internal animation loop, and our self.after-based queue poll);
        - close and garbage-collect any embedded matplotlib chart. TkAgg's
          canvas holds tkinter.Image/PhotoImage objects with reference cycles
          that plain refcounting won't free immediately; if that cleanup gets
          deferred to interpreter shutdown (after Tcl is already gone), their
          __del__ raises 'main thread is not in main loop'. Forcing it here,
          while the interpreter is still alive, avoids that."""
        try:
            self.progress.stop()
        except tk.TclError:
            pass
        if self._poll_after_id is not None:
            try:
                self.after_cancel(self._poll_after_id)
            except (tk.TclError, ValueError):
                pass
            self._poll_after_id = None
        if self._canvas is not None:
            try:
                plt.close(self._canvas.figure)
            except Exception:
                pass
            self._canvas = None
        gc.collect()
        self.destroy()

    # ---------------------------------------------------------- layout ----
    def _set_status(self, text: str, kind: str = "neutral"):
        self.status_var.set(f"●  {text}")
        bg, fg = _STATUS_STYLES.get(kind, _STATUS_STYLES["neutral"])
        self.status_pill.configure(bg=bg, fg=fg)

    def _build_layout(self):
        # ---- header -------------------------------------------------------
        header = ttk.Frame(self, style="Header.TFrame", padding=(24, 16))
        header.pack(fill="x", side="top")
        ttk.Label(header, text="Simulation Runner", style="Header.TLabel").pack(anchor="w")
        ttk.Label(header, text="Hybrid scheduling framework vs. pure-FCFS baseline",
                  style="HeaderSub.TLabel").pack(anchor="w", pady=(2, 0))

        body = ttk.Frame(self, padding=18)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)

        # ---- data source card ----------------------------------------------
        control = ttk.LabelFrame(body, text="Data source", style="Card.TLabelframe", padding=16)
        control.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        control.columnconfigure(0, weight=1)

        for value, label in self.MODES:
            ttk.Radiobutton(control, text=label, value=value, variable=self.mode_var,
                             command=self._on_mode_change).pack(anchor="w")

        file_row = ttk.Frame(control, style="Card.TFrame")
        file_row.pack(fill="x", pady=(12, 0))
        ttk.Label(file_row, text="File", style="Card.TLabel").pack(side="left")
        self.file_entry = ttk.Entry(file_row, textvariable=self.file_var, state="readonly")
        self.file_entry.pack(side="left", fill="x", expand=True, padx=10)
        self.browse_btn = ttk.Button(file_row, text="Browse…", command=self._browse_file)
        self.browse_btn.pack(side="left")

        # Only shown for CSV mode: hospital_config.csv (required) and
        # historical_arrivals.csv (optional) are auto-filled by matching the
        # patient_input.csv filename suffix, but each also has its own
        # Browse… so you can pick a differently-named file directly instead.
        self.csv_sibling_frame = ttk.Frame(control, style="Card.TFrame")

        config_row = ttk.Frame(self.csv_sibling_frame, style="Card.TFrame")
        config_row.pack(fill="x")
        ttk.Label(config_row, text="Config", style="Card.TLabel", width=10).pack(side="left")
        self.csv_config_entry = ttk.Entry(config_row, textvariable=self.csv_config_var, state="readonly")
        self.csv_config_entry.pack(side="left", fill="x", expand=True, padx=10)
        ttk.Button(config_row, text="Browse…", command=self._browse_csv_config).pack(side="left")

        historical_row = ttk.Frame(self.csv_sibling_frame, style="Card.TFrame")
        historical_row.pack(fill="x", pady=(6, 0))
        ttk.Label(historical_row, text="Historical", style="Card.TLabel", width=10).pack(side="left")
        self.csv_historical_entry = ttk.Entry(historical_row, textvariable=self.csv_historical_var, state="readonly")
        self.csv_historical_entry.pack(side="left", fill="x", expand=True, padx=10)
        ttk.Button(historical_row, text="Browse…", command=self._browse_csv_historical).pack(side="left")

        # Always packed last within `control`, so it stays below the CSV
        # Config/Historical rows even though those are shown/hidden later by
        # _on_mode_change -- see the `before=self.run_row` there, which pins
        # the CSV rows above this regardless of pack() call order.
        run_row = ttk.Frame(control, style="Card.TFrame")
        self.run_row = run_row
        run_row.pack(fill="x", pady=(16, 0))
        self.run_btn = ttk.Button(run_row, text="▶  Run simulation", style="Accent.TButton",
                                   command=self._start_run)
        self.run_btn.pack(side="left")
        self.status_pill = tk.Label(run_row, textvariable=self.status_var, font=FONT_UI_BOLD,
                                     bg=SURFACE_ALT, fg=TEXT_SECONDARY, padx=10, pady=4, bd=0)
        self.status_pill.pack(side="left", padx=12)
        self.progress = ttk.Progressbar(run_row, mode="indeterminate", length=160)

        # ---- tabs -------------------------------------------------------------
        # Plain tk.Label buttons instead of ttk.Notebook's native tabs: every
        # ttk theme bakes in its own selected-tab sizing/shape convention
        # (extra padding, a "popped forward" border) that isn't fully
        # overridable via style options. Two labels with an identical shared
        # `width=` and a click binding give exact, guaranteed-equal sizing
        # where only background/foreground change on selection -- nothing else.
        TAB_DEFS = [("log", "Process log"), ("results", "Results")]
        tab_char_width = max(len(text) for _, text in TAB_DEFS) + 2

        tab_bar = ttk.Frame(body, style="TFrame")
        tab_bar.grid(row=1, column=0, sticky="w")

        content_area = ttk.Frame(body, style="Card.TFrame")
        content_area.grid(row=2, column=0, sticky="nsew")
        body.rowconfigure(1, weight=0)
        body.rowconfigure(2, weight=1)

        self._tab_labels = {}
        self._tab_frames = {}
        for key, text in TAB_DEFS:
            lbl = tk.Label(tab_bar, text=text, font=FONT_UI, width=tab_char_width, anchor="center",
                           bg=BG, fg=TEXT_SECONDARY, padx=6, pady=9, bd=0, cursor="hand2")
            lbl.pack(side="left")
            lbl.bind("<Button-1>", lambda _e, k=key: self._select_tab(k))
            self._tab_labels[key] = lbl

        log_tab = ttk.Frame(content_area, style="Card.TFrame", padding=1)
        self.log_text = tk.Text(log_tab, wrap="word", state="disabled", bg="#171b21", fg="#d7dbe0",
                                 insertbackground="#d7dbe0", font=FONT_MONO, bd=0, padx=12, pady=10,
                                 highlightthickness=0)
        log_scroll = ttk.Scrollbar(log_tab, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        results_tab = ttk.Frame(content_area, style="Card.TFrame", padding=(16, 14))
        results_tab.rowconfigure(1, weight=1)
        results_tab.columnconfigure(0, weight=1)

        self.results_label = ttk.Label(results_tab, text="Run a simulation to see results here.",
                                        style="CardMuted.TLabel")
        self.results_label.grid(row=0, column=0, sticky="w", pady=(0, 10))

        table_frame = ttk.Frame(results_tab, style="Card.TFrame")
        table_frame.grid(row=1, column=0, sticky="nsew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table_frame, show="headings", height=3)
        tree_scroll_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(xscrollcommand=tree_scroll_x.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll_x.grid(row=1, column=0, sticky="ew")
        self.tree.tag_configure("oddrow", background=SURFACE_ALT)
        self.tree.tag_configure("evenrow", background=SURFACE)

        self.chart_frame = ttk.Frame(results_tab, style="Card.TFrame")
        self.chart_frame.grid(row=2, column=0, sticky="nsew", pady=(14, 0))
        results_tab.rowconfigure(2, weight=2)

        self._tab_frames = {"log": log_tab, "results": results_tab}
        self._select_tab("log")

    def _select_tab(self, key: str):
        for k, lbl in self._tab_labels.items():
            selected = k == key
            lbl.configure(bg=SURFACE if selected else BG, fg=ACCENT if selected else TEXT_SECONDARY)
        for k, frame in self._tab_frames.items():
            if k == key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()

    # ------------------------------------------------------------ mode ----
    def _on_mode_change(self):
        mode = self.mode_var.get()
        needs_file = mode != "auto"
        self.browse_btn.state(["!disabled"] if needs_file else ["disabled"])
        self.file_var.set("")
        self._csv_config_path = None
        self._csv_historical_path = None
        self.csv_config_var.set("(not selected)")
        self.csv_historical_var.set("(not selected — optional)")
        if mode == "csv":
            # Shown as soon as CSV mode is picked (not only after browsing to
            # patient_input.csv) so Config/Historical can be set in any order.
            # before=self.run_row keeps Run pinned below these rows even
            # though this pack() call happens after run_row's own.
            self.csv_sibling_frame.pack(fill="x", pady=(8, 0), before=self.run_row)
        else:
            self.csv_sibling_frame.pack_forget()

    def _browse_file(self):
        initial = str(DATA_INPUT_DIR) if DATA_INPUT_DIR.exists() else str(PROJECT_ROOT)
        is_csv = self.mode_var.get() == "csv"
        filetypes = ([("patient_input CSV", "*.csv"), ("All files", "*.*")] if is_csv
                     else [("Excel workbook", "*.xlsx"), ("All files", "*.*")])
        title = "Select patient_input.csv" if is_csv else "Select Excel workbook"
        try:
            path = filedialog.askopenfilename(
                parent=self,  # explicit parent -- don't rely on Tkinter's implicit default-root tracking
                title=title, initialdir=initial, filetypes=filetypes,
            )
        except Exception as exc:  # noqa: BLE001 -- surface a dialog failure visibly instead of losing it
            messagebox.showerror("Couldn't open file browser", f"{type(exc).__name__}: {exc}")
            return
        if not path:
            return
        # patient_input.csv is one of three sibling files (Chapter 4 §4.7,
        # data_input/CSV_INPUT_README.md) -- Config/Historical are never
        # auto-filled from it; pick each explicitly with its own Browse…
        # below, in any order.
        self.file_var.set(path)

    def _browse_csv_config(self):
        initial = str(DATA_INPUT_DIR) if DATA_INPUT_DIR.exists() else str(PROJECT_ROOT)
        try:
            path = filedialog.askopenfilename(
                parent=self, title="Select hospital_config.csv", initialdir=initial,
                filetypes=[("hospital_config CSV", "*.csv"), ("All files", "*.*")],
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Couldn't open file browser", f"{type(exc).__name__}: {exc}")
            return
        if path:
            self._csv_config_path = path
            self.csv_config_var.set(path)  # full path, matching how the File field displays its selection

    def _browse_csv_historical(self):
        initial = str(DATA_INPUT_DIR) if DATA_INPUT_DIR.exists() else str(PROJECT_ROOT)
        try:
            path = filedialog.askopenfilename(
                parent=self, title="Select historical_arrivals.csv (optional)", initialdir=initial,
                filetypes=[("historical_arrivals CSV", "*.csv"), ("All files", "*.*")],
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Couldn't open file browser", f"{type(exc).__name__}: {exc}")
            return
        if path:
            self._csv_historical_path = path
            self.csv_historical_var.set(path)  # full path, matching how the File field displays its selection

    # -------------------------------------------------------------- run ----
    def _start_run(self):
        mode = self.mode_var.get()
        if mode != "auto" and not self.file_var.get():
            messagebox.showwarning("No file selected", "Choose a workbook or CSV file first (Browse…).")
            return
        if mode == "csv" and not self._csv_config_path:
            messagebox.showwarning("No hospital_config.csv selected",
                                    "Choose a hospital_config.csv (Config Browse…) before running.")
            return

        self.run_btn.state(["disabled"])
        self.progress.pack(side="left", padx=6)
        self.progress.start(12)
        self._set_status("Running…", "running")
        self._clear_log()
        self._log(f"=== Starting run: mode={mode} ===")
        self._select_tab("log")

        # Captured as explicit thread arguments (not read from self.* inside
        # the worker) so a Browse click during a run can't race with the
        # background thread reading a path out from under it.
        self._worker_thread = threading.Thread(
            target=self._worker,
            args=(mode, self.file_var.get(), self._csv_config_path, self._csv_historical_path),
            daemon=True,
        )
        self._worker_thread.start()
        self._poll_after_id = self.after(100, self._poll_queue)

    def _worker(self, mode: str, file_path: str, csv_config_path: str = None, csv_historical_path: str = None):
        writer = QueueWriter(self._queue)
        start = time.time()
        try:
            with redirect_stdout(writer), redirect_stderr(writer):
                _restore_config(_ORIGINAL_CONFIG)
                if mode == "auto":
                    import run_experiments
                    _, _, summary_df = run_experiments.main()
                    result_df, kind = summary_df, "summary"
                elif mode == "calibrate":
                    import run_from_excel
                    _, _, summary_df = run_from_excel.run_calibrated(file_path)
                    result_df, kind = summary_df, "summary"
                elif mode == "trace":
                    import run_from_excel
                    _, replication_df = run_from_excel.run_trace(file_path)
                    result_df, kind = replication_df, "single_day"
                else:  # mode == "csv"
                    import run_from_csv
                    _, replication_df = run_from_csv.run_csv_replay(
                        file_path, csv_config_path, csv_historical_path)
                    result_df, kind = replication_df, "single_day"
            writer.flush()
            elapsed = time.time() - start
            self._queue.put(("done", (result_df, kind, elapsed)))
        except Exception as exc:  # noqa: BLE001 -- surface any failure to the UI, not just the console
            writer.flush()
            self._queue.put(("error", (exc, traceback.format_exc())))

    # ---------------------------------------------------------- polling ----
    def _poll_queue(self):
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "done":
                    self._on_run_done(*payload)
                elif kind == "error":
                    self._on_run_error(*payload)
        except queue.Empty:
            pass

        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._poll_after_id = self.after(100, self._poll_queue)
        else:
            self._poll_after_id = None

    def _on_run_done(self, result_df: pd.DataFrame, kind: str, elapsed: float):
        self._log(f"=== Finished in {elapsed:.2f}s ===")
        self._set_status(f"Done in {elapsed:.2f}s", "done")
        self._finish_run_ui()
        self._render_results(result_df, kind)
        self._select_tab("results")

    def _on_run_error(self, exc: Exception, tb_text: str):
        self._log("=== FAILED ===")
        self._log(tb_text)
        self._set_status(f"Error: {exc}", "error")
        self._finish_run_ui()
        messagebox.showerror("Simulation failed", f"{type(exc).__name__}: {exc}\n\nSee the Process log tab for details.")

    def _finish_run_ui(self):
        self.progress.stop()
        self.progress.pack_forget()
        self.run_btn.state(["!disabled"])

    # ------------------------------------------------------------- log ----
    def _clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _log(self, line: str):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", line + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    # --------------------------------------------------------- results ----
    def _render_results(self, df: pd.DataFrame, kind: str):
        label = ("Mean across replications, with 95% confidence intervals"
                  if kind == "summary" else
                  "Single day from the supplied patient list, replayed under each scenario (no confidence interval)")
        self.results_label.configure(text=label)

        display_df = df.copy()
        for col in display_df.select_dtypes(include="number").columns:
            display_df[col] = display_df[col].round(3)

        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = list(display_df.columns)
        for col in display_df.columns:
            pretty = _pretty_column(col)
            self.tree.heading(col, text=pretty)
            self.tree.column(col, width=min(220, max(100, len(pretty) * 7)), anchor="center")
        for i, (_, row) in enumerate(display_df.iterrows()):
            values = [_format_result_cell(v) for v in row.tolist()]
            self.tree.insert("", "end", values=values, tags=("evenrow" if i % 2 == 0 else "oddrow",))

        self._render_chart(df, kind)

    def _render_chart(self, df: pd.DataFrame, kind: str):
        # Close the matplotlib figure *before* destroying its embedded Tk
        # widget (see _on_close for why this order matters) so replacing a
        # chart across repeated runs never leaves stale Image objects behind.
        if self._canvas is not None:
            plt.close(self._canvas.figure)
            self._canvas = None
        for widget in self.chart_frame.winfo_children():
            widget.destroy()
        gc.collect()

        df = df.set_index("scenario")
        scenarios = [s for s in ("baseline", "hybrid") if s in df.index]
        colours = {"baseline": BASELINE, "hybrid": ACCENT}

        mean_col = "mean_wait_mean" if "mean_wait_mean" in df.columns else "mean_wait"
        util_col = "doctor_utilisation_mean" if "doctor_utilisation_mean" in df.columns else "doctor_utilisation"
        throughput_col = "throughput_mean" if "throughput_mean" in df.columns else "throughput"

        fig, axes = plt.subplots(1, 3, figsize=(9.5, 3.0))
        fig.patch.set_facecolor(SURFACE)

        def bar(ax, col, title, ylabel, pct=False):
            values = [df.loc[s, col] for s in scenarios]
            if pct:
                values = [v * 100 for v in values]
            bars = ax.bar(scenarios, values, color=[colours[s] for s in scenarios], width=0.55)
            if kind == "summary":
                low_col, high_col = col.replace("_mean", "_ci_low"), col.replace("_mean", "_ci_high")
                if low_col in df.columns and high_col in df.columns:
                    lows = [df.loc[s, col] - df.loc[s, low_col] for s in scenarios]
                    highs = [df.loc[s, high_col] - df.loc[s, col] for s in scenarios]
                    if pct:
                        lows = [v * 100 for v in lows]
                        highs = [v * 100 for v in highs]
                    ax.errorbar(scenarios, values, yerr=[lows, highs], fmt="none", ecolor=TEXT_SECONDARY, capsize=4)
            ax.set_title(title, fontsize=10, color=TEXT, fontfamily="Segoe UI")
            ax.set_ylabel(ylabel, fontsize=8, color=TEXT_SECONDARY)
            ax.tick_params(labelsize=8, colors=TEXT_SECONDARY)
            ax.set_facecolor(SURFACE)
            for spine in ("top", "right"):
                ax.spines[spine].set_visible(False)
            for spine in ("left", "bottom"):
                ax.spines[spine].set_color(BORDER)
            for b, v in zip(bars, values):
                ax.text(b.get_x() + b.get_width() / 2, b.get_height(), f"{v:.1f}",
                        ha="center", va="bottom", fontsize=8, color=TEXT)

        bar(axes[0], mean_col, "Mean waiting time", "minutes")
        bar(axes[1], util_col, "Doctor utilisation", "% busy", pct=True)
        bar(axes[2], throughput_col, "Throughput", "patients")

        fig.tight_layout()
        canvas = FigureCanvasTkAgg(fig, master=self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)
        self._canvas = canvas


def main():
    # A single Tk root for the whole app's lifetime -- SimulationUI.__init__
    # only builds widgets (no matplotlib involved), so it's safe to create
    # and show it immediately, then load the slow part after. An earlier
    # version showed a separate splash Tk() root first and destroyed it
    # before creating this one; that broke Tkinter's implicit default-root
    # tracking, which filedialog.askopenfilename() relies on when no
    # explicit parent is given -- Browse would silently fail to open. One
    # root throughout avoids that class of bug entirely.
    app = SimulationUI()
    app.update()  # force the window to actually paint before the blocking import below

    _load_matplotlib()
    app.run_btn.state(["!disabled"])
    app._set_status("Ready", "neutral")

    try:
        app.mainloop()
    except KeyboardInterrupt:
        try:
            app._on_close()
        except tk.TclError:
            pass


if __name__ == "__main__":
    main()
