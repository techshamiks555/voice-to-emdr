"""The Voice-to-eMDR run: call, codes, rule-derived triage, human sign-off, local eMDR mock.

Every stage reaches its module through that module's command line or HTTP interface,
never by importing it: voice-intake (`voice call`), ontology-studio (`onto suggest`),
enterprise-sandbox (`sandbox serve` with its Workbench, OIDC provider and eMDR gateway
mock). The core packages (mdrkit, recordkit) are imported directly. The LLM proposes
(extracted facts, code suggestions), the rule engine decides (triage and deadline), and a
person signs: in scripted runs the signer is a fixture account labelled as scripted,
in a throwaway database. Nothing leaves the machine; the gateway is a local mock.
"""

from __future__ import annotations

import json
import os
import secrets
import shlex
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from mdrkit.case import CodeProposal, ComplaintCase, Evidence, get_fact
from mdrkit.risk_table import load_table
from mdrkit.rules import EnterpriseContext, triage

UMBRELLA = Path(__file__).resolve().parents[3]
REVIEWER = "reviewer-scripted"


def module_command(env_name: str, package: str, script: str) -> list[str]:
    """Command for a module CLI; override with e.g. PRODUCT_VOICE_CMD in a split copy."""
    default = f"uv run --frozen --package {package} {script}"
    return shlex.split(os.environ.get(env_name, default))


def folder(name: str) -> Path:
    return Path(os.environ.get(f"PRODUCT_{name.upper().replace('-', '_')}_DIR", UMBRELLA / name))


@dataclass
class Stage:
    name: str
    seconds: float
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class Run:
    card_id: str
    stages: list[Stage] = field(default_factory=list)
    result: dict[str, Any] = field(default_factory=dict)

    def stage(self, name: str, t0: float, **detail: Any) -> None:
        self.stages.append(Stage(name, round(time.perf_counter() - t0, 3), detail))


def voice_command(
    card_id: str,
    out: Path,
    *,
    scripted: bool,
    pool: tuple[int, int] | None = None,
    ask_advice: bool = False,
) -> list[str]:
    """The `voice call` command for one card; ``pool`` is (n, seed) when not the default pool."""
    cmd = [*module_command("PRODUCT_VOICE_CMD", "v2e-voice-intake", "voice"), "call"]
    cmd += ["--card", card_id, "--out", str(out)]
    if pool is not None:
        cmd += ["--n", str(pool[0]), "--seed", str(pool[1])]
    if scripted:
        cmd.append("--scripted")
    if ask_advice:
        cmd.append("--ask-advice")
    return cmd


def voice_call(
    card_id: str,
    out: Path,
    *,
    scripted: bool,
    offline: bool,
    pool: tuple[int, int] | None = None,
    ask_advice: bool = False,
) -> dict[str, Any]:
    cmd = voice_command(card_id, out, scripted=scripted, pool=pool, ask_advice=ask_advice)
    env = {**os.environ, "LOOPKIT_OFFLINE": "1" if offline else "0"}
    subprocess.run(cmd, cwd=folder("voice-intake"), env=env, check=True, capture_output=True)
    data: dict[str, Any] = json.loads(out.read_text())
    return data


def suggest_codes(narrative: str, *, offline: bool, k: int = 3) -> dict[str, Any]:
    cmd = [*module_command("PRODUCT_ONTO_CMD", "v2e-ontology-studio", "onto"), "suggest"]
    cmd += [narrative, "-k", str(k)]
    env = {**os.environ, "LOOPKIT_OFFLINE": "1" if offline else "0"}
    proc = subprocess.run(
        cmd, cwd=folder("ontology-studio"), env=env, check=True, capture_output=True, text=True
    )
    data: dict[str, Any] = json.loads(proc.stdout.strip().splitlines()[-1])
    return data


def with_codes(case: ComplaintCase, suggestion: dict[str, Any]) -> ComplaintCase:
    """Attach ranked suggestions as AI proposals; the reviewer accepts or rejects them.

    The confidence field holds a rank score (1 for the first suggestion, 1/2 for the
    second, ...), not a calibrated probability.
    """
    desc = get_fact(case, "event.description")
    evidence: list[Evidence] = list(desc.evidence)
    codes = [
        CodeProposal(
            code=code,
            annex=code[0],
            confidence=round(1.0 / (i + 1), 4),
            evidence=evidence,
            ontology_version=suggestion.get("ontology_version"),
        )
        for i, code in enumerate(suggestion.get("codes", []))
    ]
    return case.model_copy(update={"codes": codes})


class Workbench:
    """`sandbox serve` in a child process: Workbench, OIDC, eMDR gateway mock (localhost)."""

    def __init__(self, runtime: Path) -> None:
        self.runtime = runtime
        self.token = secrets.token_urlsafe(24)
        self.password = secrets.token_urlsafe(18)
        self.proc: subprocess.Popen[bytes] | None = None
        self.base = "http://127.0.0.1:8080"
        self.oidc = "http://127.0.0.1:8090"

    def __enter__(self) -> Workbench:
        sandbox = module_command("PRODUCT_SANDBOX_CMD", "v2e-enterprise-sandbox", "sandbox")
        cwd = folder("enterprise-sandbox")
        subprocess.run(
            [
                *sandbox,
                "add-user",
                REVIEWER,
                "--name",
                "Scripted Reviewer (fixture)",
                "--role",
                "reviewer",
                "--scripted",
                "--password-stdin",
                "--runtime",
                str(self.runtime),
            ],
            cwd=cwd,
            input=(self.password + "\n").encode(),
            check=True,
            capture_output=True,
        )
        env = {**os.environ, "WORKBENCH_INTAKE_TOKEN": self.token}
        self.proc = subprocess.Popen(
            [*sandbox, "serve", "--runtime", str(self.runtime)],
            cwd=cwd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 120
        while True:
            try:
                if httpx.get(f"{self.oidc}/.well-known/openid-configuration", timeout=2).is_success:
                    break
            except httpx.HTTPError:
                pass
            if self.proc.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("sandbox serve did not start (ports 8080 and 8090-8093 busy?)")
            time.sleep(0.5)
        return self

    def __exit__(self, *exc: Any) -> None:
        if self.proc is not None and self.proc.poll() is None:
            # SIGINT lets `sandbox serve` stop its services and remove its throwaway database.
            self.proc.send_signal(signal.SIGINT)
            try:
                self.proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def intake(
        self, case: ComplaintCase, transcript: dict[str, Any], context: dict[str, Any]
    ) -> dict[str, Any]:
        r = httpx.post(
            f"{self.base}/api/intake",
            json={
                "case": case.model_dump(mode="json"),
                "transcript": transcript,
                "context": context,
            },
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=60,
        )
        r.raise_for_status()
        data: dict[str, Any] = r.json()
        return data

    def sign_in(self) -> httpx.Client:
        wb = httpx.Client(base_url=self.base, timeout=60)
        r = wb.get("/login", follow_redirects=False)
        q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
        form = {k: q[k] for k in ("client_id", "redirect_uri", "state", "code_challenge", "nonce")}
        r = httpx.post(
            f"{self.oidc}/authorize",
            data={**form, "username": REVIEWER, "password": self.password},
            follow_redirects=False,
            timeout=60,
        )
        cb = urlparse(r.headers["location"])
        r = wb.get(f"/callback?{cb.query}", follow_redirects=False)
        if r.status_code != 303:
            raise RuntimeError("scripted reviewer sign-in failed")
        return wb


def run_card(
    card_id: str,
    *,
    scripted_caller: bool,
    offline: bool,
    pool: tuple[int, int] | None = None,
    ask_advice: bool = False,
    offline_codes: bool | None = None,
) -> Run:
    """One card through call, code suggestion and triage.

    ``offline_codes`` overrides ``offline`` for the code-suggestion stage only: a replayed
    call yields a narrative the ontology index may never have embedded.
    """
    run = Run(card_id)
    with tempfile.TemporaryDirectory() as tmp:
        t0 = time.perf_counter()
        call = voice_call(
            card_id,
            Path(tmp) / "call.json",
            scripted=scripted_caller,
            offline=offline,
            pool=pool,
            ask_advice=ask_advice,
        )
        run.stage("voice intake (simulated call, grounded extraction)", t0, **call["usage"])
        case = ComplaintCase.model_validate(call["case"])
        desc = get_fact(case, "event.description").value or ""
        t0 = time.perf_counter()
        codes_offline = offline if offline_codes is None else offline_codes
        codes = suggest_codes(str(desc), offline=codes_offline) if desc else {"codes": []}
        case = with_codes(case, codes)
        run.stage(
            "code suggestion (ontology-studio, hybrid retrieval)", t0, codes=codes.get("codes")
        )
        t0 = time.perf_counter()
        card = call["card"]
        result = triage(
            case,
            load_table(),
            EnterpriseContext(remedial_action_recorded=card["remedial_action_recorded"]),
        )
        run.stage("triage (mdrkit rule engine, rule-derived)", t0, category=result.category)
        run.result = {
            "agent_snapshot": call["agent_snapshot"],
            "caller": call["caller"],
            "expected_category": card["expected_category"],
            "triage_category": result.category,
            "deadline_utc": result.deadline_utc.isoformat() if result.deadline_utc else None,
            "rule_path": [h.rule_id for h in result.rule_path],
            "escalated": call["escalated"],
            "grounded_facts": len(call["grounded_facts"]),
            "codes": codes.get("codes"),
            "case": case.model_dump(mode="json"),
            "transcript": call["transcript"],
            "context": {"remedial_action_recorded": card["remedial_action_recorded"]},
        }
    return run


def sign_and_export(run: Run, runtime: Path) -> None:
    """Hand the case to the Workbench, sign as the scripted reviewer, export to the mock."""
    with Workbench(runtime) as wb:
        sign_and_export_with(wb, run)


def sign_and_export_with(wb: Workbench, run: Run) -> None:
    """The Workbench steps for one run against an already running Workbench."""
    t0 = time.perf_counter()
    case = ComplaintCase.model_validate(run.result["case"])
    created = wb.intake(case, run.result["transcript"], run.result["context"])
    run.stage("workbench intake (recordkit version, unsigned)", t0, record_id=created["record_id"])
    rid = created["record_id"]
    t0 = time.perf_counter()
    client = wb.sign_in()
    refused = client.post(f"/cases/{rid}/export")
    client.post(f"/cases/{rid}/sign", data={"meaning": "approval"}, follow_redirects=False)
    exported = client.post(f"/cases/{rid}/export")
    run.stage(
        "human sign-off (scripted fixture reviewer) and export to the local eMDR mock",
        t0,
        unsigned_export_status=refused.status_code,
        export_status=exported.status_code,
    )
    run.result["export"] = (
        exported.json()
        if exported.is_success
        else {"status": exported.status_code, "refused": exported.text[:300]}
    )
