"use strict";

const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
const commands = require("./commands.json");
const allowed = new Set(commands.map(command => command.id));
const VERSION = 1;

function privateDirectory(directory) {
    const info = fs.lstatSync(directory);
    return info.isDirectory() && info.uid === process.getuid() && !(info.mode & 0o077);
}

async function handleRequest(api, request) {
    const success = fields => ({ version: VERSION, ok: true, ...fields });
    const failure = message => ({ version: VERSION, ok: false, message });
    if (!request || request.version !== VERSION) return failure("Unsupported protocol version.");
    const keys = Object.keys(request).sort().join(",");
    try {
        if (request.op === "status" && keys === "op,version") {
            const current = await api.getCommands(true);
            return success({ enabled: current.filter(id => allowed.has(id)) });
        }
        if (request.op === "invoke" && keys === "id,op,version" && allowed.has(request.id)) {
            const current = await api.getCommands(true);
            if (!current.includes(request.id)) return failure("Command unavailable.");
            await api.executeCommand(request.id);
            return success({ message: "VS Code command executed." });
        }
        return failure("Unknown or unsupported request.");
    } catch (_) {
        return failure("VS Code command or request failed.");
    }
}

async function startBridge(api, runtime = process.env.XDG_RUNTIME_DIR) {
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
        const reply = response => {
            if (!socket.destroyed) socket.end(JSON.stringify(response) + "\n");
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
                reply(await handleRequest(api, request));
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

module.exports = { startBridge, handleRequest };
