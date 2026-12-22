"""Small native Linux proof of concept. The runtime has no UI dependency."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
import hashlib
from pathlib import Path
import time
import tkinter as tk
import uuid
from tkinter import filedialog, font, messagebox, simpledialog, ttk

from menumenu.adapter import (Application, Catalog, Choice, ChoiceInventory, FormField,
                              FormSpec, Result, Snapshot)
from menumenu.catalog_search import SearchEntry, catalog_entries, matches
from menumenu.model import Control, DocumentError, Group, Panel, MAX_CONTROLS, new_id
from menumenu.runtime import Runtime
from menumenu.simulator import Simulator, demo_panel
from menumenu.storage import (default_path, load_panel, save_panel, save_new_panel,
                              load_tab_mode, save_tab_mode, load_skin_id, save_skin_id,
                              load_favorite_choices,
                              load_unmigrated_favorite_choices,
                              migrate_legacy_favorite_choices,
                              save_favorite_choices,
                              load_saved_forms, save_saved_forms)
from menumenu.taxonomy import (Taxonomy, TaxonomyError, default_taxonomy,
                               load_taxonomy_file, save_taxonomy_file)
from menumenu.workspace import Workspace
from menumenu.theme import ThemePlayer
from menumenu.status import StatusMonitor
from menumenu.commands import CommandExecutor
from menumenu import skins


BRANDING_DIR = Path(__file__).resolve().parent / "assets" / "branding"


def _wrap_text_lines(text: str, text_font, max_width: int) -> list[str]:
    """Word-wrap text to pixel width, breaking over-long tokens instead of clipping."""
    width = max(1, int(max_width))
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if paragraph == "":
            lines.append("")
            continue
        tokens: list[tuple[str, str]] = []
        index = 0
        while index < len(paragraph):
            if paragraph[index] == " ":
                end = index
                while end < len(paragraph) and paragraph[end] == " ":
                    end += 1
                tokens.append(("space", paragraph[index:end]))
            else:
                end = index
                while end < len(paragraph) and paragraph[end] != " ":
                    end += 1
                tokens.append(("word", paragraph[index:end]))
            index = end
        current = ""
        for kind, token in tokens:
            if kind == "space":
                if not current:
                    continue
                candidate = current + token
                if text_font.measure(candidate) <= width:
                    current = candidate
                else:
                    lines.append(current.rstrip())
                    current = ""
                continue
            remaining = token
            while remaining:
                candidate = current + remaining
                if text_font.measure(candidate) <= width:
                    current = candidate
                    remaining = ""
                    continue
                if current.strip():
                    lines.append(current.rstrip())
                    current = ""
                    continue
                low, high, best = 1, len(remaining), 0
                while low <= high:
                    middle = (low + high) // 2
                    if text_font.measure(remaining[:middle]) <= width:
                        best = middle
                        low = middle + 1
                    else:
                        high = middle - 1
                best = max(1, best)
                lines.append(remaining[:best])
                remaining = remaining[best:]
        if current.strip() or not lines:
            lines.append(current.rstrip())
    return lines


def _fit_note_preview(text: str, text_font, max_width: int) -> str:
    """Return full text when it fits two wrapped lines, else a two-line ellipsis preview."""
    if not text:
        return ""
    lines = _wrap_text_lines(text, text_font, max(1, max_width - 2))
    if len(lines) <= 2:
        return text
    second = lines[1].rstrip() if len(lines) > 1 else ""
    ellipsis = "…"
    while second and text_font.measure(second + ellipsis) > max_width:
        second = second[:-1]
    second = second.rstrip()
    return (lines[0].rstrip() if lines else "") + "\n" + second + ellipsis


def _rendered_label_font(widget) -> font.Font:
    """Return the font ttk will actually render for this label."""
    try:
        style_name = str(widget.cget("style") or widget.winfo_class() or "TLabel")
        spec = ttk.Style(widget).lookup(style_name, "font")
    except Exception:
        spec = None
    if not spec:
        spec = widget.cget("font") or "TkDefaultFont"
    if isinstance(spec, font.Font):
        return spec
    try:
        return font.nametofont(str(spec), root=widget)
    except Exception:
        return font.Font(root=widget, font=str(spec))


def _note_wrap_width(available: int) -> int:
    # Label internal horizontal padding is 12 px each side; keep a small safety
    # margin so Tk never wraps the last glyph past the right window edge.
    return max(40, int(available) - 26)


def render_controls(grid, panel: Panel, invoke=None, *, compact: bool = False,
                    progress_fields: dict[str, bool] | None = None) -> dict[str, ttk.Widget]:
    """Render the same control layout in the panel and in its inert preview.

    ``compact`` is used by catalog pages (including the generic Indicators page)
    to render state fields as two-column label/value rows with the normal skin
    typography. Personal panels keep their card styling by leaving it false.
    """
    for widget in grid.winfo_children():
        widget.destroy()
    widgets = {}
    for col in range(panel.columns):
        grid.columnconfigure(col, weight=1, uniform="panel")
    for col in range(panel.columns, 8):
        grid.columnconfigure(col, weight=0, uniform="")
    for index, group in enumerate(panel.groups):
        compact_group = compact and any(control.kind != "action" for control in group.controls)
        frame = ttk.LabelFrame(grid, text=group.label,
                               padding=(10, 4) if compact_group else 10,
                               style="Section.TLabelframe")
        frame.grid(row=index // panel.columns, column=index % panel.columns,
                   padx=5, pady=3 if compact_group else 5, sticky="nsew")
        frame.columnconfigure(0, weight=0 if compact_group else 1)
        if compact_group:
            frame.columnconfigure(1, weight=1)
        for row, control in enumerate(group.controls):
            if control.kind == "action":
                if compact_group:
                    widget = ttk.Button(frame, text=control.label,
                                        command=(lambda cid=control.id: invoke(cid)) if invoke else "",
                                        takefocus=invoke is not None, padding=(8, 2))
                else:
                    widget = ttk.Button(frame, text=control.label,
                                        command=(lambda cid=control.id: invoke(cid)) if invoke else "",
                                        takefocus=invoke is not None)
                widget.grid(row=row, column=0, columnspan=2 if compact_group else 1,
                            sticky="ew", pady=0 if compact_group else 4)
            elif compact_group:
                ttk.Label(frame, text=control.label).grid(
                    row=row, column=0, sticky="w", padx=(2, 14), pady=0)
                is_progress = bool(progress_fields and progress_fields.get(control.binding))
                if is_progress:
                    cell = ttk.Frame(frame)
                    cell.grid(row=row, column=1, sticky="w", pady=0)
                    widget = ttk.Label(cell, text="Sample value" if invoke is None else "Unavailable",
                                       anchor="w", justify="left")
                    widget.pack(side="left")
                    meter = ttk.Progressbar(cell, style="Meter.Horizontal.TProgressbar",
                                            length=110, mode="determinate", maximum=100)
                    meter.pack(side="left", padx=(6, 0))
                    setattr(widget, "_menumenu_meter", meter)
                else:
                    widget = ttk.Label(frame, text="Sample value" if invoke is None else "Unavailable",
                                       anchor="w", justify="left")
                    widget.grid(row=row, column=1, sticky="w", pady=0)
            else:
                is_progress = bool(progress_fields and progress_fields.get(control.binding))
                holder = ttk.Frame(frame, padding=(8, 8), width=208, height=70)
                holder.pack_propagate(False)
                holder.grid(row=row, column=0, sticky="ew", pady=4)
                ttk.Label(holder, text=control.label).pack(anchor="w")
                if is_progress:
                    value_row = ttk.Frame(holder)
                    value_row.pack(anchor="w")
                    widget = ttk.Label(value_row, text="Sample value" if invoke is None else "Unavailable",
                                       font=("TkDefaultFont", 14, "bold"), width=6)
                    widget.pack(side="left")
                    meter = ttk.Progressbar(value_row, style="Meter.Horizontal.TProgressbar",
                                            length=100, mode="determinate", maximum=100)
                    meter.pack(side="left", padx=(6, 0))
                    setattr(widget, "_menumenu_meter", meter)
                else:
                    widget = ttk.Label(holder, text="Sample value" if invoke is None else "Unavailable", font=("TkDefaultFont", 14, "bold"),
                                       width=20)
                    widget.pack(anchor="w")
            widgets[control.id] = widget
    return widgets


CATALOG_PAGE_SIZE = min(50, MAX_CONTROLS)


def catalog_pages(label: str, adapter_id: str, controls: tuple[Control, ...]) -> tuple[Panel, ...]:
    """Build bounded, non-persistent panel pages while preserving canonical bindings."""
    pages = []
    # Taxonomy placement IDs and unknown-command display labels can be longer
    # than panel document fields. Only local widget IDs and labels are shortened.
    reserved = {control.id for control in controls} | {"catalog-group"}
    used = {"catalog-group"}
    normalized = []
    for index, control in enumerate(controls):
        widget_id = control.id
        if len(widget_id) > 120 or widget_id in used:
            widget_id = f"catalog-control-{index}"
            while widget_id in reserved or widget_id in used:
                widget_id += "-"
        used.add(widget_id)
        normalized.append(replace(control, id=widget_id, label=control.label[:120]))
    title = label[:120]
    for start in range(0, max(1, len(normalized)), CATALOG_PAGE_SIZE):
        chunk = tuple(normalized[start:start + CATALOG_PAGE_SIZE])
        pages.append(Panel(title, adapter_id, 1, (Group("catalog-group", title, chunk),)).validated())
    return tuple(pages)


@dataclass
class PersonalDocument:
    path: Path
    panel: Panel


@dataclass
class PersonalView:
    title: ttk.Label
    connection: ttk.Button
    canvas: tk.Canvas
    grid: ttk.Frame
    grid_window: int
    widgets: dict[str, ttk.Widget] = field(default_factory=dict)


class PanelWindow:
    def __init__(self, root: tk.Tk, panel_path: Path, settings_path: Path | None = None,
                 applications: tuple[Application, ...] = ()):
        self.root = root
        self.settings_path = settings_path or default_path().with_name("preferences.json")
        self.theme = ThemePlayer(self.settings_path.with_name("menu-menu.mp3"))
        self.root.bind("<Destroy>", self._stop_theme_on_exit, add="+")
        self.tab_mode = tk.StringVar(value=load_tab_mode(self.settings_path))
        self.skin_id = tk.StringVar(value=load_skin_id(self.settings_path))
        self.palette = skins.get_skin(self.skin_id.get())
        self.catalog_views = {}
        self.adapter = Simulator()
        self.runtime = Runtime(self.adapter)
        registered = (Application("Simulator", self.adapter), *applications)
        self.applications = {app.adapter.catalog().adapter_id: app for app in registered}
        if len(self.applications) != len(registered):
            raise ValueError("Duplicate application adapter IDs.")
        self.runtimes = {key: Runtime(app.adapter) for key, app in self.applications.items()}
        self.status_monitor = StatusMonitor()
        self.command_executor = CommandExecutor()
        self._pending_commands = {}
        self._favorite_migration_attempted = set()
        self._favorite_domain_inventories = {}
        self._favorite_action_inventories = {}
        self.snapshots = {}
        self._status_sequences = {}
        self._pending_action_messages = {}
        for adapter_id, app in self.applications.items():
            self.status_monitor.register(adapter_id, app.adapter)
            self.command_executor.register(adapter_id)
            self.snapshots[adapter_id] = Snapshot(False, frozenset(), {})
            self._status_sequences[adapter_id] = 0
        self.adapter_notices = {key: None for key in self.applications}
        self.adapter_notice_revisions = {key: 0 for key in self.applications}
        self.catalog_nodes = {}
        self.catalog_status = {}
        self.catalog_canvases = {}
        self.catalog_trees = {}
        self.catalog_leaf_keys = {}
        self.catalog_warnings = {}
        self.catalog_search_entries: dict[str, tuple[tuple[str, SearchEntry], ...]] = {}
        self.catalog_search_vars = {}
        self.catalog_search_trees = {}
        self.catalog_search_refresh = {}
        self.catalog_search_traces = {}
        self._poll = None
        self._drain_after = None
        self._closed = False
        self.designer = None
        self.taxonomy_editor = None
        self.about_logo_image = None
        self.theme_dot_image = None
        self.about_logo_label = None
        self.theme_button = None
        self.root.bind("<Destroy>", self._stop_poll_on_exit, add="+")
        self.personal_documents: dict[str, PersonalDocument] = {
            "panel": PersonalDocument(panel_path.resolve(), demo_panel())}
        self.personal_views: dict[str, PersonalView] = {}
        self._personal_key = "panel"
        self.root.title("MenuMenu")
        self.root.geometry("1000x800")
        self.root.minsize(360, 260)
        self.status = tk.StringVar(value="Ready")
        self._layout()
        self._menu()
        self._apply_skin_visuals()
        if self.path.exists():
            try:
                self.personal_documents["panel"].panel = load_panel(self.path)
            except (OSError, DocumentError) as exc:
                messagebox.showerror("Panel could not be opened", f"{exc}\n\nThe sample panel will be shown. Your file has not been changed.", parent=root)
                self.personal_documents["panel"].path = default_path().with_name("recovered-panel.json").resolve()
        self._discover_saved_panels()
        self._refresh_personal_home()
        self.workspace.show_home()
        self._drain_after = self.root.after(50, self._drain_status_loop)
        self._poll = self.root.after(1000, self._poll_catalogs)
        self.request_status_refresh()

    def _menu(self):
        # Classic Tk menubuttons share the native menu grab and switch directly
        # between neighboring menus; independent ttk popup buttons do not.
        def add_menu(label):
            background = self.home_menu.cget("background")
            button = tk.Menubutton(self.home_menu, text=label, indicatoron=False,
                                   relief="flat", borderwidth=1, highlightthickness=0,
                                   padx=8, pady=4, background=background,
                                   font="TkDefaultFont", takefocus=True)
            menu = tk.Menu(button, tearoff=False)
            button.configure(menu=menu)
            button.pack(side="left")
            return menu

        file_menu = add_menu("File")
        file_menu.add_command(label="New personal panel...", command=self.new_panel)
        file_menu.add_command(label="Open panel...", command=self.open_panel)
        file_menu.add_command(label="Save panel as...", command=self.save_as)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.root.destroy)
        panel_menu = add_menu("Panel")
        panel_menu.add_command(label="Edit layout...", command=self.edit)
        view_menu = add_menu("View")
        view_menu.add_radiobutton(label="Wrap tabs into rows", variable=self.tab_mode, value="wrap",
                                  command=self.change_tab_mode)
        view_menu.add_radiobutton(label="Scroll tabs horizontally", variable=self.tab_mode, value="scroll",
                                  command=self.change_tab_mode)
        view_menu.add_separator()
        skin_menu = tk.Menu(view_menu, tearoff=False)
        view_menu.add_cascade(label="Visual skin", menu=skin_menu)
        for key, skin in skins.SKINS.items():
            skin_menu.add_radiobutton(label=skin.name, variable=self.skin_id, value=key,
                                      command=self.change_skin)
        view_menu.add_separator()
        view_menu.add_command(label="Edit command catalog...", command=self.choose_taxonomy)
        sim_menu = add_menu("Simulator")
        sim_menu.add_command(label="Connect / disconnect", command=self.toggle_simulator)
        self.workspace.tab_menu = add_menu("Open tabs")
        # About is a direct navigation item, not a second-level dialog.
        self.about_button = tk.Button(self.home_menu, text="About", command=self.open_about,
                                      relief="flat", borderwidth=1, highlightthickness=0,
                                      padx=8, pady=4, font="TkDefaultFont",
                                      background=self.home_menu.cget("background"))
        self.about_button.pack(side="left")
        self.workspace.update_menu()

    def _layout(self):
        self.palette = skins.configure(self.root, self.skin_id.get())
        self.workspace = Workspace(self.root, self.tab_mode.get(), self._tab_closed, self._tab_selected)
        self.workspace.pack(fill="both", expand=True)
        home = self.workspace.home
        self.home_menu = tk.Frame(home, background=self.palette.surface_alt)
        self.home_menu.pack(fill="x")
        self.home_menu_separator = tk.Frame(home, height=1, background=self.palette.border)
        self.home_menu_separator.pack(fill="x")
        self.exit_button = ttk.Button(home, text="Exit", command=self.root.destroy)
        self.exit_button.pack(side="bottom", anchor="w", padx=16, pady=12)
        ttk.Label(home, text="Applications", style="HomeTitle.TLabel",
                  padding=(16, 14, 12, 6)).pack(anchor="w")
        for adapter_id, app in self.applications.items():
            ttk.Button(home, text=app.name, command=lambda aid=adapter_id: self.open_catalog(aid)).pack(
                anchor="w", padx=16, pady=(0, 4))
        ttk.Label(home, text="Personal panels", style="HomeTitle.TLabel",
                  padding=(16, 12, 12, 6)).pack(anchor="w")
        ttk.Button(home, text="My panel", command=lambda: self.open_personal_panel("panel")).pack(anchor="w", padx=16)
        self.personal_list = ttk.Frame(home, padding=(16, 6, 16, 0))
        self.personal_tree = ttk.Treeview(self.personal_list, columns=("file",), show="tree headings",
                                           selectmode="browse", height=4)
        self.personal_tree.heading("#0", text="Panel")
        self.personal_tree.heading("file", text="File")
        self.personal_tree.column("#0", width=265, minwidth=120)
        self.personal_tree.column("file", width=225, minwidth=100)
        self.personal_tree.pack(side="left", fill="both", expand=True)
        personal_scroll = ttk.Scrollbar(self.personal_list, orient="vertical", command=self.personal_tree.yview)
        personal_scroll.pack(side="right", fill="y")
        self.personal_tree.configure(yscrollcommand=personal_scroll.set)
        self.personal_tree.bind("<ButtonRelease-1>", lambda event: self.open_personal_panel(
            self.personal_tree.identify_row(event.y)) if self.personal_tree.identify_row(event.y) else None)
        self.personal_tree.bind("<Return>", lambda _: self.open_personal_panel(
            self.personal_tree.selection()[0]) if self.personal_tree.selection() else None)
        status_frame = ttk.Frame(self.root, padding=(14, 8))
        status_frame.pack(fill="x")
        self.status_entry = tk.Entry(status_frame, textvariable=self.status, state="readonly",
                                     relief="flat", borderwidth=0, highlightthickness=1,
                                     exportselection=False, takefocus=True)
        skins.style_status_entry(self.status_entry, self.palette)
        self.status_entry.pack(fill="x")
        self.status_menu = tk.Menu(self.status_entry, tearoff=False)
        self.status_menu.add_command(label="Copy status", command=self.copy_status)
        self.status_entry.bind("<Control-c>", self._copy_status_selection)
        self.status_entry.bind("<Control-a>", self._select_status)
        self.status_entry.bind("<Button-3>", self._status_popup)

    def _apply_skin_visuals(self):
        self.palette = skins.configure(self.root, self.skin_id.get())
        self.root._menumenu_skin = self.palette
        for view in self.personal_views.values():
            view.canvas.configure(background=self.palette.bg)
        for canvas in getattr(self, "catalog_canvases", {}).values():
            if canvas.winfo_exists():
                canvas.configure(background=self.palette.bg)
        designer = getattr(self, "designer", None)
        if designer is not None and designer.winfo_exists():
            designer.palette = self.palette
            designer.preview_canvas.configure(background=self.palette.bg)
        if hasattr(self, "home_menu"):
            self.home_menu.configure(background=self.palette.surface_alt)
            self.home_menu_separator.configure(background=self.palette.border)
            self.about_button.configure(background=self.palette.surface_alt, foreground=self.palette.fg,
                                        activebackground=self.palette.select, activeforeground=self.palette.fg)
            for child in self.home_menu.winfo_children():
                if isinstance(child, tk.Menubutton):
                    child.configure(background=self.palette.surface_alt, foreground=self.palette.fg,
                                    activebackground=self.palette.select, activeforeground=self.palette.fg)
                    menu_name = child.cget("menu")
                    if menu_name:
                        skins.style_menu(self.root.nametowidget(menu_name), self.palette)
        if hasattr(self, "status_entry"):
            skins.style_status_entry(self.status_entry, self.palette)
        if hasattr(self, "status_menu"):
            skins.style_menu(self.status_menu, self.palette)
        if hasattr(self, "workspace"):
            self.workspace.apply_skin(self.palette)
        logo_label = getattr(self, "about_logo_label", None)
        if logo_label is not None and logo_label.winfo_exists():
            logo_label.configure(background=self.palette.bg)
        theme_button = getattr(self, "theme_button", None)
        if theme_button is not None and theme_button.winfo_exists():
            theme_button.configure(background=self.palette.bg,
                                   activebackground=self.palette.bg,
                                   highlightbackground=self.palette.bg,
                                   highlightcolor=self.palette.accent)

    def change_skin(self):
        self._apply_skin_visuals()
        self.refresh()
        try:
            save_skin_id(self.settings_path, self.skin_id.get())
        except (OSError, ValueError):
            pass
        self.status.set(f"Visual skin: {self.palette.name}")

    def copy_status(self):
        """Copy the whole current status, including any off-screen text."""
        self.root.clipboard_clear()
        self.root.clipboard_append(self.status.get())

    def _copy_status_selection(self, _event=None):
        if self.status_entry.selection_present():
            start = self.status_entry.index("sel.first")
            end = self.status_entry.index("sel.last")
            self.root.clipboard_clear()
            self.root.clipboard_append(self.status_entry.get()[start:end])
        else:
            self.copy_status()
        return "break"

    def _select_status(self, _event=None):
        self.status_entry.selection_range(0, "end")
        return "break"

    def _status_popup(self, event):
        try:
            self.status_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.status_menu.grab_release()

    def open_about(self):
        if "about" in self.workspace.tabs:
            self.workspace.select("about")
            return
        page = self.workspace.add("about", "About")
        if self.about_logo_image is None:
            self.about_logo_image = tk.PhotoImage(file=str(BRANDING_DIR / "menumenu-logo-about.png"))
        self.about_logo_label = tk.Label(page, image=self.about_logo_image,
                                         background=self.palette.bg, borderwidth=0)
        self.about_logo_label.pack(anchor="w", padx=20, pady=(18, 10))
        if self.theme_dot_image is None:
            self.theme_dot_image = tk.PhotoImage(file=str(BRANDING_DIR / "theme-dot.png"))
        self.theme_button = tk.Button(page, image=self.theme_dot_image,
                                      relief="flat", borderwidth=0,
                                      highlightthickness=2,
                                      highlightbackground=self.palette.bg,
                                      highlightcolor=self.palette.accent,
                                      background=self.palette.bg,
                                      activebackground=self.palette.bg,
                                      takefocus=True, command=self.play_theme)
        self.theme_button.pack(anchor="w", padx=20, pady=12)

    def play_theme(self):
        if self.theme.playing:
            self.theme.stop()
            self.status.set("Theme stopped")
            return
        try:
            if not self.theme.path.is_file():
                path = filedialog.askopenfilename(parent=self.root, title="Choose the MenuMenu theme",
                                                  filetypes=[("MP3 audio", "*.mp3")])
                if not path:
                    return
                self.theme.install(Path(path))
            self.theme.play()
            self.status.set("Playing MenuMenu theme")
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("Theme playback", str(exc), parent=self.root)

    def _stop_theme_on_exit(self, event):
        if event.widget is self.root:
            self.theme.stop()

    def shutdown(self):
        """Cancel timers and join background workers (idempotent)."""
        if self._closed:
            return
        self._closed = True
        if self._poll is not None:
            try:
                self.root.after_cancel(self._poll)
            except tk.TclError:
                pass
            self._poll = None
        if self._drain_after is not None:
            try:
                self.root.after_cancel(self._drain_after)
            except tk.TclError:
                pass
            self._drain_after = None
        self.command_executor.stop()
        self.status_monitor.stop()
        deadline = time.monotonic() + 5.0
        for app in self.applications.values():
            wait = getattr(app.adapter, "wait_for_background_workers", None)
            if callable(wait):
                try:
                    wait(max(0.0, deadline - time.monotonic()))
                except Exception:
                    pass

    def _stop_poll_on_exit(self, event):
        if event.widget is self.root:
            self.shutdown()

    def _poll_catalogs(self):
        self._poll = None
        if self._closed:
            return
        self.request_status_refresh()
        self._poll = self.root.after(1000, self._poll_catalogs)

    def request_status_refresh(self, adapter_id: str | None = None, *, invalidate: bool = False):
        """Schedule a bounded background snapshot probe; never blocks the UI."""
        if self._closed:
            return
        if adapter_id is not None:
            if invalidate:
                self.status_monitor.invalidate(adapter_id)
            else:
                self.status_monitor.request(adapter_id)
            return
        if invalidate:
            for key in self.status_monitor.adapter_ids:
                self.status_monitor.invalidate(key)
        else:
            self.status_monitor.request()

    def _drain_status_loop(self):
        self._drain_after = None
        if self._closed:
            return
        self._apply_command_results()
        self._apply_status_results()
        self._drain_after = self.root.after(50, self._drain_status_loop)

    def _apply_command_results(self) -> bool:
        outcomes = self.command_executor.drain()
        if not outcomes:
            return False
        for outcome in outcomes:
            key = (outcome.adapter_id, outcome.scope_key, outcome.control_id)
            self._pending_commands.pop(key, None)
            result = outcome.result if isinstance(outcome.result, Result) else Result(False, "Command failed.")
            self._show_invoke_result(outcome.adapter_id, result)
        self.refresh()
        return True

    def wait_for_commands(self, timeout: float = 5.0) -> bool:
        """Pump the Tk loop until queued/running commands have reported back."""
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            self.root.update()
            self._apply_command_results()
            if not self.command_executor.busy() and not self._pending_commands:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.002)

    def _apply_status_results(self) -> bool:
        results = self.status_monitor.drain()
        applied = False
        for result in results:
            if self._apply_status_probe(result):
                applied = True
        if applied:
            self.refresh()
        return applied

    def _apply_status_probe(self, result) -> bool:
        if result.error is not None or result.snapshot is None:
            return False
        if result.version != self.status_monitor.version(result.adapter_id):
            return False
        previous_sequence = self._status_sequences.get(result.adapter_id, 0)
        if result.sequence <= previous_sequence:
            return False
        self._status_sequences[result.adapter_id] = result.sequence
        previous = self.snapshots.get(result.adapter_id)
        changed = result.snapshot != previous
        self.snapshots[result.adapter_id] = result.snapshot
        action_message = self._pending_action_messages.pop(result.adapter_id, None)
        self._apply_adapter_notice(result.adapter_id, result.snapshot, action_message)
        return changed

    def _apply_adapter_notice(self, adapter_id: str, snapshot: Snapshot,
                              action_message: str | None = None):
        app = self.applications.get(adapter_id)
        if app is None:
            return
        notice = snapshot.notice
        previous = self.adapter_notices.get(adapter_id)
        revision = getattr(snapshot, "notice_revision", 0)
        previous_revision = self.adapter_notice_revisions.get(adapter_id, 0)
        changed = (revision != previous_revision
                   or (revision == 0 and notice != previous))
        if changed:
            if notice is not None:
                if action_message is not None:
                    if notice != action_message:
                        self.status.set(notice)
                elif previous is not None and self.status.get() == previous:
                    self.status.set(notice)
            self.adapter_notices[adapter_id] = notice
            self.adapter_notice_revisions[adapter_id] = revision
        elif action_message is not None and notice == action_message:
            self.adapter_notices[adapter_id] = notice
            self.adapter_notice_revisions[adapter_id] = revision

    def wait_for_status(self, timeout: float = 3.0) -> bool:
        """Pump the Tk loop until current background probes are drained.

        Used by tests and diagnostics; ordinary UI paths never wait here.
        """
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            self.root.update()
            self._apply_status_results()
            if not self.status_monitor.busy() and not self.status_monitor.has_results():
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.002)

    def _snapshot_for(self, adapter_id: str) -> Snapshot:
        return self.snapshots.get(adapter_id, Snapshot(False, frozenset(), {}))

    def _tab_closed(self, key):
        self.catalog_views.pop(key, None)
        self.catalog_status.pop(key, None)
        self.catalog_canvases.pop(key, None)
        if key.startswith("catalog:") and key.count(":") == 1:
            adapter_id = key.split(":", 1)[1]
            self.catalog_trees.pop(adapter_id, None)
            query = self.catalog_search_vars.pop(adapter_id, None)
            trace_id = self.catalog_search_traces.pop(adapter_id, None)
            if query is not None and trace_id is not None:
                query.trace_remove("write", trace_id)
            self.catalog_search_trees.pop(adapter_id, None)
            self.catalog_search_refresh.pop(adapter_id, None)
            self.catalog_search_entries.pop(adapter_id, None)
        if key == "about":
            self.theme.stop()
            self.about_logo_label = None
            self.theme_button = None
        self.personal_views.pop(key, None)

    def _tab_selected(self, key):
        if key in self.personal_documents:
            self._personal_key = key

    @property
    def panel(self):
        return self.personal_documents[self._personal_key].panel

    @property
    def path(self):
        return self.personal_documents[self._personal_key].path

    @property
    def widgets(self):
        view = self.personal_views.get(self._personal_key)
        return view.widgets if view is not None else {}

    @property
    def title(self):
        return self.personal_views[self._personal_key].title

    @property
    def grid(self):
        return self.personal_views[self._personal_key].grid

    def _panel_key_for_path(self, path: Path) -> str | None:
        canonical = path.resolve()
        return next((key for key, doc in self.personal_documents.items() if doc.path == canonical), None)

    def _register_personal(self, path: Path, panel: Panel) -> str:
        path = path.resolve()
        key = self._panel_key_for_path(path) or f"personal:{new_id()}"
        self.personal_documents[key] = PersonalDocument(path, panel)
        self._refresh_personal_home()
        if key in self.personal_views:
            self.render(key)
        return key

    def _discover_saved_panels(self):
        # Only the application's conventional per-adapter personal filenames,
        # never arbitrary configuration documents or directories.
        directory = self.settings_path.parent
        paths = {p for pattern in ("*-personal.json", "*-personal-*.json")
                 for p in directory.glob(pattern)}
        for path in sorted(paths):
            try:
                if not path.is_file() or self._panel_key_for_path(path) is not None:
                    continue
                panel = load_panel(path)
            except (OSError, DocumentError, RuntimeError):
                continue
            self.personal_documents[f"personal:{new_id()}"] = PersonalDocument(path.resolve(), panel)

    def _tab_label(self, key: str) -> str:
        if key == "panel":
            return "My panel"
        doc = self.personal_documents[key]
        same = [other for other in self.personal_documents.values() if other.panel.title == doc.panel.title]
        if len(same) == 1 and doc.panel.title != "My panel":
            return doc.panel.title
        same_filename = sum(other.path.name == doc.path.name for other in same)
        suffix = str(doc.path) if same_filename > 1 else doc.path.name
        return f"{doc.panel.title} ({suffix})"

    def _refresh_personal_home(self):
        tree = self.personal_tree
        if tree.get_children():
            tree.delete(*tree.get_children())
        for key, doc in self.personal_documents.items():
            if key != "panel":
                tree.insert("", "end", iid=key, text=doc.panel.title, values=(doc.path.name,))
            self.workspace.rename(key, self._tab_label(key))
        if tree.get_children():
            tree.configure(height=min(5, len(tree.get_children())))
            self.personal_list.pack(fill="both", expand=True)
        else:
            self.personal_list.pack_forget()

    def open_personal_panel(self, key=None):
        key = key or self._personal_key
        if key not in self.personal_documents:
            return
        if key in self.workspace.tabs:
            self.workspace.select(key)
            return
        panel_page = self.workspace.add(key, self._tab_label(key))
        toolbar = ttk.Frame(panel_page, padding=(12, 8))
        toolbar.pack(fill="x")
        title = ttk.Label(toolbar, font=("TkDefaultFont", 13, "bold"))
        title.pack(side="left")
        ttk.Button(toolbar, text="Edit layout", command=lambda: self.edit(key)).pack(side="right")
        connection = ttk.Button(toolbar, text="Disconnect", command=lambda: self.toggle_connection(key))
        connection.pack(side="right", padx=(0, 6))
        body = ttk.Frame(panel_page)
        body.pack(fill="both", expand=True, padx=8)
        canvas = tk.Canvas(body, highlightthickness=0, borderwidth=0, background=self.palette.bg)
        vs = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        hs = ttk.Scrollbar(body, orient="horizontal", command=canvas.xview)
        canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        canvas.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        grid = ttk.Frame(canvas, padding=8)
        grid_window = canvas.create_window((0, 0), window=grid, anchor="nw")
        self.personal_views[key] = PersonalView(title, connection, canvas, grid, grid_window)
        grid.bind("<Configure>", lambda event: self._resize_canvas(key))
        canvas.bind("<Configure>", lambda event: self._resize_canvas(key))
        self.render(key)

    def change_tab_mode(self):
        self.workspace.set_mode(self.tab_mode.get())
        try:
            save_tab_mode(self.settings_path, self.tab_mode.get())
        except (OSError, ValueError) as exc:
            self.status.set(f"Tab preference could not be saved: {exc}")

    def open_catalog(self, adapter_id: str = "simulator"):
        key = f"catalog:{adapter_id}"
        if key in self.workspace.tabs:
            self.workspace.select(key)
            return
        app = self.applications[adapter_id]
        page = self.workspace.add(key, app.name)
        ttk.Label(page, text=f"{app.name} — available functions",
                  font=("TkDefaultFont", 14, "bold"), padding=12).pack(anchor="w")
        if app.help_text:
            ttk.Label(page, text=app.help_text, wraplength=650).pack(anchor="w", padx=12)
        status = ttk.Label(page)
        status.pack(anchor="w", padx=12)
        self.catalog_status[key] = (adapter_id, status)
        ttk.Label(page, text="Expand with the arrow; select a label to open its panel.").pack(anchor="w", padx=12)
        search_bar = ttk.Frame(page, padding=(12, 6, 12, 0))
        search_bar.pack(fill="x")
        ttk.Label(search_bar, text="Search commands").pack(side="left")
        query = tk.StringVar()
        entry = ttk.Entry(search_bar, textvariable=query)
        entry.pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(search_bar, text="Clear", command=lambda: query.set("")).pack(side="left")
        result_count = ttk.Label(search_bar)
        result_count.pack(side="left", padx=(8, 0))
        body = ttk.Frame(page, padding=(12, 8))
        body.pack(fill="both", expand=True)
        hierarchy = ttk.Frame(body)
        hierarchy.pack(fill="both", expand=True)
        tree = ttk.Treeview(hierarchy, show="tree", selectmode="browse")
        scroll = ttk.Scrollbar(hierarchy, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        results_frame = ttk.Frame(body)
        results = ttk.Treeview(results_frame, columns=("path",), show="tree headings", selectmode="browse")
        results.heading("#0", text="Command")
        results.heading("path", text="Category path")
        results.column("#0", width=265, minwidth=180)
        results.column("path", width=420, minwidth=180)
        results_frame.rowconfigure(0, weight=1)
        results_frame.columnconfigure(0, weight=1)
        results.grid(row=0, column=0, sticky="nsew")
        vs = ttk.Scrollbar(results_frame, orient="vertical", command=results.yview)
        hs = ttk.Scrollbar(results_frame, orient="horizontal", command=results.xview)
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        results.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.catalog_trees[adapter_id] = tree
        self.catalog_search_vars[adapter_id] = query
        self.catalog_search_trees[adapter_id] = results
        self._populate_catalog_tree(tree, adapter_id)

        def refresh_search(*_args):
            items = results.get_children()
            if items:
                results.delete(*items)
            query_text = query.get()
            if not query_text.strip():
                results_frame.pack_forget()
                hierarchy.pack(fill="both", expand=True)
                result_count.configure(text="")
                return
            hierarchy.pack_forget()
            results_frame.pack(fill="both", expand=True)
            selected = [(node_id, item) for node_id, item in self.catalog_search_entries[adapter_id]
                        if matches(item, query_text)]
            # Keep full paths readable with a horizontal scrollbar instead of
            # silently clipping long names to the initial column width.
            measure = font.nametofont("TkDefaultFont", root=self.root).measure
            results.column("#0", width=max(265, max((measure(item.label) + 32 for _, item in selected), default=0)))
            results.column("path", width=max(420, max((measure(item.path_label) + 16 for _, item in selected), default=0)))
            for node_id, item in selected:
                results.insert("", "end", iid=node_id, text=item.label, values=(item.path_label,))
            result_count.configure(text=f"{len(selected)} results" if selected else "No results")

        self.catalog_search_refresh[adapter_id] = refresh_search
        self.catalog_search_traces[adapter_id] = query.trace_add("write", refresh_search)

        def open_selected_result(_event=None):
            selected = results.selection()
            if selected:
                self.open_catalog_node(selected[0], adapter_id)
            return "break"

        def open_first_result(_event=None):
            items = results.get_children()
            if items:
                results.selection_set(items[0])
                open_selected_result()
            return "break"

        def focus_results(_event=None):
            items = results.get_children()
            if items:
                results.focus_set()
                results.focus(items[0])
                results.selection_set(items[0])
            return "break"

        def clear_search(_event=None):
            query.set("")
            entry.focus_set()
            return "break"

        def focus_search(_event=None):
            entry.focus_set()
            entry.selection_range(0, "end")
            return "break"

        results.bind("<Return>", open_selected_result)
        results.bind("<ButtonRelease-1>", lambda event: self.open_catalog_node(
            results.identify_row(event.y), adapter_id) if results.identify_row(event.y) else None)
        entry.bind("<Return>", open_first_result)
        entry.bind("<Down>", focus_results)
        for widget in (entry, results):
            widget.bind("<Escape>", clear_search)
        for widget in (tree, results):
            widget.bind("<Control-f>", focus_search)
        warning = self.catalog_warnings.get(adapter_id)
        if warning:
            self.status.set(warning)

        def click(event):
            item = tree.identify_row(event.y)
            element = tree.identify_element(event.x, event.y)
            if item and "text" in element:
                self.open_catalog_node(item, adapter_id)

        tree.bind("<ButtonRelease-1>", click)
        tree.bind("<Return>", lambda _: self.open_catalog_node(tree.selection()[0], adapter_id)
                  if tree.selection() else None)
        self.refresh()

    def taxonomy_path(self, adapter_id: str) -> Path:
        return self.settings_path.with_name(f"{adapter_id}-taxonomy.json")

    def default_taxonomy_for(self, adapter_id: str) -> Taxonomy:
        return default_taxonomy(self.applications[adapter_id].adapter.catalog())

    def load_taxonomy_for(self, adapter_id: str) -> tuple[Taxonomy, bool, str | None]:
        """Return (taxonomy, legacy_default, sanitized warning)."""
        default = self.default_taxonomy_for(adapter_id)
        legacy = getattr(self.applications[adapter_id].adapter.catalog(), "taxonomy", None) is None
        path = self.taxonomy_path(adapter_id)
        self.catalog_warnings.pop(adapter_id, None)
        if not path.exists():
            return default, legacy, None
        try:
            return load_taxonomy_file(path, adapter_id), False, None
        except TaxonomyError:
            warning = "User taxonomy is invalid; showing the restorable default catalog taxonomy."
            self.catalog_warnings[adapter_id] = warning
            return default, legacy, warning

    def _populate_catalog_tree(self, tree: ttk.Treeview, adapter_id: str):
        children = tree.get_children()
        if children:
            tree.delete(*children)
        app = self.applications[adapter_id]
        catalog = app.adapter.catalog()
        actions = {action.id: action for action in catalog.actions}
        taxonomy, legacy, _warning = self.load_taxonomy_for(adapter_id)
        nodes = {}
        leaf_keys = set()
        self.catalog_nodes[adapter_id] = nodes
        self.catalog_leaf_keys[adapter_id] = leaf_keys

        def cat_iid(category_id: str) -> str:
            return category_id if legacy else f"category:{category_id}"

        def place_iid(placement_id: str) -> str:
            return placement_id if legacy else f"placement:{placement_id}"

        def control_for(placement):
            action = actions.get(placement.action_id)
            label = action.label if action is not None else f"Unavailable: {placement.action_id}"
            return Control(placement.id, label, "action", placement.action_id), label

        def add_placements(tree_parent: str, category_id: str):
            for placement in taxonomy.placements_in(category_id):
                control, label = control_for(placement)
                iid = place_iid(placement.id)
                tree.insert(tree_parent, "end", iid=iid, text=label,
                        values=("Placement", placement.action_id))
                nodes[iid] = (label, (control,))
                leaf_keys.add(iid)

        def add_category(tree_parent: str, category):
            iid = cat_iid(category.id)
            all_placements = taxonomy.placements_in(category.id, include_children=True)
            text = category.label
            if not all_placements:
                text += " (no cataloged commands yet)"
            tree.insert(tree_parent, "end", iid=iid, text=text, open=False)
            controls = tuple(control_for(p)[0] for p in all_placements)
            nodes[iid] = (category.label, controls)
            for child in taxonomy.children(category.id):
                add_category(iid, child)
            add_placements(iid, category.id)

        for category in taxonomy.children(None):
            add_category("", category)
        search_entries = []
        for item in catalog_entries(catalog, taxonomy):
            if item.placement_id is not None:
                node_id = place_iid(item.placement_id)
            else:
                # Search can find known actions deliberately left unplaced
                # without reinserting them into the user's saved tree.
                node_id = f"unplaced:{item.action_id}"
                nodes[node_id] = (item.label, (Control(node_id, item.label, "action", item.action_id),))
                leaf_keys.add(node_id)
            search_entries.append((node_id, item))
        self.catalog_search_entries[adapter_id] = tuple(search_entries)
        # Keep the existing read-only state-field overview as a generic page.
        if catalog.state_fields:
            tree.insert("", "end", iid="indicators", text="Status overview", open=False)
            indicator_controls = []
            for field in catalog.state_fields:
                control = Control(f"indicator:{field.id}", field.label, "indicator", field.id)
                tree.insert("indicators", "end", iid=control.id, text=control.label)
                nodes[control.id] = (control.label, (control,))
                leaf_keys.add(control.id)
                indicator_controls.append(control)
            nodes["indicators"] = ("Status overview", tuple(indicator_controls))

    def choose_taxonomy(self):
        if len(self.applications) == 1:
            adapter_id = next(iter(self.applications))
        else:
            options = [(key, app.name) for key, app in self.applications.items()]
            dialog = ChoiceDialog(self.root, options, title="Edit command catalog — choose adapter")
            adapter_id = dialog.result
            if not adapter_id:
                return None
        return self.edit_taxonomy(adapter_id)

    def edit_taxonomy(self, adapter_id: str):
        if adapter_id not in self.applications:
            raise DocumentError("Unknown application adapter.")
        catalog = self.applications[adapter_id].adapter.catalog()
        taxonomy, _legacy, warning = self.load_taxonomy_for(adapter_id)
        if warning:
            self.status.set(warning)
        default = self.default_taxonomy_for(adapter_id)
        target = self.taxonomy_path(adapter_id)

        def apply(draft: Taxonomy):
            try:
                save_taxonomy_file(target, draft)
            except (OSError, TaxonomyError) as exc:
                messagebox.showerror("Save failed", f"{exc}\n\nYour draft remains open.", parent=self.root)
                return False
            # A user-initiated taxonomy change invalidates cached detail pages.
            # Personal panels and other applications must remain untouched.
            prefix = f"catalog:{adapter_id}:"
            for key in list(self.workspace.tabs):
                if key.startswith(prefix):
                    self.workspace.close(key)
            tree = self.catalog_trees.get(adapter_id)
            if tree is not None and tree.winfo_exists():
                self._populate_catalog_tree(tree, adapter_id)
                update_search = self.catalog_search_refresh.get(adapter_id)
                if update_search is not None:
                    update_search()
            self.status.set(f"Command catalog saved to {target.name}")
            self.refresh()
            return True

        def clear_editor():
            if self.taxonomy_editor is editor:
                self.taxonomy_editor = None
        editor = TaxonomyEditor(self.root, catalog, taxonomy, default, apply, on_destroy=clear_editor)
        self.taxonomy_editor = editor
        return editor

    def open_catalog_node(self, node_id: str, adapter_id: str = "simulator"):
        nodes = self.catalog_nodes.get(adapter_id, {})
        if node_id not in nodes:
            return
        key = f"catalog:{adapter_id}:{node_id}"
        if key in self.workspace.tabs:
            self.workspace.select(key)
            return
        app = self.applications[adapter_id]
        runtime = self.runtimes[adapter_id]
        label, controls = nodes[node_id]
        catalog = app.adapter.catalog()
        actions = {action.id: action for action in catalog.actions}
        state_fields = {field.id: field for field in catalog.state_fields}
        progress_fields = {field.id: field.progress for field in catalog.state_fields
                           if field.progress}
        # The catalog can declare supporting actions for a leaf page. They are
        # ordinary separately invoked controls, never implicit action chains.
        notes = list(dict.fromkeys(actions[control.binding].note for control in controls
                                   if control.kind == "action" and control.binding in actions
                                   and actions[control.binding].note))
        action_controls = [control for control in controls if control.kind == "action"]
        if node_id in self.catalog_leaf_keys.get(adapter_id, set()) and len(action_controls) == 1:
            primary = actions.get(action_controls[0].binding)
            if primary:
                included = {primary.id}
                for related_id in primary.related_actions:
                    if related_id in actions and related_id not in included:
                        related = actions[related_id]
                        related_control_id = f"action:{related.id}"
                        if any(control.id == related_control_id for control in controls):
                            related_control_id = f"related:{related.id}"
                        controls += (Control(related_control_id, related.label, "action", related.id),)
                        included.add(related_id)
        # Adapter-neutral metadata: an action may name the state fields that
        # belong with it. Show those fields on every category or action page
        # containing the action, de-duplicated in action and field order.
        existing_state = {control.binding for control in controls if control.kind == "indicator"}
        related_controls = []
        for control in controls:
            if control.kind != "action":
                continue
            action = actions.get(control.binding)
            if action is None:
                continue
            for field_id in action.related_state_fields:
                if field_id in existing_state or field_id not in state_fields:
                    continue
                existing_state.add(field_id)
                field = state_fields[field_id]
                related_controls.append(
                    Control(f"indicator:{field.id}", field.label, "indicator", field.id))
        if related_controls:
            controls += tuple(related_controls)
        pages = catalog_pages(label, adapter_id, controls)
        page = self.workspace.add(key, label)
        ttk.Label(page, text=f"{app.name} / {label}", padding=(12, 6),
                  font=("TkDefaultFont", 13, "bold")).pack(anchor="w")
        if not controls:
            ttk.Label(page, text="No cataloged commands yet.", padding=(12, 0)).pack(anchor="w")
        status = ttk.Label(page, padding=(12, 0))
        status.pack(anchor="w")
        self.catalog_status[key] = (adapter_id, status)
        note = None
        note_button = None
        note_state = {"expanded": False, "width": 0}
        note_parts: list[str] = []
        if notes:
            note = ttk.Label(page, text="", padding=(12, 3),
                             justify="left", anchor="w", wraplength=40)
            note._menumenu_notes = note_state
            note.pack(side="bottom", fill="x", anchor="w")
            note_font = _rendered_label_font(note)

            def apply_note():
                width = note_state["width"]
                if width <= 1:
                    width = page.winfo_width()
                if width <= 1:
                    width = 600
                wrap = _note_wrap_width(width)
                note_state["wrap"] = wrap
                if note_state["expanded"]:
                    note.configure(text="\n\n".join(note_parts), wraplength=wrap)
                else:
                    collapsed = "  ·  ".join(note_parts)
                    note.configure(text=_fit_note_preview(collapsed, note_font, wrap),
                                   wraplength=wrap)

            def toggle_note():
                note_state["expanded"] = not note_state["expanded"]
                if note_button is not None:
                    note_button.configure(text="Hide notes" if note_state["expanded"]
                                          else "Show notes")
                apply_note()

            note_button = ttk.Button(page, text="Show notes", command=toggle_note,
                                     padding=(8, 1))
            note_button.pack(side="bottom", anchor="w", padx=12, pady=(2, 0))

            def update_note_wrap(event):
                width = max(1, event.width)
                if width != note_state["width"]:
                    note_state["width"] = width
                    apply_note()

            page.bind("<Configure>", update_note_wrap, add="+")
        if len(pages) > 1:
            navigation = ttk.Frame(page, padding=(12, 4))
            navigation.pack(fill="x")
            page_number = tk.StringVar()
            previous = ttk.Button(navigation, text="Previous", command=lambda: show_page(current - 1))
            previous.pack(side="left")
            ttk.Label(navigation, textvariable=page_number, padding=(8, 0)).pack(side="left")
            following = ttk.Button(navigation, text="Next", command=lambda: show_page(current + 1))
            following.pack(side="left")
        body = ttk.Frame(page, padding=(8, 4))
        body.pack(fill="both", expand=True)
        canvas = tk.Canvas(body, highlightthickness=0, borderwidth=0, background=self.palette.bg)
        self.catalog_canvases[key] = canvas
        scroll = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        area = ttk.Frame(canvas)
        frame_id = canvas.create_window((0, 0), anchor="nw", window=area)
        area.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(frame_id, width=event.width))

        current = 0

        def show_page(index):
            nonlocal current
            if not 0 <= index < len(pages):
                return
            current = index
            panel = pages[index]

            def invoke(control_id):
                self._invoke_panel(panel, control_id, key)

            widgets = render_controls(area, panel, invoke, compact=True,
                                      progress_fields=progress_fields)
            self.catalog_views[key] = (panel, widgets)
            canvas.yview_moveto(0)
            if note is not None:
                page_notes = list(dict.fromkeys(actions[c.binding].note for c in panel.groups[0].controls
                                                 if c.kind == "action" and c.binding in actions
                                                 and actions[c.binding].note))
                note_parts[:] = page_notes
                apply_note()
            if len(pages) > 1:
                page_number.set(f"Page {current + 1} of {len(pages)}")
                previous.state(["disabled"] if current == 0 else ["!disabled"])
                following.state(["disabled"] if current == len(pages) - 1 else ["!disabled"])
            self.refresh()

        show_page(0)

    def _resize_canvas(self, key):
        view = self.personal_views.get(key)
        if view is None:
            return
        width = max(view.canvas.winfo_width(), view.grid.winfo_reqwidth())
        view.canvas.itemconfigure(view.grid_window, width=width)
        view.canvas.configure(scrollregion=view.canvas.bbox("all"))

    def render(self, key=None):
        """Rebuild only the explicitly edited/opened personal panel."""
        key = key or self._personal_key
        view = self.personal_views.get(key)
        if view is None:
            return
        panel = self.personal_documents[key].panel
        view.title.configure(text=f"{panel.title} ({panel.adapter_id})")
        progress_fields = {}
        app = self.applications.get(panel.adapter_id)
        if app is not None:
            try:
                progress_fields = {field.id: field.progress
                                   for field in app.adapter.catalog().state_fields
                                   if field.progress}
            except Exception:
                progress_fields = {}
        view.widgets = render_controls(view.grid, panel, lambda control_id: self.invoke(control_id, key),
                                       progress_fields=progress_fields)
        self.refresh()
        self._resize_canvas(key)

    def _personal_runtime(self, key=None) -> Runtime:
        panel = self.personal_documents[key or self._personal_key].panel
        return self.runtimes.get(panel.adapter_id, self.runtime)

    def _personal_catalog(self, key=None) -> Catalog:
        panel = self.personal_documents[key or self._personal_key].panel
        application = self.applications.get(panel.adapter_id)
        return application.adapter.catalog() if application else Catalog(panel.adapter_id, (), ())

    def _next_panel_path(self, adapter_id: str) -> Path:
        base = default_path().with_name(f"{adapter_id}-personal.json")
        if not base.exists():
            return base
        for index in range(2, 1000):
            candidate = base.with_name(f"{adapter_id}-personal-{index}.json")
            if not candidate.exists():
                return candidate
        raise DocumentError("No free personal panel filename available.")

    def new_panel(self, adapter_id: str | None = None, path: Path | None = None):
        """Create a personal panel for a registered adapter without hand-editing JSON."""
        if adapter_id is None:
            options = [(key, app.name) for key, app in self.applications.items()]
            dialog = ChoiceDialog(self.root, options, title="New personal panel — choose adapter")
            adapter_id = dialog.result
            if not adapter_id:
                return None
        if adapter_id not in self.applications:
            raise DocumentError("Select a registered adapter first.")
        application = self.applications[adapter_id]
        choose_path = path is None
        target = path or self._next_panel_path(adapter_id)
        draft = Panel(title=f"{application.name} panel", adapter_id=adapter_id, columns=2,
                      groups=(Group("actions", "Actions", ()),)).validated()

        def apply(panel: Panel):
            candidate = target
            if choose_path and candidate.exists():
                candidate = self._next_panel_path(adapter_id)
            try:
                candidate = candidate.resolve()
                if candidate.exists():
                    replace_ok = messagebox.askyesno(
                        "Replace existing panel?",
                        f"{candidate.name} already exists. Replace its contents?",
                        parent=self.root)
                    if not replace_ok:
                        return False
                    save_panel(candidate, panel)
                else:
                    save_new_panel(candidate, panel)
            except (OSError, DocumentError, RuntimeError) as exc:
                messagebox.showerror("Save failed", f"{exc}\n\nYour draft remains open.", parent=self.root)
                return False
            key = self._register_personal(candidate, panel)
            self.open_personal_panel(key)
            self.status.set(f"Personal panel saved to {candidate.name}")
            return True

        def clear_designer():
            if self.designer is designer:
                self.designer = None
        designer = Designer(self.root, draft, application.adapter.catalog(), apply, on_destroy=clear_designer)
        self.designer = designer
        return designer

    def _status_color(self, tone: str) -> str:
        return {
            "success": self.palette.success,
            "warning": self.palette.warning,
            "danger": self.palette.danger,
            "info": self.palette.info,
            "muted": self.palette.muted,
        }.get(tone, self.palette.fg)

    def _meter_style(self, tone: str) -> str:
        prefix = {"success": "Success", "warning": "Warning", "danger": "Danger",
                  "info": "Info", "muted": "Muted"}.get(tone)
        return (f"{prefix}.Meter.Horizontal.TProgressbar" if prefix
                else "Meter.Horizontal.TProgressbar")

    def _apply_status_tone(self, widget, tone_map, value):
        meter = getattr(widget, "_menumenu_meter", None)
        for pattern, tone in tone_map:
            if fnmatchcase(str(value), pattern):
                widget.configure(foreground=self._status_color(tone))
                if meter is not None:
                    meter.configure(style=self._meter_style(tone))
                return
        widget.configure(foreground=self.palette.fg)
        if meter is not None:
            meter.configure(style=self._meter_style(""))

    @staticmethod
    def _update_meter(widget, value):
        meter = getattr(widget, "_menumenu_meter", None)
        if meter is None:
            return
        text = str(value).strip()
        number = None
        if text.endswith("%"):
            try:
                number = float(text[:-1].strip())
            except ValueError:
                number = None
        if number is None or not (number == number):
            meter.configure(value=0)
        else:
            meter.configure(value=max(0.0, min(100.0, number)))

    def refresh(self):
        """Change properties of existing widgets, never their position or identity."""
        tone_maps = {}
        for adapter_id, app in self.applications.items():
            try:
                fields = app.adapter.catalog().state_fields
            except Exception:
                fields = ()
            tone_maps[adapter_id] = {
                item.id: item.tone_map for item in fields if item.tone_map
            }
        for key, view in self.personal_views.items():
            panel = self.personal_documents[key].panel
            runtime = self._personal_runtime(key)
            snapshot = self._snapshot_for(panel.adapter_id)
            states = runtime.display_from_snapshot(panel, snapshot)
            for group in panel.groups:
                for control in group.controls:
                    widget = view.widgets[control.id]
                    state = states[control.id]
                    if control.kind == "action":
                        pending = (panel.adapter_id, key, control.id) in self._pending_commands
                        widget.state(["!disabled"] if state.enabled and not pending else ["disabled"])
                    else:
                        widget.configure(text=state.value)
                        self._update_meter(widget, state.value)
                        tones = tone_maps.get(panel.adapter_id, {}).get(control.binding)
                        if tones:
                            self._apply_status_tone(widget, tones, state.value)
            if panel.adapter_id == "simulator":
                view.connection.state(["!disabled"])
                view.connection.configure(text="Disconnect" if snapshot.connected else "Connect")
            else:
                view.connection.state(["disabled"])
                view.connection.configure(text=snapshot.connection_label or
                                          ("Connected" if snapshot.connected and panel.adapter_id in self.runtimes else "Disconnected"))

        for adapter_id, status in self.catalog_status.values():
            snapshot = self._snapshot_for(adapter_id)
            status.configure(text=snapshot.connection_label or ("Connected" if snapshot.connected else "Disconnected"))
        for key, (panel, widgets) in list(self.catalog_views.items()):
            if key not in self.workspace.tabs:
                del self.catalog_views[key]
                continue
            states = self.runtimes[panel.adapter_id].display_from_snapshot(
                panel, self._snapshot_for(panel.adapter_id))
            for group in panel.groups:
                for control in group.controls:
                    widget = widgets[control.id]
                    state = states[control.id]
                    if control.kind == "action":
                        pending = (panel.adapter_id, key, control.id) in self._pending_commands
                        widget.state(["!disabled"] if state.enabled and not pending else ["disabled"])
                    else:
                        widget.configure(text=state.value)
                        self._update_meter(widget, state.value)
                        tones = tone_maps.get(panel.adapter_id, {}).get(control.binding)
                        if tones:
                            self._apply_status_tone(widget, tones, state.value)

    def _show_invoke_result(self, adapter_id: str, result: Result):
        """Show an action result without blocking on adapter status.

        A fast background worker can publish its completion notice before the
        first refresh observes the pending one; in that case show the new notice
        directly instead of leaving the stale progress message on screen. The
        optional notice revision distinguishes consecutive identical completions.
        """
        self.status.set(result.message)
        app = self.applications.get(adapter_id)
        if app is None:
            return
        # Notices and completion feedback are reconciled from the next
        # background snapshot, never by probing synchronously on the UI thread.
        self._pending_action_messages[adapter_id] = result.message
        self.request_status_refresh(adapter_id, invalidate=True)

    def invoke(self, control_id: str, key=None):
        key = key or self._personal_key
        panel = self.personal_documents[key].panel
        self._invoke_panel(panel, control_id, key)

    def _command_label(self, panel: Panel, control_id: str, action) -> str:
        control = next((c for g in panel.groups for c in g.controls if c.id == control_id), None)
        label = (control.label if control is not None else "") or (getattr(action, "label", "") or "")
        label = label.strip().rstrip(".").strip()
        return label or control_id

    def _queue_command(self, adapter_id: str, scope_key: str, control_id: str,
                       label: str, run, failure_message: str) -> tuple[bool, str]:
        pending_key = (adapter_id, scope_key, control_id)
        if pending_key in self._pending_commands:
            return False, "Command already in progress."
        status = self.command_executor.submit(
            adapter_id, scope_key, control_id, run, failure_message)
        if status == "duplicate":
            return False, "Command already in progress."
        if status == "full":
            return False, "Command queue is full. Wait for the current command to finish."
        if status != "ok":
            return False, "Command cannot be started."
        self._pending_commands[pending_key] = True
        self.status.set(f"Executing {label}...")
        self.refresh()
        return True, ""

    def _invoke_panel(self, panel: Panel, control_id: str, scope_key: str):
        runtime = self.runtimes.get(panel.adapter_id, self.runtime)
        snapshot = self._snapshot_for(panel.adapter_id)
        action = self._action_for_control(panel, control_id)
        kind = getattr(action, "kind", "action") if action is not None else "action"
        state = runtime.display_from_snapshot(panel, snapshot).get(control_id)
        if state is not None and not state.enabled:
            self._show_invoke_result(panel.adapter_id,
                                     Result(False, state.reason or "Action is unavailable."))
            self.refresh()
            return
        pending_key = (panel.adapter_id, scope_key, control_id)
        if pending_key in self._pending_commands:
            self.status.set("Command already in progress.")
            return
        if self.command_executor.is_full(panel.adapter_id):
            self.status.set("Command queue is full. Wait for the current command to finish.")
            return
        label = self._command_label(panel, control_id, action)
        if kind in ("choice", "form"):
            def submit(fn, failure_message):
                queued, message = self._queue_command(
                    panel.adapter_id, scope_key, control_id, label, fn, failure_message)
                return Result(queued, message)

            if kind == "choice":
                result = self._invoke_choice(panel.adapter_id, action, submit)
            else:
                result = self._invoke_form(panel.adapter_id, action, submit)
            if pending_key not in self._pending_commands:
                self._show_invoke_result(panel.adapter_id, result)
                self.refresh()
            return
        def run():
            return runtime.invoke(panel, control_id, snapshot)

        queued, message = self._queue_command(
            panel.adapter_id, scope_key, control_id, label, run, "Command failed.")
        if not queued:
            self._show_invoke_result(panel.adapter_id, Result(False, message))
            self.refresh()

    def _action_for_control(self, panel: Panel, control_id: str):
        app = self.applications.get(panel.adapter_id)
        if app is None:
            return None
        control = next((c for g in panel.groups for c in g.controls if c.id == control_id), None)
        if control is None or control.kind != "action":
            return None
        return next((a for a in app.adapter.catalog().actions if a.id == control.binding), None)

    @staticmethod
    def _clean_choice_text(value, limit: int = 200) -> str:
        if not isinstance(value, str):
            return ""
        text = "".join(ch if ch.isprintable() else " " for ch in value)
        return " ".join(text.split())[:limit]

    @staticmethod
    def _valid_favorite_domain(candidate) -> bool:
        return (isinstance(candidate, str) and 0 < len(candidate) <= 120
                and candidate.isascii() and candidate[0].isalnum()
                and all(ch.isalnum() or ch in "_.:/-" for ch in candidate))

    @classmethod
    def _favorite_domain(cls, action) -> str:
        raw = getattr(action, "favorite_domain", "")
        if isinstance(raw, str):
            candidate = raw.strip()
            if cls._valid_favorite_domain(candidate):
                return candidate
        raw_id = getattr(action, "id", "") or "default"
        if not isinstance(raw_id, str):
            raw_id = "default"
        if cls._valid_favorite_domain(raw_id):
            return raw_id
        digest = hashlib.sha256(raw_id.encode("utf-8", "replace")).hexdigest()[:16]
        return f"action-{digest}"

    def _collect_favorite_domain_choices(self, adapter_id: str, adapter, by_domain):
        """Return available inventories and None for unavailable domains.

        A domain inventory is complete only when every choice action in that
        domain returns a valid list/tuple of choices (an empty tuple is a valid
        empty inventory). An exception or malformed result marks the domain
        unavailable so migration preserves legacy entries instead of treating
        the failure as absence. Successful domain/action inventories are cached
        for this window; only unavailable actions/domains are retried on a
        later dialog.
        """
        inventories = self._favorite_domain_inventories.setdefault(adapter_id, {})
        action_inventories = self._favorite_action_inventories.setdefault(adapter_id, {})
        inventory_fn = getattr(adapter, "choice_inventory", None)
        domain_choices = {}
        if callable(inventory_fn):
            # Availability-aware inventories are queried again on each deferred
            # attempt: an adapter state may transition from available to
            # loading/unavailable (or recover), and an unavailable inventory
            # must never be cached as a successful empty result.
            for domain, action_ids in by_domain.items():
                ids: set[str] = set()
                available = True
                for action_id in action_ids:
                    try:
                        inventory = inventory_fn(action_id)
                    except Exception:
                        available = False
                        break
                    if (not isinstance(inventory, ChoiceInventory)
                            or not inventory.available or not inventory.complete):
                        available = False
                        break
                    raw_choices = inventory.choices
                    if not isinstance(raw_choices, (list, tuple)):
                        available = False
                        break
                    for item in raw_choices:
                        if isinstance(item, Choice):
                            choice_id = self._clean_choice_text(item.id, 200)
                            if choice_id:
                                ids.add(choice_id)
                value = ids if available else None
                domain_choices[domain] = value
            return domain_choices
        for domain, action_ids in by_domain.items():
            cached = inventories.get(domain)
            if isinstance(cached, set):
                domain_choices[domain] = cached
                continue
            ids: set[str] = set()
            available = True
            for action_id in action_ids:
                cached_ids = action_inventories.get(action_id)
                if isinstance(cached_ids, set):
                    ids.update(cached_ids)
                    continue
                try:
                    raw_choices = adapter.choices(action_id)
                except Exception:
                    available = False
                    break
                if not isinstance(raw_choices, (list, tuple)):
                    available = False
                    break
                action_ids_found: set[str] = set()
                for item in raw_choices:
                    if isinstance(item, Choice):
                        choice_id = self._clean_choice_text(item.id, 200)
                        if choice_id:
                            action_ids_found.add(choice_id)
                action_inventories[action_id] = action_ids_found
                ids.update(action_ids_found)
            value = ids if available else None
            inventories[domain] = value
            domain_choices[domain] = value
        return domain_choices

    def _migrate_legacy_favorites(self, adapter_id: str, adapter):
        """Migrate old adapter-level favorites only with unambiguous domains."""
        try:
            if adapter_id in self._favorite_migration_attempted:
                return
            if not load_unmigrated_favorite_choices(self.settings_path, adapter_id):
                return
            catalog = adapter.catalog()
            actions = [action for action in catalog.actions
                       if getattr(action, "kind", "action") == "choice"]
            by_domain: dict[str, list[str]] = {}
            for action in actions:
                domain = self._favorite_domain(action)
                by_domain.setdefault(domain, []).append(action.id)
            domain_choices = self._collect_favorite_domain_choices(
                adapter_id, adapter, by_domain)
            result = migrate_legacy_favorite_choices(
                self.settings_path, adapter_id, domain_choices)
            if result.get("complete", True):
                self._favorite_migration_attempted.add(adapter_id)
                self._favorite_domain_inventories.pop(adapter_id, None)
                self._favorite_action_inventories.pop(adapter_id, None)
        except Exception:
            # Migration must never block choice selection; legacy data stays
            # intact in preferences until a later safe attempt.
            return

    def _invoke_choice(self, adapter_id: str, action, submit=None) -> Result:
        app = self.applications.get(adapter_id)
        if app is None:
            return Result(False, "Choice selection is unavailable.")
        choices_fn = getattr(app.adapter, "choices", None)
        invoke_fn = getattr(app.adapter, "invoke_choice", None)
        if not callable(choices_fn) or not callable(invoke_fn):
            return Result(False, "Choice selection is unavailable.")
        self._migrate_legacy_favorites(adapter_id, app.adapter)
        try:
            raw_choices = choices_fn(action.id)
        except Exception:
            return Result(False, "Choices could not be loaded.")
        choices = []
        seen = set()
        for item in raw_choices if isinstance(raw_choices, (list, tuple)) else ():
            if not isinstance(item, Choice):
                continue
            choice_id = self._clean_choice_text(item.id, 200)
            if not choice_id or choice_id in seen:
                continue
            seen.add(choice_id)
            label = self._clean_choice_text(item.label, 200) or choice_id
            choices.append(Choice(choice_id, label, self._clean_choice_text(item.detail, 200),
                                  self._clean_choice_text(item.group, 80)))
        domain = self._favorite_domain(action)
        favorites = [Choice(entry["id"], entry["label"], entry.get("detail", ""),
                            entry.get("group", ""))
                     for entry in load_favorite_choices(self.settings_path, adapter_id, domain)]
        favorites_only = bool(getattr(action, "favorites_only", False))
        if favorites_only and not favorites:
            messagebox.showinfo("No favorites",
                                "No favorite choices are saved in MenuMenu preferences yet.",
                                parent=self.root)
            return Result(False, "No favorite choices saved.")

        def persist(entries):
            save_favorite_choices(self.settings_path, adapter_id, [
                {"id": entry.id, "label": entry.label, "detail": entry.detail,
                 "group": entry.group} for entry in entries], domain)

        selected = show_choice_dialog(
            self.root, action.label, choices, favorites, persist,
            favorites_only=favorites_only)
        if selected is None:
            return Result(False, "Selection cancelled.")
        lines = [action.label, "", f"Selected: {selected.label}"]
        if selected.group:
            lines.append(f"Provider / group: {selected.group}")
        if selected.detail:
            lines.append(selected.detail)
        confirm = getattr(action, "confirm_text", "") or "Apply this change now? It will be verified afterwards."
        lines.extend(["", confirm])
        if not messagebox.askokcancel("Confirm change", "\n".join(lines), parent=self.root):
            return Result(False, "Change cancelled.")
        if submit is not None:
            return submit(lambda: invoke_fn(action.id, selected.id), "Choice action failed.")
        try:
            result = invoke_fn(action.id, selected.id)
        except Exception:
            return Result(False, "Choice action failed.")
        return result if isinstance(result, Result) else Result(False, "Choice action failed.")

    def _invoke_form(self, adapter_id: str, action, submit=None) -> Result:
        app = self.applications.get(adapter_id)
        if app is None:
            return Result(False, "Form action is unavailable.")
        spec_fn = getattr(app.adapter, "form_spec", None)
        invoke_fn = getattr(app.adapter, "invoke_form", None)
        if not callable(spec_fn) or not callable(invoke_fn):
            return Result(False, "Form action is unavailable.")
        try:
            spec = spec_fn(action.id)
        except Exception:
            return Result(False, "Form definition could not be loaded.")
        if not isinstance(spec, FormSpec) or not isinstance(spec.fields, tuple):
            return Result(False, "Form definition is invalid.")
        field_ids = [field.id for field in spec.fields if isinstance(field, FormField)]
        if len(field_ids) != len(spec.fields) or len(set(field_ids)) != len(field_ids):
            return Result(False, "Form definition is invalid.")

        def persist(entries):
            save_saved_forms(self.settings_path, adapter_id, action.id, entries)

        saved = load_saved_forms(self.settings_path, adapter_id, action.id)
        values = show_form_dialog(self.root, action.label, spec, saved, persist)
        if values is None:
            return Result(False, "Cancelled.")
        confirm = getattr(action, "confirm_text", "") or ""
        if confirm:
            lines = [action.label, "", confirm]
            if not messagebox.askokcancel("Confirm change", "\n".join(lines), parent=self.root):
                return Result(False, "Change cancelled.")
        if submit is not None:
            return submit(lambda: invoke_fn(action.id, values), "Form action failed.")
        try:
            result = invoke_fn(action.id, values)
        except Exception:
            return Result(False, "Form action failed.")
        return result if isinstance(result, Result) else Result(False, "Form action failed.")

    def perform_invoke(self, panel: Panel, control_id: str) -> Result:
        runtime = self.runtimes.get(panel.adapter_id, self.runtime)
        snapshot = self._snapshot_for(panel.adapter_id)
        action = self._action_for_control(panel, control_id)
        kind = getattr(action, "kind", "action") if action is not None else "action"
        if kind == "choice":
            state = runtime.display_from_snapshot(panel, snapshot).get(control_id)
            if state is not None and not state.enabled:
                return Result(False, state.reason or "Action is unavailable.")
            return self._invoke_choice(panel.adapter_id, action)
        if kind == "form":
            state = runtime.display_from_snapshot(panel, snapshot).get(control_id)
            if state is not None and not state.enabled:
                return Result(False, state.reason or "Action is unavailable.")
            return self._invoke_form(panel.adapter_id, action)
        return runtime.invoke(panel, control_id, snapshot)

    def toggle_connection(self, key=None):
        panel = self.personal_documents[key or self._personal_key].panel
        if panel.adapter_id != "simulator":
            self.status.set("Connection is managed by the selected application adapter.")
            return
        self.toggle_simulator()

    def toggle_simulator(self):
        self.adapter.connected = not self.adapter.connected
        self.status.set("Simulator connected" if self.adapter.connected else "Simulator disconnected")
        self.request_status_refresh("simulator", invalidate=True)
        self.refresh()

    def open_panel(self, path=None):
        path = path or filedialog.askopenfilename(parent=self.root, title="Open panel", filetypes=[("Panel JSON", "*.json")])
        if not path:
            return
        try:
            path = Path(path).resolve()
            key = self._panel_key_for_path(path)
            if key is not None and key in self.personal_views:
                self.open_personal_panel(key)
                return key
            panel = load_panel(path)
        except (OSError, DocumentError, RuntimeError) as exc:
            messagebox.showerror("Open failed", str(exc), parent=self.root)
            return
        key = self._register_personal(path, panel)
        self.open_personal_panel(key)
        self.status.set(f"Opened {path.name}")
        return key

    def save_as(self, path=None):
        source = self.personal_documents[self._personal_key]
        path = path or filedialog.asksaveasfilename(parent=self.root, title="Save panel as", defaultextension=".json",
                                          filetypes=[("Panel JSON", "*.json")])
        if not path:
            return
        try:
            path = Path(path).resolve()
            if path.exists():
                if path != source.path and not messagebox.askyesno(
                        "Replace existing panel?", f"{path.name} already exists. Replace its contents?", parent=self.root):
                    return
                save_panel(path, source.panel)
            else:
                save_new_panel(path, source.panel)
        except (OSError, DocumentError, RuntimeError) as exc:
            messagebox.showerror("Save failed", str(exc), parent=self.root)
            return
        key = self._register_personal(path, source.panel)
        self.open_personal_panel(key)
        self.status.set(f"Saved {path.name}")
        return key

    def edit(self, key=None):
        # Bind the draft to its own document, never whichever tab is selected later.
        key = key or self._personal_key
        document = self.personal_documents[key]

        def apply(draft: Panel):
            try:
                save_panel(document.path, draft)
            except (OSError, DocumentError) as exc:
                messagebox.showerror("Save failed", str(exc), parent=self.root)
                return False
            document.panel = draft
            self._refresh_personal_home()
            self.render(key)
            self.open_personal_panel(key)
            self.status.set(f"Layout saved to {document.path.name}")
            return True

        def clear_designer():
            if self.designer is designer:
                self.designer = None
        designer = Designer(self.root, document.panel, self._personal_catalog(key), apply, on_destroy=clear_designer)
        self.designer = designer
        return designer


class Designer(tk.Toplevel):
    """A keyboard-accessible tree editor for groups and controls."""

    def __init__(self, root, panel: Panel, catalog: Catalog, apply, on_destroy=None):
        super().__init__(root)
        self._trace_ids = []
        self._on_destroy = on_destroy
        self._closing = False
        self.title(f"MenuMenu — Edit layout ({catalog.adapter_id})")
        self.geometry("1120x610")
        self.minsize(720, 440)
        self.transient(root)
        self.grab_set()
        self.panel, self.catalog, self.apply = panel, catalog, apply
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="Panel title").pack(side="left")
        self.panel_title = tk.StringVar(value=panel.title)
        ttk.Entry(top, textvariable=self.panel_title).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Label(top, text="Columns").pack(side="left")
        self.columns = tk.StringVar(value=str(panel.columns))
        ttk.Spinbox(top, from_=1, to=8, textvariable=self.columns, width=4).pack(side="left")
        body = ttk.Frame(self, padding=(10, 0, 10, 10))
        body.pack(fill="both", expand=True)
        split = ttk.Panedwindow(body, orient="horizontal")
        split.pack(fill="both", expand=True)
        edit_pane = ttk.Frame(split, padding=(0, 0, 6, 0))
        preview_pane = ttk.Frame(split, padding=(6, 0, 0, 0))
        split.add(edit_pane, weight=1)
        split.add(preview_pane, weight=1)
        self.tree = ttk.Treeview(edit_pane, columns=("kind", "binding"), selectmode="browse")
        self.tree.heading("#0", text="Group / control")
        self.tree.heading("kind", text="Type")
        self.tree.heading("binding", text="Binding")
        self.tree.column("#0", width=205)
        self.tree.column("kind", width=80, stretch=False)
        self.tree.column("binding", width=125)
        scroll = ttk.Scrollbar(edit_pane, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        commands = ttk.Frame(edit_pane, padding=(8, 0))
        commands.pack(side="right", fill="y")
        for text, fn in [
            ("Add group", self.add_group), ("Add control", self.add_control), ("Edit selected", self.edit_item),
            ("Move up", lambda: self.move(-1)), ("Move down", lambda: self.move(1)),
            ("Move to group", self.transfer), ("Remove selected", self.remove),
        ]:
            ttk.Button(commands, text=text, command=lambda f=fn: self.guard(f)).pack(fill="x", pady=3)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        ttk.Label(preview_pane, text="Live preview", font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        ttk.Label(preview_pane, text="Preview only — actions do not run.").pack(anchor="w", pady=(0, 6))
        self.preview_title = ttk.Label(preview_pane, font=("TkDefaultFont", 13, "bold"))
        self.preview_title.pack(anchor="w", padx=8)
        self.preview_message = ttk.Label(preview_pane, wraplength=320)
        self.preview_message.pack(anchor="w", padx=8)
        viewport = ttk.Frame(preview_pane)
        viewport.pack(fill="both", expand=True)
        viewport.rowconfigure(0, weight=1)
        viewport.columnconfigure(0, weight=1)
        self.palette = getattr(root, "_menumenu_skin", skins.get_skin("dark"))
        self.preview_canvas = tk.Canvas(viewport, highlightthickness=0, borderwidth=0,
                                        background=self.palette.bg)
        vs = ttk.Scrollbar(viewport, orient="vertical", command=self.preview_canvas.yview)
        hs = ttk.Scrollbar(viewport, orient="horizontal", command=self.preview_canvas.xview)
        self.preview_canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.preview_canvas.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        self.preview_grid = ttk.Frame(self.preview_canvas, padding=8)
        self.preview_window = self.preview_canvas.create_window((0, 0), window=self.preview_grid, anchor="nw")
        self.preview_grid.bind("<Configure>", self.resize_preview)
        self.preview_canvas.bind("<Configure>", self.resize_preview)
        self._trace_ids.append((self.panel_title, self.panel_title.trace_add("write", self.refresh_preview)))
        self._trace_ids.append((self.columns, self.columns.trace_add("write", self.refresh_preview)))
        footer = ttk.Frame(self, padding=10)
        footer.pack(fill="x")
        ttk.Label(footer, text="Changes are applied only when saved.").pack(side="left")
        ttk.Button(footer, text="Cancel", command=self.cancel).pack(side="right", padx=4)
        ttk.Button(footer, text="Save layout", command=lambda: self.guard(self.save)).pack(side="right")
        self.tree.bind("<Double-1>", lambda _: self.guard(self.edit_item))
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.rebuild()

    def _remove_traces(self):
        for variable, trace_id in self._trace_ids:
            try:
                variable.trace_remove("write", trace_id)
            except (tk.TclError, ValueError):
                pass
        self._trace_ids.clear()

    def destroy(self):
        if self._closing:
            return
        self._closing = True
        self._remove_traces()
        try:
            super().destroy()
        finally:
            callback = self._on_destroy
            self._on_destroy = None
            if callback is not None:
                callback()

    def cancel(self):
        self.destroy()

    def guard(self, callback):
        try:
            callback()
        except (DocumentError, ValueError) as exc:
            messagebox.showerror("Invalid change", str(exc), parent=self)
        finally:
            if self.winfo_exists():
                self.grab_set()

    def rebuild(self, selection=None):
        current = self.tree.selection()
        selected = selection or (current[0] if current else None)
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        for group in self.panel.groups:
            self.tree.insert("", "end", iid=group.id, text=group.label, values=("Group", ""), open=True)
            for control in group.controls:
                self.tree.insert(group.id, "end", iid=control.id, text=control.label,
                                 values=(control.kind.title(), control.binding))
        self.refresh_preview()
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)
            self.tree.see(selected)

    def resize_preview(self, _event=None):
        width = max(self.preview_canvas.winfo_width(), self.preview_grid.winfo_reqwidth())
        self.preview_canvas.itemconfigure(self.preview_window, width=width)
        self.preview_canvas.configure(scrollregion=self.preview_canvas.bbox("all"))

    def refresh_preview(self, *_args):
        try:
            draft = self.current_draft()
        except (ValueError, DocumentError):
            self.preview_message.configure(text="Enter a valid title and column count to update the preview.")
            return
        self.preview_message.configure(text="")
        self.preview_title.configure(text=draft.title)
        self.preview_widgets = render_controls(self.preview_grid, draft)
        self.resize_preview()

    def current_draft(self) -> Panel:
        return replace(self.panel, title=self.panel_title.get(), columns=int(self.columns.get())).validated()

    def selected(self):
        items = self.tree.selection()
        if not items:
            raise DocumentError("Select a group or control first.")
        item = items[0]
        parent = self.tree.parent(item)
        return (parent or item), (item if parent else None)

    def add_group(self):
        label = simpledialog.askstring("Add group", "Group name:", parent=self)
        if label is not None:
            self.panel = self.panel.add_group(label)
            self.rebuild(self.panel.groups[-1].id)

    def add_control(self):
        group_id, _ = self.selected()
        dialog = ControlDialog(self, self.catalog)
        if dialog.result:
            label, kind, binding = dialog.result
            self.panel = self.panel.add_control(group_id, label, kind, binding)
            self.rebuild(self.panel.group(group_id).controls[-1].id)

    def edit_item(self):
        group_id, control_id = self.selected()
        group = self.panel.group(group_id)
        if control_id is None:
            label = simpledialog.askstring("Edit group", "Group name:", initialvalue=group.label, parent=self)
            if label is not None:
                self.panel = self.panel.replace_group(replace(group, label=label))
        else:
            control = next(c for c in group.controls if c.id == control_id)
            dialog = ControlDialog(self, self.catalog, control)
            if dialog.result:
                label, kind, binding = dialog.result
                self.panel = self.panel.edit_control(group_id, replace(control, label=label, kind=kind, binding=binding))
        self.rebuild()

    def move(self, offset):
        group_id, control_id = self.selected()
        self.panel = (self.panel.move_control(group_id, control_id, offset) if control_id else
                      self.panel.move_group(group_id, offset))
        self.rebuild()

    def transfer(self):
        group_id, control_id = self.selected()
        if not control_id:
            raise DocumentError("Select a control to move.")
        choices = [g for g in self.panel.groups if g.id != group_id]
        if not choices:
            raise DocumentError("Create another group first.")
        dialog = ChoiceDialog(self, [(g.id, g.label) for g in choices])
        if dialog.result:
            self.panel = self.panel.transfer_control(group_id, control_id, dialog.result)
            self.rebuild(control_id)

    def remove(self):
        group_id, control_id = self.selected()
        if not messagebox.askyesno("Remove selected", "Remove this item and any controls inside it?", parent=self):
            return
        self.panel = (self.panel.remove_control(group_id, control_id) if control_id else self.panel.remove_group(group_id))
        self.rebuild()

    def save(self):
        draft = self.current_draft()
        if self.apply(draft):
            self.destroy()


class TaxonomyEditor(tk.Toplevel):
    """Keyboard-accessible editor for the adapter-neutral command taxonomy."""

    _UNSET = object()

    def __init__(self, root, catalog: Catalog, taxonomy: Taxonomy,
                 default: Taxonomy, apply, on_destroy=None):
        super().__init__(root)
        self._on_destroy = on_destroy
        self._closing = False
        self.title(f"MenuMenu — Command catalog ({catalog.adapter_id})")
        self.geometry("900x580")
        self.minsize(560, 380)
        self.transient(root)
        self.grab_set()
        self.catalog, self.taxonomy, self.default, self.apply = catalog, taxonomy, default, apply
        self.actions = {action.id: action for action in catalog.actions}
        ttk.Label(self, text="Task-oriented command catalog", style="HomeTitle.TLabel",
                  padding=(10, 10, 10, 2)).pack(anchor="w")
        ttk.Label(self, text="Categories are presentation only. Action references point to the canonical "
                             "adapter action; the same action may appear in several branches.",
                  padding=(10, 0, 10, 8), wraplength=760, justify="left").pack(anchor="w")
        body = ttk.Frame(self, padding=(10, 0, 10, 10))
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=("kind", "action"), selectmode="browse")
        self.tree.heading("#0", text="Category / action reference")
        self.tree.heading("kind", text="Kind")
        self.tree.heading("action", text="Canonical action")
        self.tree.column("#0", width=300)
        self.tree.column("kind", width=95, stretch=False)
        self.tree.column("action", width=220)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        commands = ttk.Frame(body, padding=(8, 0, 0, 0))
        commands.pack(side="right", fill="y")
        buttons = [
            ("Add category", self.add_category),
            ("Rename category", self.rename_category),
            ("Move category", self.move_category),
            ("Remove category", self.remove_category),
            ("Add action reference", self.add_reference),
            ("Move reference", self.move_reference),
            ("Remove reference", self.remove_reference),
        ]
        self.commands = commands
        for text, callback in buttons:
            ttk.Button(commands, text=text, command=lambda f=callback: self.guard(f)).pack(
                fill="x", pady=2)
        self.tree.pack(side="left", fill="both", expand=True)
        footer = ttk.Frame(self, padding=10)
        footer.pack(fill="x")
        self.draft_message = ttk.Label(footer, text="Changes are applied only when saved.")
        self.draft_message.pack(side="left")
        ttk.Button(footer, text="Cancel", command=self.cancel).pack(side="right", padx=4)
        ttk.Button(footer, text="Save catalog", command=lambda: self.guard(self.save)).pack(side="right")
        ttk.Button(footer, text="Reset to default", command=lambda: self.guard(self.reset_default)).pack(
            side="right", padx=4)
        self.tree.bind("<Delete>", lambda _: self.guard(self.remove_reference_or_category))
        self.tree.bind("<Return>", lambda _: self.guard(self.toggle_selected))
        self.tree.bind("<Control-s>", lambda _: self.guard(self.save))
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.rebuild()

    def destroy(self):
        if self._closing:
            return
        self._closing = True
        try:
            super().destroy()
        finally:
            callback = self._on_destroy
            self._on_destroy = None
            if callback is not None:
                callback()

    def cancel(self):
        self.destroy()

    def guard(self, callback):
        try:
            return callback()
        except (TaxonomyError, ValueError, DocumentError) as exc:
            messagebox.showerror("Invalid catalog change", str(exc), parent=self)
        finally:
            if self.winfo_exists():
                self.grab_set()

    def _selected(self):
        items = self.tree.selection()
        if not items:
            raise TaxonomyError("Select a category or an action reference first.")
        iid = items[0]
        if iid.startswith("cat:"):
            return "category", iid[4:]
        if iid.startswith("ref:"):
            return "reference", iid[4:]
        raise TaxonomyError("Unknown taxonomy item.")

    def _selected_category(self, required=True):
        kind, item_id = self._selected()
        if kind == "category":
            return item_id
        if not required:
            return self.taxonomy.category(
                next(p.category_id for p in self.taxonomy.placements if p.id == item_id))
        raise TaxonomyError("Select a category first.")

    def _label_for_placement(self, placement) -> str:
        action = self.actions.get(placement.action_id)
        return action.label if action is not None else f"Unavailable: {placement.action_id}"

    def rebuild(self, selection=None):
        current = self.tree.selection()
        selected = selection or (current[0] if current else None)
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)

        def add_category(parent_iid: str, category):
            iid = "cat:" + category.id
            placed = self.taxonomy.placements_in(category.id, include_children=True)
            text = category.label if placed else f"{category.label} (no cataloged commands yet)"
            self.tree.insert(parent_iid, "end", iid=iid, text=text,
                             values=("Category", ""), open=True)
            for child in self.taxonomy.children(category.id):
                add_category(iid, child)
            for placement in self.taxonomy.placements_in(category.id):
                self.tree.insert(iid, "end", iid="ref:" + placement.id,
                                 text=self._label_for_placement(placement),
                                 values=("Placement", placement.action_id))

        for category in self.taxonomy.children(None):
            add_category("", category)
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)
            self.tree.focus(selected)
            self.tree.see(selected)

    def add_category(self, label=None, parent_id=_UNSET, category_id=None):
        if parent_id is self._UNSET:
            if self.tree.selection():
                kind, item_id = self._selected()
                if kind == "category":
                    parent_id = item_id
                else:
                    placement = next(p for p in self.taxonomy.placements if p.id == item_id)
                    parent_id = placement.category_id
            else:
                parent_id = None
        if label is None:
            label = simpledialog.askstring("Add category", "Category name:", parent=self)
            if label is None:
                return None
        updated = self.taxonomy.add_category(label, parent_id, category_id)
        new_id = next(c.id for c in updated.categories if c.id not in {x.id for x in self.taxonomy.categories})
        self.taxonomy = updated
        self.rebuild("cat:" + new_id)
        return new_id

    def rename_category(self, category_id=None, label=None):
        if category_id is None:
            category_id = self._selected_category()
        if label is None:
            current = self.taxonomy.category(category_id).label
            label = simpledialog.askstring("Rename category", "Category name:",
                                           initialvalue=current, parent=self)
            if label is None:
                return
        self.taxonomy = self.taxonomy.rename_category(category_id, label)
        self.rebuild("cat:" + category_id)

    def move_category(self, category_id=None, new_parent_id=_UNSET):
        if category_id is None:
            category_id = self._selected_category()
        if new_parent_id is self._UNSET:
            excluded = self.taxonomy.descendants(category_id)
            choices = [("", "(top level)")]
            choices += [(c.id, " > ".join(self.taxonomy.path(c.id)))
                        for c in self.taxonomy.categories if c.id not in excluded]
            dialog = ChoiceDialog(self, choices, title="Move category to")
            if getattr(dialog, "result", None) is None:
                return
            new_parent_id = dialog.result or None
        self.taxonomy = self.taxonomy.move_category(category_id, new_parent_id)
        self.rebuild("cat:" + category_id)

    def remove_category(self, category_id=None, confirm=True):
        if category_id is None:
            category_id = self._selected_category()
        if confirm and not messagebox.askyesno(
                "Remove category",
                "Remove this category, its subcategories and all action references inside it? "
                "Canonical actions remain available elsewhere.",
                parent=self):
            return
        self.taxonomy = self.taxonomy.remove_category(category_id)
        self.rebuild()

    def add_reference(self, action_id=None, category_id=None):
        if category_id is None:
            category_id = self._selected_category()
        if action_id is None:
            choices = [(a.id, f"{a.label}  [{a.id}]") for a in self.catalog.actions]
            if not choices:
                raise TaxonomyError("This adapter declares no actions.")
            dialog = ChoiceDialog(self, choices, title="Add action reference")
            if not dialog.result:
                return None
            action_id = dialog.result
        updated = self.taxonomy.add_reference(category_id, action_id)
        new_id = next(p.id for p in updated.placements
                      if p.id not in {x.id for x in self.taxonomy.placements})
        self.taxonomy = updated
        self.rebuild("ref:" + new_id)
        return new_id

    def move_reference(self, placement_id=None, category_id=_UNSET):
        if placement_id is None:
            kind, placement_id = self._selected()
            if kind != "reference":
                raise TaxonomyError("Select an action reference first.")
        if category_id is self._UNSET:
            choices = [(c.id, " > ".join(self.taxonomy.path(c.id))) for c in self.taxonomy.categories]
            dialog = ChoiceDialog(self, choices, title="Move action reference to")
            if getattr(dialog, "result", None) is None:
                return
            category_id = dialog.result
        self.taxonomy = self.taxonomy.move_reference(placement_id, category_id)
        self.rebuild("ref:" + placement_id)

    def remove_reference(self, placement_id=None, confirm=True):
        if placement_id is None:
            kind, placement_id = self._selected()
            if kind != "reference":
                raise TaxonomyError("Select an action reference first.")
        if confirm and not messagebox.askyesno(
                "Remove action reference",
                "Remove this placement? The canonical action and its other references stay available.",
                parent=self):
            return
        self.taxonomy = self.taxonomy.remove_reference(placement_id)
        self.rebuild()

    def remove_reference_or_category(self):
        kind, item_id = self._selected()
        if kind == "reference":
            self.remove_reference(item_id, confirm=True)
        else:
            self.remove_category(item_id, confirm=True)

    def toggle_selected(self):
        items = self.tree.selection()
        if not items:
            return
        iid = items[0]
        if iid.startswith("cat:"):
            self.tree.item(iid, open=not self.tree.item(iid, "open"))

    def reset_default(self):
        self.taxonomy = self.default
        self.draft_message.configure(text="Default taxonomy restored in the draft; Save catalog to apply.")
        self.rebuild()

    def save(self):
        if self.apply(self.taxonomy.validated()):
            self.destroy()


class ChoiceActionDialog(tk.Toplevel):
    """Generic searchable selection dialog for adapter choice actions."""

    def __init__(self, parent, action_label: str, choices, favorites,
                 save_favorites, *, favorites_only: bool = False):
        super().__init__(parent)
        self._trace_ids = []
        self._closing = False
        self.title(action_label.rstrip(".") or action_label)
        self.geometry(f"660x480+{parent.winfo_rootx() + 40}+{parent.winfo_rooty() + 30}")
        self.minsize(480, 360)
        self.transient(parent)
        self.result: Choice | None = None
        self._save_favorites = save_favorites
        self.favorites_only = bool(favorites_only)
        self._choices_by_id: dict[str, Choice] = {}
        for choice in choices:
            self._choices_by_id[choice.id] = choice
        self._favorite_ids: set[str] = set()
        for favorite in favorites:
            self._favorite_ids.add(favorite.id)
            self._choices_by_id.setdefault(favorite.id, favorite)
        self._rows: dict[str, Choice] = {}

        outer = ttk.Frame(self, padding=10)
        outer.pack(fill="both", expand=True)
        search_row = ttk.Frame(outer)
        search_row.pack(side="top", fill="x")
        ttk.Label(search_row, text="Search").pack(side="left")
        self.query = tk.StringVar()
        self._trace_ids.append((self.query, self.query.trace_add("write", lambda *_: self._refresh(self._selected_id()))))
        self.search_entry = ttk.Entry(search_row, textvariable=self.query)
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.search_entry.focus_set()
        filter_row = ttk.Frame(outer)
        filter_row.pack(side="top", fill="x", pady=(6, 0))
        ttk.Label(filter_row, text="Filter").pack(side="left")
        groups = sorted({choice.group for choice in self._choices_by_id.values() if choice.group})
        self.group_filter = tk.StringVar(value="All groups")
        self._trace_ids.append((self.group_filter, self.group_filter.trace_add("write", lambda *_: self._refresh(self._selected_id()))))
        self.filter_box = ttk.Combobox(filter_row, textvariable=self.group_filter,
                                       state="readonly", values=("All groups", *groups))
        self.filter_box.pack(side="left", fill="x", expand=True, padx=(8, 0))

        buttons = ttk.Frame(outer)
        buttons.pack(side="bottom", fill="x", pady=(8, 0))
        self.toggle_button = ttk.Button(buttons, text="Add favorite", command=self.toggle_favorite)
        self.toggle_button.pack(side="left")
        ttk.Button(buttons, text="Cancel", command=self.cancel).pack(side="right")
        ttk.Button(buttons, text="Apply", command=self.confirm).pack(side="right", padx=(0, 6))
        self.feedback = ttk.Label(outer, text="")
        self.feedback.pack(side="bottom", fill="x", pady=(4, 0))
        self.detail = ttk.Label(outer, text="", justify="left", wraplength=620)
        self.detail.pack(side="bottom", fill="x")

        table = ttk.Frame(outer)
        table.pack(side="top", fill="both", expand=True, pady=(8, 6))
        self.tree = ttk.Treeview(table, columns=("favorite", "label", "group"),
                                 show="headings", selectmode="browse", height=10)
        self.tree.heading("favorite", text="★")
        self.tree.heading("label", text="Model / choice")
        self.tree.heading("group", text="Provider / group")
        self.tree.column("favorite", width=32, stretch=False, anchor="center")
        self.tree.column("label", width=390)
        self.tree.column("group", width=170)
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._update_detail())
        self.tree.bind("<Double-1>", lambda _: self.confirm())
        self.tree.bind("<Return>", lambda _: self.confirm())
        self.bind("<Escape>", lambda _: self.cancel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self._refresh()

    def _remove_traces(self):
        for variable, trace_id in self._trace_ids:
            try:
                variable.trace_remove("write", trace_id)
            except (tk.TclError, ValueError):
                pass
        self._trace_ids.clear()

    def destroy(self):
        if self._closing:
            return
        self._closing = True
        self._remove_traces()
        super().destroy()

    def _search_text(self, choice: Choice) -> str:
        return " ".join((choice.label, choice.group, choice.id)).casefold()

    def _visible_choices(self) -> list[Choice]:
        query = self.query.get().strip().casefold()
        selected_group = self.group_filter.get()
        choices = [choice for choice in self._choices_by_id.values()
                   if not self.favorites_only or choice.id in self._favorite_ids]
        if selected_group and selected_group != "All groups":
            choices = [choice for choice in choices if choice.group == selected_group]
        if query:
            choices = [choice for choice in choices if query in self._search_text(choice)]
        return sorted(choices, key=lambda choice: (
            0 if choice.id in self._favorite_ids else 1,
            choice.group.casefold(), choice.label.casefold(), choice.id))

    def _selected_id(self) -> str | None:
        selected = self.tree.selection()
        if not selected:
            return None
        choice = self._rows.get(selected[0])
        return choice.id if choice else None

    def _selected_choice(self) -> Choice | None:
        selected = self.tree.selection()
        return self._rows.get(selected[0]) if selected else None

    def _refresh(self, select_id: str | None = None):
        visible = self._visible_choices()
        self.tree.delete(*self.tree.get_children())
        self._rows = {}
        selected_iid = None
        for index, choice in enumerate(visible):
            iid = f"row-{index}"
            self._rows[iid] = choice
            self.tree.insert("", "end", iid=iid, values=(
                "★" if choice.id in self._favorite_ids else "", choice.label, choice.group))
            if select_id is not None and choice.id == select_id:
                selected_iid = iid
        children = self.tree.get_children()
        if children:
            target = selected_iid or children[0]
            self.tree.selection_set(target)
            self.tree.focus(target)
            if selected_iid is not None:
                self.tree.see(selected_iid)
        self._update_detail()

    def _update_detail(self):
        choice = self._selected_choice()
        if choice is None:
            self.detail.configure(text="No choices match." if self.query.get().strip() else "No choices available.")
            self.toggle_button.state(["disabled"])
            return
        self.toggle_button.state(["!disabled"])
        self.toggle_button.configure(
            text="Remove favorite" if choice.id in self._favorite_ids else "Add favorite")
        lines = [f"Selected: {choice.label}"]
        if choice.group:
            lines.append(f"Provider / group: {choice.group}")
        if choice.detail:
            lines.append(choice.detail)
        self.detail.configure(text="\n".join(lines))

    def toggle_favorite(self):
        choice = self._selected_choice()
        if choice is None:
            return
        if choice.id in self._favorite_ids:
            self._favorite_ids.remove(choice.id)
        else:
            self._favorite_ids.add(choice.id)
        entries = sorted((self._choices_by_id[cid] for cid in self._favorite_ids),
                         key=lambda item: (item.group.casefold(), item.label.casefold(), item.id))
        try:
            self._save_favorites(entries)
            self.feedback.configure(text="Favorites saved in MenuMenu preferences.")
        except (OSError, ValueError):
            self.feedback.configure(text="Favorites could not be saved.")
        self._refresh(choice.id)

    def confirm(self):
        choice = self._selected_choice()
        if choice is None:
            messagebox.showinfo("Select a target", "Select a choice first.", parent=self)
            return
        self.result = choice
        self.destroy()

    def cancel(self):
        self.result = None
        self.destroy()


def choose_directory(parent, initial: str = "", title: str = "Choose directory") -> str | None:
    """Reusable adapter-neutral directory browser helper."""
    options = {"parent": parent, "title": title, "mustexist": True}
    if initial:
        try:
            candidate = Path(initial).expanduser()
            if candidate.is_dir():
                options["initialdir"] = str(candidate)
        except OSError:
            pass
    selected = filedialog.askdirectory(**options)
    return selected or None


class FormDialog(tk.Toplevel):
    """Reusable compact adapter-neutral form with directory and select fields.

    When ``spec.saved_label`` is set, MenuMenu preferences can store, load,
    edit and remove named definitions. Removing a saved definition only edits
    MenuMenu preferences; it never touches project files or directories.
    """

    def __init__(self, parent, action_label: str, spec: FormSpec,
                 saved_entries, save_callback):
        super().__init__(parent)
        self.spec = spec
        self.saved_entries = [{"id": entry.get("id", ""), "label": entry.get("label", ""),
                               "values": dict(entry.get("values", {}))}
                              for entry in saved_entries]
        self.save_callback = save_callback
        self.result = None
        self.vars = {}
        self.select_controls = {}
        self.entries = {}
        self._saved_labels = []
        self.title(spec.title or action_label)
        self.resizable(False, False)
        try:
            self.transient(parent)
        except tk.TclError:
            pass
        self.bind("<Escape>", lambda _event: self.cancel())
        body = ttk.Frame(self, padding=(14, 12))
        body.pack(fill="both", expand=True)
        row = 0
        heading = ttk.Label(body, text=spec.title or action_label,
                            font=("TkDefaultFont", 12, "bold"))
        heading.grid(row=row, column=0, columnspan=3, sticky="w")
        row += 1
        if spec.description:
            ttk.Label(body, text=spec.description, wraplength=520, justify="left").grid(
                row=row, column=0, columnspan=3, sticky="w", pady=(2, 8))
            row += 1
        noun = spec.saved_label.strip()
        self.saved_combo = None
        if noun:
            saved_frame = ttk.Frame(body)
            saved_frame.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(0, 8))
            saved_frame.columnconfigure(1, weight=1)
            ttk.Label(saved_frame, text=f"Saved {noun}").grid(row=0, column=0, sticky="w")
            self.saved_var = tk.StringVar()
            self.saved_combo = ttk.Combobox(saved_frame, textvariable=self.saved_var,
                                            state="readonly", width=34)
            self.saved_combo.grid(row=0, column=1, sticky="ew", padx=(8, 6))
            self.saved_combo.bind("<<ComboboxSelected>>", self._saved_selected)
            self.save_saved_button = ttk.Button(
                saved_frame, text=f"Save {noun}", command=self.save_definition)
            self.save_saved_button.grid(row=0, column=2, padx=(0, 6))
            self.delete_saved_button = ttk.Button(
                saved_frame, text=f"Delete {noun}", command=self.delete_definition)
            self.delete_saved_button.grid(row=0, column=3)
            self._refresh_saved_combo()
            row += 1
        for field in spec.fields:
            label_text = field.label + (" *" if field.required else "")
            ttk.Label(body, text=label_text).grid(row=row, column=0, sticky="w",
                                                  padx=(0, 10), pady=4)
            var = tk.StringVar(value=field.default if field.kind != "select" else "")
            self.vars[field.id] = var
            if field.kind == "directory":
                holder = ttk.Frame(body)
                holder.grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)
                holder.columnconfigure(0, weight=1)
                entry = ttk.Entry(holder, textvariable=var, width=45)
                entry.grid(row=0, column=0, sticky="ew")
                ttk.Button(holder, text="Browse...",
                           command=lambda f=field: self.browse_directory(f)).grid(
                    row=0, column=1, padx=(6, 0))
                self.entries[field.id] = entry
            elif field.kind == "select":
                display_to_value = {}
                value_to_display = {}
                displays = []
                if not field.required:
                    displays.append(field.empty_label)
                    display_to_value[field.empty_label] = ""
                    value_to_display[""] = field.empty_label
                for option in field.options:
                    display = option.label or option.id
                    if display in display_to_value:
                        continue
                    displays.append(display)
                    display_to_value[display] = option.id
                    value_to_display[option.id] = display
                combo = ttk.Combobox(body, textvariable=var, values=displays,
                                     state="readonly", width=45)
                combo.grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)
                self.select_controls[field.id] = (combo, displays, display_to_value,
                                                  value_to_display)
                initial = field.default
                if not initial and field.required and field.options:
                    initial = field.options[0].id
                if not field.required:
                    var.set(field.empty_label)
                if initial:
                    self._set_field_value(field, initial)
                elif field.required and displays:
                    var.set(displays[0])
                self.entries[field.id] = combo
            else:
                entry = ttk.Entry(body, textvariable=var, width=49)
                entry.grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)
                self.entries[field.id] = entry
            row += 1
            if field.help:
                ttk.Label(body, text=field.help, wraplength=520, justify="left").grid(
                    row=row, column=1, columnspan=2, sticky="w", pady=(0, 4))
                row += 1
            if field.kind != "select":
                value = field.default
                if value:
                    self._set_field_value(field, value)
        buttons = ttk.Frame(body)
        buttons.grid(row=row, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text=spec.submit_label or "Submit",
                   command=self.submit).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Cancel", command=self.cancel).pack(side="left")
        first = next((self.entries[field.id] for field in spec.fields
                      if field.id in self.entries), None)
        if first is not None:
            first.focus_set()
        self.protocol("WM_DELETE_WINDOW", self.cancel)

    def _field(self, field_id: str):
        return next((field for field in self.spec.fields if field.id == field_id), None)

    def _set_field_value(self, field: FormField, value: str) -> None:
        if field.kind == "select":
            control = self.select_controls.get(field.id)
            if control is None:
                return
            combo, displays, display_to_value, value_to_display = control
            if value not in value_to_display:
                display = f"{value} (saved)" if value else field.empty_label
                if display not in display_to_value:
                    displays.append(display)
                    combo.configure(values=displays)
                display_to_value[display] = value
                value_to_display[value] = display
            self.vars[field.id].set(value_to_display[value])
        else:
            self.vars[field.id].set(value)

    def _refresh_saved_combo(self, selected_id: str | None = None) -> None:
        if self.saved_combo is None:
            return
        noun = self.spec.saved_label.strip()
        displays = [f"New {noun}"]
        self._saved_labels = displays
        seen = {}
        for entry in self.saved_entries:
            label = entry["label"] or entry["id"]
            count = seen.get(label, 0) + 1
            seen[label] = count
            displays.append(label if count == 1 else f"{label} ({count})")
        self.saved_combo.configure(values=displays)
        index = 0
        if selected_id is not None:
            for i, entry in enumerate(self.saved_entries, start=1):
                if entry["id"] == selected_id:
                    index = i
                    break
        self.saved_combo.current(index)

    def _saved_selected(self, _event=None) -> None:
        if self.saved_combo is None:
            return
        index = self.saved_combo.current()
        if index <= 0:
            for field in self.spec.fields:
                if field.kind == "select":
                    self._set_field_value(field, "")
                else:
                    self._set_field_value(field, field.default)
            return
        entry = self.saved_entries[index - 1]
        for field in self.spec.fields:
            self._set_field_value(field, entry["values"].get(field.id, ""))

    def browse_directory(self, field: FormField) -> None:
        current = self.vars[field.id].get().strip()
        chosen = choose_directory(self, current, title=f"Choose {field.label.lower()}")
        if chosen:
            self.vars[field.id].set(chosen)

    def _collect(self, require_existing_directory: bool) -> dict[str, str] | None:
        values = {}
        for field in self.spec.fields:
            raw = self.vars[field.id].get()
            if field.kind == "select":
                control = self.select_controls.get(field.id)
                if control is not None and raw in control[2]:
                    value = control[2][raw]
                else:
                    value = "" if raw == field.empty_label else raw
            else:
                value = raw.strip()
            if len(value) > max(1, int(field.max_length)):
                messagebox.showwarning(
                    "Form value too long",
                    f"{field.label} must be at most {field.max_length} characters.",
                    parent=self)
                return None
            if field.required and not value:
                messagebox.showwarning("Incomplete form",
                                       f"{field.label} is required.", parent=self)
                return None
            if (field.kind == "directory" and value and require_existing_directory):
                try:
                    exists = Path(value).expanduser().is_dir()
                except OSError:
                    exists = False
                if not exists:
                    messagebox.showwarning(
                        "Directory unavailable",
                        f"{field.label} must be an existing directory.", parent=self)
                    return None
            values[field.id] = value
        return values

    def save_definition(self) -> None:
        if not self.spec.saved_label.strip():
            return
        values = self._collect(require_existing_directory=True)
        if values is None:
            return
        label = next((values[field.id] for field in self.spec.fields
                      if values.get(field.id)), "")
        if not label:
            label = f"Saved {self.spec.saved_label.strip()}"
        index = self.saved_combo.current() if self.saved_combo is not None else 0
        staged = [{"id": entry["id"], "label": entry["label"],
                   "values": dict(entry["values"])} for entry in self.saved_entries]
        if index > 0:
            entry_id = staged[index - 1]["id"]
            staged[index - 1] = {"id": entry_id, "label": label[:200],
                                 "values": dict(values)}
        else:
            entry_id = uuid.uuid4().hex[:12]
            staged.append({"id": entry_id, "label": label[:200],
                           "values": dict(values)})
        try:
            self.save_callback(staged)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Save failed", str(exc), parent=self)
            return
        self.saved_entries = staged
        self._refresh_saved_combo(entry_id)

    def delete_definition(self) -> None:
        if self.saved_combo is None:
            return
        index = self.saved_combo.current()
        if index <= 0:
            messagebox.showinfo("No saved selection",
                                f"Select a saved {self.spec.saved_label.strip()} to delete.",
                                parent=self)
            return
        entry = self.saved_entries[index - 1]
        noun = self.spec.saved_label.strip()
        if not messagebox.askyesno(
                f"Delete saved {noun}",
                f"Delete the saved {noun} definition '{entry['label']}'?\n\n"
                "Only the MenuMenu definition is removed. Files and directories are not deleted.",
                parent=self):
            return
        staged = [{"id": item["id"], "label": item["label"],
                   "values": dict(item["values"])}
                  for position, item in enumerate(self.saved_entries, start=1)
                  if position != index]
        try:
            self.save_callback(staged)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Delete failed", str(exc), parent=self)
            return
        self.saved_entries = staged
        self._refresh_saved_combo()

    def submit(self) -> None:
        values = self._collect(require_existing_directory=True)
        if values is None:
            return
        self.result = values
        self.destroy()

    def cancel(self) -> None:
        self.result = None
        self.destroy()


def show_form_dialog(parent, action_label: str, spec: FormSpec, saved_entries,
                     save_callback) -> dict[str, str] | None:
    dialog = FormDialog(parent, action_label, spec, saved_entries, save_callback)
    try:
        dialog.update_idletasks()
        dialog.grab_set()
    except tk.TclError:
        pass
    dialog.wait_window()
    return dialog.result


def show_choice_dialog(parent, action_label: str, choices, favorites, save_favorites,
                       *, favorites_only: bool = False) -> Choice | None:
    dialog = ChoiceActionDialog(parent, action_label, choices, favorites, save_favorites,
                                favorites_only=favorites_only)
    try:
        dialog.update_idletasks()
        dialog.grab_set()
    except tk.TclError:
        pass
    dialog.wait_window()
    return dialog.result


class ChoiceDialog(simpledialog.Dialog):
    def __init__(self, parent, options, title="Move to group"):
        self.options = options
        self.result = None
        super().__init__(parent, title)

    def body(self, master):
        self.choices = ttk.Combobox(master, state="readonly",
                                    values=[f"{label} ({key[:8]})" for key, label in self.options], width=34)
        self.choices.pack(padx=10, pady=10)
        self.choices.current(0)
        return self.choices

    def apply(self):
        self.result = self.options[self.choices.current()][0]


class ControlDialog(simpledialog.Dialog):
    def __init__(self, parent, catalog: Catalog, control: Control | None = None):
        self.catalog, self.control = catalog, control
        super().__init__(parent, "Configure control")

    def body(self, master):
        self.label = tk.StringVar(value=self.control.label if self.control else "")
        self.kind = tk.StringVar(value=self.control.kind if self.control else "action")
        ttk.Label(master, text="Display label").grid(row=0, column=0, sticky="w", pady=4)
        entry = ttk.Entry(master, textvariable=self.label, width=37)
        entry.grid(row=0, column=1, pady=4)
        ttk.Label(master, text="Type").grid(row=1, column=0, sticky="w")
        kind = ttk.Combobox(master, textvariable=self.kind, state="readonly", values=("action", "indicator"))
        kind.grid(row=1, column=1, sticky="ew", pady=4)
        kind.bind("<<ComboboxSelected>>", self.update_bindings)
        ttk.Label(master, text="Application binding").grid(row=2, column=0, sticky="w")
        self.binding_choice = ttk.Combobox(master, state="readonly", width=37)
        self.binding_choice.grid(row=2, column=1, pady=4)
        self.update_bindings(initial=True)
        return entry

    def update_bindings(self, _event=None, initial=False):
        items = self.catalog.actions if self.kind.get() == "action" else self.catalog.state_fields
        self.bindings = [(a.id, a.label) for a in items]
        if initial and self.control and self.control.binding not in {i[0] for i in self.bindings}:
            self.bindings.append((self.control.binding, "Unavailable binding"))
        self.binding_choice.configure(values=[f"{label} ({key})" for key, label in self.bindings])
        if self.bindings:
            index = next((i for i, item in enumerate(self.bindings) if initial and self.control and item[0] == self.control.binding), 0)
            self.binding_choice.current(index)
        else:
            self.binding_choice.set("")

    def validate(self):
        if not self.label.get().strip() or self.binding_choice.current() < 0:
            messagebox.showwarning("Incomplete control", "Enter a label and select a binding.", parent=self)
            return False
        return True

    def apply(self):
        self.result = (self.label.get(), self.kind.get(), self.bindings[self.binding_choice.current()][0])


def launch(panel_path: Path | None = None, applications: tuple[Application, ...] = ()):
    root = tk.Tk()
    window = PanelWindow(root, panel_path or default_path(), applications=applications)
    if panel_path is not None:
        window.open_personal_panel()
    root.mainloop()
