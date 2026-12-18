# TASK-071 — Visual skins and README hero

**Status: PASS.** A centralized visual skin layer with live-selectable Midnight (dark) and
Daylight (light) palettes is implemented and tested (80/80 GUI tests OK), actual styled UI
screenshots and a widescreen README hero were produced, and both implementation and README
branches are pushed normally. `main`, `feature/core-prototype`, live owner windows/configs,
trust and installed watcher were untouched.

## 1. Implementation branches and SHAs

- **Implementation:** `feature/visual-skins` from exact pin
  `3505d40c4f3f4d58cc93548fc4e7ab0580d94dad`, exact commit
  **`875814f50fb1f23e214dc2d61abcf210f0544aad`** (normal push).
- **README docs branch:** `docs/readme-hero` prepared from current `main`
  (`8a3b3f57a8e15273f5c43cf9fb21647caf430bef`), exact commit
  **`31185afb1da906dbb7f99ec9bc1e00674d8b0811`** — contains only reviewed
  `assets/readme-hero.png` and the updated introductory `README.md` placing the image with alt
  text at the beginning, before long prose. `main` itself was not changed.

## 2. Visual design implemented

- New `menumenu/skins.py` is a reusable visual layer completely separate from core/adapter
  models, panel documents and the audio `menumenu/theme.py` (music playback preserved,
  including its red dot button). It holds `Palette` tokens (backgrounds/surfaces, foreground,
  muted, accent/accent-foreground, border, selection, hover, disabled, input, danger), typography
  (DejaVu Sans 10/9/11/18), spacing and ttk widget styles, plus tab-surface and menu/status
  styling; adding a skin is a new `Palette` entry in `SKINS`.
- **Midnight (dark)** uses deep slate surfaces, blue-grey borders, cyan-teal accents for active
  tabs/focus/section headings and muted disabled text. **Daylight (light)** uses cool white
  surfaces, slate text, deep teal accents and tinted selection. Both style Home, hierarchical
  catalog/tree, personal panels, Designer/live preview, dialogs, tabs, scrollbars and status
  bar, including enabled/disabled/connected states.
- **Live switch:** **☰ → View → Visual skin → Midnight / Daylight** applies immediately to all
  open screens without restart and sets a status message. Choice persists in the small UI
  preferences file independently of the panel document; existing `tab_overflow` preference is
  preserved and malformed preferences fall back safely. `File → New personal panel…` collision
  safety, navigation, keyboard access and all TASK-068/069 behavior remain intact.

## 3. Screenshots, hero and tests

- Actual UI captures (isolated private Xvfb, illustrative sanitized demo content, no personal
  data) are under `assets/screenshots/`: dark and light × Home (1400×850), VS Code catalog
  (1400×850), personal panel (1400×850 and 900×600), Designer/Live preview (1120×610). Visual
  inspection confirmed dark/light surfaces match consistently, text is readable, controls fit
  without clipping at second-monitor and smaller 900×600 sizes, disabled actions are visible
  distinct, and the Designer preview is inert and unclipped; canvases/lists now use skin
  backgrounds rather than old light placeholders.
- **README hero:** `assets/readme-hero.png` (1640×520, ~68 KB optimized PNG) is a widescreen
  composition of the two actual panel captures, clearly labeled “Midnight skin — actual
  MenuMenu panel capture” / “Daylight skin — actual MenuMenu panel capture”, with the project
  tagline; no invented UI, fake functions or proprietary assets. It appears with alt text at
  the beginning of the feature README and the `docs/readme-hero` README.
- **Tests:** new `tests/test_skins.py` (3 tests) covers distinct coherent palettes, skin
  persistence independent of panel bytes and alongside tab preference/malformed fallback, live
  switching with root/tab/status/Home/panel/catalog/About/theme-button checks and restart
  persistence; updated the old hardcoded active-tab colour assertion to the default skin token
  and preserved the red music-theme dot expectation. Full isolated Xvfb suite with
  `MENUMENU_REQUIRE_DISPLAY=1`: **`Ran 80 tests in 1.860s, OK`** (0 failures/errors/skips).
  Headless demo exited **0** printing `Running`, `Completed`, `Idle`.

## 4. Limits

Presentation-only slice: no core taxonomy rewrite or task-oriented multi-placement command
catalog yet; custom user-editable palettes are not included (add a `Palette` entry); Home
remains intentionally sparse and a future visual pass can add richer card composition. All
screenshots are actual UI captures at the listed window sizes; no real-user/private desktop was
captured. Audio theme playback behavior is unchanged.
