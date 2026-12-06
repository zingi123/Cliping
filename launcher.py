"""Becomes DigiRGCloud.exe (PyInstaller). Lives in the install folder next to app.py.
First run: builds .venv. Then starts the app, opens the browser, restarts after an update."""
import os, subprocess, sys, time, webbrowser
from pathlib import Path

HERE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
VPY = HERE / ".venv" / "Scripts" / "python.exe"
PORT = os.environ.get("NEONCLIPPING_PORT", "8770")


def ensure_env():
    if VPY.exists():
        return
    print("First run: installing (5-15 min, needs internet)...")
    subprocess.check_call(["python", "-m", "venv", str(HERE / ".venv")], cwd=HERE)
    subprocess.check_call([str(VPY), "-m", "pip", "install", "-r", "requirements.txt"], cwd=HERE)


def main():
    ensure_env()
    opened = False
    while True:
        p = subprocess.Popen([str(VPY), "app.py"], cwd=HERE)
        if not opened:
            time.sleep(4); webbrowser.open(f"http://127.0.0.1:{PORT}"); opened = True
        code = p.wait()
        if code != 42:          # 42 = "updated, restart me"
            break


if __name__ == "__main__":
    main()
