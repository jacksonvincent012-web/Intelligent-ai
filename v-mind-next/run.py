import os, sys, time, urllib.request
from pathlib import Path
HERE = Path(__file__).parent
os.chdir(HERE)
sys.path.insert(0, str(HERE))
os.environ.setdefault("V_MIND_PORT", "8010")
PORT = int(os.environ["V_MIND_PORT"])
import uvicorn
from server import app
print(f"V-Mind Next on http://127.0.0.1:{PORT}")
uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
