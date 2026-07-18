"""Run the internal chat + employee together, with one command.

Starts the Internal Messaging System (SQLite, zero-infra), waits for it to be
healthy, seeds the starting channel, then launches the employee worker pointed at
it. Ctrl+C stops everything.

Usage (use the project's Python, e.g. the .venv one):
    python scripts/run_local.py                 # chat + seed + employee
    python scripts/run_local.py --no-employee   # just chat + seed (no OpenAI key needed)
    python scripts/run_local.py --port 8085

Env:
    EMPLOYEE_OPENAI_API_KEY   required unless --no-employee (the employee's LLM)
    CHAT_DB_PATH              optional (default ./data/chat.db)
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _wait_health(url: str, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001 — not up yet
            time.sleep(0.5)
    return False


def _shutdown(procs: list[subprocess.Popen]) -> None:
    for p in reversed(procs):
        if p.poll() is None:
            p.terminate()
    for p in reversed(procs):
        try:
            p.wait(timeout=5)
        except Exception:  # noqa: BLE001
            p.kill()


def main() -> int:
    try:
        sys.stdout.reconfigure(line_buffering=True)   # show progress live, not on exit
    except Exception:  # noqa: BLE001
        pass

    ap = argparse.ArgumentParser(description="Run internal chat + employee locally.")
    ap.add_argument("--port", type=int, default=8085)
    ap.add_argument("--no-employee", action="store_true", help="chat + seed only")
    ap.add_argument("--db", default=os.environ.get("CHAT_DB_PATH", str(ROOT / "data" / "chat.db")))
    args = ap.parse_args()

    env = dict(os.environ)
    env["CHAT_DB_PATH"] = args.db
    base = f"http://localhost:{args.port}"
    py = sys.executable
    procs: list[subprocess.Popen] = []

    # 1) chat server
    print(f"[run_local] starting internal chat on {base}  (db={args.db})")
    procs.append(subprocess.Popen(
        [py, "-m", "uvicorn", "services.internal_messaging.app.main:app",
         "--port", str(args.port), "--log-level", "warning"],
        cwd=str(ROOT), env=env,
    ))
    if not _wait_health(f"{base}/health"):
        print("[run_local] ERROR: chat did not become healthy")
        _shutdown(procs)
        return 1
    print("[run_local] chat is up.")

    # 2) seed one channel (idempotent)
    print("[run_local] seeding world ...")
    subprocess.run([py, "-m", "services.internal_messaging.bootstrap"],
                   cwd=str(ROOT), env=env, check=False)

    # 3) employee worker (unless skipped)
    if not args.no_employee:
        if not env.get("EMPLOYEE_OPENAI_API_KEY"):
            print("[run_local] WARNING: EMPLOYEE_OPENAI_API_KEY not set — the employee "
                  "will error when a persona activates. Use --no-employee to skip it.")
        env.setdefault("EMPLOYEE_INTERNAL_MESSAGING_URL", base)
        print("[run_local] starting employee worker ...")
        procs.append(subprocess.Popen(
            [py, "-m", "services.employee.app.main"], cwd=str(ROOT), env=env,
        ))

    print("\n[run_local] Running. Wake the employee by posting a mention, e.g.:")
    print(f'  curl -X POST {base}/api/channels/<CID>/messages '
          f'-H "Authorization: Bearer COO-1" -H "Content-Type: application/json" '
          f'-d "{{\\"body\\":\\"status @EMP-QA-17\\"}}"')
    print("  (get <CID> from the 'created ... channel' line above)")
    print("[run_local] Ctrl+C to stop everything.\n")

    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        print("[run_local] a process exited; shutting down the rest.")
    except KeyboardInterrupt:
        print("\n[run_local] stopping ...")
    _shutdown(procs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
