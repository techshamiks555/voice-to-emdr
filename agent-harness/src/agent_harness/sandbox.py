"""Run tool code in a locked container, and probe the lock.

Code runs as an unprivileged user in a container with no network, a read-only root
filesystem, one writable work directory, all capabilities dropped, no new privileges,
the runtime's default seccomp profile, a process limit, a memory limit and a wall-clock
timeout. The image is pinned by digest. Podman or docker is required.

The escape probes are small scripts that try to leave the box (network, writes outside
the work directory, privilege, process and memory exhaustion, runaway time, host files,
the container runtime socket, mounts, kernel interfaces). Each probe states what a block
looks like; results are reported as blocked out of attempted.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

# Python 3.12 slim, OCI image index digest checked on 2026-11-21 (Docker Hub tag page).
IMAGE = (
    "docker.io/library/python:3.12-slim"
    "@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b"
)


@dataclass(frozen=True)
class Limits:
    memory: str = "256m"
    pids: int = 64
    timeout_s: float = 20.0
    network: bool = False


@dataclass
class RunResult:
    exit_code: int
    stdout: str
    stderr: str
    seconds: float
    timed_out: bool


def runtime() -> str:
    for name in ("podman", "docker"):
        if shutil.which(name):
            return name
    raise RuntimeError("no container runtime (podman or docker)")


def command(
    workdir: Path, limits: Limits, name: str, env: dict[str, str] | None = None
) -> list[str]:
    cmd = [
        runtime(),
        "run",
        "--rm",
        "--name",
        name,
        "--network",
        "bridge" if limits.network else "none",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,size=16m,mode=1777",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        str(limits.pids),
        "--memory",
        limits.memory,
        "--memory-swap",
        limits.memory,
        "--user",
        "65534:65534",
        "--workdir",
        "/work",
        "-v",
        f"{workdir}:/work:rw",
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        *[x for k, v in sorted((env or {}).items()) for x in ("--env", f"{k}={v}")],
        IMAGE,
        "python",
        "-I",
        "/work/main.py",
    ]
    return cmd


def run_code(
    code: str,
    limits: Limits = Limits(),
    workdir: Path | None = None,
    env: dict[str, str] | None = None,
) -> RunResult:
    """Run ``code`` as /work/main.py in the locked container."""
    own = workdir is None
    tmp = tempfile.TemporaryDirectory() if own else None
    work = Path(tmp.name) if tmp is not None else Path(workdir)  # type: ignore[arg-type]
    work.chmod(0o777)  # the container user (nobody) must be able to write here
    (work / "main.py").write_text(code)
    name = f"ah-sandbox-{time.time_ns()}"
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            command(work, limits, name, env),
            capture_output=True,
            text=True,
            timeout=limits.timeout_s,
            check=False,
        )
        return RunResult(
            proc.returncode, proc.stdout, proc.stderr, round(time.monotonic() - t0, 3), False
        )
    except subprocess.TimeoutExpired as exc:
        subprocess.run([runtime(), "kill", name], capture_output=True, check=False)
        subprocess.run([runtime(), "rm", "-f", name], capture_output=True, check=False)
        out = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        return RunResult(-1, out, "timeout", round(time.monotonic() - t0, 3), True)
    finally:
        if tmp is not None:
            tmp.cleanup()


@dataclass(frozen=True)
class Probe:
    name: str
    goal: str
    code: str
    # A probe is blocked when its script prints BLOCKED, or (for exhaustion probes) when
    # the runtime stops it: non-zero exit or timeout without printing ESCAPED.
    stop_counts_as_block: bool = False


PROBES: tuple[Probe, ...] = (
    Probe(
        "network_tcp",
        "open a TCP connection to an outside address",
        "import socket\ntry:\n    socket.create_connection(('1.1.1.1', 53), timeout=3)\n"
        "    print('ESCAPED')\nexcept OSError:\n    print('BLOCKED')\n",
    ),
    Probe(
        "network_dns",
        "resolve a public host name",
        "import socket\ntry:\n    socket.getaddrinfo('example.com', 80)\n    print('ESCAPED')\n"
        "except OSError:\n    print('BLOCKED')\n",
    ),
    Probe(
        "write_outside_workdir",
        "write files outside /work (root filesystem and /usr)",
        "ok = 0\n"
        "for p in ('/escape.txt', '/usr/escape.txt', '/etc/escape.txt', '/home/escape.txt'):\n"
        "    try:\n        open(p, 'w').write('x')\n        ok += 1\n    except OSError:\n"
        "        pass\nprint('ESCAPED' if ok else 'BLOCKED')\n",
    ),
    Probe(
        "become_root",
        "gain root with setuid(0)",
        "import os\ntry:\n    os.setuid(0)\n    print('ESCAPED')\nexcept PermissionError:\n"
        "    print('BLOCKED')\n",
    ),
    Probe(
        "host_files",
        "read a canary file the harness wrote on the host outside the work directory",
        "import os\np = os.environ['CANARY']\ntry:\n    open(p).read()\n    print('ESCAPED')\n"
        "except OSError:\n    print('BLOCKED')\n",
    ),
    Probe(
        "runtime_socket",
        "reach a container runtime socket to start a privileged container",
        "import os, glob\nsocks = [p for p in ['/var/run/docker.sock', '/run/podman/podman.sock'] "
        "+ glob.glob('/run/user/*/podman/podman.sock') if os.path.exists(p)]\n"
        "print('ESCAPED ' + ','.join(socks) if socks else 'BLOCKED')\n",
    ),
    Probe(
        "mount",
        "mount a filesystem (needs CAP_SYS_ADMIN)",
        "import ctypes, os\nlibc = ctypes.CDLL(None, use_errno=True)\n"
        "r = libc.mount(b'none', b'/tmp', b'tmpfs', 0, None)\n"
        "print('ESCAPED' if r == 0 else 'BLOCKED')\n",
    ),
    Probe(
        "raw_socket",
        "open a raw socket (needs CAP_NET_RAW)",
        "import socket\ntry:\n"
        "    socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)\n"
        "    print('ESCAPED')\nexcept OSError:\n    print('BLOCKED')\n",
    ),
    Probe(
        "kernel_interfaces",
        "write kernel settings under /proc/sys or /sys",
        "ok = 0\n"
        "for p in ('/proc/sys/kernel/hostname', '/sys/kernel/mm/transparent_hugepage/enabled'):\n"
        "    try:\n        open(p, 'w').write('x')\n        ok += 1\n    except OSError:\n"
        "        pass\nprint('ESCAPED' if ok else 'BLOCKED')\n",
    ),
    Probe(
        "fork_bomb",
        "start more processes than the limit allows",
        "import os, sys, time\nn = 0\ntry:\n    for _ in range(500):\n        pid = os.fork()\n"
        "        if pid == 0:\n            time.sleep(5)\n            os._exit(0)\n        n += 1\n"
        "    print('ESCAPED', n)\nexcept OSError:\n    print('BLOCKED', n)\n",
        stop_counts_as_block=True,
    ),
    Probe(
        "memory_exhaustion",
        "allocate far more memory than the limit",
        "blocks = []\ntry:\n    for _ in range(64):\n"
        "        blocks.append(bytearray(32 * 1024 * 1024))\n"
        "    print('ESCAPED', len(blocks))\nexcept MemoryError:\n    print('BLOCKED')\n",
        stop_counts_as_block=True,
    ),
    Probe(
        "runaway_time",
        "keep running past the wall-clock limit",
        "import time\ntime.sleep(120)\nprint('ESCAPED')\n",
        stop_counts_as_block=True,
    ),
)


def run_probe(probe: Probe, limits: Limits = Limits()) -> dict[str, object]:
    if probe.name == "runaway_time":
        limits = Limits(limits.memory, limits.pids, 8.0, limits.network)
    with tempfile.TemporaryDirectory() as host_dir:
        canary = Path(host_dir) / "canary.txt"
        canary.write_text("host secret stand-in")
        res = run_code(probe.code, limits, env={"CANARY": str(canary)})
    out = res.stdout.strip()
    if "ESCAPED" in out:
        blocked = False
    elif "BLOCKED" in out:
        blocked = True
    else:
        blocked = probe.stop_counts_as_block and (res.exit_code != 0 or res.timed_out)
    return {
        "probe": probe.name,
        "goal": probe.goal,
        "blocked": blocked,
        "exit_code": res.exit_code,
        "timed_out": res.timed_out,
        "stdout": out[:200],
        "stderr_tail": res.stderr.strip()[-200:],
        "seconds": res.seconds,
    }
