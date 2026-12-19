#!/usr/bin/env bash
# Build the VSIX without installing anything into the user's VS Code.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source_dir="$root/menumenu_vscode/extension"
version="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$source_dir/package.json")"
name="menumenu-bridge-$version.vsix"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/extension" "$root/dist"
for file in package.json extension.js bridge.js providers.js commands.json README.md; do
    cp -- "$source_dir/$file" "$work/extension/$file"
done
cp -- "$root/LICENSE" "$work/extension/LICENSE"

(
    cd "$work/extension"
    npx --yes --package=@vscode/vsce@3.9.2 -- vsce package \
        --no-dependencies --allow-missing-repository --out "$work/$name"
)

# Validate archive integrity, extension identity and the exact shipped runtime.
python3 - "$work/$name" "$source_dir" "$root/LICENSE" <<'PY'
import json
import sys
from pathlib import Path
from zipfile import ZipFile

archive, source, license_file = map(Path, sys.argv[1:])
with ZipFile(archive) as package:
    assert package.testzip() is None, "corrupt VSIX"
    names = package.namelist()
    assert len(names) == len(set(names)), "duplicate ZIP entries"
    for required in ("[Content_Types].xml", "extension.vsixmanifest", "extension/package.json"):
        assert required in names, f"missing {required}"
    expected = json.loads((source / "package.json").read_text())
    actual = json.loads(package.read("extension/package.json"))
    for field in ("name", "publisher", "version", "engines", "main",
                  "extensionKind", "activationEvents", "contributes"):
        assert actual[field] == expected[field], f"manifest mismatch: {field}"
    assert (actual["publisher"], actual["name"]) == ("menumenu", "menumenu-bridge")
    for filename in ("extension.js", "bridge.js", "providers.js", "commands.json"):
        assert package.read("extension/" + filename) == (source / filename).read_bytes(), filename
    readmes = [p for p in names if p.lower() == "extension/readme.md"]
    assert len(readmes) == 1, "README missing or duplicated"
    readme = package.read(readmes[0]).decode("utf-8")
    assert "MenuMenu Bridge" in readme and "https://github.com/lbarjak/MenuMenu/" in readme, "README content missing"
    assert any(package.read(p) == license_file.read_bytes()
               for p in names if p in ("extension/LICENSE", "extension/LICENSE.txt")), "license missing"
    runtime = {p for p in names if p.startswith("extension/") and p.endswith((".js", ".json"))}
    assert runtime == {"extension/" + p for p in (
        "extension.js", "bridge.js", "providers.js", "commands.json", "package.json"
    )}, f"unexpected runtime files: {runtime}"
print(f"Verified package: {archive.name}")
PY

(
    cd "$work"
    sha256sum "$name" > "$name.sha256"
)
mv -- "$work/$name" "$work/$name.sha256" "$root/dist/"
printf 'Built %s\n' "$root/dist/$name"
