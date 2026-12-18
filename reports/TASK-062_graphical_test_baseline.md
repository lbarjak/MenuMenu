# TASK-062 — Full graphical test baseline

**Status: PASS.** All existing tests passed with no skips and the headless demo succeeded on
the pinned prototype, using an isolated private virtual display. No source or test file was
modified; no system package was installed; no real VS Code instance, user test workspace, or
desktop session was touched.

## 1. Tested source and isolation

- **Pinned source:** `feature/core-prototype` at
  **`f4595468d2a48572bcbe753b842718308e4fc0e4`**, checked out detached in a separate temporary
  clone. The existing development checkout remained clean and unchanged on the same commit;
  `main` and `feature/core-prototype` remote refs were not modified.
- **Environment:** system Python 3.14.4 (stdlib, Tk 8.6), `xauth` 1:1.1.2-1.1build1 already
  installed, Node.js v24.21.0 present for the existing bridge tests. Each run used fresh private
  temporary `HOME`, `TMPDIR`, `XDG_CONFIG_HOME`, `XDG_RUNTIME_DIR`, `XDG_CACHE_HOME`, and
  `XDG_DATA_HOME` directories (mode 0700, outside the repository), with no `DISPLAY` inherited.
- The owner's separate MenuMenu-Test workspace and running VS Code were left untouched; no real
  VS Code process was started, no package installation required root, and no network service or
  paid API was used.

## 2. Xvfb prerequisite and unprivileged isolated solution

- Initial TASK-061 prerequisite check: `Xvfb`/`xvfb-run` were **not installed**; `xauth` was
  present. `apt-get -s install --no-install-recommends xvfb` showed exactly **one new package**
  (`xvfb 2:21.1.22-1ubuntu1.3` from the already configured Ubuntu repository); all its
  dependencies were already installed, and no existing package would be removed or upgraded.
- System installation was unavailable to this unprivileged session: `sudo -n true` returned
  `sudo: interactive authentication is required`; no password prompt or privilege bypass was
  attempted.
- **Safe isolated unprivileged alternative used:** downloaded that single `xvfb` `.deb` package
  with the standard package manager into a private temporary directory and extracted it with
  `dpkg-deb -x` into an isolated private root. Nothing was installed into the system package
  database (`dpkg-query xvfb` still reports not installed); only the extracted
  `usr/bin/Xvfb` 2:21.1.22-1ubuntu1.3 and `usr/bin/xvfb-run` were placed first in the child
  `PATH`. All linked libraries were already present (`ldd` had no missing libraries). The
  private X server was started by `xvfb-run -a`, which also handled its own temporary auth
  cookie/display and shut down after the test run.

## 3. Executed commands and observed results

All commands were run from the pinned temporary checkout with the isolated environment above;
the extracted Xvfb directory was prepended to `PATH` for the GUI run.

1. Headless demo:

   ```bash
   python3 -m menumenu --headless-demo
   ```

   Exit **0**; output exactly:
   `Operation: Running`, `Operation: Completed`, `Operation: Idle`.

2. Full suite under the private virtual display:

   ```bash
   xvfb-run -a python3 -m unittest discover -s tests -v
   ```

   Exit **0**; **`Ran 68 tests in 1.406s` — `OK`**. Counts from verbose output:
   **68 executed, 68 passed, 0 failed, 0 errors, 0 skipped**. All 18 previously skipped
   `test_ui.UiTests` cases now executed and passed under Xvfb; all 32 `test_core`, 5
   `test_tabs`, 2 `test_theme`, and 11 `test_vscode` tests (including real Node/Unix-socket
   bridge transport and catalog/request tests) passed as well. No failure details to report;
   no test was masked or modified.

## 4. Repeatable future GUI regression command

With `xvfb` and `xauth` installed through the normal distribution package manager:

```bash
env -i PATH=/usr/bin:/bin HOME="$TMP/guard-home" TMPDIR="$TMP/guard-tmp" \
  XDG_CONFIG_HOME="$TMP/guard-config" XDG_RUNTIME_DIR="$TMP/guard-runtime" \
  XDG_CACHE_HOME="$TMP/guard-cache" XDG_DATA_HOME="$TMP/guard-data" \
  LANG=C.UTF-8 LC_ALL=C xvfb-run -a python3 -m unittest discover -s tests -v
```

The `guard-*` directories should be fresh private 0700 temporary directories so tests never
read or write a user profile. For an unprivileged host where installing `xvfb` is not possible,
the same isolated download-and-extract procedure works:

```bash
mkdir -p "$TMP/xvfb-pkg" "$TMP/xvfb-root"
(cd "$TMP/xvfb-pkg" && apt-get download xvfb)
dpkg-deb -x "$TMP/xvfb-pkg"/xvfb_*.deb "$TMP/xvfb-root"
PATH="$TMP/xvfb-root/usr/bin:/usr/bin:/bin" xvfb-run -a \
  python3 -m unittest discover -s tests -v
```

## 5. Publication

This report is the sole Hermes-changed file added directly on the pinned assignment branch
`task/062-graphical-test-baseline` at base commit
`5ef03c7c8ef78c08c7e3994790e3d2248f6a44fe`. No next task is auto-started; `main` and
`feature/core-prototype` remain unchanged.
