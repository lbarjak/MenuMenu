"use strict";

// Explicit optional dependencies for the curated SSH catalogue. No enumeration,
// installation, enablement changes, native command execution, or SSH connections.
const SSH_PROVIDERS = [
    "ms-vscode-remote.remote-ssh",
    "ms-vscode.remote-explorer"
];

async function prepareSSHProviders(extensions, reportError = (id, error) =>
        console.error("MenuMenu optional provider:", id, error instanceof Error ? error.message : String(error))) {
    await Promise.all(SSH_PROVIDERS.map(async id => {
        try {
            const extension = extensions.getExtension(id);
            if (extension && !extension.isActive) {
                await extension.activate();
            }
        } catch (error) {
            // A missing/failing optional provider must never prevent built-in
            // commands or the independent provider from becoming available.
            reportError(id, error);
        }
    }));
}

module.exports = { prepareSSHProviders };
