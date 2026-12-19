"use strict";
const vscode = require("vscode");
const { startBridge, createSession, startSession } = require("./bridge");
const { prepareSSHProviders } = require("./providers");

let bridge;
let opening;
const session = createSession(false, () => prepareSSHProviders(vscode.extensions));

async function ensureListener() {
    if (bridge) return bridge;
    if (!opening) {
        opening = startBridge(vscode.commands, undefined, session)
            .then(result => { bridge = result; return result; })
            .finally(() => { opening = undefined; });
    }
    return opening;
}

async function activate(context) {
    context.subscriptions.push(
        vscode.commands.registerCommand("menumenu.startBridge", async () => {
            try {
                await ensureListener();
                startSession(session);
                vscode.window.showInformationMessage("MenuMenu bridge started for this window.");
            } catch (error) {
                vscode.window.showErrorMessage("MenuMenu bridge: " + error.message);
            }
        }),
        vscode.commands.registerCommand("menumenu.stopBridge", () => {
            session.active = false;
            vscode.window.showInformationMessage("MenuMenu bridge stopped. Start Bridge remains available.");
        })
    );
    // The local lifecycle endpoint is available after startup, but regular
    // editor commands remain disabled until the user explicitly starts it.
    try {
        await ensureListener();
    } catch (error) {
        console.error("MenuMenu lifecycle listener:", error.message);
    }
}

async function deactivate() {
    session.active = false;
    if (opening) {
        try { await opening; } catch (_) { /* already failed */ }
    }
    if (bridge) bridge.close();
    bridge = undefined;
}
module.exports = { activate, deactivate };
