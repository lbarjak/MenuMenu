"""Native workspace with non-shrinking tabs and two overflow modes."""

from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk

from menumenu.tabs import tab_positions


@dataclass
class Tab:
    label: str
    page: ttk.Frame
    button: ttk.Button
    container: ttk.Frame
    window: int
    close_button: ttk.Button


class Workspace(ttk.Frame):
    """Owns pages; selecting a tab never recreates its content."""

    def __init__(self, parent, mode="wrap", on_close=None):
        super().__init__(parent)
        self.mode = mode
        self.on_close = on_close
        self.tabs: dict[str, Tab] = {}
        self.active: str | None = None
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        self.menu_button = ttk.Menubutton(bar, text="☰", style="MainMenu.TMenubutton")
        self.menu_button.pack(side="left", anchor="n")
        self.menu = tk.Menu(self.menu_button, tearoff=False)
        self.menu_button.configure(menu=self.menu)
        self.tab_menu = tk.Menu(self.menu, tearoff=False)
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
        self._layout_pending = None

    def add(self, key: str, label: str) -> ttk.Frame:
        if key in self.tabs:
            self.select(key)
            return self.tabs[key].page
        page = ttk.Frame(self.pages)
        container = ttk.Frame(self.canvas, style="Tab.TFrame")
        button = ttk.Button(container, text=label, command=lambda: self.select(key),
                            style="Tab.TButton")
        button.pack(side="left", fill="both")
        close_button = ttk.Button(container, text="×", width=2, command=lambda: self.close(key),
                                  style="Tab.TButton")
        close_button.pack(side="left", fill="y")
        window = self.canvas.create_window((0, 0), anchor="nw", window=container)
        self.tabs[key] = Tab(label, page, button, container, window, close_button)
        self.select(key)
        self.schedule_reflow()
        return page

    def select(self, key: str):
        if key not in self.tabs:
            return
        self.hide_current_page()
        self.active = key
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
        for key, tab in self.tabs.items():
            style = "ActiveTab.TButton" if key == self.active else "Tab.TButton"
            tab.container.configure(style="ActiveTab.TFrame" if key == self.active else "Tab.TFrame")
            tab.button.configure(style=style)
            tab.close_button.configure(style=style)

    def show_home(self):
        self.hide_current_page()
        self.active = None
        self.home.pack(fill="both", expand=True)
        self.update_styles()
        self.update_menu()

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
