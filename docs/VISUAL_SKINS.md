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

The README's stacked Midnight/Daylight screenshots are fresh 1000×800 captures from the actual
running MenuMenu application, using identical populated content and layout in both skins with
isolated, realistic, non-sensitive demonstration data:

- Midnight — `assets/screenshots/menumenu-midnight-1000x800.png`
- Daylight — `assets/screenshots/menumenu-daylight-1000x800.png`

Both show the same **Hermes Control Room** personal panel (live status, usage/context
metrics and context utilization) at the 1000×800 reference size. Additional 0.3.0 captures for
the Hermes Agent dashboard and new-session dialog live in
[menumenu_hermes/README.md](../menumenu_hermes/README.md); VS Code personal panel and catalog
search captures live in [menumenu_vscode/README.md](../menumenu_vscode/README.md). Brand artwork
used by About and the README lives under `menumenu/assets/branding/`: the reusable
`menumenu-logo.svg` master, antialiased `menumenu-logo.png` and `@2x` variants, and the
antialiased red theme dot (`theme-dot.svg`, `theme-dot.png`, `theme-dot@2x.png`).

Legacy captures under `assets/screenshots/` (1400×850 / 900×600 / 1120×610 Home, catalog,
panel, designer and editor views plus `assets/readme-hero.png`) were produced before the
1000×800 README refresh and are retained only for historical reference; new documentation and
README references should use the current 1000×800 pair.

## Limits

The skin layer changes presentation only and remains independent of the task-oriented command
catalog and its multiple placements. The Designer preview is intentionally inert. Custom user palettes are not
editable yet; adding a skin currently means adding a `Palette` entry.
