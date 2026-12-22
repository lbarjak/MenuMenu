"""GUI smoke tests. Run under a real X11 desktop or xvfb-run."""

from pathlib import Path
import tempfile
import os
import unittest

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow, Designer
except ImportError:
    tk = None


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class UiTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            if os.environ.get("MENUMENU_REQUIRE_DISPLAY") == "1":
                self.fail(f"A display is required: {exc}")
            self.skipTest(f"No graphical display: {exc}")
        self.addCleanup(self.root.destroy)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.window = PanelWindow(self.root, Path(self.temp.name) / "panel.json",
                                  Path(self.temp.name) / "preferences.json")
        self.root.update_idletasks()
        self.assertTrue(self.window.wait_for_status())

    def wait_status(self, window=None):
        target = window or self.window
        self.assertTrue(target.wait_for_commands())
        self.assertTrue(target.wait_for_status())

    def refresh_status(self, window=None):
        target = window or self.window
        target.request_status_refresh()
        self.wait_status(target)

    def test_widgets_stay_in_place_during_state_changes(self):
        self.window.open_personal_panel()
        widgets = dict(self.window.widgets)
        positions = {key: widget.grid_info() for key, widget in widgets.items() if widget.winfo_manager() == "grid"}
        self.assertFalse(widgets["start-button"].instate(["disabled"]))
        widgets["start-button"].invoke()
        self.root.update_idletasks()
        self.wait_status()
        self.assertTrue(widgets["start-button"].instate(["disabled"]))
        self.assertFalse(widgets["complete-button"].instate(["disabled"]))
        self.assertEqual(widgets["phase-field"].cget("text"), "Running")
        self.assertEqual(self.window.widgets, widgets)
        self.assertEqual(positions, {key: widget.grid_info() for key, widget in widgets.items() if widget.winfo_manager() == "grid"})
        self.window.toggle_connection()
        self.wait_status()
        self.assertTrue(widgets["complete-button"].instate(["disabled"]))
        self.assertEqual(widgets["phase-field"].cget("text"), "Unavailable")

    def test_designer_draft_saves_only_on_apply(self):
        received = []
        editor = Designer(self.root, self.window.panel, self.window.adapter.catalog(),
                          lambda draft: received.append(draft) or True)
        editor.panel_title.set("My custom panel")
        editor.tree.selection_set("status")
        editor.move(-1)
        self.assertEqual(received, [])
        self.assertEqual(self.window.panel.groups[0].id, "operation")
        editor.save()
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].title, "My custom panel")
        self.assertEqual(received[0].groups[0].id, "status")

    def test_preview_updates_title_and_grid_without_applying(self):
        received = []
        editor = Designer(self.root, self.window.panel, self.window.adapter.catalog(),
                          lambda draft: received.append(draft) or True)
        self.addCleanup(lambda: editor.destroy() if editor.winfo_exists() else None)
        editor.panel_title.set("Preview title")
        self.assertEqual(editor.preview_title.cget("text"), "Preview title")
        editor.columns.set("1")
        frames = editor.preview_grid.winfo_children()
        self.assertEqual([(int(f.grid_info()["row"]), int(f.grid_info()["column"])) for f in frames],
                         [(0, 0), (1, 0)])
        editor.tree.selection_set("status")
        editor.move(-1)
        self.assertEqual(editor.preview_grid.winfo_children()[0].cget("text"),
                         editor.panel.groups[0].label)
        self.assertEqual(received, [])
        self.assertEqual(self.window.panel.groups[0].id, "operation")

    def test_preview_is_inert_and_cancel_does_not_save(self):
        received = []
        editor = Designer(self.root, self.window.panel, self.window.adapter.catalog(),
                          lambda draft: received.append(draft) or True)
        before = self.window.adapter.snapshot()
        editor.preview_widgets["start-button"].invoke()
        self.assertEqual(self.window.adapter.snapshot(), before)
        self.assertEqual(editor.preview_widgets["phase-field"].cget("text"), "Sample value")
        editor.columns.set("")
        self.assertTrue(editor.preview_message.cget("text"))
        editor.columns.set("2")
        self.assertEqual(editor.preview_message.cget("text"), "")
        editor.destroy()
        self.assertEqual(received, [])
        self.assertFalse(self.window.path.exists())

    def test_preview_matches_runtime_control_layout(self):
        self.window.open_personal_panel()
        editor = Designer(self.root, self.window.panel, self.window.adapter.catalog(), lambda _: True)
        self.addCleanup(lambda: editor.destroy() if editor.winfo_exists() else None)
        for actual, preview in zip(self.window.grid.winfo_children(), editor.preview_grid.winfo_children()):
            self.assertEqual(actual.cget("text"), preview.cget("text"))
            for coord in ("row", "column"):
                self.assertEqual(actual.grid_info()[coord], preview.grid_info()[coord])
        self.assertEqual(set(editor.preview_widgets), set(self.window.widgets))

    def test_workspace_wrap_and_scroll_without_shrinking(self):
        workspace = self.window.workspace
        for index in range(10):
            workspace.add(f"test:{index}", f"Example page {index}")
        self.root.geometry("550x620")
        self.root.update()
        widths = [tab.container.winfo_reqwidth() for tab in workspace.tabs.values()]
        coords = [workspace.canvas.coords(tab.window) for tab in workspace.tabs.values()]
        self.assertGreater(len({y for x, y in coords}), 1)
        self.window.tab_mode.set("scroll")
        self.window.change_tab_mode()
        self.root.update()
        self.assertEqual(widths, [tab.container.winfo_reqwidth() for tab in workspace.tabs.values()])
        self.assertEqual(len({workspace.canvas.coords(tab.window)[1] for tab in workspace.tabs.values()}), 1)
        from menumenu.storage import load_tab_mode
        self.assertEqual(load_tab_mode(self.window.settings_path), "scroll")

    def test_catalog_navigation_does_not_invoke_actions(self):
        self.window.open_personal_panel()
        before = self.window.adapter.snapshot()
        self.window.open_catalog()
        self.window.open_catalog_node("actions")
        self.window.open_catalog_node("action:start")
        key = "catalog:simulator:action:start"
        page = self.window.workspace.tabs[key].page
        self.window.open_catalog_node("action:start")
        self.assertIs(self.window.workspace.tabs[key].page, page)
        self.assertEqual(self.window.adapter.snapshot(), before)
        self.window.catalog_views[key][1]["action:start"].invoke()
        self.assertEqual(self.window.adapter.phase, "Running")
        self.wait_status()
        self.assertEqual(self.window.widgets["phase-field"].cget("text"), "Running")
        self.window.workspace.close(key)
        self.assertNotIn(key, self.window.workspace.tabs)
        self.assertIn("panel", self.window.workspace.tabs)

    def test_main_tab_stays_visible_and_reopens_home(self):
        workspace = self.window.workspace
        self.assertEqual(list(workspace.tabs), [])
        self.assertIsNone(workspace.active)
        self.assertEqual(workspace.home.winfo_manager(), "pack")
        self.assertEqual(str(self.root.cget("menu")), "")
        self.assertEqual(workspace.home_tab.itemcget("label", "text"), "☰")
        self.window.open_catalog()
        self.root.update_idletasks()
        self.assertEqual(workspace.home.winfo_manager(), "")
        self.assertEqual(workspace.active, "catalog:simulator")
        self.assertEqual(workspace.tabs[workspace.active].page.winfo_manager(), "pack")
        self.click_tab(workspace.home_tab, "label")
        self.assertEqual(workspace.home.winfo_manager(), "pack")
        self.assertEqual(workspace.tabs["catalog:simulator"].page.winfo_manager(), "")
        self.assertIn("catalog:simulator", workspace.tabs)
        from tkinter import ttk
        self.assertEqual([w.cget("text") for w in self.window.home_menu.winfo_children()
                          if isinstance(w, tk.Menubutton)],
                         ["File", "Panel", "View", "Simulator", "Open tabs"])
        self.assertEqual(self.window.exit_button.cget("text"), "Exit")
        self.assertEqual(self.window.exit_button.pack_info()["side"], "bottom")
        panel_button = next(w for w in workspace.home.winfo_children()
                            if isinstance(w, ttk.Button) and w.cget("text") == "My panel")
        panel_button.invoke()
        self.assertEqual(workspace.active, "panel")
        self.assertIn("catalog:simulator", workspace.tabs)
        self.assertEqual(workspace.home.winfo_manager(), "")

    def test_all_tabs_close_immediately_and_last_restores_home(self):
        workspace = self.window.workspace
        self.window.open_personal_panel()
        self.window.open_catalog()
        self.window.open_catalog_node("action:start")
        for key in ("panel", "catalog:simulator", "catalog:simulator:action:start"):
            surface = workspace.tabs[key].container
            self.assertEqual(surface.itemcget("close", "text"), "×")
            self.click_tab(surface, "close")
            self.assertNotIn(key, workspace.tabs)
        self.root.update_idletasks()
        self.assertEqual(list(workspace.tabs), [])
        self.assertIsNone(workspace.active)
        self.assertEqual(workspace.home.winfo_manager(), "pack")
        self.assertEqual(self.window.catalog_views, {})
        self.assertEqual(self.window.widgets, {})
        self.assertFalse(self.window.path.exists())
        self.window.toggle_connection()
        self.wait_status()
        self.window.open_personal_panel()
        self.assertTrue(self.window.widgets["start-button"].instate(["disabled"]))


    def test_hamburger_is_square_permanent_tab(self):
        tab = self.window.workspace.home_tab
        self.assertEqual(tab.winfo_reqwidth(), tab.winfo_reqheight())
        self.assertEqual(tab.itemcget("label", "text"), "☰")
        self.assertEqual(tab.find_withtag("close"), ())
        self.assertEqual(len(tab.find_all()), 2)
        self.assertEqual(tab.bind("<Delete>"), "")

    def click_tab(self, surface, region):
        self.root.update()
        x = surface.close_start + 3 if region == "close" else 3
        y = surface.tab_height // 2
        surface.event_generate("<ButtonPress-1>", x=x, y=y)
        surface.event_generate("<ButtonRelease-1>", x=x, y=y)

    def test_tab_is_one_surface_and_hover_has_no_inner_divider(self):
        workspace = self.window.workspace
        self.window.open_personal_panel()
        self.window.open_catalog()
        self.root.update()
        tab = workspace.tabs["panel"].container
        self.assertEqual(tab.winfo_children(), [])
        self.assertEqual(len(tab.find_all()), 3)
        self.assertEqual(tab.type(tab.outline), "rectangle")
        self.assertEqual(tab.itemcget("label", "text"), "My panel")
        self.assertEqual(tab.itemcget("close", "text"), "×")
        tab.event_generate("<Enter>", x=3, y=8)
        before = tab.itemcget(tab.outline, "fill")
        tab.event_generate("<Motion>", x=tab.close_start + 3, y=8)
        self.assertEqual(tab.itemcget(tab.outline, "fill"), before)
        self.click_tab(tab, "label")
        self.assertEqual(workspace.active, "panel")
        from menumenu.skins import get_skin
        self.assertEqual(tab.itemcget(tab.outline, "fill"), get_skin("dark").accent)
        self.click_tab(tab, "close")
        self.assertNotIn("panel", workspace.tabs)
        self.assertEqual(workspace.active, "catalog:simulator")

    def test_main_menu_switches_in_one_click(self):
        self.root.update()
        file_button, panel_button, view_button, *_ = self.window.home_menu.winfo_children()
        file_menu = file_button.nametowidget(file_button.cget("menu"))
        panel_menu = panel_button.nametowidget(panel_button.cget("menu"))
        view_menu = view_button.nametowidget(view_button.cget("menu"))

        def point(button):
            return (button.winfo_rootx() + button.winfo_width() // 2,
                    button.winfo_rooty() + button.winfo_height() // 2)

        def event(widget, sequence, where):
            x, y = point(where)
            widget.event_generate(sequence, x=x-widget.winfo_rootx(), y=y-widget.winfo_rooty(),
                                  rootx=x, rooty=y)

        event(file_button, "<Enter>", file_button)
        event(file_button, "<ButtonPress-1>", file_button)
        event(file_button, "<ButtonRelease-1>", file_button)
        self.root.update()
        try:
            self.assertTrue(file_menu.winfo_ismapped())
            current = file_button
            for target, old_menu, new_menu in (
                (panel_button, file_menu, panel_menu),
                (view_button, panel_menu, view_menu),
            ):
                # While the old menubutton holds the menu grab, pointer events
                # arrive there even when the pointer is over the next button.
                event(current, "<Leave>", target)
                event(current, "<Motion>", target)
                event(current, "<ButtonPress-1>", target)
                event(target, "<ButtonRelease-1>", target)
                self.root.update()
                self.assertFalse(old_menu.winfo_ismapped())
                self.assertTrue(new_menu.winfo_ismapped())
                current = target
        finally:
            self.root.tk.call("tk::MenuUnpost", "")

    def test_about_tab_and_red_dot(self):
        from unittest.mock import PropertyMock, patch
        workspace = self.window.workspace
        self.window.about_button.invoke()
        self.assertEqual(workspace.active, "about")
        page = workspace.tabs["about"].page
        # Original brand artwork replaces the old text-based logo.
        self.assertEqual(self.window.about_logo_image.width(), 280)
        self.assertEqual(self.window.about_logo_image.height(), 104)
        self.assertTrue(self.window.about_logo_label.cget("image"))
        self.assertFalse(any(isinstance(child, tk.Label) and child.cget("text") == "Menu"
                             for child in page.winfo_children()))
        # Antialiased red circle, no Unicode dot and no permanent rectangular border.
        self.assertEqual(self.window.theme_dot_image.width(), 24)
        self.assertEqual(self.window.theme_dot_image.height(), 24)
        button = self.window.theme_button
        self.assertEqual(button.cget("text"), "")
        self.assertTrue(button.cget("image"))
        self.assertEqual(int(button.cget("borderwidth")), 0)
        self.assertEqual(str(button.cget("relief")), "flat")
        self.assertGreaterEqual(int(button.cget("highlightthickness")), 2)
        self.assertEqual(button.cget("background"), self.window.palette.bg)
        self.assertEqual(button.cget("highlightbackground"), self.window.palette.bg)
        self.assertEqual(button.cget("highlightcolor"), self.window.palette.accent)
        self.assertTrue(button.cget("takefocus"))
        source = Path(self.temp.name) / "source.mp3"
        source.write_bytes(b"test fixture")
        with patch("menumenu.ui.filedialog.askopenfilename", return_value=str(source)) as choose, \
             patch.object(self.window.theme, "play") as play:
            self.window.theme_button.invoke()
            choose.assert_called_once()
            play.assert_called_once()
            self.window.theme_button.invoke()
            choose.assert_called_once()
            self.assertEqual(play.call_count, 2)
        self.assertEqual(self.window.theme.path.read_bytes(), source.read_bytes())
        # Existing play/stop toggle functionality is preserved.
        with patch.object(type(self.window.theme), "playing",
                          new_callable=PropertyMock, return_value=True), \
             patch.object(self.window.theme, "stop") as stop:
            self.window.theme_button.invoke()
            stop.assert_called_once()
            self.assertIn("stopped", self.window.status.get().lower())
        # Both skins and responsive resizing keep the About artwork coherent.
        for width, height in ((730, 650), (1000, 800)):
            self.root.geometry(f"{width}x{height}")
            self.root.update_idletasks(); self.root.update()
            for skin in ("dark", "light"):
                self.window.skin_id.set(skin)
                self.window.change_skin()
                self.root.update()
                palette = self.window.palette
                self.assertEqual(self.window.about_logo_label.cget("background"),
                                 palette.bg)
                self.assertEqual(self.window.theme_button.cget("background"), palette.bg)
                self.assertEqual(self.window.theme_button.cget("highlightbackground"),
                                 palette.bg)
                self.assertEqual(self.window.theme_button.cget("highlightcolor"),
                                 palette.accent)
                self.assertTrue(self.window.theme_button.cget("image"))
        workspace.show_home()
        self.window.about_button.invoke()
        self.assertIs(workspace.tabs["about"].page, page)
        workspace.close("about")
        self.assertNotIn("about", workspace.tabs)

    def test_about_reuses_images_and_releases_closed_widget_references(self):
        self.window.open_about()
        logo_image = self.window.about_logo_image
        dot_image = self.window.theme_dot_image
        self.window.workspace.close("about")
        self.assertNotIn("about", self.window.workspace.tabs)
        self.assertIsNone(self.window.about_logo_label)
        self.assertIsNone(self.window.theme_button)
        self.assertIs(self.window.about_logo_image, logo_image)
        self.assertIs(self.window.theme_dot_image, dot_image)
        self.window.skin_id.set("light")
        self.window.change_skin()
        self.root.update_idletasks()
        self.window.open_about()
        self.assertIs(self.window.about_logo_image, logo_image)
        self.assertIs(self.window.theme_dot_image, dot_image)
        logo = self.window.about_logo_image
        dot = self.window.theme_dot_image
        label = self.window.about_logo_label
        button = self.window.theme_button
        assert logo is not None and dot is not None and label is not None and button is not None
        self.assertEqual((logo.width(), logo.height()), (280, 104))
        self.assertEqual((dot.width(), dot.height()), (24, 24))
        self.assertTrue(label.cget("image"))
        self.assertTrue(button.cget("image"))

    def test_branding_assets_and_readme_references(self):
        repo = Path(__file__).resolve().parent.parent
        branding = repo / "menumenu" / "assets" / "branding"
        svg = (branding / "menumenu-logo.svg").read_text(encoding="utf-8")
        self.assertIn("Menu", svg)
        self.assertIn("Your applications. Your interface.", svg)
        self.assertIn('rx="24"', svg)
        for name, width, height in (("menumenu-logo.png", 560, 208),
                                    ("menumenu-logo@2x.png", 1120, 416)):
            image = tk.PhotoImage(file=str(branding / name))
            self.assertEqual((image.width(), image.height()), (width, height))
        logo = tk.PhotoImage(file=str(branding / "menumenu-logo.png"))
        self.assertTrue(logo.transparency_get(0, 0))
        self.assertFalse(logo.transparency_get(280, 104))
        for name, width, height in (("theme-dot.png", 24, 24),
                                    ("theme-dot@2x.png", 48, 48)):
            dot = tk.PhotoImage(file=str(branding / name))
            self.assertEqual((dot.width(), dot.height()), (width, height))
            self.assertTrue(dot.transparency_get(0, 0))
            self.assertFalse(dot.transparency_get(width // 2, height // 2))
            red, green, blue = dot.get(width // 2, height // 2)[:3]
            self.assertGreater(red, green)
            self.assertGreater(red, blue)
            # Antialiased edge: at least one semi-transparent pixel exists.
            semi = any(dot.transparency_get(x, y) is False and 0 < dot.get(x, y)[0] < 65535
                       for x in range(width) for y in range(height))
            self.assertTrue(semi)
        readme = (repo / "README.md").read_text(encoding="utf-8")
        lines = [line for line in readme.splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("![MenuMenu"))
        self.assertIn("Your applications. Your interface.", lines[0])
        self.assertIn("menumenu/assets/branding/menumenu-logo-about.png", lines[0])
        self.assertNotIn("# MenuMenu", readme)
        self.assertNotIn("**Your applications. Your interface.**", readme)
        self.assertIn("VS Code — that's where MenuMenu began.", readme)
        self.assertIn("Hermes Agent", readme)
        dark = "assets/screenshots/menumenu-midnight-1000x800.png"
        light = "assets/screenshots/menumenu-daylight-1000x800.png"
        self.assertIn(dark, readme)
        self.assertIn(light, readme)
        self.assertLess(readme.index(dark), readme.index(light))
        self.assertNotIn("dark-panel-900x600.png", readme)
        self.assertNotIn("light-panel-900x600.png", readme)
        for rel in (dark, light, "menumenu/assets/branding/menumenu-logo-about.png"):
            image = tk.PhotoImage(file=str(repo / rel))
            if "1000x800" in rel:
                self.assertEqual((image.width(), image.height()), (1000, 800))
        visual = (repo / "docs" / "VISUAL_SKINS.md").read_text(encoding="utf-8")
        self.assertIn(dark, visual)
        self.assertIn(light, visual)
        self.assertIn("menumenu-logo.svg", visual)
        self.assertIn("theme-dot.png", visual)
        self.assertNotIn("dark-panel-900x600.png", visual)
        self.assertNotIn("light-panel-900x600.png", visual)

    def test_home_menu_is_visually_separated_from_content(self):
        from tkinter import ttk
        bar = self.window.home_menu
        color = bar.cget("background")
        body = ttk.Style(self.root).lookup("TFrame", "background")
        self.assertNotEqual(self.root.winfo_rgb(color), self.root.winfo_rgb(body))
        for button in bar.winfo_children():
            self.assertEqual(button.cget("background"), color)
        self.assertEqual(self.window.home_menu_separator.cget("height"), 1)
        self.assertEqual(self.window.home_menu_separator.pack_info()["fill"], "x")

    def test_external_application_uses_namespaced_catalog_and_runtime(self):
        from menumenu.adapter import Application, Action, Catalog, Snapshot, Result
        from tkinter import ttk

        class External:
            connected = False
            invoked = []

            def catalog(self):
                return Catalog("external", (Action("start", "Start", category=("View", "Sidebar")),), ())

            def snapshot(self):
                return Snapshot(self.connected, frozenset({"start"}) if self.connected else frozenset(), {})

            def invoke(self, action_id):
                self.invoked.append(action_id)
                return Result(True, "Executed")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        adapter = External()
        window = PanelWindow(root, Path(self.temp.name) / "other.json",
                             Path(self.temp.name) / "other-preferences.json",
                             applications=(Application("Example application", adapter),))
        self.wait_status(window)
        button = next(w for w in window.workspace.home.winfo_children()
                      if isinstance(w, ttk.Button) and w.cget("text") == "Example application")
        button.invoke()
        self.assertEqual(window.workspace.active, "catalog:external")
        window.open_catalog_node("group:View/Sidebar", "external")
        group = "catalog:external:group:View/Sidebar"
        self.assertIn(group, window.workspace.tabs)
        window.open_catalog_node("action:start", "external")
        key = "catalog:external:action:start"
        widget = window.catalog_views[key][1]["action:start"]
        self.assertTrue(widget.instate(["disabled"]))
        self.assertEqual(adapter.invoked, [])
        adapter.connected = True
        self.refresh_status(window)
        self.assertFalse(widget.instate(["disabled"]))
        widget.invoke()
        self.assertTrue(window.wait_for_commands())
        self.assertEqual(adapter.invoked, ["start"])
        self.assertEqual(window.adapter.phase, "Idle")
        window.open_catalog()
        window.open_catalog_node("action:start")
        self.assertIn("catalog:simulator:action:start", window.workspace.tabs)
        self.assertIn(key, window.workspace.tabs)


    def test_status_text_is_read_only_selectable_and_copyable(self):
        text = "VS Code command executed."
        self.window.status.set(text)
        entry = self.window.status_entry
        self.assertEqual(entry.get(), text)
        self.assertEqual(entry.cget("state"), "readonly")
        entry.insert("end", "Changed")
        self.assertEqual(entry.get(), text)
        self.window.status_menu.invoke(0)
        self.assertEqual(self.root.clipboard_get(), text)
        entry.selection_range(0, 7)
        self.window._copy_status_selection()
        self.assertEqual(self.root.clipboard_get(), "VS Code")
        self.window._select_status()
        self.window._copy_status_selection()
        self.assertEqual(self.root.clipboard_get(), text)
        entry.selection_clear()
        self.window.status.set("Ready for another command")
        self.window._copy_status_selection()
        self.assertEqual(self.root.clipboard_get(), "Ready for another command")


    def test_action_note_appears_at_bottom_of_terminal_page(self):
        from menumenu.adapter import Application, Snapshot, Result
        from unittest.mock import patch
        from menumenu_vscode.adapter import VSCodeAdapter, COMMANDS
        from tkinter import ttk

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        adapter = VSCodeAdapter(Path(self.temp.name))
        window = PanelWindow(root, Path(self.temp.name) / "note-panel.json",
                             Path(self.temp.name) / "note-preferences.json",
                             applications=(Application("Visual Studio Code", adapter),))
        self.wait_status(window)
        window.open_catalog("vscode")
        command_id = "workbench.action.terminal.toggleTerminal"
        expected = next(action.note for action in COMMANDS if action.id == command_id)
        for node_id, widget_ids in (
            ("category:terminal-integrated", ("p-terminal", "p-panel-terminal")),
            ("placement:p-terminal", ("p-terminal", "action:workbench.action.togglePanel")),
        ):
            window.open_catalog_node(node_id, "vscode")
            page = window.workspace.tabs[window.workspace.active].page
            notes = [child for child in page.winfo_children()
                     if isinstance(child, ttk.Label) and child.cget("text") == expected]
            self.assertEqual(len(notes), 1)
            self.assertEqual(notes[0].pack_info()["side"], "bottom")
            self.assertIn("Ctrl+J", notes[0].cget("text"))
            panel, widgets = window.catalog_views[window.workspace.active]
            related_id = "workbench.action.togglePanel"
            self.assertEqual([c.binding for c in panel.groups[0].controls], [command_id, related_id])
            first, second = (widgets[wid] for wid in widget_ids)
            self.assertEqual(int(second.grid_info()["row"]), int(first.grid_info()["row"]) + 1)
            self.assertEqual(second.cget("text"), "Toggle Panel (Ctrl+J)")
            with patch.object(adapter, "snapshot", return_value=Snapshot(True, frozenset({command_id, related_id}), {})), \
                 patch.object(adapter, "invoke_bound", return_value=Result(True, "Executed")) as invoke:
                self.refresh_status(window)
                second.invoke()
                self.wait_status(window)
                invoke.assert_called_once()
                self.assertEqual(invoke.call_args.args[0], related_id)
        window.open_catalog_node("placement:p-explorer", "vscode")
        page = window.workspace.tabs[window.workspace.active].page
        self.assertFalse(any(isinstance(child, ttk.Label) and "Ctrl+J" in child.cget("text")
                             for child in page.winfo_children()))


    def test_bridge_lifecycle_controls_follow_connection_state(self):
        from menumenu.adapter import Application, Snapshot, Result
        from menumenu_vscode.adapter import VSCodeAdapter
        from unittest.mock import patch

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        adapter = VSCodeAdapter(Path(self.temp.name))
        window = PanelWindow(root, Path(self.temp.name) / "bridge-panel.json",
                             Path(self.temp.name) / "bridge-preferences.json",
                             applications=(Application("Visual Studio Code", adapter),))
        self.wait_status(window)
        window.open_catalog("vscode")
        reload_id, start_id = "workbench.action.reloadWindow", "menumenu.startBridge"
        nodes = window.catalog_nodes["vscode"]
        self.assertNotIn(start_id, [c.binding for c in nodes["category:workspace-window"][1]])
        window.open_catalog_node("category:workspace-window", "vscode")
        reload_panel, reload_widgets = window.catalog_views[window.workspace.active]
        self.assertEqual([c.binding for c in reload_panel.groups[0].controls], [reload_id])
        window.open_catalog_node("category:menumenu-connection", "vscode")
        key = window.workspace.active
        panel, widgets = window.catalog_views[key]
        self.assertEqual([c.binding for c in panel.groups[0].controls], [start_id])
        reload, start = reload_widgets["p-reload-window"], widgets["p-start-bridge"]
        ready = Snapshot(True, frozenset({start_id}), {}, "Bridge ready — start required")
        active = Snapshot(True, frozenset({reload_id}), {})
        with patch.object(adapter, "snapshot", return_value=ready) as snapshot, \
             patch.object(adapter, "invoke_bound", return_value=Result(True, "Accepted")) as invoke:
            self.refresh_status(window)
            self.assertTrue(reload.instate(["disabled"]))
            self.assertFalse(start.instate(["disabled"]))
            self.assertEqual(window.catalog_status[key][1].cget("text"), ready.connection_label)
            start.invoke()
            self.assertTrue(window.wait_for_commands())
            invoke.assert_called_once()
            self.assertEqual(invoke.call_args.args[0], start_id)
            snapshot.return_value = active
            self.refresh_status(window)
            self.assertFalse(reload.instate(["disabled"]))
            self.assertTrue(start.instate(["disabled"]))
            reload.invoke()
            self.assertTrue(window.wait_for_commands())
            self.assertEqual(invoke.call_args.args[0], reload_id)
            self.wait_status(window)
            window.open_catalog_node("placement:p-reload-window", "vscode")
            leaf, _ = window.catalog_views[window.workspace.active]
            self.assertEqual([c.binding for c in leaf.groups[0].controls], [reload_id, start_id])


    def test_generic_indicators_page_uses_compact_rows_and_fits_780x540(self):
        from menumenu.adapter import Application, Catalog, Snapshot, StateField
        from tkinter import ttk

        labels = ["Version", "Profile", "Gateway status", "Active agents", "Live session model",
                  "Default model (config)", "Provider (config)", "Reasoning (config)",
                  "Fallbacks (config)"]

        class IndicatorAdapter:
            def catalog(self):
                return Catalog("indicators", (), tuple(
                    StateField(f"field-{index}", label) for index, label in enumerate(labels)))

            def snapshot(self):
                return Snapshot(True, frozenset(), {
                    f"field-{index}": f"Value {index}" for index in range(len(labels))})

            def invoke(self, action_id):
                raise AssertionError("No action expected.")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        window = PanelWindow(root, Path(self.temp.name) / "indicators-panel.json",
                             Path(self.temp.name) / "indicators-preferences.json",
                             applications=(Application("Indicator demo", IndicatorAdapter()),))
        root.geometry("780x540")
        root.update()
        window.open_catalog("indicators")
        self.assertEqual(window.catalog_nodes["indicators"]["indicators"][0], "Status overview")
        window.open_catalog_node("indicators", "indicators")
        root.update()
        key = "catalog:indicators:indicators"
        self.assertIn(key, window.workspace.tabs)
        self.assertEqual(window.workspace.tabs[key].label, "Status overview")
        panel, widgets = window.catalog_views[key]
        self.assertEqual(len(panel.groups[0].controls), len(labels))
        plain_font = ttk.Label(root, text="plain").cget("font")
        for index, label in enumerate(labels):
            widget = widgets[f"indicator:field-{index}"]
            self.assertIsInstance(widget, ttk.Label)
            info = widget.grid_info()
            self.assertEqual(int(info["row"]), index)
            self.assertEqual(int(info["column"]), 1)
            self.assertIn("w", str(info["sticky"]))
            self.assertEqual(widget.cget("font"), plain_font)
            frame = widget.master
            self.assertIsInstance(frame, ttk.LabelFrame)
            self.assertFalse(any(isinstance(child, ttk.Frame) for child in frame.winfo_children()))
            row_children = [child for child in frame.winfo_children()
                            if child.winfo_manager() == "grid" and int(child.grid_info()["row"]) == index]
            row_labels = [child for child in row_children
                          if isinstance(child, ttk.Label) and child is not widget]
            self.assertEqual(len(row_labels), 1)
            self.assertEqual(row_labels[0].cget("text"), label)
            self.assertEqual(int(row_labels[0].grid_info()["column"]), 0)
        canvas = window.catalog_canvases[key]
        bbox = canvas.bbox("all")
        self.assertIsNotNone(bbox)
        self.assertGreater(canvas.winfo_height(), 0)
        self.assertLessEqual(bbox[3] - bbox[1], canvas.winfo_height())
        self.assertEqual(canvas.yview(), (0.0, 1.0))

    def test_action_related_state_fields_follow_multiple_placements(self):
        from menumenu.adapter import Action, Application, Catalog, Snapshot, StateField
        from tkinter import ttk

        class RelatedAdapter:
            def catalog(self):
                actions = (
                    Action("primary", "Primary", related_actions=("support",),
                           related_state_fields=("alpha", "shared", "missing")),
                    Action("support", "Support", related_state_fields=("shared", "beta")),
                )
                fields = (StateField("alpha", "Alpha state"), StateField("shared", "Shared state"),
                          StateField("beta", "Beta state"))
                taxonomy = {
                    "schema": "menumenu_taxonomy_v1",
                    "adapter_id": "related",
                    "categories": [
                        {"id": "cat-a", "label": "Category A", "parent_id": None},
                        {"id": "cat-b", "label": "Category B", "parent_id": None},
                    ],
                    "placements": [
                        {"id": "p-primary-a", "category_id": "cat-a", "action_id": "primary"},
                        {"id": "p-primary-b", "category_id": "cat-b", "action_id": "primary"},
                        {"id": "p-support-a", "category_id": "cat-a", "action_id": "support"},
                    ],
                }
                return Catalog("related", actions, fields, taxonomy=taxonomy)

            def snapshot(self):
                return Snapshot(True, frozenset({"primary", "support"}), {
                    "alpha": "A", "shared": "S", "beta": "B"})

            def invoke(self, action_id):
                raise AssertionError("No action expected.")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        window = PanelWindow(root, Path(self.temp.name) / "related-panel.json",
                             Path(self.temp.name) / "related-preferences.json",
                             applications=(Application("Related demo", RelatedAdapter()),))
        self.wait_status(window)
        window.open_catalog("related")
        window.open_catalog_node("category:cat-a", "related")
        key = window.workspace.active
        panel, widgets = window.catalog_views[key]
        self.assertEqual([control.binding for control in panel.groups[0].controls],
                         ["primary", "support", "alpha", "shared", "beta"])
        for index, field_id in enumerate(("alpha", "shared", "beta"), start=2):
            widget = widgets[f"indicator:{field_id}"]
            self.assertIsInstance(widget, ttk.Label)
            self.assertEqual(int(widget.grid_info()["column"]), 1)
            self.assertEqual(int(widget.grid_info()["row"]), index)
        window.open_catalog_node("category:cat-b", "related")
        panel, widgets = window.catalog_views[window.workspace.active]
        self.assertEqual([control.binding for control in panel.groups[0].controls],
                         ["primary", "alpha", "shared"])
        window.open_catalog_node("placement:p-primary-a", "related")
        panel, widgets = window.catalog_views[window.workspace.active]
        self.assertEqual([control.binding for control in panel.groups[0].controls],
                         ["primary", "support", "alpha", "shared", "beta"])
        window.open_catalog_node("placement:p-primary-b", "related")
        panel, widgets = window.catalog_views[window.workspace.active]
        self.assertEqual([control.binding for control in panel.groups[0].controls],
                         ["primary", "support", "alpha", "shared", "beta"])
        self.assertEqual(widgets["indicator:alpha"].cget("text"), "A")
        self.assertFalse(widgets["action:support"].instate(["disabled"]))
        # The repository adapter without related_state_fields stays unchanged.
        from menumenu_vscode.adapter import VSCodeAdapter
        vscode = VSCodeAdapter(Path(self.temp.name) / "vscode-runtime")
        vs_root = tk.Toplevel(self.root)
        self.addCleanup(lambda: vs_root.destroy() if vs_root.winfo_exists() else None)
        vs_window = PanelWindow(vs_root, Path(self.temp.name) / "vs-panel.json",
                                Path(self.temp.name) / "vs-preferences.json",
                                applications=(Application("Visual Studio Code", vscode),))
        self.wait_status(vs_window)
        vs_window.open_catalog("vscode")
        vs_window.open_catalog_node("category:workspace-window", "vscode")
        vs_panel, _ = vs_window.catalog_views[vs_window.workspace.active]
        self.assertEqual([control.binding for control in vs_panel.groups[0].controls],
                         ["workbench.action.reloadWindow"])


    def test_personal_panel_keeps_card_indicator_styling(self):
        from tkinter import ttk
        self.window.open_personal_panel()
        widget = self.window.widgets["phase-field"]
        holder = widget.master
        self.assertIsInstance(holder, ttk.Frame)
        self.assertEqual(int(holder.cget("width")), 208)
        self.assertEqual(int(holder.cget("height")), 70)
        font_spec = str(widget.cget("font"))
        self.assertIn("14", font_spec)
        self.assertIn("bold", font_spec)

    def test_background_notice_updates_status_only_while_previous_notice_is_shown(self):
        from menumenu.adapter import Action, Application, Catalog, Result, Snapshot

        class NoticeAdapter:
            def __init__(self):
                self.notice = None

            def catalog(self):
                return Catalog("notice", (Action("refresh", "Refresh", category=("Status",)),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"refresh"}), {}, notice=self.notice)

            def invoke(self, action_id):
                self.notice = "Refreshing..."
                return Result(True, "Refreshing...")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        adapter = NoticeAdapter()
        window = PanelWindow(root, Path(self.temp.name) / "notice-panel.json",
                             Path(self.temp.name) / "notice-preferences.json",
                             applications=(Application("Notice demo", adapter),))
        self.wait_status(window)
        window.open_catalog("notice")
        window.open_catalog_node("action:refresh", "notice")
        key = "catalog:notice:action:refresh"
        widget = window.catalog_views[key][1]["action:refresh"]
        self.refresh_status(window)
        widget.invoke()
        self.wait_status(window)
        self.assertEqual(window.status.get(), "Refreshing...")
        adapter.notice = "Refreshed."
        self.refresh_status(window)
        self.assertEqual(window.status.get(), "Refreshed.")
        window.status.set("Unrelated feedback")
        adapter.notice = "Later notice"
        self.refresh_status(window)
        self.assertEqual(window.status.get(), "Unrelated feedback")

    def test_fast_background_completion_notice_is_not_lost_before_first_refresh(self):
        from menumenu.adapter import Action, Application, Catalog, Result, Snapshot

        class FastNoticeAdapter:
            def __init__(self):
                self.notice = None

            def catalog(self):
                return Catalog("fast", (Action("refresh", "Refresh", category=("Status",)),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"refresh"}), {}, notice=self.notice)

            def invoke(self, action_id):
                # Worker completes before invoke returns: pending notice never observed alone.
                self.notice = "Refreshed fast."
                return Result(True, "Refreshing...")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        adapter = FastNoticeAdapter()
        window = PanelWindow(root, Path(self.temp.name) / "fast-panel.json",
                             Path(self.temp.name) / "fast-preferences.json",
                             applications=(Application("Fast demo", adapter),))
        self.wait_status(window)
        window.open_catalog("fast")
        window.open_catalog_node("action:refresh", "fast")
        key = "catalog:fast:action:refresh"
        widget = window.catalog_views[key][1]["action:refresh"]
        self.refresh_status(window)
        widget.invoke()
        self.wait_status(window)
        self.assertEqual(window.status.get(), "Refreshed fast.")
        window.status.set("Unrelated feedback")
        adapter.notice = "Later notice"
        self.refresh_status(window)
        self.assertEqual(window.status.get(), "Unrelated feedback")

    def test_consecutive_identical_completion_notices_with_revisions_are_not_lost(self):
        from menumenu.adapter import Action, Application, Catalog, Result, Snapshot

        class RevisionNoticeAdapter:
            def __init__(self):
                self.notice = None
                self.revision = 0
                self.fast = False

            def catalog(self):
                return Catalog("rev", (Action("refresh", "Refresh", category=("Status",)),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"refresh"}), {}, notice=self.notice,
                                notice_revision=self.revision)

            def invoke(self, action_id):
                self.revision += 1
                self.notice = "Refreshing..."
                if self.fast:
                    self.revision += 1
                    self.notice = "Refreshed."
                return Result(True, "Refreshing...")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        adapter = RevisionNoticeAdapter()
        window = PanelWindow(root, Path(self.temp.name) / "rev-panel.json",
                             Path(self.temp.name) / "rev-preferences.json",
                             applications=(Application("Revision demo", adapter),))
        self.wait_status(window)
        window.open_catalog("rev")
        window.open_catalog_node("action:refresh", "rev")
        key = "catalog:rev:action:refresh"
        widget = window.catalog_views[key][1]["action:refresh"]
        self.refresh_status(window)
        widget.invoke()
        self.wait_status(window)
        self.assertEqual(window.status.get(), "Refreshing...")
        adapter.revision += 1
        adapter.notice = "Refreshed."
        self.refresh_status(window)
        self.assertEqual(window.status.get(), "Refreshed.")
        # Second action completes with the identical text before the first refresh:
        # revision change must still replace the pending progress text.
        adapter.fast = True
        widget.invoke()
        self.wait_status(window)
        self.assertEqual(window.status.get(), "Refreshed.")
        self.refresh_status(window)
        self.assertEqual(window.status.get(), "Refreshed.")
        window.status.set("Unrelated feedback")
        adapter.revision += 1
        adapter.notice = "Later notice"
        self.refresh_status(window)
        self.assertEqual(window.status.get(), "Unrelated feedback")

    def test_favorite_choice_preferences_are_bounded_and_preserve_other_settings(self):
        from menumenu.storage import (load_favorite_choices, load_skin_id, load_tab_mode,
                                      save_favorite_choices, save_skin_id, save_tab_mode)
        prefs = Path(self.temp.name) / "favorite-preferences.json"
        save_skin_id(prefs, "light")
        save_tab_mode(prefs, "scroll")
        entries = [
            {"id": "p1", "label": "Model A", "detail": "Detail A", "group": "prov-a"},
            {"id": "p1", "label": "Duplicate", "detail": "", "group": ""},
            {"id": "", "label": "Invalid", "detail": "", "group": ""},
            {"id": "p2", "label": "M" * 300, "detail": "D" * 300, "group": "G" * 300},
        ]
        save_favorite_choices(prefs, "hermes", entries)
        loaded = load_favorite_choices(prefs, "hermes")
        self.assertEqual([entry["id"] for entry in loaded], ["p1", "p2"])
        self.assertEqual(loaded[0]["label"], "Model A")
        self.assertLessEqual(len(loaded[1]["label"]), 200)
        self.assertLessEqual(len(loaded[1]["detail"]), 200)
        self.assertLessEqual(len(loaded[1]["group"]), 200)
        self.assertEqual(load_favorite_choices(prefs, "other"), [])
        self.assertEqual(load_skin_id(prefs), "light")
        self.assertEqual(load_tab_mode(prefs), "scroll")
        save_favorite_choices(prefs, "hermes", [])
        self.assertEqual(load_favorite_choices(prefs, "hermes"), [])
        self.assertEqual(load_skin_id(prefs), "light")

    def test_choice_action_dialog_searches_and_persists_favorites(self):
        from menumenu.adapter import Choice
        from menumenu.ui import ChoiceActionDialog
        choices = [
            Choice("p1", "alpha/model", "Detail alpha", "prov-a"),
            Choice("p2", "beta/model", "Detail beta", "prov-b"),
            Choice("p3", "gamma/model", "Detail gamma", "prov-a"),
        ]
        favorites = [Choice("p2", "beta/model", "Detail beta", "prov-b")]
        saved = []
        dialog = ChoiceActionDialog(self.root, "Choose model...", choices, favorites,
                                    lambda entries: saved.append([entry.id for entry in entries]))
        self.addCleanup(lambda: dialog.destroy() if dialog.winfo_exists() else None)
        self.root.update_idletasks()
        self.assertEqual([choice.id for choice in dialog._rows.values()], ["p2", "p1", "p3"])
        first_iid = dialog.tree.get_children()[0]
        self.assertEqual(dialog.tree.item(first_iid, "values")[0], "★")
        dialog.query.set("gamma")
        self.assertEqual([choice.id for choice in dialog._rows.values()], ["p3"])
        dialog.query.set("prov-b")
        self.assertEqual([choice.id for choice in dialog._rows.values()], ["p2"])
        dialog.query.set("")
        dialog.group_filter.set("prov-a")
        self.assertEqual([choice.id for choice in dialog._rows.values()], ["p1", "p3"])
        dialog.query.set("gamma")
        self.assertEqual([choice.id for choice in dialog._rows.values()], ["p3"])
        dialog.query.set("")
        dialog.group_filter.set("All groups")
        self.assertEqual([choice.id for choice in dialog._rows.values()], ["p2", "p1", "p3"])
        p1_iid = next(iid for iid, choice in dialog._rows.items() if choice.id == "p1")
        dialog.tree.selection_set(p1_iid)
        dialog.toggle_favorite()
        self.assertEqual(saved, [["p1", "p2"]])
        self.assertIn("Favorites saved in MenuMenu preferences.", dialog.feedback.cget("text"))
        self.assertEqual([choice.id for choice in dialog._rows.values()], ["p1", "p2", "p3"])
        p3_iid = next(iid for iid, choice in dialog._rows.items() if choice.id == "p3")
        dialog.tree.selection_set(p3_iid)
        dialog.confirm()
        self.assertEqual(dialog.result.id, "p3")

        favorite_only = ChoiceActionDialog(self.root, "Use favorite model...", choices, favorites,
                                           lambda entries: saved.append([]), favorites_only=True)
        self.addCleanup(lambda: favorite_only.destroy() if favorite_only.winfo_exists() else None)
        self.assertEqual([choice.id for choice in favorite_only._rows.values()], ["p2"])
        favorite_only.query.set("does-not-exist")
        self.assertEqual(favorite_only._rows, {})
        favorite_only.cancel()

    def test_designer_traces_and_dialog_references_release_on_all_close_paths(self):
        import gc
        from weakref import ref
        base_commands = len(self.root.tk.call("info", "commands"))
        refs = []
        saved = []
        for index in range(20):
            editor = Designer(self.root, self.window.panel, self.window.adapter.catalog(),
                              lambda draft: saved.append(draft) or True)
            self.root.update()
            editor.panel_title.set(f"Dialog title {index}")
            self.assertEqual(editor.preview_title.cget("text"), f"Dialog title {index}")
            editor.columns.set("1")
            self.assertEqual(editor.preview_message.cget("text"), "")
            editor.columns.set("")
            self.assertTrue(editor.preview_message.cget("text"))
            editor.columns.set("1")
            refs.append(ref(editor))
            path = index % 4
            if path == 0:
                editor.cancel()
            elif path == 1:
                editor.panel_title.set(f"Saved title {index}")
                editor.save()
                self.assertEqual(saved[-1].title, f"Saved title {index}")
            elif path == 2:
                protocol = editor.protocol("WM_DELETE_WINDOW")
                self.assertTrue(protocol)
                editor.tk.call(protocol)
            else:
                editor.destroy()
            self.root.update()
            self.assertEqual(editor._trace_ids, [])
            del editor
            gc.collect()
        self.assertTrue(all(item() is None for item in refs))
        self.assertEqual(len(self.root.tk.call("info", "commands")), base_commands)

        editor = self.window.edit("panel")
        self.root.update()
        editor_ref = ref(editor)
        editor.cancel()
        self.root.update()
        self.assertIsNone(self.window.designer)
        del editor
        gc.collect()
        self.assertIsNone(editor_ref())

        if "simulator" in self.window.applications:
            taxonomy = self.window.edit_taxonomy("simulator")
            self.root.update()
            taxonomy_ref = ref(taxonomy)
            protocol = taxonomy.protocol("WM_DELETE_WINDOW")
            self.assertTrue(protocol)
            taxonomy.tk.call(protocol)
            self.root.update()
            self.assertIsNone(self.window.taxonomy_editor)
            del taxonomy
            gc.collect()
            self.assertIsNone(taxonomy_ref())
        self.assertEqual(len(self.root.tk.call("info", "commands")), base_commands)

    def test_choice_action_dialog_traces_and_references_release_on_all_close_paths(self):
        import gc
        from weakref import ref
        from menumenu.adapter import Choice
        from menumenu.ui import ChoiceActionDialog
        choices = [
            Choice("p1", "alpha/model", "Detail alpha", "prov-a"),
            Choice("p2", "beta/model", "Detail beta", "prov-b"),
            Choice("p3", "gamma/model", "Detail gamma", "prov-a"),
        ]
        base_commands = len(self.root.tk.call("info", "commands"))
        refs = []
        for index in range(20):
            dialog = ChoiceActionDialog(self.root, "Choose model...", choices, (), lambda _entries: None)
            self.root.update()
            dialog.query.set("gamma")
            self.assertEqual([choice.id for choice in dialog._rows.values()], ["p3"])
            dialog.query.set("")
            dialog.group_filter.set("prov-a")
            self.assertEqual([choice.id for choice in dialog._rows.values()], ["p1", "p3"])
            dialog.group_filter.set("All groups")
            refs.append(ref(dialog))
            path = index % 4
            if path == 0:
                dialog.cancel()
            elif path == 1:
                first = dialog.tree.get_children()[0]
                dialog.tree.selection_set(first)
                dialog.confirm()
                self.assertIsNotNone(dialog.result)
            elif path == 2:
                protocol = dialog.protocol("WM_DELETE_WINDOW")
                self.assertTrue(protocol)
                dialog.tk.call(protocol)
                self.assertIsNone(dialog.result)
            else:
                dialog.destroy()
                self.assertIsNone(dialog.result)
            self.root.update()
            self.assertEqual(dialog._trace_ids, [])
            del dialog
            gc.collect()
        self.assertTrue(all(item() is None for item in refs))
        self.assertEqual(len(self.root.tk.call("info", "commands")), base_commands)

    def test_window_choice_action_confirms_scope_and_reuses_favorites(self):
        from unittest.mock import patch
        from menumenu.adapter import Action, Application, Catalog, Choice, Result, Snapshot
        from menumenu.model import Control, Group, Panel
        from menumenu.storage import save_favorite_choices, save_panel

        class ChoiceAdapter:
            def __init__(self):
                self.invoked = []

            def catalog(self):
                return Catalog("choice", (
                    Action("choose", "Choose model...", category=("Pick",), kind="choice",
                           favorite_domain="choices"),
                    Action("favorite", "Use favorite...", category=("Pick",), kind="choice",
                           favorites_only=True, favorite_domain="choices"),
                ), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"choose", "favorite"}), {})

            def choices(self, action_id):
                return (Choice("p1", "Model A", "Scope: persistent default (test)", "prov-a"),
                        Choice("p2", "Model B", "Scope: persistent default (test)", "prov-b"))

            def invoke_choice(self, action_id, choice_id):
                self.invoked.append((action_id, choice_id))
                return Result(True, f"Chosen {choice_id}")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        adapter = ChoiceAdapter()
        window = PanelWindow(root, Path(self.temp.name) / "choice-panel.json",
                             Path(self.temp.name) / "choice-preferences.json",
                             applications=(Application("Choice demo", adapter),))
        self.wait_status(window)
        window.open_catalog("choice")
        window.open_catalog_node("action:choose", "choice")
        key = window.workspace.active
        widget = window.catalog_views[key][1]["action:choose"]
        selected = Choice("p1", "Model A", "Scope: persistent default (test)", "prov-a")
        with patch("menumenu.ui.show_choice_dialog", return_value=selected) as chooser, \
             patch("menumenu.ui.messagebox.askokcancel", return_value=False) as confirm:
            widget.invoke()
            self.assertEqual(window.status.get(), "Change cancelled.")
            self.assertEqual(adapter.invoked, [])
            chooser.assert_called_once()
            self.assertIn("Selected: Model A", confirm.call_args.args[1])
            self.assertIn("Scope: persistent default (test)", confirm.call_args.args[1])
        with patch("menumenu.ui.show_choice_dialog", return_value=selected), \
             patch("menumenu.ui.messagebox.askokcancel", return_value=True):
            widget.invoke()
            self.wait_status(window)
            self.assertEqual(adapter.invoked, [("choose", "p1")])
            self.assertEqual(window.status.get(), "Chosen p1")

        window.open_catalog_node("action:favorite", "choice")
        fav_key = window.workspace.active
        fav_widget = window.catalog_views[fav_key][1]["action:favorite"]
        with patch("menumenu.ui.messagebox.showinfo") as info:
            fav_widget.invoke()
            self.assertTrue(info.called)
            self.assertEqual(window.status.get(), "No favorite choices saved.")
            self.assertEqual(adapter.invoked, [("choose", "p1")])
        save_favorite_choices(window.settings_path, "choice", [
            {"id": "p2", "label": "Model B", "detail": "Scope: persistent default (test)",
             "group": "prov-b"}], "choices")
        with patch("menumenu.ui.show_choice_dialog", return_value=Choice(
                "p2", "Model B", "Scope: persistent default (test)", "prov-b")) as chooser, \
             patch("menumenu.ui.messagebox.askokcancel", return_value=True):
            fav_widget.invoke()
            self.wait_status(window)
            self.assertEqual(chooser.call_args.kwargs["favorites_only"], True)
            self.assertIn(("favorite", "p2"), adapter.invoked)

        personal = Panel("Choice personal", "choice", 1, (
            Group("g", "Pick", (Control("choose", "Choose model...", "action", "choose"),)),
        )).validated()
        target = Path(self.temp.name) / "choice-personal.json"
        save_panel(target, personal)
        personal_key = window.open_panel(target)
        with patch("menumenu.ui.show_choice_dialog", return_value=selected), \
             patch("menumenu.ui.messagebox.askokcancel", return_value=True):
            window.invoke("choose", personal_key)
            self.wait_status(window)
        self.assertEqual(adapter.invoked[-1], ("choose", "p1"))

    def test_generic_status_tone_metadata_colors_catalog_and_personal_values(self):
        from menumenu.adapter import Action, Application, Catalog, Result, Snapshot, StateField
        from menumenu.model import Control, Group, Panel
        from menumenu.storage import save_panel

        class ToneAdapter:
            def catalog(self):
                return Catalog("tones", (Action("refresh", "Refresh", category=("Status",),
                                                related_state_fields=("status",)),),
                               (StateField("status", "Status", (
                                   ("Idle", "muted"), ("Working", "info"),
                                   ("Waiting*", "warning"), ("Error*", "danger"),
                                   ("Done", "success"),
                               )),))

            def snapshot(self):
                return Snapshot(True, frozenset({"refresh"}), {"status": "Waiting for approval"})

            def invoke(self, action_id):
                return Result(True, "Refreshed")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        window = PanelWindow(root, Path(self.temp.name) / "tones-panel.json",
                             Path(self.temp.name) / "tones-preferences.json",
                             applications=(Application("Tone demo", ToneAdapter()),))
        self.wait_status(window)
        window.open_catalog("tones")
        window.open_catalog_node("action:refresh", "tones")
        key = window.workspace.active
        panel, widgets = window.catalog_views[key]
        self.assertEqual([control.binding for control in panel.groups[0].controls],
                         ["refresh", "status"])
        self.assertEqual(widgets["indicator:status"].cget("text"), "Waiting for approval")
        self.assertEqual(str(widgets["indicator:status"].cget("foreground")),
                         window.palette.warning)
        personal = Panel("Tone personal", "tones", 1, (
            Group("g", "Status", (Control("status", "Status", "indicator", "status"),)),
        )).validated()
        target = Path(self.temp.name) / "tones-personal.json"
        save_panel(target, personal)
        personal_key = window.open_panel(target)
        window.refresh()
        view = window.personal_views[personal_key]
        self.assertEqual(view.widgets["status"].cget("text"), "Waiting for approval")
        self.assertEqual(str(view.widgets["status"].cget("foreground")),
                         window.palette.warning)
        dark_warning = window.palette.warning
        window.skin_id.set("light")
        window.change_skin()
        self.assertNotEqual(window.palette.warning, dark_warning)
        self.assertEqual(str(widgets["indicator:status"].cget("foreground")),
                         window.palette.warning)
        self.assertEqual(str(view.widgets["status"].cget("foreground")),
                         window.palette.warning)

    def test_status_overview_stays_compact_and_scrolls_as_fields_grow(self):
        from menumenu.adapter import Application, Catalog, Snapshot, StateField
        from tkinter import ttk

        labels = [f"Status field {index}" for index in range(30)]

        class ManyFieldsAdapter:
            def catalog(self):
                return Catalog("many", (), tuple(
                    StateField(f"field-{index}", label) for index, label in enumerate(labels)))

            def snapshot(self):
                return Snapshot(True, frozenset(), {
                    f"field-{index}": f"Value {index}" for index in range(len(labels))})

            def invoke(self, action_id):
                raise AssertionError("No action expected.")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        window = PanelWindow(root, Path(self.temp.name) / "many-panel.json",
                             Path(self.temp.name) / "many-preferences.json",
                             applications=(Application("Many fields", ManyFieldsAdapter()),))
        root.geometry("780x540")
        root.update()
        window.open_catalog("many")
        window.open_catalog_node("indicators", "many")
        root.update()
        key = "catalog:many:indicators"
        panel, widgets = window.catalog_views[key]
        self.assertEqual(len(panel.groups[0].controls), 30)
        plain_font = ttk.Label(root, text="plain").cget("font")
        for index in (0, 29):
            widget = widgets[f"indicator:field-{index}"]
            self.assertIsInstance(widget, ttk.Label)
            self.assertEqual(widget.cget("font"), plain_font)
            self.assertEqual(int(widget.grid_info()["row"]), index)
            self.assertEqual(int(widget.grid_info()["column"]), 1)
            frame = widget.master
            self.assertIsInstance(frame, ttk.LabelFrame)
            self.assertFalse(any(isinstance(child, ttk.Frame) for child in frame.winfo_children()))
        canvas = window.catalog_canvases[key]
        bbox = canvas.bbox("all")
        self.assertIsNotNone(bbox)
        self.assertGreater(bbox[3] - bbox[1], canvas.winfo_height())
        self.assertLess(canvas.yview()[1], 1.0)
        canvas.yview_scroll(3, "units")
        root.update()
        self.assertGreater(canvas.yview()[0], 0.0)
        canvas.yview_moveto(1.0)
        root.update()
        self.assertGreater(canvas.yview()[0], 0.0)

    def assert_compact_note_rendered(self, root, page, note_label):
        """Check collapsed note uses at most two rendered lines, with font metrics."""
        from tkinter import font as tkfont, ttk

        style_name = str(note_label.cget("style") or note_label.winfo_class() or "TLabel")
        font_spec = ttk.Style(root).lookup(style_name, "font")
        if isinstance(font_spec, tkfont.Font):
            text_font = font_spec
        elif font_spec:
            try:
                text_font = tkfont.nametofont(str(font_spec), root=root)
            except Exception:
                text_font = tkfont.Font(root=root, font=str(font_spec))
        else:
            text_font = tkfont.nametofont("TkDefaultFont", root=root)
        line_height = max(1, int(text_font.metrics("linespace")))
        padding_value = note_label.cget("padding")
        if isinstance(padding_value, str):
            padding = [int(part) for part in padding_value.split()]
        elif isinstance(padding_value, (tuple, list)):
            padding = [int(part) for part in padding_value]
        else:
            padding = []
        if len(padding) >= 4:
            vertical_padding = padding[1] + padding[3]
        elif len(padding) >= 2:
            vertical_padding = padding[1] * 2
        elif padding:
            vertical_padding = padding[0] * 2
        else:
            vertical_padding = 0
        # Measure the ttk theme's non-font chrome (border/layout padding) with a
        # one-line probe in the same style and padding, then add a second line.
        probe = ttk.Label(root, text="X", style=str(note_label.cget("style") or ""),
                          padding=padding_value)
        probe.update_idletasks()
        probe_height = probe.winfo_reqheight()
        probe.destroy()
        theme_border = max(0, probe_height - line_height - vertical_padding)
        max_two_line_height = 2 * line_height + vertical_padding + theme_border
        self.assertLessEqual(note_label.winfo_height(), max_two_line_height)
        self.assertGreaterEqual(note_label.winfo_height(),
                                line_height + vertical_padding)
        usable_height = max(0, note_label.winfo_height() - vertical_padding
                            - theme_border)
        rendered_lines = max(1, (usable_height + line_height - 1) // line_height)
        self.assertLessEqual(rendered_lines, 2)
        wrap = int(note_label.cget("wraplength"))
        self.assertGreater(wrap, 0)
        self.assertLess(wrap, 100000)
        self.assertLessEqual(wrap, max(40, page.winfo_width() - 24))
        self.assertLessEqual(note_label.winfo_x() + note_label.winfo_width(),
                             page.winfo_width() + 1)
        text = note_label.cget("text")
        self.assertLessEqual(len(text.splitlines()), 2)
        if "\n" in text:
            for line in text.splitlines():
                self.assertLessEqual(text_font.measure(line), wrap + 1)

    def test_catalog_notes_are_compact_expandable_and_preserve_full_text(self):
        from menumenu.adapter import Action, Application, Catalog, Result, Snapshot
        from tkinter import ttk

        note = ("A deliberately long informational note explaining the action, its scope, "
                "and its safety properties so the bottom area would dominate a small window "
                "if it were wrapped by default.")

        class NoteAdapter:
            def catalog(self):
                return Catalog("notes", (Action("act", "Act", category=("Status",), note=note),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"act"}), {})

            def invoke(self, action_id):
                return Result(True, "Done")

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        window = PanelWindow(root, Path(self.temp.name) / "notes-panel.json",
                             Path(self.temp.name) / "notes-preferences.json",
                             applications=(Application("Notes demo", NoteAdapter()),))
        root.geometry("780x540")
        root.update()
        window.open_catalog("notes")
        window.open_catalog_node("action:act", "notes")
        root.update()
        page = window.workspace.tabs[window.workspace.active].page
        note_label = next(child for child in page.winfo_children()
                          if isinstance(child, ttk.Label) and child.cget("text") == note)
        self.assertEqual(note_label.pack_info()["side"], "bottom")
        self.assert_compact_note_rendered(root, page, note_label)
        collapsed_height = note_label.winfo_height()
        toggle = next(child for child in page.winfo_children()
                      if isinstance(child, ttk.Button) and child.cget("text") == "Show notes")
        toggle.invoke()
        root.update()
        self.assertGreaterEqual(note_label.winfo_height(), collapsed_height)
        self.assertEqual(note_label.cget("text"), note)
        self.assertEqual(toggle.cget("text"), "Hide notes")
        toggle.invoke()
        root.update()
        self.assert_compact_note_rendered(root, page, note_label)
        self.assertEqual(toggle.cget("text"), "Show notes")

    def test_catalog_notes_wrap_and_reflow_responsively_on_resize_and_skins(self):
        from menumenu.adapter import Action, Application, Catalog, Result, Snapshot
        from tkinter import font as tkfont, ttk

        note = ("This is a deliberately long shared note that must wrap to the available "
                "width instead of extending past the right window edge, with enough words "
                "to require more than two lines at both compact and wide window sizes. "
                "It is reused by adapters and skins without adapter-specific UI logic. ") * 3
        note = note.strip()

        class NoteAdapter:
            def catalog(self):
                return Catalog("notes", (Action("act", "Act", category=("Status",),
                                                note=note),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"act"}), {})

            def invoke(self, action_id):
                return Result(True, "Done")

        def assert_note_geometry(root, page, note_label, check_ellipsis):
            root.update_idletasks()
            root.update()
            wrap = int(note_label.cget("wraplength"))
            self.assertGreater(wrap, 0)
            self.assertLessEqual(wrap, max(40, page.winfo_width() - 24))
            self.assertLessEqual(note_label.winfo_x() + note_label.winfo_width(),
                                 page.winfo_width() + 1)
            text = note_label.cget("text")
            self.assertLessEqual(len(text.splitlines()), 2)
            self.assertEqual(note_label.pack_info()["side"], "bottom")
            text_font = tkfont.nametofont("TkDefaultFont")
            for line in text.splitlines():
                self.assertLessEqual(text_font.measure(line), wrap + 1)
            self.assert_compact_note_rendered(root, page, note_label)
            if check_ellipsis:
                self.assertTrue(text.endswith("…"), text)
                self.assertNotEqual(text, note)

        for skin in ("dark", "light"):
            with self.subTest(skin=skin):
                root = tk.Toplevel(self.root)
                self.addCleanup(lambda r=root: r.destroy() if r.winfo_exists() else None)
                window = PanelWindow(root, Path(self.temp.name) / f"notes-{skin}-panel.json",
                                     Path(self.temp.name) / f"notes-{skin}-prefs.json",
                                     applications=(Application("Notes demo", NoteAdapter()),))
                window.skin_id.set(skin)
                window.change_skin()
                for width, height in ((730, 650), (1000, 800), (560, 520), (730, 650),
                                      (1000, 800)):
                    root.geometry(f"{width}x{height}")
                    root.update_idletasks()
                    root.update()
                    if not window.workspace.tabs:
                        window.open_catalog("notes")
                        window.open_catalog_node("action:act", "notes")
                        root.update_idletasks()
                        root.update()
                    page = window.workspace.tabs[window.workspace.active].page
                    note_label = next(child for child in page.winfo_children()
                                      if hasattr(child, "_menumenu_notes"))
                    toggle = next(child for child in page.winfo_children()
                                  if isinstance(child, ttk.Button)
                                  and child.cget("text") in ("Show notes", "Hide notes"))
                    # collapsed state: max two lines with ellipsis, wrapped to width
                    if toggle.cget("text") == "Hide notes":
                        toggle.invoke()
                        root.update()
                    assert_note_geometry(root, page, note_label, check_ellipsis=True)
                    collapsed_wrap = int(note_label.cget("wraplength"))
                    collapsed_text = note_label.cget("text")
                    collapsed_height = note_label.winfo_height()
                    # expanded state: full text, still wrapped and resizable
                    toggle.invoke()
                    root.update_idletasks()
                    root.update()
                    self.assertEqual(toggle.cget("text"), "Hide notes")
                    self.assertEqual(note_label.cget("text"), note)
                    expanded_wrap = int(note_label.cget("wraplength"))
                    self.assertEqual(expanded_wrap, collapsed_wrap)
                    self.assertGreater(note_label.winfo_height(), collapsed_height)
                    self.assertLessEqual(note_label.winfo_x() + note_label.winfo_width(),
                                         page.winfo_width() + 1)
                    # resize while expanded: wraplength must recalculate
                    root.geometry(f"{width - 60}x{height - 20}")
                    root.update_idletasks()
                    root.update()
                    resized_wrap = int(note_label.cget("wraplength"))
                    self.assertNotEqual(resized_wrap, expanded_wrap)
                    self.assertLessEqual(resized_wrap, max(40, page.winfo_width() - 24))
                    self.assertEqual(note_label.cget("text"), note)
                    # back to collapsed: preview reflows to new width
                    toggle.invoke()
                    root.update_idletasks()
                    root.update()
                    assert_note_geometry(root, page, note_label, check_ellipsis=True)
                    self.assertNotEqual(note_label.cget("text"), "")
                    self.assertEqual(collapsed_text.endswith("…"), True)
                    root.geometry(f"{width}x{height}")
                    root.update_idletasks()
                    root.update()

    def test_note_preview_wraps_unbreakable_tokens_without_clipping(self):
        from tkinter import font as tkfont
        from menumenu.ui import _fit_note_preview

        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        root.update_idletasks()
        text_font = tkfont.nametofont("TkDefaultFont")
        long_token = "https://example.invalid/" + "a" * 300
        preview = _fit_note_preview(long_token, text_font, 220)
        lines = preview.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))
        for line in lines:
            self.assertLessEqual(text_font.measure(line), 220 + 1)

    def test_generic_progress_state_field_renders_compact_meter_in_catalog_and_panel(self):
        from menumenu.adapter import Action, Application, Catalog, Result, Snapshot, StateField
        from menumenu.model import Control, Group, Panel
        from menumenu.storage import save_panel
        from tkinter import ttk

        class ProgressAdapter:
            def __init__(self):
                self.value = "42%"

            def catalog(self):
                return Catalog("progress", (
                    Action("refresh", "Refresh", category=("Usage",),
                           related_state_fields=("pct",)),
                ), (StateField("pct", "Utilization", (
                    ("[0-7]*%", "info"), ("[89]*%", "warning"), ("100%", "danger"),
                    ("Unavailable", "muted"),
                ), progress=True),))

            def snapshot(self):
                return Snapshot(True, frozenset({"refresh"}), {"pct": self.value})

            def invoke(self, action_id):
                return Result(True, "Refreshed")

        adapter = ProgressAdapter()
        root = tk.Toplevel(self.root)
        self.addCleanup(lambda: root.destroy() if root.winfo_exists() else None)
        window = PanelWindow(root, Path(self.temp.name) / "progress-panel.json",
                             Path(self.temp.name) / "progress-preferences.json",
                             applications=(Application("Progress demo", adapter),))
        root.geometry("780x540")
        root.update()
        self.wait_status(window)
        window.open_catalog("progress")
        window.open_catalog_node("action:refresh", "progress")
        root.update()
        key = window.workspace.active
        panel, widgets = window.catalog_views[key]
        self.assertEqual([control.binding for control in panel.groups[0].controls],
                         ["refresh", "pct"])
        widget = widgets["indicator:pct"]
        self.assertIsInstance(widget, ttk.Label)
        cell = widget.master
        self.assertIsInstance(cell, ttk.Frame)
        self.assertEqual(int(cell.grid_info()["column"]), 1)
        self.assertEqual(widget.cget("text"), "42%")
        self.assertEqual(str(widget.cget("foreground")), window.palette.info)
        meter = getattr(widget, "_menumenu_meter", None)
        self.assertIsInstance(meter, ttk.Progressbar)
        self.assertIs(meter.master, cell)
        self.assertEqual(float(meter.cget("value")), 42.0)
        self.assertEqual(str(meter.cget("style")), "Info.Meter.Horizontal.TProgressbar")
        root.update()
        self.assertGreaterEqual(meter.winfo_x(), widget.winfo_x() + widget.winfo_width())
        self.assertLessEqual(meter.winfo_x() - (widget.winfo_x() + widget.winfo_width()), 8)

        adapter.value = "96%"
        self.refresh_status(window)
        self.assertEqual(widget.cget("text"), "96%")
        self.assertEqual(str(widget.cget("foreground")), window.palette.warning)
        self.assertEqual(float(meter.cget("value")), 96.0)
        self.assertEqual(str(meter.cget("style")), "Warning.Meter.Horizontal.TProgressbar")

        adapter.value = "Unavailable"
        self.refresh_status(window)
        self.assertEqual(widget.cget("text"), "Unavailable")
        self.assertEqual(str(widget.cget("foreground")), window.palette.muted)
        self.assertEqual(float(meter.cget("value")), 0.0)
        self.assertEqual(str(meter.cget("style")), "Muted.Meter.Horizontal.TProgressbar")

        adapter.value = "42%"
        personal = Panel("Progress personal", "progress", 1, (
            Group("usage", "Usage", (
                Control("pct", "Utilization", "indicator", "pct"),
            )),
        )).validated()
        target = Path(self.temp.name) / "progress-personal.json"
        save_panel(target, personal)
        personal_key = window.open_panel(target)
        self.refresh_status(window)
        view = window.personal_views[personal_key]
        self.assertEqual(view.widgets["pct"].cget("text"), "42%")
        personal_meter = getattr(view.widgets["pct"], "_menumenu_meter", None)
        self.assertIsInstance(personal_meter, ttk.Progressbar)
        self.assertIs(personal_meter.master, view.widgets["pct"].master)
        self.assertEqual(float(personal_meter.cget("value")), 42.0)
        self.assertEqual(str(personal_meter.cget("style")),
                         "Info.Meter.Horizontal.TProgressbar")
        root.update()
        pct_widget = view.widgets["pct"]
        self.assertGreaterEqual(personal_meter.winfo_x(),
                                pct_widget.winfo_x() + pct_widget.winfo_width())
        self.assertLessEqual(personal_meter.winfo_x() -
                             (pct_widget.winfo_x() + pct_widget.winfo_width()), 8)
        window.skin_id.set("light")
        window.change_skin()
        self.assertEqual(str(view.widgets["pct"].cget("foreground")), window.palette.info)
        self.assertEqual(str(personal_meter.cget("style")),
                         "Info.Meter.Horizontal.TProgressbar")


    def test_generic_form_dialog_directory_browser_saved_definitions_and_delete_safety(self):
        from unittest.mock import patch
        from menumenu.adapter import Choice, FormField, FormSpec
        from menumenu.storage import load_saved_forms, save_saved_forms
        from menumenu.ui import FormDialog

        prefs = Path(self.temp.name) / "form-preferences.json"
        directory = Path(self.temp.name) / "Project Space Ünïcode 東京"
        directory.mkdir()
        spec = FormSpec(
            "New demo entry",
            (
                FormField("name", "Name", "text", required=True, max_length=40),
                FormField("folder", "Working directory", "directory", required=True),
                FormField("profile", "Profile", "select", required=True,
                          options=(Choice("default", "default (current profile)"),
                                   Choice("work", "work (different profile)"))),
                FormField("note", "Note", "text", required=False),
            ),
            description="Compact reusable form.",
            submit_label="Start", saved_label="project")

        dialog = FormDialog(self.root, "New...", spec, [], lambda entries: save_saved_forms(
            prefs, "demo", "new", entries))
        self.root.update_idletasks(); self.root.update()
        self.assertLessEqual(dialog.winfo_reqwidth(), 760)
        self.assertLessEqual(dialog.winfo_reqheight(), 620)
        self.assertEqual(dialog.vars["profile"].get(), "default (current profile)")
        dialog.vars["folder"].set(str(directory))
        with patch("menumenu.ui.filedialog.askdirectory", return_value=str(directory)) as choose:
            dialog.browse_directory(spec.fields[1])
            choose.assert_called_once()
            self.assertTrue(choose.call_args.kwargs["mustexist"])
            self.assertEqual(choose.call_args.kwargs["initialdir"], str(directory))
        self.assertEqual(dialog.vars["folder"].get(), str(directory))
        dialog.vars["name"].set("Saved Demo")
        dialog.vars["profile"].set("work (different profile)")
        dialog.vars["note"].set("Unicode note")
        dialog.save_definition()
        self.root.update()
        saved = load_saved_forms(prefs, "demo", "new")
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["label"], "Saved Demo")
        self.assertEqual(saved[0]["values"],
                         {"name": "Saved Demo", "folder": str(directory),
                          "profile": "work", "note": "Unicode note"})
        self.assertTrue(directory.is_dir())
        # Selecting the saved entry populates every field again for editing.
        dialog.vars["name"].set("")
        dialog.saved_combo.current(1)
        dialog._saved_selected()
        self.assertEqual(dialog.vars["name"].get(), "Saved Demo")
        self.assertEqual(dialog.vars["profile"].get(), "work (different profile)")
        # Editing updates the existing entry instead of duplicating it.
        dialog.vars["name"].set("Edited Demo")
        dialog.save_definition()
        saved = load_saved_forms(prefs, "demo", "new")
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["label"], "Edited Demo")
        # Deleting only removes the MenuMenu definition; files/directories remain.
        marker = directory / "keep.txt"
        marker.write_text("keep", encoding="utf-8")
        with patch("menumenu.ui.messagebox.askyesno", return_value=True) as confirm:
            dialog.delete_definition()
            confirm.assert_called_once()
        self.assertEqual(load_saved_forms(prefs, "demo", "new"), [])
        self.assertTrue(directory.is_dir())
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")
        self.assertEqual(dialog.saved_combo.current(), 0)
        # Missing directory is rejected before submission; valid values submit.
        dialog.vars["name"].set("Final Demo")
        dialog.vars["folder"].set(str(Path(self.temp.name) / "missing"))
        with patch("menumenu.ui.messagebox.showwarning") as warn:
            dialog.submit()
            warn.assert_called_once()
            self.assertIn("existing directory", " ".join(str(c) for c in warn.call_args.args))
        self.assertEqual(dialog.result, None)
        dialog.vars["folder"].set(str(directory))
        dialog.vars["profile"].set("default (current profile)")
        dialog.submit()
        self.assertEqual(dialog.result["folder"], str(directory))
        self.assertEqual(dialog.result["profile"], "default")
        self.assertEqual(dialog.result["name"], "Final Demo")

    def test_generic_form_action_dispatch_saved_storage_limits_and_secret_rejection(self):
        from unittest.mock import patch
        from menumenu.adapter import (Action, Application, Catalog, Choice, FormField,
                                      FormSpec, Result, Snapshot)
        from menumenu.model import Control, Group, Panel
        from menumenu.storage import load_saved_forms, save_saved_forms
        from menumenu.ui import PanelWindow

        class FormAdapter:
            def __init__(self):
                self.submitted = None

            def catalog(self):
                return Catalog("formapp", (
                    Action("formapp.new", "New entry...", kind="form", confirm_text=""),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"formapp.new"}), {})

            def invoke(self, action_id):
                return Result(False, "not used")

            def form_spec(self, action_id):
                if action_id != "formapp.new":
                    return None
                return FormSpec("New entry", (
                    FormField("name", "Name", "text", required=True),
                    FormField("folder", "Folder", "directory", required=True),
                    FormField("choice", "Choice", "select", required=False,
                              options=(Choice("a", "Option A"), Choice("b", "Option B"))),
                ), submit_label="Start", saved_label="project")

            def invoke_form(self, action_id, values):
                self.submitted = (action_id, dict(values))
                return Result(True, "Form submitted.")

        root = tk.Tk()
        try:
            root.withdraw()
            adapter = FormAdapter()
            panel_path = Path(self.temp.name) / "form-panel.json"
            settings = Path(self.temp.name) / "form-dispatch-prefs.json"
            window = PanelWindow(root, panel_path, settings, applications=(
                Application("Form Demo", adapter),))
            self.assertTrue(window.wait_for_status())
            panel = Panel("Form panel", "formapp", 1, (
                Group("g", "Group", (
                    Control("form-control", "New entry...", "action", "formapp.new"),)),)).validated()
            with patch("menumenu.ui.show_form_dialog",
                       return_value={"name": "Demo", "folder": self.temp.name, "choice": "b"}) as form:
                result = window.perform_invoke(panel, "form-control")
            self.assertTrue(result.ok)
            self.assertEqual(adapter.submitted,
                             ("formapp.new", {"name": "Demo", "folder": self.temp.name,
                                              "choice": "b"}))
            form.assert_called_once()
            self.assertEqual(form.call_args.args[2].saved_label, "project")

            prefs = Path(self.temp.name) / "saved-form-prefs.json"
            save_saved_forms(prefs, "formapp", "formapp.new", [
                {"id": "p1", "label": "One", "values": {"name": "One", "folder": "/tmp"}},
                {"id": "p1", "label": "Duplicate", "values": {"name": "Dup"}},
                {"id": "bad", "label": "Secret", "values": {"api_key": "nope"}},
                {"id": "p2", "label": "Two", "values": {"name": "Two"}},
            ])
            loaded = load_saved_forms(prefs, "formapp", "formapp.new")
            self.assertEqual([entry["id"] for entry in loaded], ["p1", "p2"])
            self.assertEqual(loaded[0]["values"]["name"], "One")
            # Malformed preferences never break loading.
            prefs.write_text("not json", encoding="utf-8")
            self.assertEqual(load_saved_forms(prefs, "formapp", "formapp.new"), [])
        finally:
            root.destroy()

    def test_saved_form_capacity_and_failed_persistence_stage_changes(self):
        from unittest.mock import patch
        from menumenu.adapter import FormField, FormSpec
        from menumenu.storage import load_saved_forms, save_saved_forms
        from menumenu.ui import FormDialog

        prefs = Path(self.temp.name) / "capacity-preferences.json"
        entries = [{"id": f"p{i}", "label": f"Project {i}",
                    "values": {"name": f"Project {i}", "folder": self.temp.name}}
                   for i in range(100)]
        save_saved_forms(prefs, "demo", "new", entries)
        self.assertEqual(len(load_saved_forms(prefs, "demo", "new")), 100)
        before = prefs.read_bytes()
        extra = entries + [{"id": "p100", "label": "Overflow",
                            "values": {"name": "Overflow", "folder": self.temp.name}}]
        with self.assertRaises(ValueError) as raised:
            save_saved_forms(prefs, "demo", "new", extra)
        self.assertIn("limited to 100", str(raised.exception))
        self.assertEqual(prefs.read_bytes(), before)
        self.assertEqual(len(load_saved_forms(prefs, "demo", "new")), 100)
        # Editing at capacity is allowed and persists without adding an entry.
        edited = [dict(entry) for entry in entries]
        edited[0] = {"id": "p0", "label": "Edited at capacity",
                     "values": {"name": "Edited at capacity", "folder": self.temp.name}}
        save_saved_forms(prefs, "demo", "new", edited)
        loaded = load_saved_forms(prefs, "demo", "new")
        self.assertEqual(len(loaded), 100)
        self.assertEqual(loaded[0]["label"], "Edited at capacity")
        self.assertTrue(Path(self.temp.name).is_dir())

        prefs2 = Path(self.temp.name) / "dialog-preferences.json"
        directory = Path(self.temp.name) / "Saved Project"
        directory.mkdir()
        spec = FormSpec("New demo entry", (
            FormField("name", "Name", "text", required=True, max_length=40),
            FormField("folder", "Folder", "directory", required=True),
        ), submit_label="Start", saved_label="project")
        initial = [{"id": "p1", "label": "First",
                    "values": {"name": "First", "folder": str(directory)}}]
        save_saved_forms(prefs2, "demo", "new", initial)
        dialog = FormDialog(self.root, "New...", spec,
                            load_saved_forms(prefs2, "demo", "new"),
                            lambda rows: save_saved_forms(prefs2, "demo", "new", rows))
        self.root.update()
        try:
            dialog.vars["name"].set("Failed Create")
            dialog.vars["folder"].set(str(directory))
            with patch("menumenu.ui.messagebox.showerror") as error, \
                    patch("menumenu.storage._atomic_write", side_effect=OSError("disk full")):
                dialog.save_definition()
                error.assert_called_once()
            self.assertEqual(len(dialog.saved_entries), 1)
            self.assertEqual(dialog.saved_entries[0]["label"], "First")
            self.assertEqual(dialog.saved_combo.current(), 0)
            self.assertEqual(len(load_saved_forms(prefs2, "demo", "new")), 1)
            # Retry succeeds after the persistence failure.
            dialog.save_definition()
            self.assertEqual(len(dialog.saved_entries), 2)
            self.assertEqual(len(load_saved_forms(prefs2, "demo", "new")), 2)
            # Failed edit leaves the old definition in place; retry updates it.
            dialog.saved_combo.current(1)
            dialog._saved_selected()
            dialog.vars["name"].set("Edit Attempt")
            with patch("menumenu.ui.messagebox.showerror") as error, \
                    patch("menumenu.storage._atomic_write", side_effect=OSError("disk full")):
                dialog.save_definition()
                error.assert_called_once()
            self.assertEqual(dialog.saved_entries[0]["label"], "First")
            self.assertEqual(load_saved_forms(prefs2, "demo", "new")[0]["label"], "First")
            self.assertEqual(dialog.saved_combo.current(), 1)
            dialog.save_definition()
            loaded = load_saved_forms(prefs2, "demo", "new")
            self.assertEqual(loaded[0]["label"], "Edit Attempt")
            self.assertEqual(len(loaded), 2)
        finally:
            dialog.destroy()

        dialog = FormDialog(self.root, "New...", spec,
                            load_saved_forms(prefs2, "demo", "new"),
                            lambda rows: save_saved_forms(prefs2, "demo", "new", rows))
        self.root.update()
        try:
            dialog.saved_combo.current(1)
            dialog._saved_selected()
            with patch("menumenu.ui.messagebox.askyesno", return_value=True), \
                    patch("menumenu.ui.messagebox.showerror") as error, \
                    patch("menumenu.storage._atomic_write", side_effect=OSError("disk full")):
                dialog.delete_definition()
                error.assert_called_once()
            self.assertEqual(len(dialog.saved_entries), 2)
            self.assertEqual(dialog.saved_entries[0]["label"], "Edit Attempt")
            self.assertEqual(dialog.saved_combo.current(), 1)
            self.assertEqual(len(load_saved_forms(prefs2, "demo", "new")), 2)
            # Retry deletes only the selected definition; directory remains intact.
            with patch("menumenu.ui.messagebox.askyesno", return_value=True):
                dialog.delete_definition()
            self.assertEqual(len(dialog.saved_entries), 1)
            self.assertEqual(len(load_saved_forms(prefs2, "demo", "new")), 1)
            self.assertEqual(dialog.saved_combo.current(), 0)
            self.assertTrue(directory.is_dir())
            # Cancelled delete changes nothing.
            dialog.saved_combo.current(1)
            dialog._saved_selected()
            with patch("menumenu.ui.messagebox.askyesno", return_value=False):
                dialog.delete_definition()
            self.assertEqual(len(dialog.saved_entries), 1)
            self.assertEqual(dialog.saved_combo.current(), 1)
            # Failed create followed by cancel publishes no staged state.
            dialog.saved_combo.current(0)
            dialog.vars["name"].set("Cancelled Create")
            dialog.vars["folder"].set(str(directory))
            with patch("menumenu.ui.messagebox.showerror") as error, \
                    patch("menumenu.storage._atomic_write", side_effect=OSError("disk full")):
                dialog.save_definition()
                error.assert_called_once()
            dialog.cancel()
            self.assertIsNone(dialog.result)
            self.assertEqual(len(load_saved_forms(prefs2, "demo", "new")), 1)
        finally:
            if dialog.winfo_exists():
                dialog.destroy()
