#!/usr/bin/env python3
"""NanoOS Welcome: the first-run app. Opens the other NanoOS apps and
installs common software and desktops with one click."""

import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QProcess
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

import nanoos_ui
from nanoos_ui import ActionCard, NanoShell

APP_NAME = "NanoOS Welcome"
DESKTOP_ID = "org.nanoos.Welcome"
VERSION = "2.0"
PACMAN = shutil.which("pacman") or "/usr/bin/pacman"


def os_release(key, default=""):
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return default


EDITION = os_release("NAME", "NanoOS")
GAMING = EDITION != "NanoOS Basic"

# The NanoOS apps, opened from the Welcome page (only the installed ones show).
NANOOS_APPS = [
    ("NanoOS Control Center", "System overview, performance mode, updates and storage.",
     "/usr/bin/nanoos-control-center", "nanoos-control-center"),
    ("NanoOS Game Mode", "Automatic per-game performance profiles.",
     "/usr/bin/nanoos-gamemode", "nanoos-gamemode"),
    ("NanoOS Kernel Manager", "Install and switch kernels; picks the right one for your CPU.",
     "/usr/bin/nanoos-kernel-manager", "nanoos-kernel-manager"),
    ("Shelly", "Install apps from the repositories, the AUR and Flathub.",
     "/usr/bin/shelly-ui", "shelly"),
]

# (group, [(title, description, packages)]): one short list, the usual picks.
APPS = [
    ("Gaming", [
        ("Steam", "Valve's game store and launcher.", ["steam"]),
        ("Lutris", "Launcher for games from other stores.", ["lutris"]),
        ("Prism Launcher", "Minecraft launcher.", ["prismlauncher"]),
        ("OBS Studio", "Recording and streaming.", ["obs-studio"]),
        ("Discord", "Voice and text chat.", ["discord"]),
        ("MangoHud", "Performance overlay.", ["mangohud", "lib32-mangohud"]),
        ("Gamescope", "Game compositor (frame limit, scaling).", ["gamescope"]),
    ] if GAMING else []),
    ("Everyday", [
        ("Firefox", "Web browser.", ["firefox"]),
        ("Chromium", "Web browser.", ["chromium"]),
        ("VLC", "Media player.", ["vlc"]),
        ("LibreOffice", "Office suite.", ["libreoffice-fresh"]),
        ("Flatpak", "Apps from Flathub.", ["flatpak"]),
        ("btop", "System monitor in the terminal.", ["btop"]),
    ]),
    ("Creative", [
        ("GIMP", "Image editor.", ["gimp"]),
        ("Krita", "Digital painting.", ["krita"]),
        ("Kdenlive", "Video editor.", ["kdenlive"]),
        ("Blender", "3D creation.", ["blender"]),
    ]),
    ("Development", [
        ("Developer tools", "git, base-devel, Python.", ["git", "base-devel", "python", "python-pip"]),
        ("Visual Studio Code", "Code editor (Code - OSS).", ["code"]),
        ("Neovim", "Terminal editor.", ["neovim"]),
        ("Docker", "Containers.", ["docker"]),
    ]),
]

DESKTOPS = [
    ("KDE Plasma", "The NanoOS desktop.", ["plasma"]),
    ("GNOME", "Simple, touch-friendly desktop.", ["gnome"]),
    ("COSMIC", "Modern desktop by System76.", ["cosmic"]),
    ("XFCE", "Light desktop for older PCs.", ["xfce4", "xfce4-goodies"]),
    ("Cinnamon", "Traditional desktop.", ["cinnamon"]),
    ("Hyprland", "Tiling Wayland compositor.", ["hyprland", "kitty", "waybar", "rofi"]),
    ("Sway", "i3-style tiling Wayland compositor.", ["sway", "foot", "waybar"]),
    ("Niri", "Scrolling tiling Wayland compositor.", ["niri"]),
]


def installed_packages():
    try:
        return set(subprocess.run(["pacman", "-Qq"], capture_output=True, text=True).stdout.split())
    except OSError:
        return set()


def package_groups():
    """{group: [members]} so installed groups (plasma, gnome) count as installed."""
    groups = {}
    try:
        output = subprocess.run(["pacman", "-Sg"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return groups
    for line in output.splitlines():
        group, _, member = line.partition(" ")
        if member:
            groups.setdefault(group, []).append(member)
    return groups


class WelcomeWindow(NanoShell):
    APP_NAME = APP_NAME
    MENU = ["Welcome", "Apps", "Desktops", "System", "Settings"]
    NAV_ICONS = {
        "Welcome": "go-home", "Apps": "applications-other", "Desktops": "preferences-desktop",
        "System": "computer", "Settings": "configure",
    }
    START_PAGE = "Welcome"

    def build_pages(self):
        self.groups = package_groups()
        self.package_cards = []
        self.build_welcome()
        self.build_install_page("Apps", "Popular apps, one click each. Shelly has everything else.",
                                [(group, items) for group, items in APPS if items])
        self.build_install_page("Desktops", "Add another desktop. Pick it on the login screen afterwards.",
                                [("", DESKTOPS)])
        self.build_system()
        self.build_settings()
        self.refresh_installed()

    # ------------------------------------------------------------ pages
    def build_welcome(self):
        version = os_release("VERSION")
        page, layout = self.page_header(
            f"Welcome to {EDITION} {version}".strip(),
            "Everything is set up. Open a NanoOS app or add software below.",
        )
        for title, description, program, icon in NANOOS_APPS:
            if Path(program).is_file():
                layout.addWidget(ActionCard(title, description, "Open",
                                            lambda p=program, t=title: self.launch(p, t), icon=icon))
        layout.addWidget(ActionCard(
            "Website", "Release notes, help and downloads.", "Open",
            lambda: self.launch("xdg-open", "the NanoOS website", "https://nanoosproject.org"),
            icon="internet-web-browser"))
        layout.addStretch(1)
        self.add_page("Welcome", page)

    def build_install_page(self, name, description, groups):
        page, layout = self.page_header(name, description)
        for group, items in groups:
            if group:
                layout.addWidget(self.group_label(group))
            for title, card_description, packages in items:
                card = ActionCard(title, card_description, "Install",
                                  lambda p=packages, t=title: self.install(p, t),
                                  icon=[packages[0], title.lower().replace(" ", "-"), "package-x-generic"])
                self.package_cards.append((card, packages))
                layout.addWidget(card)
        layout.addStretch(1)
        self.add_page(name, page)

    def build_system(self):
        page, layout = self.page_header("System", "This PC.", action=("Refresh", self.build_system))
        cpu = "Unknown"
        try:
            for line in Path("/proc/cpuinfo").read_text(errors="replace").splitlines():
                if line.startswith("model name"):
                    cpu = line.split(":", 1)[1].strip()
                    break
        except OSError:
            pass
        for title, value in (("Edition", f"{EDITION} {os_release('VERSION')}".strip()),
                             ("Computer name", socket.gethostname()),
                             ("Kernel", os.uname().release), ("Processor", cpu)):
            layout.addWidget(ActionCard(title, value, "Copy", lambda v=value, t=title: self.copy_value(t, v)))
        if Path("/usr/bin/nanoos-kernel-manager").is_file():
            layout.addWidget(ActionCard("Kernels", "Install, remove or switch kernels.", "Open",
                                        lambda: self.launch("/usr/bin/nanoos-kernel-manager", "Kernel Manager"),
                                        icon="nanoos-kernel-manager"))
        layout.addStretch(1)
        self.add_page("System", page)

    def build_settings(self):
        page, layout = self.page_header("Settings", "How the NanoOS apps look.")
        current = nanoos_ui.theme_setting()
        for value, title, description in (("system", "Follow the desktop", "Light or dark, like your desktop."),
                                           ("light", "Light", "Always light."),
                                           ("dark", "Dark", "Always dark.")):
            card = ActionCard(title, description, "Use", lambda v=value: self.set_theme(v))
            if value == current:
                card.set_badge("In use", "ok")
                card.set_action(visible=False)
            layout.addWidget(card)
        layout.addStretch(1)
        self.add_page("Settings", page)

    # ------------------------------------------------------------ actions
    def launch(self, program, title, *args):
        if QProcess.startDetached(program, list(args)):
            self.status.setText(f"Opened {title}.")
        else:
            self.status.setText(f"Could not open {title}.")

    def missing(self, packages, installed):
        return [p for p in packages if p not in installed
                and not (p in self.groups and all(m in installed for m in self.groups[p]))]

    def install(self, packages, title):
        missing = self.missing(packages, installed_packages())
        if missing:
            self.run_privileged([PACMAN, "-S", "--needed", "--noconfirm", *missing], title, verb="Installing")

    def refresh_installed(self):
        installed = installed_packages()
        for card, packages in self.package_cards:
            try:
                if self.missing(packages, installed):
                    card.set_badge(None)
                    card.set_action("Install", True)
                else:
                    card.set_badge("Installed", "ok")
                    card.set_action(visible=False)
            except RuntimeError:
                continue

    def set_theme(self, value):
        nanoos_ui.save_theme_setting(value)
        QMessageBox.information(self, "Appearance", "The new look is used the next time a NanoOS app opens.")
        self.build_settings()
        self.show_page("Settings")

    def on_task_finished(self, title, success):
        self.refresh_installed()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("NanoOS")
    app.setDesktopFileName(DESKTOP_ID)
    app.setWindowIcon(QIcon.fromTheme("nanoos-welcome"))
    window = WelcomeWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
