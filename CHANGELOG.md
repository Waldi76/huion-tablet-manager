# Changelog

## 1.0.0 - First public release

- GPL-3.0-only approved by the author.
- Release metadata and real-device screenshots; no functional changes from 0.9.4.
- Forced update rollback and session restart verified on the supported hardware.

## 0.9.4 - Update rollback

- Restore the previously running session manager after rollback.
- Report failed restoration operations and retain the backup.

## 0.9.3 — Security overhead optimization

- Cache account group membership for the lifetime of each backend (restart after group changes).
- Batch strip configuration metadata checks under one unprivileged credential scope.
- Avoid duplicate button configuration and idle help socket metadata checks.
- Preserve validation and unprivileged IPC.

## 0.9.2 — UI polish

- Reserve sufficient width for localized touch-strip function names without rearranging settings.

## 0.9.1 — security hardening

- User-credential filesystem checks and nonblocking IPC; reject symlink endpoints and non-owned configuration files.
- Validate management assignments and profile structure; suppress actions on malformed backend configuration.
- Include user autostart in update rollback; replace autostart atomically.

## 0.9 — pre-release
- Bilingual repository documentation, proposed GPL-3.0-only license, contribution and security guidance, release checklist and preliminary review.
- Version metadata updated; runtime functionality retained from 0.8.6.

## 0.8–0.8.6
- Polish/English gettext interface, language preference, translated guides and diagnostics.
- Empty gettext key handling, improved layer selectors, layout and author information.

## 0.7–0.7.5
- Installer, uninstaller, systemd/Polkit integration, autostart and in-place updates.
- Reduced idle polling; independent session manager and on-demand GUI; improved icon and helper windows.

## 0.6–0.6.2
- Eight strip layers, additional actions, global profile-management strip layer.

## 0.5–0.5.3
- Background operation, backend controls, extended actions and diagnostics.

## 0.4–0.4.9.1
- Named profiles, import/export, templates, eight button layers, layer swaps, quick chooser and dynamic assignment overview.

## 0.3–0.3.1
- Pressure curve editor, pressure test and expanded help.

## 0.1–0.2.3
- Initial GTK panel, GNOME settings integration and touch-strip backend; dual HID interface handling for USB reconnection.
