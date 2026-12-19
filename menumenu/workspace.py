"""Native workspace with non-shrinking tabs and two overflow modes."""

from dataclasses import dataclass
import tkinter as tk
from tkinter import font, ttk

from menumenu.tabs import tab_positions
from menumenu.skins import DARK, Palette


class TabSurface(tk.Canvas):
    """One drawn tab; the label and close glyph are hit regions, not widgets."""

    def __init__(self, parent, label, select, close=None):
        self._select, self._close = select, close
        self._active = False
        self._hover = False
        self._focused = False
        self._pressed_region = None
        self._skin = DARK
        self.label_font = font.nametofont("TkDefaultFont", root=parent)
        label_width = max(self.label_font.measure(label), self.label_font.measure("00000000000")) + 16
        close_width = self.label_font.measure("00") + 16
        self.tab_height = self.label_font.metrics("linespace") + 14
        if close is None:
            self.tab_width = self.tab_height
            self.close_start = self.tab_width
            label_width = self.tab_width
        else:
            self.close_start = label_width
            self.tab_width = label_width + close_width + 2
        super().__init__(parent, width=self.tab_width, height=self.tab_height,
                         highlightthickness=0, borderwidth=0, takefocus=True)
        self.outline = self.create_rectangle(0, 0, self.tab_width - 1, self.tab_height - 1,
                                             tags=("surface",))
        self.create_text(label_width / 2, self.tab_height / 2, text=label,
                         font=self.label_font, tags=("label",))
        if close is not None:
            self.create_text(label_width + close_width / 2, self.tab_height / 2,
                             text="×", font=self.label_font, tags=("close",))
        self.bind("<Enter>", lambda _: self._set_hover(True))
        self.bind("<Leave>", lambda _: self._set_hover(False))
        self.bind("<FocusIn>", lambda _: self._set_focus(True))
        self.bind("<FocusOut>", lambda _: self._set_focus(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Return>", lambda _: self._select())
        self.bind("<space>", lambda _: self._select())
        if close is not None:
            self.bind("<Delete>", lambda _: self._close())
            self.bind("<Control-w>", lambda _: self._close())
        self._paint()

    def set_active(self, active):
        self._active = active
        self._paint()

    def _set_hover(self, hover):
        self._hover = hover
        self._paint()

    def _set_focus(self, focused):
        self._focused = focused
        self._paint()

    def apply_skin(self, skin: Palette):
        self._skin = skin
        self.itemconfigure("label", fill=skin.accent_fg if self._active else skin.fg)
        self.itemconfigure("close", fill=skin.accent_fg if self._active else skin.muted)
        self._paint()

    def _paint(self):
        skin = self._skin
        fill = skin.accent if self._active else skin.hover if self._hover else skin.surface_alt
        outline = skin.accent if self._focused else skin.border
        self.itemconfigure(self.outline, fill=fill, outline=outline)
        self.itemconfigure("label", fill=skin.accent_fg if self._active else skin.fg)
        self.itemconfigure("close", fill=skin.accent_fg if self._active else skin.muted)
        self.configure(background=fill, highlightbackground=skin.bg)

    def _hit(self, x, y):
        if not (0 <= x < self.tab_width and 0 <= y < self.tab_height):
            return None
        return "close" if x >= self.close_start else "label"

    def _press(self, event):
        self.focus_set()
        self._pressed_region = self._hit(event.x, event.y)

    def _release(self, event):
        region = self._hit(event.x, event.y)
        pressed, self._pressed_region = self._pressed_region, None
        if region and region == pressed:
            if region == "close":
                self._close()
            else:
                self._select()


@dataclass
class Tab:
    label: str
    page: ttk.Frame
    container: TabSurface
    window: int


class Workspace(ttk.Frame):
    """Owns pages; selecting a tab never recreates its content."""

    def __init__(self, parent, mode="wrap", on_close=None, on_select=None):
        super().__init__(parent)
        self.mode = mode
        self.on_close = on_close
        self.on_select = on_select
        self._skin = DARK
        self.tabs: dict[str, Tab] = {}
        self.active: str | None = None
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        self.home_tab = TabSurface(bar, "☰", self.show_home)
        self.home_tab.pack(side="left", anchor="n", padx=(0, 4))
        self.home_tab.set_active(True)
        strip = ttk.Frame(bar)
        strip.pack(side="left", fill="x", expand=True)
        self.canvas = tk.Canvas(strip, height=1, highlightthickness=0, borderwidth=0,
                                background="#d9d9d9")
        self.canvas.pack(fill="x")
        self.scroll = ttk.Scrollbar(strip, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.scroll.set)
        self.canvas.bind("<Configure>", self.reflow)
        self.pages = ttk.Frame(self)
        self.pages.pack(fill="both", expand=True)
        self.home = ttk.Frame(self.pages)
        self.home.pack(fill="both", expand=True)
        self.tab_menu: tk.Menu | None = None
        self._layout_pending = None

    def add(self, key: str, label: str) -> ttk.Frame:
        if key in self.tabs:
            self.select(key)
            return self.tabs[key].page
        page = ttk.Frame(self.pages)
        container = TabSurface(self.canvas, label, lambda: self.select(key),
                               lambda: self.close(key))
        container.apply_skin(self._skin)
        window = self.canvas.create_window((0, 0), anchor="nw", window=container)
        self.tabs[key] = Tab(label, page, container, window)
        self.select(key)
        self.schedule_reflow()
        return page

    def select(self, key: str):
        if key not in self.tabs:
            return
        self.hide_current_page()
        self.active = key
        if self.on_select is not None:
            self.on_select(key)
        self.tabs[key].page.pack(fill="both", expand=True)
        self.update_styles()
        self.update_menu()
        self.schedule_reflow()

    def hide_current_page(self):
        if self.active is not None and self.active in self.tabs:
            self.tabs[self.active].page.pack_forget()
        else:
            self.home.pack_forget()

    def update_styles(self):
        self.home_tab.set_active(self.active is None)
        for key, tab in self.tabs.items():
            tab.container.set_active(key == self.active)

    def apply_skin(self, skin: Palette):
        self._skin = skin
        self.canvas.configure(background=skin.surface_alt)
        self.home_tab.apply_skin(skin)
        for key, tab in self.tabs.items():
            tab.container.apply_skin(skin)

    def show_home(self):
        self.hide_current_page()
        self.active = None
        self.home.pack(fill="both", expand=True)
        self.update_styles()
        self.update_menu()

    def rename(self, key: str, label: str):
        tab = self.tabs.get(key)
        if tab is None or tab.label == label:
            return
        container = TabSurface(self.canvas, label, lambda: self.select(key),
                               lambda: self.close(key))
        container.apply_skin(self._skin)
        container.set_active(key == self.active)
        self.canvas.itemconfigure(tab.window, window=container)
        tab.container.destroy()
        tab.container = container
        tab.label = label
        self.update_menu()
        self.schedule_reflow()

    def close(self, key: str):
        tab = self.tabs.get(key)
        if tab is None:
            return
        order = list(self.tabs)
        index = order.index(key)
        self.canvas.delete(tab.window)
        tab.container.destroy()
        tab.page.destroy()
        del self.tabs[key]
        if self.on_close is not None:
            self.on_close(key)
        if self.active == key:
            self.active = None
            remaining = list(self.tabs)
            if remaining:
                self.select(remaining[max(0, index - 1)])
            else:
                self.show_home()
        self.update_menu()
        self.schedule_reflow()

    def update_menu(self):
        if self.tab_menu is None:
            return
        self.tab_menu.delete(0, "end")
        if not self.tabs:
            self.tab_menu.add_command(label="No open tabs", state="disabled")
        for key, tab in self.tabs.items():
            self.tab_menu.add_command(label=("● " if key == self.active else "    ") + tab.label,
                                      command=lambda k=key: self.select(k))

    def set_mode(self, mode: str):
        if mode not in ("wrap", "scroll"):
            raise ValueError("Invalid tab overflow mode.")
        self.mode = mode
        self.canvas.xview_moveto(0)
        self.schedule_reflow()

    def schedule_reflow(self):
        if self._layout_pending is None:
            self._layout_pending = self.after_idle(self.reflow)

    def reflow(self, _event=None):
        if self._layout_pending is not None:
            self.after_cancel(self._layout_pending)
            self._layout_pending = None
        if not self.tabs:
            self.canvas.configure(height=1, scrollregion=(0, 0, 1, 1))
            self.scroll.pack_forget()
            return
        entries = list(self.tabs.values())
        widths = [tab.container.winfo_reqwidth() for tab in entries]
        height = max(tab.container.winfo_reqheight() for tab in entries)
        available = max(1, self.canvas.winfo_width())
        positions = tab_positions(widths, available, self.mode == "wrap")
        extent = 1
        for tab, width, (row, x) in zip(entries, widths, positions):
            self.canvas.coords(tab.window, x, row * (height + 4))
            extent = max(extent, x + width)
        total_h = (positions[-1][0] + 1) * (height + 4)
        self.canvas.configure(height=total_h, scrollregion=(0, 0, extent, total_h))
        # A single label wider than the viewport must remain reachable even in wrap mode.
        if extent > available:
            self.scroll.pack(fill="x")
        else:
            self.scroll.pack_forget()
            self.canvas.xview_moveto(0)
        if self.mode == "scroll" and self.active:
            active_index = list(self.tabs).index(self.active)
            x = positions[active_index][1]
            left = self.canvas.canvasx(0)
            if x < left:
                self.canvas.xview_moveto(x / extent)
            elif x + widths[active_index] > left + available:
                self.canvas.xview_moveto(max(0, x + widths[active_index] - available) / extent)

    def destroy(self):
        if self._layout_pending is not None:
            self.after_cancel(self._layout_pending)
            self._layout_pending = None
        super().destroy()
