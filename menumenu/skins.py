"""Centralized visual skin layer for MenuMenu (independent from audio theme.py)."""

from dataclasses import dataclass
from tkinter import ttk


@dataclass(frozen=True)
class Palette:
    id: str
    name: str
    appearance: str
    bg: str
    surface: str
    surface_alt: str
    fg: str
    muted: str
    accent: str
    accent_fg: str
    border: str
    select: str
    hover: str
    disabled: str
    input_bg: str
    danger: str
    success: str = "#1b7f4b"
    warning: str = "#b26a00"
    info: str = "#0f6b63"


LIGHT = Palette(
    "light", "Daylight", "light",
    bg="#f1f3f6", surface="#ffffff", surface_alt="#e8ecf1",
    fg="#1c2430", muted="#5e6b7a", accent="#0f6b63", accent_fg="#ffffff",
    border="#d2d9e2", select="#d5ece8", hover="#e1f1ee", disabled="#98a3b0",
    input_bg="#fbfcfd", danger="#b42318", success="#1b7f4b", warning="#b26a00",
    info="#0f6b63")

DARK = Palette(
    "dark", "Midnight", "dark",
    bg="#10151c", surface="#18202a", surface_alt="#202b38",
    fg="#e9f0f7", muted="#9fb0c1", accent="#54d6c7", accent_fg="#061417",
    border="#2e3d4e", select="#214a4d", hover="#273d47", disabled="#647383",
    input_bg="#141b23", danger="#ff8a80", success="#6fd08c", warning="#f0c36b",
    info="#54d6c7")

SKINS = {skin.id: skin for skin in (LIGHT, DARK)}
DEFAULT_SKIN = "dark"
BASE_FONT = ("DejaVu Sans", 10)
SMALL_FONT = ("DejaVu Sans", 9)
HEADING_FONT = ("DejaVu Sans", 11, "bold")
TITLE_FONT = ("DejaVu Sans", 18, "bold")


def get_skin(skin_id: str | None) -> Palette:
    return SKINS.get(skin_id, SKINS[DEFAULT_SKIN])


def configure(root, skin_id: str | None) -> Palette:
    """Apply a coherent palette and ttk styles to the running application."""
    skin = get_skin(skin_id)
    root.configure(background=skin.bg)
    try:
        root.option_add("*Font", BASE_FONT)
    except Exception:
        pass
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(".", background=skin.bg, foreground=skin.fg, font=BASE_FONT,
                    bordercolor=skin.border, lightcolor=skin.surface,
                    darkcolor=skin.surface_alt, troughcolor=skin.surface_alt,
                    focuscolor=skin.accent)
    style.configure("TFrame", background=skin.bg)
    style.configure("TLabel", background=skin.bg, foreground=skin.fg, font=BASE_FONT)
    style.configure("HomeTitle.TLabel", background=skin.bg, foreground=skin.fg, font=TITLE_FONT)
    style.configure("Muted.TLabel", background=skin.bg, foreground=skin.muted, font=SMALL_FONT)
    style.configure("Card.TFrame", background=skin.surface, bordercolor=skin.border, relief="solid")
    style.configure("TButton", background=skin.surface_alt, foreground=skin.fg,
                    bordercolor=skin.border, padding=(12, 9), font=BASE_FONT,
                    relief="flat", focusthickness=1)
    style.map("TButton",
              background=[("disabled", skin.bg), ("pressed", skin.select), ("active", skin.hover)],
              foreground=[("disabled", skin.disabled), ("active", skin.fg)],
              bordercolor=[("focus", skin.accent), ("active", skin.accent)],
              relief=[("pressed", "flat"), ("active", "flat")])
    style.configure("Section.TLabelframe", background=skin.surface, bordercolor=skin.border,
                    relief="solid", borderwidth=1, padding=12)
    style.configure("Section.TLabelframe.Label", background=skin.surface, foreground=skin.accent,
                    font=HEADING_FONT)
    style.configure("TLabelframe", background=skin.surface, bordercolor=skin.border,
                    relief="solid", borderwidth=1, padding=10)
    style.configure("TLabelframe.Label", background=skin.surface, foreground=skin.accent,
                    font=HEADING_FONT)
    style.configure("Treeview", background=skin.surface, fieldbackground=skin.surface,
                    foreground=skin.fg, bordercolor=skin.border, rowheight=29,
                    font=BASE_FONT, relief="flat")
    style.map("Treeview", background=[("selected", skin.select)],
              foreground=[("selected", skin.fg)])
    style.configure("Treeview.Heading", background=skin.surface_alt, foreground=skin.muted,
                    font=HEADING_FONT, relief="flat", bordercolor=skin.border)
    style.map("Treeview.Heading", background=[("active", skin.hover)])
    for widget in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(widget, fieldbackground=skin.input_bg, background=skin.input_bg,
                        foreground=skin.fg, insertcolor=skin.fg, bordercolor=skin.border,
                        arrowcolor=skin.fg, padding=5, font=BASE_FONT)
        style.map(widget, fieldbackground=[("readonly", skin.surface_alt),
                                          ("disabled", skin.bg)],
                  foreground=[("disabled", skin.disabled)])
    style.configure("TScrollbar", background=skin.surface_alt, troughcolor=skin.bg,
                    bordercolor=skin.border, arrowcolor=skin.muted)
    style.map("TScrollbar", background=[("active", skin.hover)])
    style.configure("Horizontal.TScrollbar", background=skin.surface_alt, troughcolor=skin.bg,
                    bordercolor=skin.border, arrowcolor=skin.muted)
    style.configure("TPanedwindow", background=skin.bg)
    style.configure("TSeparator", background=skin.border)
    style.configure("TMenu", background=skin.surface, foreground=skin.fg)
    style.configure("Meter.Horizontal.TProgressbar", background=skin.accent,
                    troughcolor=skin.surface_alt, bordercolor=skin.border,
                    lightcolor=skin.accent, darkcolor=skin.accent, thickness=6)
    for name, color in (("Success", skin.success), ("Info", skin.info),
                        ("Warning", skin.warning), ("Danger", skin.danger),
                        ("Muted", skin.muted)):
        style.configure(f"{name}.Meter.Horizontal.TProgressbar", background=color,
                        troughcolor=skin.surface_alt, bordercolor=skin.border,
                        lightcolor=color, darkcolor=color, thickness=6)
    return skin


def style_status_entry(entry, skin: Palette) -> None:
    entry.configure(readonlybackground=skin.surface, foreground=skin.fg,
                    highlightbackground=skin.border, highlightcolor=skin.accent,
                    font=SMALL_FONT)


def style_menu(menu, skin: Palette) -> None:
    try:
        menu.configure(background=skin.surface, foreground=skin.fg, activebackground=skin.select,
                       activeforeground=skin.fg, disabledforeground=skin.disabled,
                       relief="flat", borderwidth=1)
    except Exception:
        pass
