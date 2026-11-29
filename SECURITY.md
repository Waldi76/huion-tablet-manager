# Security / Bezpieczeństwo

Release 1.0.0. No independent security audit has been completed.

The GUI and session coordinator run as the desktop user. Two root services access evdev, hidraw and uinput to implement tablet actions. They do not grab the physical keyboard; they query modifier state. The pad is grabbed in extended mode. Root configuration reads use the installing user's effective filesystem credentials and a 1 MiB regular-file limit. Configuration can trigger synthetic keyboard and mouse input in the active desktop: import only trusted profiles. Systemd restricts filesystem writes, privileges and socket families; Polkit permits only start/stop of the two named units by the active local installing user. These measures are not a complete sandbox.

Install only trusted source archives: the installer executes with sudo. Do not grant broad input-group access or change device permissions to work around errors. Diagnostic reports omit serial numbers and profile/shortcut data, but review them before sharing.

Report suspected vulnerabilities privately to the maintainer through a private channel agreed with the maintainer; no public security contact or response SLA has yet been established. Do not post exploit details or private configuration in public issues.

PL: GUI działa z uprawnieniami użytkownika, a dwa backendy z uprawnieniami root. Odczytują urządzenia wejściowe i generują zdarzenia klawiatury/myszy. Importuj tylko zaufane profile i instaluj wyłącznie zaufane archiwa. Raport przed udostępnieniem sprawdź samodzielnie. Zgłoszenia bezpieczeństwa przekazuj prywatnie autorowi; kanał kontaktowy wymaga ustalenia przed publikacją.

See docs/REVIEW.md for preliminary findings and remaining release gates.
