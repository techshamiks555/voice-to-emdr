"""Canary release with automatic rollback, monitored by an anytime-valid e-process.

Traffic moves to the candidate in steps (for example 10, 25, 50 and 100 percent). Every
candidate reply is checked (here: does it parse as JSON and match the schema). A betting
e-process tests H0: candidate failure rate <= the allowed rate; it may be checked after
every request without inflating the false-alarm rate. When it rejects, or when a step's
latency p95 breaches the SLO, all traffic returns to the baseline at once and the event
is recorded. A canary that clears every step stops at "awaiting approval": promotion to
production still needs a human signature.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import numpy as np
from jsonschema import Draft202012Validator

from loopkit.sequential import BettingEProcess


@dataclass(frozen=True)
class CanaryPlan:
    steps: tuple[float, ...] = (0.1, 0.25, 0.5, 1.0)
    requests_per_step: int = 80
    allowed_failure_rate: float = 0.05
    alpha: float = 0.05
    latency_p95_ms: float = 500.0
    seed: int = 20261121


@dataclass
class CanaryRun:
    events: list[dict[str, Any]] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)
    outcome: str = ""  # rolled_back or awaiting_approval
    rolled_back_at: int | None = None


def run_canary(
    baseline_url: str,
    candidate_url: str,
    prompts: list[str],
    schema: dict[str, Any],
    plan: CanaryPlan = CanaryPlan(),
    headers: dict[str, str] | None = None,
) -> CanaryRun:
    rng = random.Random(plan.seed)
    validator = Draft202012Validator(schema)
    monitor = BettingEProcess(m=plan.allowed_failure_rate, alpha=plan.alpha)
    out = CanaryRun()
    weight = 0.0
    with httpx.Client(timeout=60, headers=headers or {}) as http:
        for step, share in enumerate(plan.steps):
            weight = share
            out.events.append({"event": "shift", "step": step, "candidate_share": share})
            latencies: list[float] = []
            for _ in range(plan.requests_per_step):
                arm = "candidate" if rng.random() < weight else "baseline"
                url = candidate_url if arm == "candidate" else baseline_url
                prompt = prompts[rng.randrange(len(prompts))]
                t0 = time.perf_counter()
                ok = False
                try:
                    r = http.post(
                        f"{url}/v1/chat/completions",
                        json={
                            "model": "served",
                            "messages": [{"role": "user", "content": prompt}],
                            "response_format": {
                                "type": "json_schema",
                                "json_schema": {"schema": schema},
                            },
                        },
                    )
                    if r.status_code == 200:
                        text = r.json()["choices"][0]["message"]["content"]
                        ok = not any(True for _ in validator.iter_errors(json.loads(text)))
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                    # A timeout, refused connection or malformed reply counts as a failure.
                    ok = False
                ms = (time.perf_counter() - t0) * 1000.0
                n = len(out.requests)
                out.requests.append(
                    {"i": n, "step": step, "arm": arm, "ok": ok, "ms": round(ms, 3)}
                )
                if arm != "candidate":
                    continue
                latencies.append(ms)
                monitor.update(0.0 if ok else 1.0)
                if monitor.rejected:
                    out.events.append(
                        {
                            "event": "rollback",
                            "reason": "candidate failure rate above the allowed rate "
                            f"(e-process capital {monitor.capital:.2f} >= {1 / plan.alpha:.0f})",
                            "after_request": n,
                            "candidate_requests": monitor.t,
                        }
                    )
                    out.outcome, out.rolled_back_at = "rolled_back", n
                    return out
            p95 = float(np.percentile(latencies, 95)) if latencies else 0.0
            if latencies and p95 > plan.latency_p95_ms:
                out.events.append(
                    {
                        "event": "rollback",
                        "reason": f"step p95 {p95:.1f} ms over the SLO",
                        "step": step,
                    }
                )
                out.outcome, out.rolled_back_at = "rolled_back", len(out.requests) - 1
                return out
            out.events.append({"event": "step_passed", "step": step, "p95_ms": round(p95, 3)})
    out.outcome = "awaiting_approval"
    out.events.append({"event": "awaiting_approval", "note": "promotion needs a human signature"})
    return out
