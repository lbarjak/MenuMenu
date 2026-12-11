"use strict";
const vscode = require("vscode");
const { startBridge } = require("./bridge");

let bridge;
let starting = false;

function stop() {
    if (bridge) bridge.close();
    bridge = undefined;
}

function activate(context) {
    context.subscriptions.push(
        vscode.commands.registerCommand("menumenu.startBridge", async () => {
            if (bridge || starting) return;
            starting = true;
            try {
                bridge = await startBridge(vscode.commands);
                vscode.window.showInformationMessage("MenuMenu bridge started for this window.");
            } catch (error) {
                vscode.window.showErrorMessage("MenuMenu bridge: " + error.message);
            } finally {
                starting = false;
            }
        }),
        vscode.commands.registerCommand("menumenu.stopBridge", () => {
            stop();
            vscode.window.showInformationMessage("MenuMenu bridge stopped.");
        })
    );
}

function deactivate() { stop(); }
module.exports = { activate, deactivate };
