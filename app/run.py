"""
run.py - starts the whole Smart Retail app with ONE command (no .bat needed).

    python -m app.run

It starts:
  * the back end (uvicorn)  -> http://127.0.0.1:8000/docs
  * the screens (streamlit) -> http://localhost:8501  (opens in the browser)

Both use the Python of the environment you're in (.venv312), so activate it first.
Press Ctrl+C once in this terminal to stop BOTH.
Before running: start the SQL Warehouse in Databricks.
"""

import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # repo root
PY = sys.executable  # the Python of the active environment


def wait_for_back_end(seconds: int = 60) -> bool:
    """Wait until the back end answers, so the Home page doesn't say 'not running'."""
    for _ in range(seconds):
        try:
            urllib.request.urlopen("http://127.0.0.1:8000/docs", timeout=2)
            return True
        except Exception:
            time.sleep(1)
    return False


def main():
    os.chdir(ROOT)
    if not os.path.exists(".env"):
        sys.exit("[ERROR] .env not found in the repo root. Copy .env.example to .env and fill it in.")

    print("Starting the back end (uvicorn) ...")
    back_end = subprocess.Popen(
        [PY, "-m", "uvicorn", "app.api.main:app", "--reload", "--reload-dir", "app"])

    if not wait_for_back_end():
        print("[WARN] The back end is slow to start - check the messages above.")

    print("Starting the screens (streamlit) ...")
    screens = subprocess.Popen([PY, "-m", "streamlit", "run", "app/ui/Home.py"])

    print("\n  BACK END : http://127.0.0.1:8000/docs")
    print("  SCREENS  : http://localhost:8501")
    print("  Press Ctrl+C here to stop both.\n")

    try:
        while back_end.poll() is None and screens.poll() is None:
            time.sleep(1)
        print("[WARN] One of the two programs stopped - stopping the other one too.")
    except KeyboardInterrupt:
        print("\nStopping ...")
    finally:
        for proc in (screens, back_end):
            if proc.poll() is None:
                proc.terminate()
        for proc in (screens, back_end):
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        print("Stopped.")


if __name__ == "__main__":
    main()
