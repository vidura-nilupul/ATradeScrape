import asyncio
import json
import os
import queue
import sys
import threading

# Ensure portable runtime finds bundled Tcl/Tk libraries before importing tkinter
_exe_dir = os.path.dirname(os.path.abspath(sys.executable))
_tcl_dir = os.path.join(_exe_dir, "tcl", "tcl8.6")
_tk_dir = os.path.join(_exe_dir, "tcl", "tk8.6")
if os.path.isdir(_tcl_dir) and "TCL_LIBRARY" not in os.environ:
    os.environ["TCL_LIBRARY"] = _tcl_dir
if os.path.isdir(_tk_dir) and "TK_LIBRARY" not in os.environ:
    os.environ["TK_LIBRARY"] = _tk_dir

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from playwright.async_api import async_playwright

from chart_capture import (
    CHART_RENDER_DELAY,
    capture_chart,
    configure_playwright_browsers_path,
    fetch_symbols,
    get_app_dir,
    get_data_dir,
    get_default_output_dir,
    launch_browser_context,
)

APP_TITLE = "CSE Automated Technical Chart Capture"
TARGET_URL = "https://online.softlogicstockbrokers.lk/"


class ChartCaptureApp:
    """Standalone desktop GUI for capturing Softlogic TradingView charts."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("760x620")
        self.root.minsize(680, 540)

        self.app_dir = get_app_dir()
        self.data_dir = get_data_dir()
        self.config_path = os.path.join(self.data_dir, "config.json")
        self.symbols_path = os.path.join(self.data_dir, "symbols.txt")
        self.user_data_dir = os.path.join(self.data_dir, "browser_data")
        self.error_log_path = os.path.join(self.data_dir, "execution_errors.log")

        self.ui_queue: queue.Queue = queue.Queue()
        self.worker_thread: threading.Thread | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.ready_event: asyncio.Event | None = None
        self.stop_requested = threading.Event()
        self.browser_open = False
        self.capturing = False
        self._closing = False

        os.makedirs(self.data_dir, exist_ok=True)
        config = self._load_config()
        default_out = get_default_output_dir()

        self.output_dir_var = tk.StringVar(value=config.get("output_dir", default_out))
        self.delay_var = tk.StringVar(value=str(config.get("chart_render_delay", CHART_RENDER_DELAY)))
        self.rescan_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="Idle — Choose your screenshot folder and click Step 1.")
        self.symbols_info_var = tk.StringVar(value="")

        self._build_ui()
        self._refresh_symbols_info()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._process_ui_queue)

    # ─────────────────────────────────────────
    # Config persistence
    # ─────────────────────────────────────────
    def _load_config(self) -> dict:
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def _save_config(self) -> None:
        try:
            delay_val = int(self.delay_var.get())
        except ValueError:
            delay_val = CHART_RENDER_DELAY
        data = {
            "output_dir": self.output_dir_var.get().strip(),
            "chart_render_delay": max(1, delay_val),
        }
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as exc:
            self._log(f"Warning: could not save config.json ({exc})")

    # ─────────────────────────────────────────
    # UI layout
    # ─────────────────────────────────────────
    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill=tk.BOTH, expand=True)

        # ── 1. Screenshot folder picker ──
        folder_frame = ttk.LabelFrame(outer, text="1. Screenshot Output Folder", padding=10)
        folder_frame.pack(fill=tk.X, pady=(0, 10))

        row = ttk.Frame(folder_frame)
        row.pack(fill=tk.X)

        self.folder_entry = ttk.Entry(row, textvariable=self.output_dir_var)
        self.folder_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        self.browse_btn = ttk.Button(row, text="Browse...", command=self._choose_folder)
        self.browse_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.open_folder_btn = ttk.Button(row, text="Open Folder", command=self._open_folder)
        self.open_folder_btn.pack(side=tk.LEFT)

        ttk.Label(
            folder_frame,
            text="Screenshots are saved inside <selected folder>\\YYYY-MM-DD\\CSE_<SYMBOL>_<TIMESTAMP>.png",
            foreground="#555555",
        ).pack(anchor=tk.W, pady=(6, 0))

        # ── 2. Options & Symbol list ──
        opts_frame = ttk.LabelFrame(outer, text="2. Capture Settings", padding=10)
        opts_frame.pack(fill=tk.X, pady=(0, 10))

        opts_row = ttk.Frame(opts_frame)
        opts_row.pack(fill=tk.X)

        ttk.Label(opts_row, text="Chart render delay (seconds):").pack(side=tk.LEFT)
        self.delay_spin = ttk.Spinbox(opts_row, from_=1, to=60, width=5, textvariable=self.delay_var)
        self.delay_spin.pack(side=tk.LEFT, padx=(6, 20))

        self.rescan_check = ttk.Checkbutton(
            opts_row,
            text="Re-scan all symbols (AA-ZZ)",
            variable=self.rescan_var,
        )
        self.rescan_check.pack(side=tk.LEFT)

        ttk.Label(opts_frame, textvariable=self.symbols_info_var, foreground="#555555").pack(
            anchor=tk.W, pady=(6, 0)
        )

        # ── 3. Instructions & Actions ──
        ctrl_frame = ttk.LabelFrame(outer, text="3. Run Workflow", padding=10)
        ctrl_frame.pack(fill=tk.X, pady=(0, 10))

        guide = (
            "Step 1: Click 'Launch Browser', log in to Softlogic, and open Charts > Advance Charts.\n"
            "Step 2: Ensure your TradingView indicators (Bollinger Bands, RSI) are enabled, then click 'Start Capture'."
        )
        ttk.Label(ctrl_frame, text=guide, justify=tk.LEFT).pack(anchor=tk.W, pady=(0, 8))

        btn_row = ttk.Frame(ctrl_frame)
        btn_row.pack(fill=tk.X)

        self.launch_btn = ttk.Button(
            btn_row, text="Step 1: Launch Browser", command=self._on_launch_browser
        )
        self.launch_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.start_btn = ttk.Button(
            btn_row,
            text="Step 2: Chart Ready — Start Capture",
            command=self._on_start_capture,
            state=tk.DISABLED,
        )
        self.start_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.stop_btn = ttk.Button(
            btn_row, text="Stop", command=self._on_stop, state=tk.DISABLED
        )
        self.stop_btn.pack(side=tk.LEFT)

        # ── Progress & Status ──
        prog_frame = ttk.Frame(outer)
        prog_frame.pack(fill=tk.X, pady=(0, 8))

        self.progress = ttk.Progressbar(prog_frame, mode="determinate", maximum=100)
        self.progress.pack(fill=tk.X, pady=(0, 4))

        ttk.Label(prog_frame, textvariable=self.status_var).pack(anchor=tk.W)

        # ── Live Log ──
        log_frame = ttk.LabelFrame(outer, text="Activity Log", padding=6)
        log_frame.pack(fill=tk.BOTH, expand=True)

        self.log_text = scrolledtext.ScrolledText(
            log_frame, wrap=tk.WORD, state=tk.DISABLED, height=12, font=("Consolas", 9)
        )
        self.log_text.pack(fill=tk.BOTH, expand=True)

    # ─────────────────────────────────────────
    # UI helpers & callbacks
    # ─────────────────────────────────────────
    def _choose_folder(self) -> None:
        initial = self.output_dir_var.get().strip() or self.app_dir
        if not os.path.isdir(initial):
            initial = self.app_dir
        chosen = filedialog.askdirectory(title="Select Screenshot Output Folder", initialdir=initial)
        if chosen:
            self.output_dir_var.set(os.path.normpath(chosen))
            self._save_config()

    def _open_folder(self) -> None:
        folder = self.output_dir_var.get().strip()
        if not folder:
            messagebox.showwarning("No Folder", "Please select a screenshot folder first.")
            return
        os.makedirs(folder, exist_ok=True)
        try:
            os.startfile(folder)
        except Exception as exc:
            messagebox.showerror("Error", f"Could not open folder:\n{exc}")

    def _refresh_symbols_info(self) -> None:
        if os.path.exists(self.symbols_path):
            try:
                with open(self.symbols_path, "r", encoding="utf-8") as f:
                    syms = [line.strip() for line in f if line.strip()]
                if len(syms) > 1:
                    self.symbols_info_var.set(
                        f"Symbol cache ready: symbols.txt ({len(syms)} symbols)"
                    )
                    return
            except Exception:
                pass
        self.symbols_info_var.set(
            "No valid symbols.txt found — will automatically scan AA-ZZ on first capture."
        )

    def _log(self, msg: str) -> None:
        self.ui_queue.put(("log", msg))

    def _set_status(self, msg: str) -> None:
        self.ui_queue.put(("status", msg))

    def _set_progress(self, current: int, total: int, label: str = "") -> None:
        self.ui_queue.put(("progress", (current, total, label)))

    def _set_state(self, state: str) -> None:
        self.ui_queue.put(("state", state))

    def _process_ui_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "log":
                    self.log_text.configure(state=tk.NORMAL)
                    self.log_text.insert(tk.END, payload + "\n")
                    self.log_text.see(tk.END)
                    self.log_text.configure(state=tk.DISABLED)
                elif kind == "status":
                    self.status_var.set(payload)
                elif kind == "progress":
                    current, total, label = payload
                    pct = (current / total * 100.0) if total > 0 else 0.0
                    self.progress["value"] = pct
                    if label:
                        self.status_var.set(f"{label} ({current}/{total})")
                elif kind == "state":
                    self._apply_ui_state(payload)
                elif kind == "refresh_symbols":
                    self._refresh_symbols_info()
                elif kind == "error_popup":
                    messagebox.showerror("Error", payload)
        except queue.Empty:
            pass
        self.root.after(100, self._process_ui_queue)

    def _apply_ui_state(self, state: str) -> None:
        if state == "launching":
            self.browser_open = False
            self.capturing = False
            self.launch_btn.configure(state=tk.DISABLED)
            self.start_btn.configure(state=tk.DISABLED)
            self.stop_btn.configure(state=tk.NORMAL)
            self.browse_btn.configure(state=tk.DISABLED)
            self.folder_entry.configure(state=tk.DISABLED)
            self.delay_spin.configure(state=tk.DISABLED)
            self.rescan_check.configure(state=tk.DISABLED)
        elif state == "waiting_login":
            self.browser_open = True
            self.capturing = False
            self.launch_btn.configure(state=tk.DISABLED)
            self.start_btn.configure(state=tk.NORMAL)
            self.stop_btn.configure(state=tk.NORMAL)
        elif state == "capturing":
            self.capturing = True
            self.launch_btn.configure(state=tk.DISABLED)
            self.start_btn.configure(state=tk.DISABLED)
            self.stop_btn.configure(state=tk.NORMAL)
            self.browse_btn.configure(state=tk.DISABLED)
            self.folder_entry.configure(state=tk.DISABLED)
            self.delay_spin.configure(state=tk.DISABLED)
            self.rescan_check.configure(state=tk.DISABLED)
        elif state == "idle":
            self.browser_open = False
            self.capturing = False
            self.launch_btn.configure(state=tk.NORMAL)
            self.start_btn.configure(state=tk.DISABLED)
            self.stop_btn.configure(state=tk.DISABLED)
            self.browse_btn.configure(state=tk.NORMAL)
            self.folder_entry.configure(state=tk.NORMAL)
            self.delay_spin.configure(state=tk.NORMAL)
            self.rescan_check.configure(state=tk.NORMAL)

    # ─────────────────────────────────────────
    # Button handlers
    # ─────────────────────────────────────────
    def _on_launch_browser(self) -> None:
        out_dir = self.output_dir_var.get().strip()
        if not out_dir:
            messagebox.showwarning("Output Folder Required", "Please select a folder for screenshots.")
            return
        try:
            os.makedirs(out_dir, exist_ok=True)
        except Exception as exc:
            messagebox.showerror("Invalid Folder", f"Cannot use output folder:\n{out_dir}\n\n{exc}")
            return

        try:
            delay_val = int(self.delay_var.get())
            if delay_val < 1:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Invalid Delay", "Chart render delay must be a whole number >= 1.")
            return

        self._save_config()
        self.stop_requested.clear()
        self.progress["value"] = 0
        self._set_state("launching")
        self._set_status("Launching browser...")

        self.worker_thread = threading.Thread(
            target=self._run_worker,
            args=(out_dir, delay_val, self.rescan_var.get()),
            daemon=True,
        )
        self.worker_thread.start()

    def _on_start_capture(self) -> None:
        if self.loop and self.ready_event:
            self._set_state("capturing")
            self.loop.call_soon_threadsafe(self.ready_event.set)

    def _on_stop(self) -> None:
        self.stop_requested.set()
        self._set_status("Stopping after current step...")
        self._log("Stop requested...")
        if self.loop and self.ready_event and not self.ready_event.is_set():
            self.loop.call_soon_threadsafe(self.ready_event.set)

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        self.stop_requested.set()
        if self.loop and self.ready_event and not self.ready_event.is_set():
            try:
                self.loop.call_soon_threadsafe(self.ready_event.set)
            except Exception:
                pass

        if self.worker_thread and self.worker_thread.is_alive():
            self._set_status("Shutting down safely — waiting for the current browser step to finish...")
            self.root.after(200, self._finish_close)
        else:
            self._finish_close()

    def _finish_close(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            self.root.after(200, self._finish_close)
            return
        self._save_config()
        self.root.destroy()

    # ─────────────────────────────────────────
    # Background asyncio worker
    # ─────────────────────────────────────────
    def _run_worker(self, output_dir: str, render_delay: int, force_rescan: bool) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self.loop = loop
        try:
            loop.run_until_complete(self._async_session(output_dir, render_delay, force_rescan))
        except Exception as exc:
            self._log(f"ERROR: {exc}")
            self.ui_queue.put(("error_popup", str(exc)))
        finally:
            self.loop = None
            self.ready_event = None
            loop.close()
            self._set_state("idle")
            self.ui_queue.put(("refresh_symbols", None))

    async def _async_session(self, output_dir: str, render_delay: int, force_rescan: bool) -> None:
        configure_playwright_browsers_path()
        self.ready_event = asyncio.Event()

        browser = None
        async with async_playwright() as p:
            try:
                browser = await launch_browser_context(p, self.user_data_dir, log=self._log)
                page = browser.pages[0] if browser.pages else await browser.new_page()
                self._log(f"Opening {TARGET_URL} ...")
                await page.goto(TARGET_URL)

                self._log("=" * 56)
                self._log("ACTION REQUIRED IN BROWSER:")
                self._log("1. Log in to the Softlogic Stockbrokers platform.")
                self._log("2. Navigate to Charts > Advance Charts.")
                self._log("3. Ensure indicators (Bollinger Bands, RSI) are enabled.")
                self._log("4. Click 'Step 2: Chart Ready — Start Capture'.")
                self._log("=" * 56)

                self._set_state("waiting_login")
                self._set_status("Waiting for you to log in, open Advance Charts, and click Step 2...")

                await self.ready_event.wait()
                if self.stop_requested.is_set():
                    self._set_status("Stopped before capture.")
                    return

                symbols = []
                if not force_rescan and os.path.exists(self.symbols_path):
                    with open(self.symbols_path, "r", encoding="utf-8") as f:
                        symbols = [line.strip() for line in f if line.strip()]
                    if len(symbols) <= 1:
                        self._log("symbols.txt is incomplete; running AA-ZZ scan...")
                        symbols = []
                    else:
                        self._log(f"Loaded {len(symbols)} symbols from symbols.txt")

                if not symbols:
                    self._set_status("Scanning AA-ZZ symbols inside TradingView...")
                    symbols = await fetch_symbols(
                        browser,
                        symbols_file=self.symbols_path,
                        log=self._log,
                        should_stop=self.stop_requested.is_set,
                        on_progress=self._set_progress,
                    )
                    if symbols:
                        with open(self.symbols_path, "w", encoding="utf-8") as f:
                            f.writelines(sym + "\n" for sym in symbols)
                        self._log(f"Saved {len(symbols)} symbols to {self.symbols_path}")
                        self.ui_queue.put(("refresh_symbols", None))

                if self.stop_requested.is_set():
                    self._set_status("Stopped by user.")
                    return

                if not symbols:
                    self._log("No symbols to process.")
                    self._set_status("Finished — no symbols found.")
                    return

                total = len(symbols)
                self._log(f"\nSaving screenshots to: {output_dir}")
                self._log(f"Processing {total} symbols (render delay: {render_delay}s)...\n")

                for idx, symbol in enumerate(symbols, 1):
                    if self.stop_requested.is_set():
                        self._log("Capture stopped by user.")
                        self._set_status(f"Stopped at {idx - 1}/{total} symbols.")
                        return

                    self._set_progress(idx, total, f"Capturing {symbol}")
                    await capture_chart(
                        browser,
                        symbol,
                        output_dir=output_dir,
                        chart_render_delay=render_delay,
                        error_log_file=self.error_log_path,
                        log=self._log,
                    )

                self._log("\nAll done!")
                self._set_progress(total, total, "Completed")
                self._set_status(f"Completed! Captured {total} charts into {output_dir}")
            finally:
                if browser is not None:
                    try:
                        await browser.close()
                    except Exception:
                        pass


def main() -> None:
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except Exception:
        pass
    ChartCaptureApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
