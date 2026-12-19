# Visual skins

MenuMenu ships a centralized visual layer (`menumenu/skins.py`) that is independent of the
adapter/core model, panel files and audio `menumenu/theme.py` playback. It supplies coherent
palettes, typography, spacing and ttk widget styles for every screen: Home, hierarchical
catalogs, personal panels, the designer/live preview, dialogs, tabs and status bar.

## Select a skin

Use **☰ → View → Visual skin → Midnight** or **Daylight**. The switch applies immediately to
all open screens without restart; the choice is saved in the small UI preferences file next to
the panel file, independently of the panel document. Existing tab-overflow preferences are
preserved. Invalid or missing preference values safely fall back to Midnight.

- **Midnight** (dark): deep slate surfaces, soft blue-grey borders, cyan-teal accent for active
  tabs, focus and section headings, clear muted disabled controls.
- **Daylight** (light): warm cool-white surfaces, slate typography, deep teal accent, tinted
  selection and restrained borders.

Both use DejaVu Sans with compact controls (10 pt base, 9 pt status/pagination text, 11 pt
section headings, bold 18 pt Home titles), consistent 12–16 px spacing and flat, restrained
borders. They aim at a dedicated second-monitor window and resize down cleanly to smaller
windows (tested at 1400×850, 900×600; Designer 1120×610). Navigation, keyboard access, audio
theme playback and all behavior are unchanged.

## Add a skin

Add a `Palette` instance in `menumenu/skins.py` to `SKINS` (tokens: background/surface/alternate
surface, foreground/muted, accent/accent-foreground, border/selection/hover, disabled, input
background, danger). The same token table drives ttk styles, tab surfaces, canvases, status
entry and menus; no screen-specific palette duplication is needed. Keep all text/background
pairs readable and ensure disabled states remain visibly distinct from enabled controls.

## Screenshots

Actual UI captures from isolated virtual displays with illustrative demo content (no personal
data) are stored under `assets/screenshots/`: dark/light × Home, VS Code catalog tree, personal
panel (1400×850 and 900×600), and Designer/Live preview (1120×610). `assets/readme-hero.png` is
a widescreen composition of the dark and light actual panel captures, explicitly labeled as
actual MenuMenu UI captures.

## Limits

The skin layer changes presentation only and remains independent of the task-oriented command
catalog and its multiple placements. The Designer preview is intentionally inert. Custom user palettes are not
editable yet; adding a skin currently means adding a `Palette` entry.
