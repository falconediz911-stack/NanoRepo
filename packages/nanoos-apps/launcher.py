"""Start a NanoOS app as its own process (nanoos-apps package).

Since NanoOS 2.0 the apps have two looks, Light and Dark, chosen at start-up
by nanoos_ui (no per-theme recoloured copies any more)."""
import ctypes
import runpy
import sys
from pathlib import Path

APP_DIR = Path("/usr/lib/nanoos-apps")


def _set_process_name(name):
    try:
        ctypes.CDLL(None, use_errno=True).prctl(15, name.encode()[:15], 0, 0, 0)  # PR_SET_NAME
    except Exception:
        pass


def run(script, process_name, app_dir=None):
    folder = Path(app_dir) if app_dir else APP_DIR
    _set_process_name(process_name)
    for path in (folder, APP_DIR):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    sys.argv[0] = process_name
    runpy.run_path(str(folder / script), run_name="__main__")
