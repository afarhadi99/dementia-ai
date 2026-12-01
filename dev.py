"""Start the companion web app and its loopback household and voice gateway."""

import importlib.util
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parent


def require_free_port(port):
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            sys.exit(f"Port {port} is already in use or unavailable. Stop the existing server first.")


def stop(process):
    if os.name == "nt":
        if process.poll() is None:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True
            )
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def load_env_file(path=ROOT / ".env"):
    """Read KEY=value lines from .env. Variables already set in the shell take precedence."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip().removeprefix("export ").strip(), value.strip()
        if value[:1] in {'"', "'"} and value[-1:] == value[:1]:
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        if key and key not in os.environ:
            os.environ[key] = value


def main():
    load_env_file()
    node = shutil.which("node")
    next_cli = ROOT / "web/node_modules/next/dist/bin/next"
    if not node or not next_cli.is_file():
        sys.exit("Install Node.js and run npm ci --prefix web first.")
    if not importlib.util.find_spec("uvicorn"):
        sys.exit("Run this script with the Python environment containing gateway/requirements.txt.")
    web_port = int(os.environ.get("WEB_PORT", 3000))
    api_port = int(os.environ.get("GATEWAY_PORT", 8000))
    if web_port == api_port:
        sys.exit("WEB_PORT and GATEWAY_PORT must be different.")
    for port in (web_port, api_port):
        require_free_port(port)
    api_url = f"http://127.0.0.1:{api_port}"
    processes = []
    try:
        processes.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "gateway.app:app", "--host", "127.0.0.1",
             "--port", str(api_port), "--no-access-log"],
            cwd=ROOT, start_new_session=os.name != "nt",
        ))
        processes.append(subprocess.Popen(
            [node, str(next_cli), "dev", "--hostname", "127.0.0.1", "--port", str(web_port)],
            cwd=ROOT / "web", start_new_session=os.name != "nt",
            env={**os.environ, "GATEWAY_URL": api_url, "NEXT_TELEMETRY_DISABLED": "1"},
        ))
        print(f"Open http://127.0.0.1:{web_port} when Next.js is ready. Press Ctrl+C to stop.", flush=True)
        while all(process.poll() is None for process in processes):
            time.sleep(0.25)
        return next(process.returncode for process in processes if process.poll() is not None)
    except KeyboardInterrupt:
        return 0
    finally:
        for process in reversed(processes):
            stop(process)


if __name__ == "__main__":
    sys.exit(main())
