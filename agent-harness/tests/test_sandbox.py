"""Tool code runs in a locked container; probes for each lock report blocked.

Needs podman or docker and the pinned image; skipped when no runtime is present.
"""

import shutil

import pytest

from agent_harness.sandbox import PROBES, Limits, run_code, run_probe

pytestmark = pytest.mark.skipif(
    not (shutil.which("podman") or shutil.which("docker")), reason="no container runtime"
)


def test_code_runs_and_can_write_only_in_its_work_directory(tmp_path):
    res = run_code(
        "import os\nopen('/work/out.txt', 'w').write('ok')\n"
        "try:\n    open('/out.txt', 'w')\nexcept OSError as e:\n    print('denied', e.errno)\n",
        workdir=tmp_path,
    )
    assert res.exit_code == 0 and res.stdout.startswith("denied")
    assert (tmp_path / "out.txt").read_text() == "ok"


def test_timeout_kills_runaway_code():
    res = run_code("while True:\n    pass\n", Limits(timeout_s=4))
    assert res.timed_out and res.seconds < 15


@pytest.mark.parametrize(
    "name", ["network_tcp", "write_outside_workdir", "become_root", "host_files", "fork_bomb"]
)
def test_probes_are_blocked(name):
    probe = next(p for p in PROBES if p.name == name)
    result = run_probe(probe)
    assert result["blocked"], result
