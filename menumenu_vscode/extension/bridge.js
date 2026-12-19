"use strict";

const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
const commands = require("./commands.json");
const allowed = new Set(commands.map(command => command.id));
const VERSION = 1;
const START = "menumenu.startBridge";
const RELOAD = "workbench.action.reloadWindow";

function createSession(active = false, prepareProviders = null) {
    return { active, reloading: false, prepareProviders, preparing: null };
}

function startSession(session) {
    session.active = true;
    // Extension activation can be slow. Acknowledge Start Bridge immediately;
    // existing commands remain usable while optional providers activate.
    if (session.prepareProviders && !session.preparing) {
        session.preparing = Promise.resolve()
            .then(() => session.prepareProviders())
            .catch(error => console.error("MenuMenu provider preparation:", error instanceof Error ? error.message : String(error)))
            .finally(() => { session.preparing = null; });
    }
}

function privateDirectory(directory) {
    const info = fs.lstatSync(directory);
    return info.isDirectory() && info.uid === process.getuid() && !(info.mode & 0o077);
}

async function handleRequest(api, request, session) {
    const success = fields => ({ version: VERSION, ok: true, ...fields });
    const failure = message => ({ version: VERSION, ok: false, message });
    if (!request || request.version !== VERSION) return failure("Unsupported protocol version.");
    const keys = Object.keys(request).sort().join(",");
    try {
        if (request.op === "status" && keys === "op,version") {
            const state = session.reloading ? "reloading" : session.active ? "active" : "ready";
            let enabled = [];
            if (state === "ready") {
                enabled = [START];
            } else if (state === "active") {
                const current = await api.getCommands(true);
                enabled = current.filter(id => allowed.has(id) && id !== START);
            }
            return success({ enabled, bridge_state: state,
                ...(state === "active" && session.preparing ? { preparing_providers: true } : {}) });
        }
        if (request.op === "invoke" && keys === "id,op,version" && allowed.has(request.id)) {
            if (session.reloading) return failure("VS Code is reloading.");
            if (request.id === START) {
                startSession(session);
                return success({ message: "MenuMenu bridge started." });
            }
            if (!session.active) return failure("Start the bridge first.");
            const current = await api.getCommands(true);
            if (session.reloading || !session.active) return failure("Bridge is not active.");
            if (!current.includes(request.id)) return failure("Command unavailable.");
            if (request.id === RELOAD) {
                // Send acceptance before invoking a command that tears down
                // this very connection. This is not an execution confirmation.
                session.reloading = true;
                return success({
                    message: "Reload requested. Wait for Bridge ready, then start the bridge.",
                    afterReply: async () => {
                        try {
                            await api.executeCommand(RELOAD);
                        } catch (error) {
                            console.error("MenuMenu reload failed:", error);
                        } finally {
                            session.reloading = false;
                        }
                    }
                });
            }
            await api.executeCommand(request.id);
            return success({ message: "VS Code command executed." });
        }
        return failure("Unknown or unsupported request.");
    } catch (_) {
        return failure("VS Code command or request failed.");
    }
}

async function startBridge(api, runtime = process.env.XDG_RUNTIME_DIR, session = createSession()) {
    if (!runtime || !privateDirectory(runtime)) {
        throw new Error("A private XDG_RUNTIME_DIR is required.");
    }
    const directory = fs.mkdtempSync(path.join(runtime, "menumenu-vscode-"));
    const endpoint = path.join(directory, "bridge.sock");
    const sockets = new Set();
    const cleanup = () => {
        try { fs.rmSync(directory, { recursive: true, force: true }); } catch (_) { /* best effort */ }
    };

    const server = net.createServer(socket => {
        sockets.add(socket);
        socket.on("close", () => sockets.delete(socket));
        socket.on("error", () => socket.destroy());
        socket.setTimeout(2000, () => socket.destroy());
        let data = Buffer.alloc(0);
        let handled = false;
        const reply = ({ afterReply, ...response }) => {
            if (socket.destroyed) {
                if (afterReply) session.reloading = false;
                return;
            }
            let dispatched = false;
            if (afterReply) {
                socket.once("close", () => {
                    if (!dispatched) session.reloading = false;
                });
            }
            socket.end(JSON.stringify(response) + "\n", () => {
                if (afterReply) {
                    dispatched = true;
                    void afterReply();
                }
            });
        };
        socket.on("data", async chunk => {
            if (handled) return;
            if (data.length + chunk.length > 8192) { handled = true; socket.destroy(); return; }
            data = Buffer.concat([data, chunk]);
            const newline = data.indexOf(10);
            if (newline < 0) return;
            handled = true;
            try {
                const request = JSON.parse(data.subarray(0, newline).toString("utf8"));
                reply(await handleRequest(api, request, session));
            } catch (_) {
                reply({ version: VERSION, ok: false, message: "Invalid JSON request." });
            }
        });
    });
    try {
        await new Promise((resolve, reject) => {
            server.once("error", reject);
            server.listen(endpoint, () => {
                server.removeListener("error", reject);
                resolve();
            });
        });
        fs.chmodSync(endpoint, 0o600);
    } catch (error) {
        server.close();
        cleanup();
        throw error;
    }
    let closed = false;
    const close = () => {
        if (closed) return;
        closed = true;
        for (const socket of sockets) socket.destroy();
        server.close();
        cleanup();
    };
    server.on("error", close);
    return { endpoint, close };
}

module.exports = { startBridge, handleRequest, createSession, startSession };
