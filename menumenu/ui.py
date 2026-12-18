"""Small native Linux proof of concept. The runtime has no UI dependency."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from menumenu.adapter import Application, Catalog
from menumenu.model import Control, DocumentError, Group, Panel
from menumenu.runtime import Runtime
from menumenu.simulator import Simulator, demo_panel
from menumenu.storage import (default_path, load_panel, save_panel, save_new_panel,
                              load_tab_mode, save_tab_mode, load_skin_id, save_skin_id)
from menumenu.workspace import Workspace
from menumenu.theme import ThemePlayer
from menumenu import skins


def render_controls(grid, panel: Panel, invoke=None) -> dict[str, ttk.Widget]:
    """Render the same control layout in the panel and in its inert preview."""
    for widget in grid.winfo_children():
        widget.destroy()
    widgets = {}
    for col in range(panel.columns):
        grid.columnconfigure(col, weight=1, uniform="panel")
    for col in range(panel.columns, 8):
        grid.columnconfigure(col, weight=0, uniform="")
    for index, group in enumerate(panel.groups):
        frame = ttk.LabelFrame(grid, text=group.label, padding=10, style="Section.TLabelframe")
        frame.grid(row=index // panel.columns, column=index % panel.columns,
                   padx=5, pady=5, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        for row, control in enumerate(group.controls):
            if control.kind == "action":
                widget = ttk.Button(frame, text=control.label,
                                    command=(lambda cid=control.id: invoke(cid)) if invoke else None,
                                    takefocus=invoke is not None)
                widget.grid(row=row, column=0, sticky="ew", pady=4)
            else:
                holder = ttk.Frame(frame, padding=(8, 8), width=208, height=70)
                holder.pack_propagate(False)
                holder.grid(row=row, column=0, sticky="ew", pady=4)
                ttk.Label(holder, text=control.label).pack(anchor="w")
                widget = ttk.Label(holder, text="Sample value" if invoke is None else "Unavailable", font=("TkDefaultFont", 14, "bold"),
                                   width=20)
                widget.pack(anchor="w")
            widgets[control.id] = widget
    return widgets


class PanelWindow:
    def __init__(self, root: tk.Tk, panel_path: Path, settings_path: Path | None = None,
                 applications: tuple[Application, ...] = ()):
        self.root = root
        self.path = panel_path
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
        self.catalog_nodes = {}
        self.catalog_status = {}
        self.catalog_canvases = {}
        self._poll = None
        self.root.bind("<Destroy>", self._stop_poll_on_exit, add="+")
        self.panel = demo_panel()
        self.widgets: dict[str, ttk.Widget] = {}
        self.root.title("MenuMenu")
        self.root.geometry("790x540")
        self.root.minsize(360, 260)
        self.status = tk.StringVar(value="Ready")
        self._layout()
        self._menu()
        self._apply_skin_visuals()
        if self.path.exists():
            try:
                self.panel = load_panel(self.path)
            except (OSError, DocumentError) as exc:
                messagebox.showerror("Panel could not be opened", f"{exc}\n\nThe sample panel will be shown. Your file has not been changed.", parent=root)
                self.path = default_path().with_name("recovered-panel.json")
        self.workspace.show_home()
        if applications:
            self._poll = self.root.after(1000, self._poll_catalogs)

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
        sim_menu = add_menu("Simulator")
        sim_menu.add_command(label="Connect / disconnect", command=self.toggle_connection)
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
        self.workspace = Workspace(self.root, self.tab_mode.get(), self._tab_closed)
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
        ttk.Button(home, text="My panel", command=self.open_personal_panel).pack(anchor="w", padx=16)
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
        if hasattr(self, "canvas"):
            self.canvas.configure(background=self.palette.bg)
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
        if hasattr(self, "theme_button") and self.theme_button.winfo_exists():
            self.theme_button.configure(background=self.palette.bg, activebackground=self.palette.bg)

    def change_skin(self):
        self._apply_skin_visuals()
        try:
            save_skin_id(self.settings_path, self.skin_id.get())
        except OSError:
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
        header = tk.Frame(page, background=self.palette.surface_alt, padx=24, pady=18)
        header.pack(fill="x")
        brand = tk.Frame(header, background=self.palette.surface_alt)
        brand.pack(anchor="w")
        tk.Label(brand, text="Menu", fg=self.palette.accent, bg=self.palette.surface_alt,
                 font=("TkDefaultFont", 26, "bold")).pack(side="left")
        tk.Label(brand, text="Menu", fg=self.palette.fg, bg=self.palette.surface_alt,
                 font=("TkDefaultFont", 26, "bold")).pack(side="left")
        tk.Label(header, text="Your applications. Your interface.", fg=self.palette.muted,
                 bg=self.palette.surface_alt, font=("TkDefaultFont", 11)).pack(anchor="w")
        self.theme_button = tk.Button(page, text="●", foreground="#d32f2f",
                                      activeforeground="#d32f2f",
                                      font=("TkDefaultFont", 24), relief="flat", borderwidth=0,
                                      background=self.palette.bg, command=self.play_theme)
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

    def _stop_poll_on_exit(self, event):
        if event.widget is self.root and self._poll is not None:
            self.root.after_cancel(self._poll)
            self._poll = None

    def _poll_catalogs(self):
        self._poll = None
        self.refresh()
        self._poll = self.root.after(1000, self._poll_catalogs)

    def _tab_closed(self, key):
        self.catalog_views.pop(key, None)
        self.catalog_status.pop(key, None)
        if key == "about":
            self.theme.stop()
        if key == "panel":
            self.widgets.clear()

    def open_personal_panel(self):
        if "panel" in self.workspace.tabs:
            self.workspace.select("panel")
            return
        panel_page = self.workspace.add("panel", "My panel")
        toolbar = ttk.Frame(panel_page, padding=(12, 8))
        toolbar.pack(fill="x")
        self.title = ttk.Label(toolbar, font=("TkDefaultFont", 13, "bold"))
        self.title.pack(side="left")
        ttk.Button(toolbar, text="Edit layout", command=self.edit).pack(side="right")
        self.connection = ttk.Button(toolbar, text="Disconnect", command=self.toggle_connection)
        self.connection.pack(side="right", padx=(0, 6))
        body = ttk.Frame(panel_page)
        body.pack(fill="both", expand=True, padx=8)
        self.canvas = tk.Canvas(body, highlightthickness=0, borderwidth=0, background=self.palette.bg)
        vs = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        hs = ttk.Scrollbar(body, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        self.grid = ttk.Frame(self.canvas, padding=8)
        self.grid_window = self.canvas.create_window((0, 0), window=self.grid, anchor="nw")
        self.grid.bind("<Configure>", self._resize_canvas)
        self.canvas.bind("<Configure>", self._resize_canvas)
        self.render()

    def change_tab_mode(self):
        self.workspace.set_mode(self.tab_mode.get())
        try:
            save_tab_mode(self.settings_path, self.tab_mode.get())
        except OSError as exc:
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
        body = ttk.Frame(page, padding=(12, 8))
        body.pack(fill="both", expand=True)
        tree = ttk.Treeview(body, show="tree", selectmode="browse")
        scroll = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        catalog = app.adapter.catalog()
        nodes = {}
        self.catalog_nodes[adapter_id] = nodes
        # Namespace category paths independently of action IDs. A group view
        # contains all descendant actions, in catalog order.
        from urllib.parse import quote
        for group_key, label, kind, entries in (
            ("actions", "Actions", "action", catalog.actions),
            ("indicators", "Indicators", "indicator", catalog.state_fields),
        ):
            for entry in entries:
                control = Control(f"{kind}:{entry.id}", entry.label, kind, entry.id)
                category = getattr(entry, "category", ())
                path = category or (label,)
                parent = ""
                for depth, part in enumerate(path):
                    group_id = (group_key if not category else
                                "group:" + "/".join(quote(item, safe="") for item in path[:depth + 1]))
                    if group_id not in nodes:
                        tree.insert(parent, "end", iid=group_id, text=part, open=False)
                        nodes[group_id] = (part, ())
                    group_label, controls = nodes[group_id]
                    nodes[group_id] = (group_label, controls + (control,))
                    parent = group_id
                tree.insert(parent, "end", iid=control.id, text=control.label)
                nodes[control.id] = (control.label, (control,))

        def click(event):
            item = tree.identify_row(event.y)
            element = tree.identify_element(event.x, event.y)
            if item and "text" in element:
                self.open_catalog_node(item, adapter_id)

        tree.bind("<ButtonRelease-1>", click)
        tree.bind("<Return>", lambda _: self.open_catalog_node(tree.selection()[0], adapter_id)
                  if tree.selection() else None)
        self.refresh()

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
        actions = {action.id: action for action in app.adapter.catalog().actions}
        # The catalog can declare supporting actions for a leaf page. They are
        # ordinary separately invoked controls, never implicit action chains.
        notes = list(dict.fromkeys(actions[control.binding].note for control in controls
                                   if control.kind == "action" and control.binding in actions
                                   and actions[control.binding].note))
        if node_id.startswith("action:") and len(controls) == 1:
            primary = actions.get(controls[0].binding)
            if primary:
                included = {primary.id}
                for related_id in primary.related_actions:
                    if related_id in actions and related_id not in included:
                        related = actions[related_id]
                        controls += (Control(f"action:{related.id}", related.label, "action", related.id),)
                        included.add(related_id)
        # Split large categories into child views in a future milestone; the
        # prototype's catalogs fit the current panel schema.
        panel = Panel(label, adapter_id, 1, (Group("catalog-group", label, controls),)).validated()
        page = self.workspace.add(key, label)
        ttk.Label(page, text=f"{app.name} / {label}", padding=12,
                  font=("TkDefaultFont", 13, "bold")).pack(anchor="w")
        status = ttk.Label(page, padding=(12, 0))
        status.pack(anchor="w")
        self.catalog_status[key] = (adapter_id, status)
        if notes:
            note = ttk.Label(page, text="\n\n".join(notes), padding=(12, 8),
                             justify="left", wraplength=650)
            note.pack(side="bottom", fill="x", anchor="w")
            page.bind("<Configure>", lambda event: note.configure(
                wraplength=max(100, event.width - 24)), add="+")
        body = ttk.Frame(page, padding=8)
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

        def invoke(control_id):
            self.status.set(runtime.invoke(panel, control_id).message)
            self.refresh()
        widgets = render_controls(area, panel, invoke)
        self.catalog_views[key] = (panel, widgets)
        self.refresh()

    def _resize_canvas(self, _event=None):
        width = max(self.canvas.winfo_width(), self.grid.winfo_reqwidth())
        self.canvas.itemconfigure(self.grid_window, width=width)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def render(self):
        """Rebuild only when the user explicitly edits or opens a panel."""
        if "panel" not in self.workspace.tabs:
            return
        self.title.configure(text=f"{self.panel.title} ({self.panel.adapter_id})")
        self.widgets = render_controls(self.grid, self.panel, self.invoke)
        self.refresh()
        self._resize_canvas()

    def _personal_runtime(self) -> Runtime:
        return self.runtimes.get(self.panel.adapter_id, self.runtime)

    def _personal_catalog(self) -> Catalog:
        application = self.applications.get(self.panel.adapter_id)
        return application.adapter.catalog() if application else Catalog(self.panel.adapter_id, (), ())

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
            except (OSError, DocumentError) as exc:
                messagebox.showerror("Save failed", f"{exc}\n\nYour draft remains open.", parent=self.root)
                return False
            self.panel, self.path = panel, candidate
            if "panel" in self.workspace.tabs:
                self.render()
            self.open_personal_panel()
            self.status.set(f"Personal panel saved to {self.path.name}")
            return True

        self.designer = Designer(self.root, draft, application.adapter.catalog(), apply)
        return self.designer

    def refresh(self):
        """Change properties of existing widgets, never their position or identity."""
        if "panel" in self.workspace.tabs:
            runtime = self._personal_runtime()
            states = runtime.display(self.panel)
            for group in self.panel.groups:
                for control in group.controls:
                    widget = self.widgets[control.id]
                    state = states[control.id]
                    if control.kind == "action":
                        widget.state(["!disabled"] if state.enabled else ["disabled"])
                    else:
                        widget.configure(text=state.value)
            snapshot = runtime.adapter.snapshot()
            self.connection.configure(text="Disconnect" if snapshot.connected else "Connect")
        for adapter_id, status in self.catalog_status.values():
            snapshot = self.applications[adapter_id].adapter.snapshot()
            status.configure(text=snapshot.connection_label or ("Connected" if snapshot.connected else "Disconnected"))
        for key, (panel, widgets) in list(self.catalog_views.items()):
            if key not in self.workspace.tabs:
                del self.catalog_views[key]
                continue
            states = self.runtimes[panel.adapter_id].display(panel)
            for group in panel.groups:
                for control in group.controls:
                    widget = widgets[control.id]
                    state = states[control.id]
                    if control.kind == "action":
                        widget.state(["!disabled"] if state.enabled else ["disabled"])
                    else:
                        widget.configure(text=state.value)

    def invoke(self, control_id: str):
        result = self._personal_runtime().invoke(self.panel, control_id)
        self.status.set(result.message)
        self.refresh()

    def toggle_connection(self):
        if self.panel.adapter_id != "simulator":
            self.status.set("Connection is managed by the selected application adapter.")
            return
        self.adapter.connected = not self.adapter.connected
        self.status.set("Simulator connected" if self.adapter.connected else "Simulator disconnected")
        self.refresh()

    def open_panel(self):
        path = filedialog.askopenfilename(parent=self.root, title="Open panel", filetypes=[("Panel JSON", "*.json")])
        if not path:
            return
        try:
            panel = load_panel(Path(path))
        except (OSError, DocumentError) as exc:
            messagebox.showerror("Open failed", str(exc), parent=self.root)
            return
        self.panel, self.path = panel, Path(path)
        if "panel" in self.workspace.tabs:
            self.render()
        self.open_personal_panel()
        self.status.set(f"Opened {self.path.name}")

    def save_as(self):
        path = filedialog.asksaveasfilename(parent=self.root, title="Save panel as", defaultextension=".json",
                                          filetypes=[("Panel JSON", "*.json")])
        if path:
            try:
                save_panel(Path(path), self.panel)
            except (OSError, DocumentError) as exc:
                messagebox.showerror("Save failed", str(exc), parent=self.root)
            else:
                self.path = Path(path)
                self.status.set(f"Saved {self.path.name}")

    def edit(self):
        # The designer edits an immutable draft. Cancel leaves the runtime intact.
        def apply(draft: Panel):
            try:
                save_panel(self.path, draft)
            except (OSError, DocumentError) as exc:
                messagebox.showerror("Save failed", str(exc), parent=self.root)
                return False
            self.panel = draft
            if "panel" in self.workspace.tabs:
                self.render()
            self.open_personal_panel()
            self.status.set(f"Layout saved to {self.path.name}")
            return True

        catalog = self._personal_catalog()
        self.designer = Designer(self.root, self.panel, catalog, apply)
        return self.designer


class Designer(tk.Toplevel):
    """A keyboard-accessible tree editor for groups and controls."""

    def __init__(self, root, panel: Panel, catalog: Catalog, apply):
        super().__init__(root)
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
        self.panel_title.trace_add("write", self.refresh_preview)
        self.columns.trace_add("write", self.refresh_preview)
        footer = ttk.Frame(self, padding=10)
        footer.pack(fill="x")
        ttk.Label(footer, text="Changes are applied only when saved.").pack(side="left")
        ttk.Button(footer, text="Cancel", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(footer, text="Save layout", command=lambda: self.guard(self.save)).pack(side="right")
        self.tree.bind("<Double-1>", lambda _: self.guard(self.edit_item))
        self.rebuild()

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


class ChoiceDialog(simpledialog.Dialog):
    def __init__(self, parent, options, title="Move to group"):
        self.options = options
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
