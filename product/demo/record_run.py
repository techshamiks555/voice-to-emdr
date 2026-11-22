"""The recorded product run: one live synthetic call, then the Workbench steps in a browser.

Run from the product folder (needs Ollama with the pinned extraction model, podman or
docker, and the `browser` extra):

    uv run python demo/record_run.py --card card-5-0054

The caller is scripted: it answers from its synthetic card, so what the call contains is
known. The extraction model runs live. The script prints every stage with its time and
model use (the terminal half of the demo, recorded with asciinema from demo/demo.sh), then
drives a headless browser through the Workbench and saves the video as
demo/workbench.webm: sign-in at the sandbox OIDC provider, the case page with evidence and
the rule-derived triage, an export refused before signing, the approval signature after a
fresh sign-in, and the export to the local eMDR mock. The signer is a fixture account
labelled as scripted, in a throwaway database. Every call and case here is synthetic;
nothing leaves the machine.
"""

from __future__ import annotations

import argparse
import shutil
import tempfile
import time
from pathlib import Path

from mdrkit.case import ComplaintCase
from voice_to_emdr.cli import print_run
from voice_to_emdr.pipeline import REVIEWER, Workbench, run_card

HERE = Path(__file__).resolve().parent


def browser_steps(wb: Workbench, rid: str, video_dir: Path) -> dict[str, int]:
    from playwright.sync_api import sync_playwright

    status: dict[str, int] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            record_video_dir=str(video_dir), viewport={"width": 1280, "height": 900}
        )
        page = ctx.new_page()
        page.goto(f"{wb.base}/login")
        page.fill("input[name=username]", REVIEWER)
        page.fill("input[name=password]", wb.password)
        time.sleep(0.8)
        page.click("button")
        page.wait_for_url(f"{wb.base}/cases")
        time.sleep(1.0)
        page.goto(f"{wb.base}/cases/{rid}")
        page.mouse.wheel(0, 600)
        time.sleep(2.0)
        resp = page.request.post(f"{wb.base}/cases/{rid}/export")
        status["export_before_signing"] = resp.status
        page.goto(f"{wb.base}/cases/{rid}")
        page.mouse.wheel(0, 2000)
        time.sleep(1.0)
        page.click("button[value=approval]")
        time.sleep(1.5)
        page.mouse.wheel(0, 2000)
        with page.expect_navigation():
            page.click("text=Export to the local eMDR mock")
        status["export_after_signing"] = 200 if '"gateway_status": 200' in page.content() else 0
        time.sleep(2.0)
        ctx.close()
        browser.close()
    return status


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", default="card-5-0054")
    ap.add_argument("--replay", action="store_true", help="replay model calls from the cache")
    ap.add_argument(
        "--model-caller",
        dest="scripted_caller",
        action="store_false",
        help="simulated model caller instead of the scripted caller that answers from the card",
    )
    args = ap.parse_args()
    run = run_card(args.card, scripted_caller=args.scripted_caller, offline=args.replay)
    with tempfile.TemporaryDirectory() as tmp, Workbench(Path(tmp) / "runtime") as wb:
        t0 = time.perf_counter()
        created = wb.intake(
            ComplaintCase.model_validate(run.result["case"]),
            run.result["transcript"],
            run.result["context"],
        )
        run.stage("workbench intake (recordkit version, unsigned)", t0)
        t0 = time.perf_counter()
        video_dir = Path(tmp) / "video"
        status = browser_steps(wb, created["record_id"], video_dir)
        run.stage(
            "reviewer in the browser: sign-in, evidence, sign, export (scripted)", t0, **status
        )
        videos = sorted(video_dir.glob("*.webm"))
        if videos:
            shutil.copy(videos[0], HERE / "workbench.webm")
    print_run(run)
    for s in run.stages[-1:]:
        after = s.detail.get("export_after_signing") == 200
        print(
            f"  browser: export before signing HTTP {s.detail.get('export_before_signing')}, "
            f"after signing {'accepted by the mock' if after else 'refused'}"
        )
    print("  video: demo/workbench.webm (synthetic data; fixture reviewer labelled as scripted)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
