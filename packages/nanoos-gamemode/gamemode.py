#!/usr/bin/env python3
"""NanoOS Game Mode (2.0, simple).

Games get a performance profile automatically: the nanoos-gamemode-watch
user service notices when a Steam game starts and applies that game's
profile (or the default one) through Feral GameMode, then restores
everything when it exits. This app turns that on or off, picks the default
profile, sets a profile per game, and installs the gaming tools.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QProcess
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

sys.path[:0] = ["/usr/lib/nanoos-gamemode", "/usr/lib/nanoos-apps"]
import nanoos_gamemode_core as core  # noqa: E402
import nanoos_ui  # noqa: E402
from nanoos_ui import ActionCard, NanoShell  # noqa: E402

APP_NAME = "NanoOS Game Mode"
DESKTOP_ID = "org.nanoos.GameMode"
WATCH_SERVICE = "nanoos-gamemode-watch.service"
PACMAN = shutil.which("pacman") or "/usr/bin/pacman"
STEAM_ROOTS = [
    Path.home() / ".local/share/Steam",
    Path.home() / ".steam/steam",
    Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
]
PROFILES = {
    "Balanced": "Normal speed, quieter and cooler.",
    "Performance": "Higher clocks while you play.",
    "Gaming": "Everything for the lowest frame times (recommended).",
}
SWITCHES = [
    ("gpu_performance", "Graphics at full power", "Keeps the GPU at its highest clocks."),
    ("scheduler_optimization", "Game first", "The game gets CPU time before background apps."),
    ("io_optimization", "Fast loading", "The game's disk reads go first."),
    ("screensaver_inhibit", "Screen stays on", "No screen saver or sleep while playing."),
]
NOT_GAMES = re.compile(r"proton|steam linux runtime|steamworks common|steamvr", re.I)
TOOLS = [
    ("GameMode", "The daemon that applies the profiles (needed).", ["gamemode", "lib32-gamemode"]),
    ("Steam", "Valve's game store and launcher.", ["steam"]),
    ("MangoHud", "FPS and temperature overlay.", ["mangohud", "lib32-mangohud"]),
    ("Gamescope", "Frame limits and upscaling for any game.", ["gamescope"]),
]


def save_state(state):
    core.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    core.STATE_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    # gamemode.ini always matches the chosen default profile.
    try:
        core.GAMEMODE_CONFIG.write_text(core.render_gamemode_ini(state), encoding="utf-8")
    except OSError:
        pass


def read(path):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return ""


def read_first(path, pattern):
    match = re.search(pattern, read(path))
    return match.group(1).strip() if match else ""


def installed_packages():
    try:
        return set(subprocess.run(["pacman", "-Qq"], capture_output=True, text=True).stdout.split())
    except OSError:
        return set()


def user_systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def steam_games():
    """[(appid, name)] of installed Steam games, sorted by name."""
    libraries = set()
    for root in STEAM_ROOTS:
        steamapps = root / "steamapps"
        if not steamapps.is_dir():
            continue
        libraries.add(steamapps.resolve())
        try:
            text = (steamapps / "libraryfolders.vdf").read_text(errors="replace")
        except OSError:
            text = ""
        for path in re.findall(r'"path"\s*"([^"]+)"', text):
            if (Path(path) / "steamapps").is_dir():
                libraries.add((Path(path) / "steamapps").resolve())
    games = {}
    for steamapps in libraries:
        for manifest in steamapps.glob("appmanifest_*.acf"):
            try:
                text = manifest.read_text(errors="replace")
            except OSError:
                continue
            appid = re.search(r'"appid"\s*"(\d+)"', text)
            name = re.search(r'"name"\s*"([^"]+)"', text)
            if appid and name and not NOT_GAMES.search(name.group(1)):
                games[appid.group(1)] = name.group(1)
    return sorted(games.items(), key=lambda item: item[1].casefold())


class GameModeWindow(NanoShell):
    APP_NAME = APP_NAME
    MENU = ["Overview", "Profiles", "Per-Game", "Hardware", "Settings"]
    START_PAGE = "Overview"

    def __init__(self):
        self.state = core.load_state()
        self.request = None          # gamemoded -r while "Use now" is on
        super().__init__()

    def build_pages(self):
        self.build_main()
        self.build_profiles()
        self.build_games()
        self.build_hardware()
        self.build_tools()

    # ------------------------------------------------------------ Game Mode
    def build_main(self):
        page, layout = self.page_header(
            "Overview", "Games get more performance automatically while they run.")
        installed = shutil.which("gamemoded") is not None
        auto = bool(self.state.get("auto_profiles", True))
        card = ActionCard(
            "Automatic for every game",
            "When a Steam game starts its profile is applied; when it closes, everything goes back."
            if installed else "Install GameMode first (Settings).",
            "Turn off" if auto else "Turn on", self.toggle_auto, enabled=installed)
        card.set_badge("On" if auto else "Off", "ok" if auto else "info")
        layout.addWidget(card)

        now = self.request is not None and self.request.state() != QProcess.ProcessState.NotRunning
        card = ActionCard(
            "Use it now", "Apply the default profile right now, until you turn it off or close this app.",
            "Stop" if now else "Start", self.toggle_now, enabled=installed)
        if now:
            card.set_badge("Running", "ok")
        layout.addWidget(card)

        current = self.state.get("profile") if self.state.get("profile") in PROFILES else "Gaming"
        layout.addWidget(ActionCard("Default profile", f"{current}: {PROFILES[current]}",
                                    "Change", lambda: self.show_page("Profiles")))
        layout.addStretch(1)
        self.add_page("Overview", page)

    def build_profiles(self):
        page, layout = self.page_header(
            "Profiles", "The profile every game gets unless it has its own (Per-Game).")
        current = self.state.get("profile") if self.state.get("profile") in PROFILES else "Gaming"
        for name, description in PROFILES.items():
            card = ActionCard(name, description, "Use", lambda n=name: self.set_profile(n))
            if name == current:
                card.set_badge("Default", "ok")
                card.set_action(visible=False)
            layout.addWidget(card)
        layout.addStretch(1)
        self.add_page("Profiles", page)

    def toggle_auto(self):
        # The watcher service always runs (enabled for every user); it
        # follows this setting, so nothing needs root.
        enable = not self.state.get("auto_profiles", True)
        self.state["auto_profiles"] = enable
        save_state(self.state)
        if enable:
            user_systemctl("start", WATCH_SERVICE)
        self.status.setText("Automatic profiles on." if enable else "Automatic profiles off.")
        self.build_main()

    def toggle_now(self):
        if self.request is not None and self.request.state() != QProcess.ProcessState.NotRunning:
            self.request.terminate()
            self.request.waitForFinished(1500)
            self.request = None
            self.status.setText("Game Mode stopped.")
        else:
            save_state(self.state)
            self.request = QProcess(self)
            self.request.start(shutil.which("gamemoded") or "/usr/bin/gamemoded", ["-r"])
            self.status.setText(f"Game Mode running with the {self.state.get('profile', 'Gaming')} profile.")
        self.build_main()

    def set_profile(self, name):
        self.state["profile"] = name
        save_state(self.state)
        self.status.setText(f"Default profile: {name}.")
        self.build_main()
        self.build_profiles()

    # ------------------------------------------------------------ Games
    def build_games(self):
        page, layout = self.page_header(
            "Per-Game", "Give a game its own profile. Others use the default profile.",
            action=("Refresh", self.build_games))
        games = steam_games()
        if not games:
            layout.addWidget(ActionCard("No Steam games found", "Install a game in Steam, then press Refresh."))
        assignments = self.state.get("game_profiles") if isinstance(self.state.get("game_profiles"), dict) else {}
        for appid, name in games:
            key = core.game_key("Steam", appid)
            profile = assignments.get(key) if assignments.get(key) in PROFILES else None
            card = ActionCard(name, f"Profile: {profile or 'default'}", "Change",
                              lambda k=key, n=name: self.change_game(k, n))
            if profile:
                card.set_badge(profile, "info")
            layout.addWidget(card)
        layout.addStretch(1)
        self.add_page("Per-Game", page)

    def change_game(self, key, name):
        choices = ["Default", *PROFILES]
        current = (self.state.get("game_profiles") or {}).get(key, "Default")
        value, ok = QInputDialog.getItem(self, name, "Profile for this game:", choices,
                                         choices.index(current) if current in choices else 0, False)
        if not ok:
            return
        profiles = dict(self.state.get("game_profiles") or {})
        if value == "Default":
            profiles.pop(key, None)
        else:
            profiles[key] = value
        self.state["game_profiles"] = profiles
        save_state(self.state)
        self.build_games()

    # ------------------------------------------------------------ Tools
    def build_tools(self):
        page, layout = self.page_header("Settings", "What a profile changes, the look of the app, and gaming software.")
        layout.addWidget(self.group_label("While a game runs"))
        for key, title, description in SWITCHES:
            on = self.state.get(key, True)
            card = ActionCard(title, description, "Turn off" if on else "Turn on",
                              lambda k=key: self.toggle_setting(k))
            card.set_badge("On" if on else "Off", "ok" if on else "info")
            layout.addWidget(card)
        layout.addWidget(self.group_label("Appearance"))
        look = nanoos_ui.theme_setting()
        for value, title in (("dark", "Dark"), ("light", "Light"), ("system", "Follow the desktop")):
            card = ActionCard(title, "", "Use", lambda v=value: self.set_theme(v))
            if value == look:
                card.set_badge("In use", "ok")
                card.set_action(visible=False)
            layout.addWidget(card)
        layout.addWidget(self.group_label("Gaming software"))
        installed = installed_packages()
        for title, description, packages in TOOLS:
            missing = [p for p in packages if p not in installed]
            card = ActionCard(title, description, "Install",
                              lambda m=missing, t=title: self.run_privileged(
                                  [PACMAN, "-S", "--needed", "--noconfirm", *m], t, verb="Installing"),
                              )
            if not missing:
                card.set_badge("Installed", "ok")
                card.set_action(visible=False)
            layout.addWidget(card)
        if Path("/usr/bin/nanoos-eac").is_file():
            layout.addWidget(self.group_label("Anti-cheat"))
            layout.addWidget(ActionCard(
                "Easy Anti-Cheat (Fortnite and others)",
                "Run  sudo nanoos-eac  in a terminal: it checks this PC and sets up what EAC needs.",
                "Copy command", lambda: self.copy_value("the command", "sudo nanoos-eac")))
        layout.addStretch(1)
        self.add_page("Settings", page)

    def toggle_setting(self, key):
        self.state[key] = not self.state.get(key, True)
        save_state(self.state)
        self.build_tools()
        self.show_page("Settings")

    def set_theme(self, value):
        nanoos_ui.save_theme_setting(value)
        QMessageBox.information(self, "Appearance", "The new look is used the next time a NanoOS app opens.")
        self.build_tools()
        self.show_page("Settings")

    # ------------------------------------------------------------ Hardware
    def build_hardware(self):
        page, layout = self.page_header("Hardware", "What Game Mode can tune on this PC.",
                                        action=("Refresh", self.build_hardware))
        cpu = read_first(Path("/proc/cpuinfo"), r"(?m)^model name\s*:\s*(.*)$") or "Unknown"
        layout.addWidget(ActionCard("Processor", cpu))
        governor = read(Path("/sys/devices/system/cpu/cpufreq/policy0/scaling_governor"))
        epp = read(Path("/sys/devices/system/cpu/cpufreq/policy0/energy_performance_preference"))
        details = [f"governor {governor}" if governor else "", f"power hint {epp}" if epp else ""]
        layout.addWidget(ActionCard("CPU power", "  ·  ".join(d for d in details if d) or "Not exposed by this CPU."))
        boost = read(Path("/sys/devices/system/cpu/cpufreq/boost"))
        if boost:
            layout.addWidget(ActionCard("CPU boost", "On" if boost == "1" else "Off"))
        modes = sorted(Path("/sys/bus/platform/drivers/amd_x3d_vcache").glob("*/amd_x3d_mode"))
        if modes:
            mode = read(modes[0])
            layout.addWidget(ActionCard(
                "X3D V-Cache",
                "Games use the V-Cache cores automatically while they run. Now: "
                + ("V-Cache cores" if mode == "cache" else "fastest cores"),
                "Prefer clock speed" if mode == "cache" else "Prefer V-Cache",
                lambda m=mode: self.run_privileged(
                    [core.HELPER_PATH, "x3d", "frequency" if m == "cache" else "cache"],
                    "X3D V-Cache", verb="Applying")))
        gpus = []
        for device in sorted(Path("/sys/bus/pci/devices").glob("*")):
            if read(device / "class").startswith("0x03"):
                vendor = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel"}.get(read(device / "vendor"), "Other")
                driver = (device / "driver").resolve().name if (device / "driver").exists() else "no driver"
                gpus.append(f"{vendor} ({driver})")
        layout.addWidget(ActionCard("Graphics", "  ·  ".join(gpus) or "No GPU found"))
        layout.addWidget(ActionCard("GameMode daemon",
                                    "Installed" if shutil.which("gamemoded") else "Not installed (see Settings)"))
        layout.addStretch(1)
        self.add_page("Hardware", page)

    def on_task_finished(self, title, success):
        self.build_tools()
        self.build_main()
        self.build_hardware()

    def closeEvent(self, event):
        if self.request is not None and self.request.state() != QProcess.ProcessState.NotRunning:
            self.request.terminate()
            self.request.waitForFinished(1500)
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("NanoOS")
    app.setDesktopFileName(DESKTOP_ID)
    app.setWindowIcon(QIcon.fromTheme("nanoos-gamemode"))
    window = GameModeWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
