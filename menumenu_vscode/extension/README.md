# MenuMenu Bridge

Connect MenuMenu's independent Linux desktop control panel to a local Visual Studio Code window.

Install the matching VSIX, reload VS Code, and explicitly run **MenuMenu: Start Bridge**. Run **MenuMenu: Stop Bridge** to disable command execution. The bridge uses private Unix sockets and a fixed command allowlist; it does not accept arbitrary shell commands. Use one VS Code window with the bridge loaded at a time.

[Installation, source and usage guide](https://github.com/lbarjak/MenuMenu/blob/main/menumenu_vscode/README.md)

Licensed under MIT.
