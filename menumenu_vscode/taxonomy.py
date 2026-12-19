"""Task-oriented default taxonomy for the declared VS Code actions.

Presentation data only: no bridge permission or capability is added here. Networking > SSH
is an intentionally empty future-discovery category and contains no fabricated command IDs.
"""

_CATEGORIES = [
    ("editor-files", "Editor & Files", None),
    ("editor-files-files", "Files", "editor-files"),
    ("navigation-search", "Navigation & Search", None),
    ("nav-explorer", "Explorer", "navigation-search"),
    ("nav-search", "Search", "navigation-search"),
    ("version-control", "Version Control", None),
    ("build-debug", "Build & Debug", None),
    ("build-debug-run", "Run & Debug", "build-debug"),
    ("terminal", "Terminal", None),
    ("terminal-integrated", "Integrated Terminal", "terminal"),
    ("workspace-appearance", "Workspace & Appearance", None),
    ("workspace-panels", "Panels", "workspace-appearance"),
    ("workspace-window", "Window", "workspace-appearance"),
    ("workspace-appearance-look", "Appearance", "workspace-appearance"),
    ("workspace-extensions", "Extensions", "workspace-appearance"),
    ("preferences", "Preferences", None),
    ("preferences-look", "Appearance", "preferences"),
    ("menumenu-connection", "MenuMenu / Connection", None),
    ("networking", "Networking", None),
    ("networking-ssh", "SSH", "networking"),
]

_PLACEMENTS = [
    ("p-reload-window", "workspace-window", "workbench.action.reloadWindow"),
    ("p-new-file", "editor-files-files", "workbench.action.files.newUntitledFile"),
    ("p-explorer", "nav-explorer", "workbench.view.explorer"),
    ("p-explorer-panels", "workspace-panels", "workbench.view.explorer"),
    ("p-search", "nav-search", "workbench.view.search"),
    ("p-search-panels", "workspace-panels", "workbench.view.search"),
    ("p-scm", "version-control", "workbench.view.scm"),
    ("p-debug", "build-debug-run", "workbench.view.debug"),
    ("p-extensions", "workspace-extensions", "workbench.view.extensions"),
    ("p-toggle-sidebar", "workspace-appearance-look", "workbench.action.toggleSidebarVisibility"),
    ("p-zen", "workspace-appearance-look", "workbench.action.toggleZenMode"),
    ("p-zoom-in", "workspace-appearance-look", "workbench.action.zoomIn"),
    ("p-zoom-out", "workspace-appearance-look", "workbench.action.zoomOut"),
    ("p-zoom-reset", "workspace-appearance-look", "workbench.action.zoomReset"),
    ("p-zoom-reset-editor", "editor-files", "workbench.action.zoomReset"),
    ("p-terminal", "terminal-integrated", "workbench.action.terminal.toggleTerminal"),
    ("p-terminal-panels", "workspace-panels", "workbench.action.terminal.toggleTerminal"),
    ("p-panel-terminal", "terminal-integrated", "workbench.action.togglePanel"),
    ("p-panel-workspace", "workspace-panels", "workbench.action.togglePanel"),
    ("p-settings", "preferences", "workbench.action.openSettings"),
    ("p-keybindings", "preferences", "workbench.action.openGlobalKeybindings"),
    ("p-theme", "preferences-look", "workbench.action.selectTheme"),
    ("p-theme-workspace", "workspace-appearance-look", "workbench.action.selectTheme"),
    ("p-start-bridge", "menumenu-connection", "menumenu.startBridge"),
]

VSCODE_TAXONOMY = {
    "schema": "menumenu_taxonomy_v1",
    "adapter_id": "vscode",
    "categories": [{"id": cid, "label": label, "parent_id": parent}
                   for cid, label, parent in _CATEGORIES],
    "placements": [{"id": pid, "category_id": category, "action_id": action}
                   for pid, category, action in _PLACEMENTS],
}
