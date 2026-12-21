# MenuMenu v0.3.0 — Beyond VS Code

Release checklist. Mark items complete only after verification and record the commit, test result or remaining limitation. The release is not published yet.

## HERMES-008A — Project launch

- [ ] Verify a real XFCE Terminal launch in a separate test directory. Confirm the working directory, selected profile and independent session. Verify that the existing session and persistent defaults remain unchanged. Do not send a prompt for this smoke test.
- [ ] Check saved project reuse, duplicate protection and historical session resume in a disposable test profile. Distinguish terminal launch from confirmed session startup.
- [ ] Record owner acceptance and integration into develop.

## HERMES-009 — Skills, Tools and MCP

- [ ] Inspect the installed Hermes version and supported interfaces. Document which data is available offline and which changes affect future or running sessions.
- [ ] Provide separate, searchable Skills, Tools and MCP Servers sections. Keep optional controls inside each section and show results alongside the relevant actions.
- [ ] Show the target profile. Distinguish installed, configured, enabled and live states where supported. Display unknown state explicitly. Listing must not start servers, run tools, load third-party code or send prompts.
- [ ] Support individual enable/disable operations where Hermes offers a reliable interface. Confirm the target and scope, revalidate before applying, read back and report the verified outcome. Do not expose secrets, arguments, environment variables or raw server URLs.
- [ ] Test with isolated fixtures, both skins, resizing, empty and unavailable data, stale selections and failed operations. Record unsupported cases and owner feedback.

## Release verification

- [ ] Review adapter isolation, configuration changes, privacy, background operations and GUI responsiveness. Review the deferred HERMES-007A findings.
- [ ] Run the full regression suite and exercise VS Code commands, existing personal panels, search and the packaged bridge.
- [ ] Test clean Linux installation and upgrade from v0.2.0 with existing preferences. Check operation without Hermes installed.
- [ ] Refresh README, screenshots, installation steps and release notes. Keep the optional-complexity principle in the public README.
- [ ] Reconcile develop and main, verify CI on the release candidate, and record final owner acceptance before tagging v0.3.0. Follow the [branch lifecycle](BRANCH_LIFECYCLE.md) after integration.
