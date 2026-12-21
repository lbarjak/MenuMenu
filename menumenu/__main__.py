"""MenuMenu command-line entry point."""

import argparse
from pathlib import Path

from menumenu import __version__
from menumenu.runtime import Runtime
from menumenu.simulator import Simulator, demo_panel


def main():
    parser = argparse.ArgumentParser(description="MenuMenu — Your applications. Your interface.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--panel", type=Path, help="Open a custom panel document.")
    parser.add_argument("--headless-demo", action="store_true", help="Exercise the simulator without a display.")
    args = parser.parse_args()
    if args.headless_demo:
        panel, simulator = demo_panel(), Simulator()
        runtime = Runtime(simulator)
        for control in ("start-button", "complete-button", "reset-button"):
            result = runtime.invoke(panel, control)
            print(result.message)
            if not result.ok:
                return 1
        return 0
    from menumenu.ui import launch
    from menumenu.adapter import Application
    from menumenu_hermes.adapter import HermesAdapter
    from menumenu_vscode.adapter import VSCodeAdapter
    applications = (
        Application("Visual Studio Code", VSCodeAdapter(),
                    "Open MenuMenu / MenuMenu: Start Bridge to start the VS Code connection. "
                    "To reload, open Workspace & Appearance / Window."),
        Application("Hermes Agent", HermesAdapter(),
                    "Local Hermes integration. Status and configuration are read-only; "
                    "the explicit model-selection actions confirm and verify persistent "
                    "default changes for new sessions. Running sessions and the gateway "
                    "are never restarted or switched."),
    )
    launch(args.panel, applications)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
