# Preliminary source review — 0.9

Scope: inspection of 0.8.6 installer, service definitions, safe configuration reader, session coordinator and selected backend code. This is not a comprehensive security audit. Runtime code is unchanged in 0.9 except version metadata.

Observed safeguards: root-owned installed code, restricted service management rule, user-credential configuration reads, bounded regular-file reads, atomic JSON writes, no physical keyboard grab, no shell invocation for configured shortcuts, user-owned session coordinator, rollback of installed files on update failure.

Open findings before 1.0:

- High priority: root backends send datagrams to user-controlled filesystem socket paths and perform some root-context stat/existence checks. Review peer/path ownership, symlink handling and privilege separation; consider sending as the installing user. Do not assume the current filesystem restrictions eliminate all local attack paths.
- High priority: validate malformed management-layer and profile JSON comprehensively; several code paths assume expected structure. Verify safe failure and recovery without stuck input or restart loops.
- Medium: update rollback does not include the user autostart file in its backup list; test failure recovery and restore behavior. Existing rollback asks the user to relaunch the previous panel.
- Medium: fresh installation and update need failure-path tests, including missing dependencies and partially installed files. Test on a clean supported Ubuntu VM and actual hardware.
- Medium: installed configuration uses standard ~/.config, one user, fixed model and GNOME schemas. Document rather than claim broader portability.
- Medium: check third-party provenance and author approval of GPL-3.0-only before publication. Review all template shortcuts and documentation against supported application versions.
- Documentation: legacy manual strip-backend example is for development only; avoid running it concurrently with installed service.

No fixes to these findings are claimed in this documentation release. Resolve or explicitly assess release-blocking findings before 1.0.

## 0.9.1 follow-up
Root backend config stat and datagram sends now run with the installing user's effective credentials. Final config symlinks and non-owned files are rejected; socket ownership/type/mode checked, sends nonblocking. Management actions restricted to known commands and UUID hex IDs; malformed management disables backend actions. Profile database structure checked before use; GNOME schema validation remains at activation. Autostart content included in update rollback and replaced atomically as user. Existing configuration is not migrated to a new format.

Verified locally: Python compilation, Bash syntax, actual effective-UID config read and Unix datagram send as nobody, rejection of symlink config and public socket, structural validation using an evdev stub. Not verified: GTK, physical input, actual systemd/Polkit services, forced installer failure, performance. Root backends still retain necessary privileges; this is not a complete audit. GUI recovery from corrupt profiles is limited; preserve backups and repair configuration before editing. Multi-user support and provenance review remain open.

## 0.9.4 follow-up
The author verified forced update failure, matching file checksums, both active services and automatic session-manager restart, followed by functional checks on GT1901. License approved. Independent audit, clean VM and provenance review remain unverified.
