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
from PySide6.QtWidgets import QApplication, QInputDialog

sys.path[:0] = ["/usr/lib/nanoos-gamemode", "/usr/lib/nanoos-apps"]
import nanoos_gamemode_core as core  # noqa: E402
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
    MENU = ["Game Mode", "Games", "Tools"]
    NAV_ICONS = {"Game Mode": "nanoos-gamemode", "Games": "applications-games", "Tools": "package-x-generic"}
    START_PAGE = "Game Mode"

    def __init__(self):
        self.state = core.load_state()
        self.request = None          # gamemoded -r while "Use now" is on
        super().__init__()

    def build_pages(self):
        self.build_main()
        self.build_games()
        self.build_tools()

    # ------------------------------------------------------------ Game Mode
    def build_main(self):
        page, layout = self.page_header(
            "Game Mode", "Games get more performance automatically while they run.")
        installed = shutil.which("gamemoded") is not None
        auto = bool(self.state.get("auto_profiles", True))
        card = ActionCard(
            "Automatic for every game",
            "When a Steam game starts its profile is applied; when it closes, everything goes back."
            if installed else "Install GameMode first (Tools).",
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

        layout.addWidget(self.group_label("Default profile"))
        current = self.state.get("profile") if self.state.get("profile") in PROFILES else "Gaming"
        for name, description in PROFILES.items():
            card = ActionCard(name, description, "Use", lambda n=name: self.set_profile(n))
            if name == current:
                card.set_badge("Default", "ok")
                card.set_action(visible=False)
            layout.addWidget(card)
        layout.addStretch(1)
        self.add_page("Game Mode", page)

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

    # ------------------------------------------------------------ Games
    def build_games(self):
        page, layout = self.page_header(
            "Games", "Give a game its own profile. Others use the default profile.",
            action=("Refresh", self.build_games))
        games = steam_games()
        if not games:
            layout.addWidget(ActionCard("No Steam games found", "Install a game in Steam, then press Refresh."))
        assignments = self.state.get("game_profiles") if isinstance(self.state.get("game_profiles"), dict) else {}
        for appid, name in games:
            key = core.game_key("Steam", appid)
            profile = assignments.get(key) if assignments.get(key) in PROFILES else None
            card = ActionCard(name, f"Profile: {profile or 'default'}", "Change",
                              lambda k=key, n=name: self.change_game(k, n), icon="applications-games")
            if profile:
                card.set_badge(profile, "info")
            layout.addWidget(card)
        layout.addStretch(1)
        self.add_page("Games", page)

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
        page, layout = self.page_header("Tools", "Gaming software.")
        installed = installed_packages()
        for title, description, packages in TOOLS:
            missing = [p for p in packages if p not in installed]
            card = ActionCard(title, description, "Install",
                              lambda m=missing, t=title: self.run_privileged(
                                  [PACMAN, "-S", "--needed", "--noconfirm", *m], t, verb="Installing"),
                              icon=[packages[0], "applications-games"])
            if not missing:
                card.set_badge("Installed", "ok")
                card.set_action(visible=False)
            layout.addWidget(card)
        if Path("/usr/bin/nanoos-eac").is_file():
            layout.addWidget(self.group_label("Anti-cheat"))
            layout.addWidget(ActionCard(
                "Easy Anti-Cheat (Fortnite and others)",
                "Run  sudo nanoos-eac  in a terminal: it checks this PC and sets up what EAC needs.",
                "Copy command", lambda: self.copy_value("the command", "sudo nanoos-eac"),
                icon="security-high"))
        layout.addStretch(1)
        self.add_page("Tools", page)

    def on_task_finished(self, title, success):
        self.build_tools()
        self.build_main()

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
