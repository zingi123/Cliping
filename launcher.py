"""DigiRGCloud.exe (PyInstaller --windowed). Lives next to app.py. Starts the backend hidden, opens a native-looking
app window (no tabs, no address bar), restarts the backend after an update (exit code 42), quits when the window closes."""
import ctypes, os, shutil, socket, subprocess, sys, threading, time, urllib.request     # នាំចូល module
from pathlib import Path                                                                # សម្រាប់ path

HERE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent  # folder ដែលមាន exe + app.py
VPY = HERE / ".venv" / "Scripts" / "python.exe"                                         # python ក្នុង .venv
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)                                      # លាក់ផ្ទាំងខ្មៅ
NEWCON = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)                                   # បង្ហាញ console ពេលដំឡើងលើកដំបូង
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",            # Edge (មានលើ Windows 10/11)
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",                   # ឬ Chrome
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]


def fatal(msg):                                                                         # បង្ហាញកំហុស (គ្មាន console)
    try: ctypes.windll.user32.MessageBoxW(0, msg, "DigiRGCloud", 0x10)                  # ផ្ទាំងសារ Windows
    except Exception: print(msg)
    sys.exit(1)


def add_ffmpeg():                                                                       # ដាក់ ffmpeg ក្នុង PATH
    for d in (HERE / "ffmpeg" / "bin", HERE.parent / "ffmpeg" / "bin"):                 # រកក្នុង app និង folder មេ
        if (d / "ffmpeg.exe").exists():                                                 # បើមាន
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")       # បន្ថែមចូល PATH


def ensure_env():                                                                       # បង្កើត .venv បើមិនទាន់មាន
    if VPY.exists(): return                                                             # មានរួចហើយ
    py = next((c for c in (["py", "-3"], ["python"]) if shutil.which(c[0])), None)      # រក Python ក្នុងប្រព័ន្ធ
    if not py: fatal("Python 3.10-3.13 not found. Run DigiRGCloud-Setup.bat first.")    # គ្មាន Python
    subprocess.check_call(py + ["-m", "venv", str(HERE / ".venv")], cwd=HERE, creationflags=NEWCON)  # បង្កើត venv
    subprocess.check_call([str(VPY), "-m", "pip", "install", "-r", "requirements.txt"], cwd=HERE, creationflags=NEWCON)  # ដំឡើង library


def healthy(port):                                                                      # server ឆ្លើយឬអត់?
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1): return True  # ឆ្លើយ OK
    except Exception: return False


def pick_port():                                                                        # ជ្រើស port
    p = int(os.environ.get("NEONCLIPPING_PORT", "8770"))                                # លំនាំដើម 8770 (ទុកទិន្នន័យ browser ដដែល)
    if healthy(p): return p                                                             # app កំពុងរត់ហើយ
    with socket.socket() as s:
        try: s.bind(("127.0.0.1", p)); return p                                         # port ទំនេរ
        except OSError:
            s.close(); t = socket.socket(); t.bind(("127.0.0.1", 0)); q = t.getsockname()[1]; t.close(); return q  # port ផ្សេង


def open_window(port):                                                                  # បើកផ្ទាំង app
    b = next((x for x in BROWSERS if os.path.exists(x)), None)                          # រក Edge/Chrome
    if not b: fatal("Microsoft Edge or Google Chrome is required.")                     # មិនមាន
    prof = Path(os.getenv("LOCALAPPDATA") or ".") / "DigiRGCloud" / "window"            # profile ផ្ទាល់ខ្លួន
    prof.mkdir(parents=True, exist_ok=True)                                             # បង្កើត folder
    subprocess.Popen([b, f"--app=http://127.0.0.1:{port}/", f"--user-data-dir={prof}",  # --app = គ្មាន tab/address bar
                      "--no-first-run", "--window-size=1280,820"]).wait()               # រង់ចាំរហូតបិទផ្ទាំង


def main():
    if not (HERE / "app.py").exists(): fatal("app.py not found next to DigiRGCloud.exe.")  # exe ខុស folder
    add_ffmpeg()                                                                        # ត្រៀម ffmpeg
    port = pick_port(); box = {"p": None}; stop = threading.Event()                     # port + ស្ថានភាព
    if not healthy(port):                                                               # មិនទាន់មាន app រត់
        ensure_env()                                                                    # ត្រៀម .venv
        os.environ["NEONCLIPPING_PORT"] = str(port)                                     # ប្រាប់ app ពី port
        log = open(HERE / "launcher.log", "ab")                                         # កត់ error ទុក
        def run():                                                                      # supervise backend
            while not stop.is_set():
                box["p"] = subprocess.Popen([str(VPY), "app.py"], cwd=HERE, stdout=log, stderr=log, creationflags=NOWIN)  # បើក backend លាក់
                if box["p"].wait() != 42: break                                         # 42 = update រួច បើកម្ដងទៀត
        threading.Thread(target=run, daemon=True).start()                               # រត់ក្នុង thread
        for _ in range(240):                                                            # រង់ចាំរហូត 60 វិនាទី
            if healthy(port): break
            time.sleep(0.25)
        else: fatal("App did not start. See launcher.log in the app folder.")           # មិនចាប់ផ្ដើម
    open_window(port)                                                                   # បើកផ្ទាំង (រង់ចាំបិទ)
    stop.set()                                                                          # ផ្ទាំងបិទ → បិទ backend
    if box["p"] and box["p"].poll() is None: box["p"].terminate()                       # បញ្ឈប់ app


if __name__ == "__main__":
    main()
