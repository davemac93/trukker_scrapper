"""Tkinter GUI for OLX → Trukker pipeline."""

import json
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, filedialog


def _run_in_thread(func, callback=None):
    """Run func in background thread, call callback with result on main thread."""
    def wrapper():
        try:
            result = func()
            if callback:
                root.after(0, lambda: callback(result, None))
        except Exception as e:
            if callback:
                root.after(0, lambda: callback(None, e))

    thread = threading.Thread(target=wrapper, daemon=True)
    thread.start()


# Global root for after() - set in main
root: tk.Tk = None  # type: ignore


def _log(text: str, widget: scrolledtext.ScrolledText) -> None:
    def append():
        widget.insert(tk.END, text + "\n")
        widget.see(tk.END)

    if root:
        root.after(0, append)


def create_gui() -> tk.Tk:
    """Create and return the main GUI window."""
    global root
    root = tk.Tk()
    root.title("OLX → Trukker Pipeline")
    root.geometry("800x700")
    root.minsize(600, 500)

    # Variables
    url_var = tk.StringVar()
    dry_run_var = tk.BooleanVar(value=False)
    headful_var = tk.BooleanVar(value=False)
    force_var = tk.BooleanVar(value=False)
    status_var = tk.StringVar(value="Ready")
    structured_payload: dict = {}

    # Main frame
    main = ttk.Frame(root, padding=10)
    main.pack(fill=tk.BOTH, expand=True)

    # URL input
    ttk.Label(main, text="OLX Offer URL:").pack(anchor=tk.W)
    url_entry = ttk.Entry(main, textvariable=url_var, width=70)
    url_entry.pack(fill=tk.X, pady=(0, 10))

    # Options
    opts = ttk.Frame(main)
    opts.pack(fill=tk.X, pady=(0, 10))
    ttk.Checkbutton(opts, text="Dry-run (no post)", variable=dry_run_var).pack(side=tk.LEFT, padx=(0, 15))
    ttk.Checkbutton(opts, text="Headful browser", variable=headful_var).pack(side=tk.LEFT, padx=(0, 15))
    ttk.Checkbutton(opts, text="Force (no dedupe)", variable=force_var).pack(side=tk.LEFT)

    # Buttons
    btn_frame = ttk.Frame(main)
    btn_frame.pack(fill=tk.X, pady=(0, 10))

    log_widget = scrolledtext.ScrolledText(main, height=8, state=tk.NORMAL, wrap=tk.WORD)
    log_widget.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

    json_frame = ttk.LabelFrame(main, text="Structured payload (JSON preview)")
    json_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
    json_widget = scrolledtext.ScrolledText(json_frame, height=12, wrap=tk.WORD, state=tk.DISABLED)
    json_widget.pack(fill=tk.BOTH, expand=True)

    status_frame = ttk.Frame(main)
    status_frame.pack(fill=tk.X)
    ttk.Label(status_frame, textvariable=status_var, font=("", 10, "bold")).pack(side=tk.LEFT)

    def log(msg: str) -> None:
        _log(msg, log_widget)

    def set_status(msg: str) -> None:
        status_var.set(msg)

    def update_json_preview(data: dict) -> None:
        json_widget.config(state=tk.NORMAL)
        json_widget.delete(1.0, tk.END)
        json_widget.insert(tk.END, json.dumps(data, indent=2, ensure_ascii=False))
        json_widget.config(state=tk.DISABLED)

    def do_scrape() -> None:
        url = url_var.get().strip()
        if not url:
            messagebox.showerror("Error", "Enter OLX URL")
            return
        if "olx" not in url.lower():
            messagebox.showerror("Error", "URL should be an OLX offer page")
            return

        set_status("Scraping...")
        log("Scraping OLX offer...")

        def scrape():
            from olx_scraper.scrape_olx import scrape_offer
            return scrape_offer(url, headful=headful_var.get())

        def on_done(raw, err):
            if err:
                set_status("Failed")
                log(f"Error: {err}")
                messagebox.showerror("Scrape failed", str(err))
                return
            set_status("Scraped")
            log(f"Title: {raw.title}")
            log(f"Location: {raw.location}")
            log(f"Phone: {raw.phone or '(not revealed)'}")
            log("Scrape complete.")

        _run_in_thread(scrape, on_done)

    def do_structure() -> None:
        url = url_var.get().strip()
        if not url:
            messagebox.showerror("Error", "Enter OLX URL first and scrape")
            return

        set_status("Structuring with AI...")
        log("Calling OpenRouter...")

        def structure():
            from olx_scraper.scrape_olx import scrape_offer
            from olx_scraper.ai_structure import structure_offer
            raw = scrape_offer(url, headful=headful_var.get())
            structured = structure_offer(raw)
            return raw, structured

        def on_done(result, err):
            if err:
                set_status("Failed")
                log(f"Error: {err}")
                messagebox.showerror("AI structuring failed", str(err))
                return
            raw, structured = result
            global structured_payload
            structured_payload = structured.model_dump()
            update_json_preview(structured_payload)
            set_status("Structured")
            log("AI structuring complete. Preview updated.")

        _run_in_thread(structure, on_done)

    def do_post() -> None:
        if not structured_payload:
            messagebox.showwarning("Warning", "Structure first (click 'Structure with AI') or run full pipeline")
            return

        set_status("Posting to Trukker...")
        log("Posting...")

        def post():
            from olx_scraper.models import JobAnnouncementRequest
            from olx_scraper.trukker_client import post_job
            payload = JobAnnouncementRequest.model_validate(structured_payload)
            return post_job(payload)

        def on_done(result, err):
            if err:
                set_status("Failed")
                log(f"Error: {err}")
                messagebox.showerror("Post failed", str(err))
                return
            if result.get("success"):
                job_id = result.get("data", {}).get("id") or result.get("data", {}).get("job_id")
                set_status(f"Posted! Job ID: {job_id}")
                log(f"Success! Job ID: {job_id}")
                messagebox.showinfo("Success", f"Job posted. ID: {job_id}")
            else:
                set_status("Failed")
                err_msg = result.get("error", "Unknown error")
                log(f"Post failed: {err_msg}")
                messagebox.showerror("Post failed", err_msg)

        _run_in_thread(post, on_done)

    def do_full_pipeline() -> None:
        url = url_var.get().strip()
        if not url:
            messagebox.showerror("Error", "Enter OLX URL")
            return

        set_status("Running full pipeline...")
        log("Scraping...")

        def pipeline():
            import re
            from urllib.parse import urlparse

            from olx_scraper.ai_structure import structure_offer
            from olx_scraper.models import RawOffer
            from olx_scraper.scrape_olx import scrape_offer
            from olx_scraper.storage import add_offer, is_duplicate, update_offer_status
            from olx_scraper.trukker_client import post_job

            def parse_id(u):
                p = urlparse(u).path
                m = re.search(r"/oferta/(?:[^/]+-)?([a-zA-Z0-9]+)(?:\.html)?", p)
                return m.group(1) if m else None

            if not force_var.get() and is_duplicate(url, parse_id(url)):
                return {"duplicate": True}

            raw = scrape_offer(url, headful=headful_var.get())
            add_offer(source="olx", source_url=url, source_id=parse_id(url), raw=raw.model_dump(), status="scraped")
            structured = structure_offer(raw)
            structured_dict = structured.model_dump()
            update_offer_status(url, status="structured", structured=structured_dict)

            if dry_run_var.get():
                return {"dry_run": True, "structured": structured_dict}

            result = post_job(structured)
            if result.get("success"):
                job_id = result.get("data", {}).get("id") or result.get("data", {}).get("job_id")
                update_offer_status(url, status="posted", trukker_job_id=str(job_id) if job_id else None)
                return {"success": True, "job_id": job_id, "structured": structured_dict}
            return {"success": False, "error": result.get("error"), "structured": structured_dict}

        def on_done(result, err):
            if err:
                set_status("Failed")
                log(f"Error: {err}")
                messagebox.showerror("Pipeline failed", str(err))
                return
            if result.get("duplicate"):
                set_status("Duplicate")
                log("Offer already processed. Use Force to reprocess.")
                messagebox.showinfo("Duplicate", "Offer already processed.")
                return
            if result.get("dry_run"):
                nonlocal structured_payload
                structured_payload = result.get("structured", {})
                set_status("Dry-run complete")
                update_json_preview(structured_payload)
                log("Dry-run complete. No post.")
                messagebox.showinfo("Dry-run", "Scrape + structure complete. No post.")
                return
            if result.get("success"):
                nonlocal structured_payload
                structured_payload = result.get("structured", {})
                set_status(f"Posted! Job ID: {result.get('job_id')}")
                update_json_preview(structured_payload)
                log(f"Success! Job ID: {result.get('job_id')}")
                messagebox.showinfo("Success", f"Job posted. ID: {result.get('job_id')}")
            else:
                nonlocal structured_payload
                structured_payload = result.get("structured", {})
                set_status("Failed")
                update_json_preview(structured_payload)
                log(f"Post failed: {result.get('error')}")
                messagebox.showerror("Post failed", result.get("error", "Unknown error"))

        _run_in_thread(pipeline, on_done)

    ttk.Button(btn_frame, text="Scrape", command=do_scrape).pack(side=tk.LEFT, padx=(0, 5))
    ttk.Button(btn_frame, text="Structure with AI", command=do_structure).pack(side=tk.LEFT, padx=(0, 5))
    ttk.Button(btn_frame, text="Post to Trukker", command=do_post).pack(side=tk.LEFT, padx=(0, 5))
    ttk.Button(btn_frame, text="Run full pipeline", command=do_full_pipeline).pack(side=tk.LEFT)

    return root


def main() -> None:
    """Entry point for GUI."""
    app = create_gui()
    app.mainloop()


if __name__ == "__main__":
    main()
