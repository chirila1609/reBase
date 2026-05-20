

ACCENT = (252 / 255, 139 / 255, 36 / 255, 1)
ACCENT_DARK = (220 / 255, 110 / 255, 20 / 255, 1)

PALETTES = {
    "dark": {
        "BG": (14 / 255, 14 / 255, 18 / 255, 1),
        "SURFACE": (26 / 255, 26 / 255, 34 / 255, 1),
        "SURFACE_LIGHT": (40 / 255, 40 / 255, 52 / 255, 1),
        "INPUT_BG": (40 / 255, 40 / 255, 52 / 255, 1),
        "TEXT": (0.95, 0.95, 0.97, 1),
        "TEXT_MUTED": (0.62, 0.62, 0.68, 1),
        "LOGO_RE": "ffffff",
    },
    "light": {
        "BG": (0.96, 0.96, 0.98, 1),
        "SURFACE": (1, 1, 1, 1),
        "SURFACE_LIGHT": (0.92, 0.92, 0.95, 1),
        "INPUT_BG": (0.92, 0.92, 0.95, 1),
        "TEXT": (0.12, 0.12, 0.14, 1),
        "TEXT_MUTED": (0.45, 0.45, 0.5, 1),
        "LOGO_RE": "000000",
    },
}

_is_dark = False


def is_dark_mode() -> bool:
    return _is_dark


def set_dark_mode(dark: bool):
    global _is_dark
    _is_dark = dark


def toggle_mode() -> bool:
    global _is_dark
    _is_dark = not _is_dark
    return _is_dark


def colors() -> dict:
    return PALETTES["dark" if _is_dark else "light"]


def logo_markup() -> str:
    c = colors()
    return f"[color={c['LOGO_RE']}]re[/color][color=ff8b24]Base[/color]"


# Back-compat aliases (dark defaults; prefer colors() at runtime)
BG_DARK = PALETTES["dark"]["BG"]
SURFACE = PALETTES["dark"]["SURFACE"]
SURFACE_LIGHT = PALETTES["dark"]["SURFACE_LIGHT"]
TEXT = PALETTES["dark"]["TEXT"]
TEXT_MUTED = PALETTES["dark"]["TEXT_MUTED"]

SUCCESS = (0.35, 0.78, 0.45, 1)
ERROR = (0.92, 0.35, 0.32, 1)
