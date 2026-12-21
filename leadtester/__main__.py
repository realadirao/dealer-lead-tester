"""python -m leadtester https://www.some-dealer.com"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Error as PWError
from playwright.sync_api import sync_playwright

from .models import CONFIRMED, FAILED, Lead, Result
from .rules import normalize_url
from .runner import DealerRun


def launch(p, headless: bool):
    """Installed Chrome if there is one, otherwise Playwright's Chromium. No disguises.
    Location and notification prompts are answered "Block", so nothing waits for a click."""
    for opts in ({"channel": "chrome"}, {}):
        try:
            return p.chromium.launch(headless=headless, args=["--deny-permission-prompts"], **opts)
        except PWError as e:
            err = e
    raise err


def write_summary(out: Path, results: list[Result]) -> None:
    (out / "results.json").write_text(json.dumps([r.to_dict() for r in results], indent=2), encoding="utf-8")
    cols = ["homepage", "status", "reason", "confirmation_text", "lead_request", "vehicle", "vehicle_url", "inventory_url", "form", "zip_code", "seconds"]
    with open(out / "summary.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(r.to_dict() for r in results)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="leadtester", description="Submit one test inquiry per dealership and report whether the site confirmed it.")
    ap.add_argument("urls", nargs="*", help="dealership homepage URL(s); leave out to be asked for them")
    ap.add_argument("--file", type=Path, help="text file with one homepage per line")
    ap.add_argument("--headless", action="store_true", help="no browser window (more sites block this)")
    ap.add_argument("--dry-run", action="store_true", help="fill the form but do not submit")
    ap.add_argument("--timeout", type=int, default=300, help="seconds allowed per site (default 300)")
    ap.add_argument("--out", type=Path, default=Path("runs"), help="folder for screenshots and results")
    a = ap.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # Windows consoles cannot print every character

    raw = list(a.urls)
    if a.file:
        raw += [l.strip() for l in a.file.read_text(encoding="utf-8-sig").splitlines() if l.strip() and not l.lstrip().startswith("#")]
    if not raw and sys.stdin.isatty():
        print("Paste a dealership homepage URL and press Enter. Add more on new lines, then press Enter on an empty line to start.")
        while True:
            try:
                line = input("URL: ").strip()
            except EOFError:
                break
            if not line:
                break
            raw += line.split()
    if not raw:
        ap.error("give at least one homepage URL or --file")
    try:
        urls = list(dict.fromkeys(normalize_url(u) for u in raw))
    except ValueError as e:
        ap.error(str(e))

    headless = a.headless
    if not headless and sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("No display found, running headless. Use xvfb-run for a windowed browser.")
        headless = True

    out = a.out / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    results: list[Result] = []
    with sync_playwright() as p:
        for i, url in enumerate(urls, 1):
            print(f"\n[{i}/{len(urls)}] {url}")
            folder = out / re.sub(r"[^A-Za-z0-9.-]+", "_", urlparse(url).netloc)
            browser = None
            try:  # a fresh browser per site: one crash or odd cookie cannot affect the next
                browser = launch(p, headless)
                ctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="en-US")
                r = DealerRun(ctx.new_page(), url, folder, Lead(), a.dry_run, a.timeout).run()
            except PWError as e:
                r = Result(homepage=url, status=FAILED, reason=f"browser error: {str(e).splitlines()[0]}")
            finally:
                if browser:
                    try:
                        browser.close()
                    except PWError:
                        pass
            results.append(r)
            write_summary(out, results)  # after every site, so a stopped batch keeps its results
            print(f"  => {r.status}: {r.reason}")
            if r.confirmation_text:
                print(f'     site said: "{r.confirmation_text}"')

    good = sum(r.status == CONFIRMED for r in results)
    print("\n" + "=" * 72)
    for r in results:
        print(f"{r.status:<12} {r.homepage}\n{'':<12} {r.confirmation_text or r.reason}")
    print(f"\nConfirmed by the site: {good} of {len(results)}. Evidence: {out}")
    return 0 if good == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
