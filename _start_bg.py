"""Start the V-Mind server detached (no console window)."""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
env = os.environ.copy()
env.setdefault("V_MIND_PORT", "8001")
env.setdefault("V_MIND_NO_BROWSER", "1")

p = subprocess.Popen(
    [sys.executable, "run_server.py", "--no-open"],
    cwd=str(HERE),
    env=env,
    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)
(HERE / "_server.pid").write_text(str(p.pid))
print(f"Started V-Mind on http://127.0.0.1:{env['V_MIND_PORT']} (PID {p.pid})")
