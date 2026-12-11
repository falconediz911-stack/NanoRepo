#!/usr/bin/env python3
"""NanoOS theme engine.

Every NanoOS file (apps, GRUB theme, boot splash script, Kitty, fastfetch,
window decorations) is authored in the Glacier palette (SOURCE). Obsidian is
the default NanoOS look (DEFAULT). `recolor_text()` rewrites a file's colours
into another theme:

  - accent colours (glacier cyan family)   -> the theme's accent
  - navy backgrounds, borders, muted text  -> the theme's background tint
  - near-white text                        -> the theme's foreground tint
  - everything else (status green/red/yellow, pure greys) is untouched

It understands #rrggbb, ANSI truecolour "38;2;R;G;B" and rgb()/rgba()
values, so the same function themes Python apps, Qt stylesheets, SVG,
GRUB theme.txt and terminal art.

Used by the installer (at copy time, once) and by the asset generator.
"""

import colorsys
import re

# Background, foreground, accent. Keep in sync with the installer's
# NANOOS_DESKTOP_THEMES and tools/glacier-theme/build_assets.py.
THEMES = {
    "Glacier":  ("#0b1118", "#e6eef6", "#66c7e8"),
    "Frost":    ("#111821", "#edf4fb", "#a4dcf7"),
    "Aurora":   ("#08140f", "#e1f1e9", "#6fd4a3"),
    "Ocean":    ("#06151e", "#ddf0f8", "#4fb8e6"),
    "Ember":    ("#170f0d", "#f6e8de", "#f0905f"),
    "Obsidian": ("#0d0b14", "#ece8f6", "#9673ff"),
}
# The palette NanoOS files are drawn in, and the theme NanoOS uses by default.
SOURCE = "Glacier"
DEFAULT = "Obsidian"

# The NanoOS logo's four shades (dark edge -> light core), as drawn in the
# Glacier source files. Obsidian maps them exactly to the logo's own purples.
LOGO_SOURCE = ("#1d5a80", "#2f8fb5", "#66c7e8", "#b6e7f8")
# The NanoOS ribbon logo (folded "N"): left band fold/end, middle band
# top/bottom, right band end/fold, and the shadow the middle band casts.
RIBBON_SOURCE = ("#38a3b6", "#7fc2ec", "#65a7e5", "#4da2e3", "#47b3e1", "#33a8bf", "#051b23")
EXACT = {
    "Obsidian": {
        **dict(zip(LOGO_SOURCE, ("#4c2da0", "#6e46dc", "#9673ff", "#c8afff"))),
        **dict(zip(RIBBON_SOURCE, ("#3c22cc", "#a46cff", "#a24efc", "#8a33fd",
                                   "#6a2cfc", "#3a1ad8", "#0a0028"))),
    },
}


# The NanoOS 2.0 mark ("split tile" N, tools/make-logo-assets.py) is drawn
# in brand purple and stays purple in icons and splash screens. Only the
# terminal art (the fastfetch logo) follows the theme, like the prompt:
# recolor_logo_art() maps its two purples to the theme's accent and a light
# tint of it. Obsidian keeps the brand purple.
LOGO_MARK = ("#8b5cf6", "#c4b5fd")      # main, light square


def _mix(hex_a, hex_b, amount):
    a = [int(hex_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i:i + 2], 16) for i in (1, 3, 5)]
    return tuple(round(x + (y - x) * amount) for x, y in zip(a, b))


def recolor_logo_art(text, name):
    """Return the fastfetch logo `text` in theme `name`'s colours."""
    name = theme_name(name)
    if name == "Obsidian":
        return text
    accent = THEMES[name][2]
    targets = (_mix(accent, accent, 0), _mix(accent, "#ffffff", 0.55))
    for source, target in zip(LOGO_MARK, targets):
        rgb = ";".join(str(int(source[i:i + 2], 16)) for i in (1, 3, 5))
        text = text.replace("38;2;" + rgb + "m", "38;2;%d;%d;%dm" % target)
    return text


def theme_name(value):
    """Normalise a theme name ("obsidian", " Obsidian ") or fall back."""
    value = str(value or "").strip()
    for name in THEMES:
        if name.casefold() == value.casefold():
            return name
    return DEFAULT


def _hls(hex_color):
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)


_G_BG, _G_FG, _G_ACCENT = (_hls(c) for c in THEMES[SOURCE])


def _clamp(value):
    return max(0.0, min(1.0, value))


def _map_lightness(lightness, source, target):
    """Move `source` lightness to `target`, keeping 0 and 1 fixed."""
    if lightness <= source:
        return lightness * (target / source) if source else lightness
    return 1 - (1 - lightness) * ((1 - target) / (1 - source))


class Recolorer:
    def __init__(self, name):
        self.name = theme_name(name)
        bg, fg, accent = THEMES[self.name]
        self.bg, self.fg, self.accent = _hls(bg), _hls(fg), _hls(accent)
        self.identity = self.name == SOURCE
        self._cache = {}
        for source, target in EXACT.get(self.name, {}).items():
            key = tuple(int(source[i:i + 2], 16) for i in (1, 3, 5))
            self._cache[key] = tuple(int(target[i:i + 2], 16) for i in (1, 3, 5))

    def rgb(self, r, g, b):
        """Recolour one sRGB colour (0-255 ints). Returns (r, g, b)."""
        if self.identity:
            return r, g, b
        key = (r, g, b)
        if key in self._cache:
            return self._cache[key]
        h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        hue = h * 360
        # Only the Glacier family (cyan / navy, hue 180-228) is themed.
        if not (180 <= hue <= 228) or s < 0.05:
            out = (r, g, b)
        else:
            if l >= 0.84:                       # text / near white
                target_h = self.fg[0]
                s2 = s * (self.fg[2] / _G_FG[2] if _G_FG[2] else 1)
                l2 = l
            elif s >= 0.45 and l >= 0.08:       # accent family
                target_h = self.accent[0]
                s2 = s * (self.accent[2] / _G_ACCENT[2])
                l2 = _map_lightness(l, _G_ACCENT[1], self.accent[1])
                if l2 < 0.5:
                    s2 = min(s2, 0.72)          # dark accent shades: no neon
            else:                               # backgrounds, lines, muted
                target_h = self.bg[0]
                s2 = s * (self.bg[2] / _G_BG[2])
                l2 = l
            nr, ng, nb = colorsys.hls_to_rgb(target_h, _clamp(l2), _clamp(s2))
            out = (round(nr * 255), round(ng * 255), round(nb * 255))
        self._cache[key] = out
        return out

    def hex(self, value):
        r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
        nr, ng, nb = self.rgb(r, g, b)
        out = f"#{nr:02x}{ng:02x}{nb:02x}"
        return out.upper() if value[1:].isupper() else out


_HEX = re.compile(r"#[0-9a-fA-F]{6}(?![0-9a-fA-F])")
_ANSI = re.compile(r"38;2;(\d{1,3});(\d{1,3});(\d{1,3})")
_RGB_FN = re.compile(r"(rgba?\(\s*)(\d{1,3})(\s*,\s*)(\d{1,3})(\s*,\s*)(\d{1,3})")


def recolor_text(text, name, skip_line=None):
    """Return `text` with every Glacier colour moved to theme `name`.

    `skip_line(line) -> bool` leaves matching lines alone (e.g. the 16
    ANSI palette entries in kitty.conf, which must stay red/green/...).
    """
    recolor = Recolorer(name)
    if recolor.identity:
        return text

    def fix(segment):
        segment = _HEX.sub(lambda m: recolor.hex(m.group(0)), segment)
        segment = _ANSI.sub(
            lambda m: "38;2;%d;%d;%d" % recolor.rgb(*(int(v) for v in m.groups())),
            segment,
        )

        def rgb_fn(m):
            r, g, b = recolor.rgb(int(m.group(2)), int(m.group(4)), int(m.group(6)))
            return f"{m.group(1)}{r}{m.group(3)}{g}{m.group(5)}{b}"

        return _RGB_FN.sub(rgb_fn, segment)

    if skip_line is None:
        return fix(text)
    return "".join(
        line if skip_line(line) else fix(line)
        for line in text.splitlines(keepends=True)
    )


def recolor_file(path, name, skip_line=None):
    """Recolour a text file in place. Returns True if it changed."""
    with open(path, "r", encoding="utf-8") as handle:
        original = handle.read()
    updated = recolor_text(original, name, skip_line)
    if updated == original:
        return False
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(updated)
    return True


# Files the live ISO shows in the default theme. The ISO build keeps a pristine
# (SOURCE palette) copy of each under PRISTINE; the installer copies those to
# the installed system before recolouring them to the user's theme.
PRISTINE = "/usr/share/nanoos/theme-sources"
LIVE_THEMED_FILES = (
    "usr/local/bin/nanoos-installer-gui.py",
    "usr/local/lib/nanoos_ui.py",
    "usr/local/bin/nanoos-welcome.py",
    "usr/local/bin/nanoos-control-center",
    "usr/share/fastfetch/logos/N.txt",
    "etc/fastfetch/config.jsonc",
    "etc/xdg/fastfetch/config.jsonc",
    "usr/share/nanoos/kitty/kitty.conf",
    "usr/share/icons/hicolor/scalable/apps/nanoos.svg",
)


def theme_live_system(root="/", name=DEFAULT):
    """ISO build: save pristine copies, then recolour the live files to `name`."""
    import os
    import shutil

    changed = []
    files = list(LIVE_THEMED_FILES)
    aurorae = os.path.join(root, "usr/share/aurorae/themes/NanoOS")
    if os.path.isdir(aurorae):
        files += [os.path.relpath(os.path.join(aurorae, f), root)
                  for f in sorted(os.listdir(aurorae)) if f.endswith(".svg")]
    for relative in files:
        path = os.path.join(root, relative)
        if not os.path.isfile(path):
            continue
        pristine = os.path.join(root, PRISTINE.lstrip("/"), relative)
        if not os.path.exists(pristine):
            os.makedirs(os.path.dirname(pristine), exist_ok=True)
            shutil.copy2(path, pristine)
        with open(pristine, encoding="utf-8") as handle:
            source = handle.read()
        skip = (lambda line: line.lstrip().startswith("color")) if relative.endswith("kitty.conf") else None
        themed = recolor_text(source, name, skip)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(themed)
        changed.append(relative)
    return changed


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--live":
        # nanoos_theme.py --live [ROOT]  (run by customize_airootfs.sh)
        done = theme_live_system(sys.argv[2] if len(sys.argv) > 2 else "/")
        print(f"NanoOS {DEFAULT} theme applied to {len(done)} live files.")
        sys.exit(0)
    target = theme_name(sys.argv[1] if len(sys.argv) > 1 else DEFAULT)
    for sample in ("#66c7e8", "#9be3f7", "#2f8fb5", "#10293a", "#0b1118",
                   "#101b26", "#2c4256", "#7f93a7", "#e6eef6", "#65d58f",
                   "#ef6f7a", "#f2c66d", "#ffffff"):
        print(f"{sample} -> {Recolorer(target).hex(sample)}")
