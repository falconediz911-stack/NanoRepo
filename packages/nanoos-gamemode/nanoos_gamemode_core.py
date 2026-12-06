"""NanoOS Game Mode core: profiles, saved state and gamemode.ini.

Shared by the Game Mode app (gamemode.py) and the background game watcher
(nanoos-gamemode-watch), so both always write the same configuration.
Pure Python: importing it does not load Qt.
"""

import json
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "nanoos"
STATE_FILE = CONFIG_DIR / "gamemode.json"
GAMEMODE_CONFIG = Path.home() / ".config" / "gamemode.ini"
HELPER_PATH = "/usr/lib/nanoos-gamemode/nanoos-gamemode-helper"

PROFILE_DATA = {
    "Balanced": {
        "desiredgov": "powersave",
        "desiredprof": "balanced",
        "desired_epp": "balance_performance",
        "desired_platform": "balanced",
        "renice": "0",
        "ioprio": "off",
        "softrealtime": "off",
    },
    "Performance": {
        "desiredgov": "performance",
        "desiredprof": "performance",
        "desired_epp": "performance",
        "desired_platform": "performance",
        "renice": "5",
        "ioprio": "0",
        "softrealtime": "off",
    },
    "Gaming": {
        "desiredgov": "performance",
        "desiredprof": "performance",
        "desired_epp": "performance",
        "desired_platform": "performance",
        "renice": "10",
        "ioprio": "0",
        "softrealtime": "off",
    },
}

# Games without a profile of their own get this one automatically
# (the "auto_profiles" setting turns that off).
AUTO_PROFILE = "Gaming"

# ------------------------------------------------------------ nanoos-power
# On NanoOS Handheld, nanoos-power (a root daemon) owns the CPU governor,
# EPP, CPU boost, ACPI platform profile and TDP. Game Mode must not write
# those itself there, or the two overwrite each other: it asks nanoos-power
# instead. Systems without nanoos-power keep the direct sysfs writes.

NANOOS_POWER_NAME = "org.nanoos.Power1"
NANOOS_POWER_PATH = "/org/nanoos/Power1"
PPD_NAME = "org.freedesktop.UPower.PowerProfiles"
PPD_PATH = "/org/freedesktop/UPower/PowerProfiles"
POWER_APP_ID = "org.nanoos.GameMode"

# Game Mode profile -> nanoos-power profile.
POWER_PROFILE = {"Balanced": "balanced", "Performance": "performance", "Gaming": "performance"}
# NanoOS Performance Mode (Hardware page) -> nanoos-power profile.
PERFORMANCE_MODE_POWER_PROFILE = {
    "Power Saving": "power-saver",
    "Balanced": "balanced",
    "Performance": "performance",
    "Gaming": "performance",
}
# ACPI platform profile choice -> nanoos-power profile.
PLATFORM_POWER_PROFILE = {
    "low-power": "power-saver", "quiet": "power-saver", "cool": "power-saver",
    "powersave": "power-saver", "power-saver": "power-saver",
    "balanced": "balanced",
    "balanced-performance": "performance", "performance": "performance",
}


class NanoOSPower:
    """Client for nanoos-power on the system bus.

    Uses python-dbus, which nanoos-power itself depends on: without it there
    is no nanoos-power either. A profile hold belongs to this process's bus
    connection, so the connection stays open for the life of the process and
    nanoos-power drops the hold by itself if Game Mode exits or crashes.
    """

    def __init__(self):
        self._bus = None

    def _system_bus(self):
        if self._bus is None:
            import dbus  # only needed where nanoos-power may exist
            self._bus = dbus.SystemBus()
        return self._bus

    def available(self):
        """True while nanoos-power is running."""
        try:
            return bool(self._system_bus().name_has_owner(NANOOS_POWER_NAME))
        except Exception:  # no python-dbus, no system bus, …
            return False

    def _interface(self, name, path, interface):
        import dbus
        return dbus.Interface(self._system_bus().get_object(name, path, introspect=False), interface)

    @staticmethod
    def _error(exc):
        message = exc.get_dbus_message() if hasattr(exc, "get_dbus_message") else ""
        return f"NanoOS Power: {message or exc}"

    def hold_performance(self, reason):
        """Hold the Performance profile: (cookie or None, error)."""
        try:
            ppd = self._interface(PPD_NAME, PPD_PATH, PPD_NAME)
            return int(ppd.HoldProfile("performance", str(reason), POWER_APP_ID, timeout=30)), ""
        except Exception as exc:
            return None, self._error(exc)

    def release(self, cookie):
        """Release a hold. Choosing a profile ends holds too, so a cookie
        that is already gone is not an error."""
        if cookie is None:
            return
        try:
            import dbus
            ppd = self._interface(PPD_NAME, PPD_PATH, PPD_NAME)
            ppd.ReleaseProfile(dbus.UInt32(cookie), timeout=30)
        except Exception:
            pass

    def set_profile(self, profile):
        """Choose power-saver / balanced / performance: (ok, error)."""
        try:
            power = self._interface(NANOOS_POWER_NAME, NANOOS_POWER_PATH, NANOOS_POWER_NAME)
            # Long timeout: outside the active session polkit may ask for
            # a password first.
            power.SetProfile(str(profile), timeout=130)
            return True, ""
        except Exception as exc:
            return False, self._error(exc)

    def status(self):
        """nanoos-power's status dictionary, or None."""
        try:
            power = self._interface(NANOOS_POWER_NAME, NANOOS_POWER_PATH, NANOOS_POWER_NAME)
            data = json.loads(str(power.GetStatus(timeout=10)))
            return data if isinstance(data, dict) else None
        except Exception:
            return None


nanoos_power = NanoOSPower()


def load_state():
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def game_key(source, launch_target):
    """Same key the Game Mode app stores per-game profiles under."""
    return f"{source}|{launch_target}"


def profile_for_game(state, key):
    """(profile, automatic) for a game key, or (None, False) when the game
    should be left alone."""
    assignments = state.get("game_profiles")
    assigned = assignments.get(key, "") if isinstance(assignments, dict) else ""
    if assigned in PROFILE_DATA:
        return assigned, False
    if state.get("auto_profiles", True):
        # The default profile chosen in the app (Gaming unless changed).
        default = state.get("profile")
        return (default if default in PROFILE_DATA else AUTO_PROFILE), True
    return None, False


def _read(path):
    try:
        return Path(path).read_text(encoding="utf-8").split()
    except OSError:
        return []


def render_gamemode_ini(state, profile_name=None, power_managed=None):
    """gamemode.ini text for `profile_name` (default: the selected profile)
    with the switches saved in `state`. `power_managed`: nanoos-power owns
    power (None: ask the system bus)."""
    name = profile_name or state.get("profile")
    if name not in PROFILE_DATA:
        name = "Gaming"
    profile = PROFILE_DATA[name]
    desiredprof = "performance" if state.get("gpu_performance", True) else "balanced"
    ioprio = "0" if state.get("io_optimization", True) else "off"
    renice = profile["renice"] if state.get("scheduler_optimization", True) else "0"
    inhibit = "1" if state.get("screensaver_inhibit", True) else "0"

    # gamemode.ini only takes effect while GameMode is active, so it must
    # always carry the profile's governor, limited to ones the kernel offers.
    governors = _read("/sys/devices/system/cpu/cpufreq/policy0/scaling_available_governors")
    desiredgov = profile["desiredgov"]
    if power_managed is None:
        power_managed = nanoos_power.available()
    if power_managed:
        # nanoos-power owns the governor: Game Mode holds its Performance
        # profile during the game (performance governor), otherwise
        # GameMode must keep whatever nanoos-power chose.
        held = POWER_PROFILE[name] == "performance"
        current = _read("/sys/devices/system/cpu/cpufreq/policy0/scaling_governor")
        desiredgov = "performance" if held else (current[0] if current else desiredgov)
    if governors and desiredgov not in governors:
        desiredgov = "performance" if "performance" in governors else governors[0]

    # Platform profile (laptops / handhelds), only when exposed.
    platform_line = ""
    if power_managed:
        # Same as the profile nanoos-power applies (nothing outside a hold).
        desiredprof = "performance" if POWER_PROFILE[name] == "performance" else ""
    if desiredprof and desiredprof in _read("/sys/firmware/acpi/platform_profile_choices"):
        platform_line = f"desiredprof={desiredprof}\n"

    return f"""[general]
reaper_freq=5
desiredgov={desiredgov}
{platform_line}softrealtime={profile["softrealtime"]}
renice={renice}
ioprio={ioprio}
inhibit_screensaver={inhibit}
disable_splitlock=1
"""
