#!/usr/bin/env python3
"""NanoOS Kernel Manager.

Install, remove and choose kernels on an installed NanoOS. It knows which
NanoOS kernel suits this CPU (Zen 4/5, x86-64-v4 or generic), never offers a
CPU-tuned kernel that would not boot here, installs the matching headers
when a DKMS driver (NVIDIA) needs them, and sets the kernel GRUB starts.
Administrator actions run through pkexec with live output, like the other
NanoOS apps.
"""

import os
import re
import shutil
import sys
from pathlib import Path

try:
    from PySide6.QtCore import QThread, Signal
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox
except ImportError:
    print("NanoOS Kernel Manager requires PySide6 (pacman -S pyside6).", file=sys.stderr)
    sys.exit(1)

import nanoos_platform as platform_api
from control_center import BOOT_CONFIG, boot_report, package_versions
from nanoos_ui import ActionCard, NanoShell

APP_NAME = "NanoOS Kernel Manager"
DESKTOP_ID = "org.nanoos.KernelManager"
PACMAN = shutil.which("pacman") or "/usr/bin/pacman"

# name, title, what it is for, CPU requirement ("zen4", "v4" or None)
CATALOG = [
    ("nanoos-gaming", "NanoOS Gaming",
     "The NanoOS kernel: NanoSched for smooth frame times, Clang ThinLTO + AutoFDO. Runs on every 64-bit PC.",
     None),
    ("nanoos-gaming-zen5", "NanoOS Gaming for Zen 5",
     "The NanoOS kernel compiled for AMD Ryzen 9000 and newer (znver5).",
     "zen5"),
    ("nanoos-gaming-zen", "NanoOS Gaming for Zen 4/5",
     "The NanoOS kernel compiled for AMD Ryzen 7000/9000 (znver4, tuned for znver5).",
     "zen4"),
    ("nanoos-gaming-v4", "NanoOS Gaming x86-64-v4",
     "The NanoOS kernel compiled for CPUs with AVX-512 (x86-64-v4).",
     "v4"),
    ("linux-nanoos-fluffy", "NanoOS Fluffy",
     "The calm NanoOS kernel from NanoOS Basic: no burst scheduling, power-friendly.",
     None),
    ("linux", "Linux", "The standard Arch Linux kernel.", None),
    ("linux-lts", "Linux LTS", "Long-term support kernel: the safest fallback to keep installed.", None),
    ("linux-zen", "Linux Zen", "Arch's desktop-tuned kernel.", None),
    ("linux-hardened", "Linux Hardened", "Security-focused kernel (some games and anti-cheats may not run).", None),
]
TITLES = {name: title for name, title, _, _ in CATALOG}


def cpu_flags():
    text = platform_api.read_file("/proc/cpuinfo")
    vendor = re.search(r"(?m)^vendor_id\s*:\s*(\S+)", text)
    flags = re.search(r"(?m)^flags\s*:\s*(.*)$", text)
    model = re.search(r"(?m)^model name\s*:\s*(.*)$", text)
    return (vendor.group(1) if vendor else "", set(flags.group(1).split()) if flags else set(),
            model.group(1).strip() if model else "Unknown CPU")


def cpu_support():
    """What the CPU can run. Zen 4+ is detected the same way as the installer
    (AMD + avx512_bf16); x86-64-v4 needs the AVX-512 F/BW/CD/DQ/VL set."""
    vendor, flags, model = cpu_flags()
    v4 = {"avx512f", "avx512bw", "avx512cd", "avx512dq", "avx512vl"} <= flags
    zen4 = vendor == "AuthenticAMD" and "avx512_bf16" in flags
    zen5 = zen4 and {"avx_vnni", "movdir64b"} <= flags      # same test as the installer
    return {"zen4": zen4, "zen5": zen5, "v4": v4, "model": model}


def recommended_kernel(support, available=()):
    available = set(available)
    candidates = []
    if support["zen5"]:
        candidates.append("nanoos-gaming-zen5")
    if support["zen4"]:
        candidates.append("nanoos-gaming-zen")
    if support["v4"]:
        candidates.append("nanoos-gaming-v4")
    candidates.append("nanoos-gaming")

    # A CPU-tuned build is only useful if it is installed or available from
    # an enabled repository. Otherwise recommend the next compatible build.
    for name in candidates:
        if not available or name in available:
            return name
    return None


def repo_versions(names):
    """{name: version} for the catalog kernels the enabled repos carry."""
    result = platform_api.run([PACMAN, "-Si", *names])
    found, name = {}, None
    for line in result.stdout.splitlines():
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if key == "Name":
            name = value
        elif key == "Version" and name:
            found.setdefault(name, value)
    return found


def collect():
    versions = package_versions()
    support = cpu_support()
    repo = repo_versions([name for name, *_ in CATALOG])
    return {
        "versions": versions,
        "boot": boot_report(versions),
        "repo": repo,
        "support": support,
        "recommended": recommended_kernel(support, set(repo) | {k for k in versions}),
        "dkms": any(name.endswith("-dkms") for name in versions),
        "live": Path("/run/archiso").exists(),
    }


class Worker(QThread):
    ready = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.ready.emit(collect())
        except Exception as exc:  # shown in the UI, never crash the app
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class KernelManager(NanoShell):
    APP_NAME = APP_NAME
    BRAND_SUB = "KERNEL MANAGER"
    EYEBROW = "NANOOS  /  KERNEL MANAGER"
    FOOTER = "NANOOS KERNEL MANAGER"
    MENU = ["Kernels", "Boot menu"]
    NAV_ICONS = {
        "Kernels": ["preferences-system-linux", "cpu"],
        "Boot menu": "system-run",
    }
    START_PAGE = "Kernels"
    LOG_PLACEHOLDER = "Output from kernel installs and boot changes appears here."
    DESCRIPTIONS = {
        "Kernels": "Install, remove and switch kernels. Kernels this CPU cannot start are never offered.",
        "Boot menu": "Which kernel GRUB starts by default, and how long the menu waits.",
    }

    def __init__(self):
        self.report = None
        self.worker = None
        super().__init__()
        self.refresh()

    # ------------------------------------------------------------ data
    def build_pages(self):
        for name in self.MENU:
            page, layout = self.new_page(name)
            layout.addWidget(ActionCard("Reading kernels…", "This takes a moment."))
            layout.addStretch(1)
            self.add_page(name, page)

    def new_page(self, name):
        return self.page_header(name, self.DESCRIPTIONS[name], action=("Refresh", self.refresh))

    def refresh(self):
        if self.worker is not None and self.worker.isRunning():
            return
        self.worker = Worker(self)
        self.worker.ready.connect(self.render)
        self.worker.failed.connect(lambda error: self.status.setText(f"Could not read kernels: {error}"))
        self.worker.start()

    def render(self, report):
        self.report = report
        self.build_kernels(report)
        self.build_boot(report)

    def on_task_finished(self, title, success):
        self.refresh()

    # ------------------------------------------------------------ Kernels
    def build_kernels(self, r):
        page, layout = self.new_page("Kernels")
        support, boot = r["support"], r["boot"]
        installed = {k["name"]: k for k in boot["kernels"]}
        recommended = r["recommended"]
        if boot["reboot_needed"]:
            layout.addWidget(ActionCard(
                "Restart to finish", "The running kernel was updated or removed. Restart to use the new one.",
                icon="system-reboot",
            ))
        cpu_note = support["model"]
        if support["zen5"]:
            cpu_note += "  ·  Zen 5 kernel supported"
        elif support["zen4"]:
            cpu_note += "  ·  Zen 4/5 kernel supported"
        elif support["v4"]:
            cpu_note += "  ·  x86-64-v4 kernel supported"
        if recommended:
            layout.addWidget(ActionCard(
                "Recommended for this PC", f"{TITLES[recommended]}  ·  {cpu_note}",
                None if recommended in installed else "Install",
                lambda: self.install(recommended), enabled=not r["live"], icon="emblem-favorite",
            ))
        else:
            layout.addWidget(ActionCard(
                "No NanoOS kernel available",
                "No compatible NanoOS kernel is installed or available in the enabled repositories.",
                icon="dialog-warning",
            ))

        layout.addWidget(self.group_label("Installed"))
        for name, kernel in installed.items():
            parts = [f"Version {kernel['version']}",
                     "headers installed" if kernel["headers"] else "no headers"]
            if kernel["nvidia"] is not None:
                parts.append("NVIDIA driver built" if kernel["nvidia"] else "NVIDIA driver missing")
            removable = not kernel["running"] and len(installed) > 1 and not r["live"]
            card = ActionCard(
                TITLES.get(name, name), "  ·  ".join(parts), "Remove",
                lambda name=name: self.remove(name), enabled=removable,
                icon=["preferences-system-linux", "cpu"],
            )
            if kernel["nvidia"] is False or (r["dkms"] and not kernel["headers"]):
                card.set_badge("Driver missing", "bad")
            elif kernel["running"]:
                card.set_badge("Running", "ok")
            if kernel["running"] or len(installed) == 1:
                card.set_action(visible=False)
            layout.addWidget(card)
        if r["dkms"] and any(not k["headers"] or k["nvidia"] is False for k in installed.values()):
            layout.addWidget(ActionCard(
                "Repair kernel drivers",
                "Install the missing headers so DKMS builds the driver for every kernel.",
                "Repair", self.repair, enabled=not r["live"], icon="tools-wizard",
            ))

        layout.addWidget(self.group_label("Available"))
        shown = 0
        for name, title, about, needs in CATALOG:
            if name in installed:
                continue
            version = r["repo"].get(name)
            if version is None:
                continue  # not in the enabled repositories
            fits = needs is None or support.get(needs, False)
            detail = f"{about}  ·  {version}"
            if not fits:
                detail += "  ·  This CPU cannot start it."
            card = ActionCard(title, detail, "Install", lambda name=name: self.install(name),
                              enabled=fits and not r["live"], icon=["preferences-system-linux", "cpu"])
            if name == recommended:
                card.set_badge("Recommended", "ok")
            elif not fits:
                card.set_badge("Not for this CPU", "bad")
            layout.addWidget(card)
            shown += 1
        if not shown:
            layout.addWidget(ActionCard("Nothing else to install",
                                        "Every kernel in the enabled repositories is already installed."))
        layout.addStretch(1)
        self.add_page("Kernels", page)

    def packages_for(self, name):
        """The kernel plus its headers when a DKMS driver has to be built."""
        return [name, f"{name}-headers"] if self.report and self.report["dkms"] else [name]

    def install(self, name):
        self.run_privileged([PACMAN, "-S", "--needed", "--noconfirm", *self.packages_for(name)],
                            TITLES.get(name, name), verb="Installing")

    def remove(self, name):
        title = TITLES.get(name, name)
        answer = QMessageBox.question(
            self, "Remove kernel",
            f"Remove {title}? It disappears from the boot menu. The running kernel is never removed.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        versions = self.report["versions"] if self.report else {}
        packages = [p for p in (name, f"{name}-headers") if p in versions]
        self.run_privileged([PACMAN, "-R", "--noconfirm", *packages], f"Removing {title}",
                            verb="Removing")

    def repair(self):
        kernels = self.report["boot"]["kernels"]
        missing = [f"{k['name']}-headers" for k in kernels if not k["headers"]]
        if missing:
            self.run_privileged([PACMAN, "-S", "--needed", "--noconfirm", *missing], "Kernel driver repair")
        else:
            self.run_privileged(["dkms", "autoinstall"], "Kernel driver repair")

    # ------------------------------------------------------------ Boot menu
    def build_boot(self, r):
        page, layout = self.new_page("Boot menu")
        boot = r["boot"]
        can_change = boot["grub"] and not r["live"] and os.path.isfile(BOOT_CONFIG)
        if not boot["grub"]:
            layout.addWidget(ActionCard("GRUB not detected",
                                        "Boot settings are only available with the GRUB boot loader."))
        default = boot["default"]
        layout.addWidget(self.group_label("Default kernel"))
        for kernel in boot["kernels"]:
            card = ActionCard(
                TITLES.get(kernel["name"], kernel["name"]), f"Version {kernel['version']}",
                "Boot by default",
                lambda name=kernel["name"]: self.set_default(name),
                enabled=can_change, icon=["preferences-system-linux", "cpu"],
            )
            if kernel["name"] == default:
                card.set_badge("Default", "ok")
                card.set_action(visible=False)
            layout.addWidget(card)
        layout.addWidget(ActionCard(
            "First menu entry",
            "Start whatever kernel is first in the menu (the NanoOS kernel on new installs).",
            None if not default else "Use first entry", lambda: self.set_default("auto"),
            enabled=can_change, icon="go-first",
        ))
        layout.addWidget(self.group_label("Menu"))
        timeout = boot["timeout"]
        layout.addWidget(ActionCard(
            "Menu timeout",
            f"The boot menu waits {timeout} s before starting the default." if timeout
            else "Boot menu timeout not set.",
            "Change", self.change_timeout, enabled=can_change, icon="chronometer",
        ))
        layout.addStretch(1)
        self.add_page("Boot menu", page)

    def set_default(self, name):
        title = "First entry" if name == "auto" else TITLES.get(name, name)
        self.run_privileged([BOOT_CONFIG, "default", name], f"Default kernel: {title}", verb="Applying")

    def change_timeout(self):
        current = (self.report or {}).get("boot", {}).get("timeout") or "5"
        choices = ["0", "1", "2", "3", "5", "10", "15", "30"]
        value, ok = QInputDialog.getItem(
            self, "Boot menu timeout", "Seconds before the default entry starts:",
            choices, choices.index(current) if current in choices else 4, False,
        )
        if ok and value != current:
            self.run_privileged([BOOT_CONFIG, "timeout", value], f"Boot menu timeout {value} s",
                                verb="Applying")

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            self.worker.wait(3000)
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("NanoOS")
    app.setDesktopFileName(DESKTOP_ID)
    app.setWindowIcon(QIcon.fromTheme("nanoos-kernel-manager"))
    window = KernelManager()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
