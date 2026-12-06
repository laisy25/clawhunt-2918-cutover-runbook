"""Render docs/runbook.html into a printable PDF with the installed Edge/Chrome engine.

No new software is installed: the browser that ships with Windows is used in headless mode.
If neither browser is present the script exits 3 and the Markdown remains the deliverable.
"""
import argparse
import pathlib
import subprocess
import sys

CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
]


def find_browser() -> str | None:
    for candidate in CANDIDATES:
        if pathlib.Path(candidate).exists():
            return candidate
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", default="docs/runbook.html")
    parser.add_argument("--pdf", default="docs/runbook.pdf")
    args = parser.parse_args(argv)

    browser = find_browser()
    if browser is None:
        print("no headless browser found; the HTML remains the printable form", file=sys.stderr)
        return 3

    html = pathlib.Path(args.html).resolve()
    pdf = pathlib.Path(args.pdf).resolve()
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf}",
        html.as_uri(),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not pdf.exists():
        print(proc.stdout[-2000:], proc.stderr[-2000:], file=sys.stderr)
        return 1
    print(f"{pdf} ({pdf.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
