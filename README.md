# Huion Tablet Manager

**1.0.0** · [Polski](README.pl.md)

A GTK 4 / Libadwaita configuration utility for the Huion Kamvas Pro 20 (GT1901, USB `256c:006e`) on GNOME. Created by Waldemar Hawro (it-sensei.pl), with implementation assistance from ChatGPT (OpenAI).

## Screenshots

![Dynamic overview](docs/screenshots/overview.png)

[Gallery / Galeria](docs/screenshots/README.md)

## Features

- Monitor mapping, pen pressure curve and pressure test, pen button settings.
- Native GNOME button handling or extended handling: 16 buttons across eight Shift/Ctrl/Alt layers.
- Touch-strip scrolling, zoom, volume, shortcuts and other actions; both strips share assignments because their reports are identical.
- Named profiles, JSON import/export, application templates, global profile-management layer and quick profile chooser.
- Dynamic assignment overview, Polish/English UI, diagnostics and background operation with on-demand GUI.

## Compatibility

Tested by the author on Ubuntu 26.04.1 LTS, GNOME 50 / Wayland, kernel 7.0.0-44, DIGImend 13, libinput 1.31.1 and GT1901. Other distributions, tablet models, X11 and stock kernel drivers are not validated. This is not a driver installer. It does not replace GNOME or modify udev rules. One installing user per machine; installed configuration uses `~/.config/huion-tablet-manager/`.

## Install or update

Extract the trusted release archive, open a terminal in its directory and run:

```sh
sudo bash install.sh
```

The installer uses apt, installs root-owned files in `/opt/huion-tablet-manager`, creates two systemd services and a narrowly scoped Polkit rule, and adds a launcher and user autostart. Open Huion Tablet Manager from the application menu. Enable the backends under Tablet → Device handling as needed. Updates stop installed processes, preserve profiles, back up installed files and restore previously active services. A subsequent login starts the background manager and services. Do not run the GUI as root.

Uninstall:

```sh
sudo bash /opt/huion-tablet-manager/uninstall.sh
```

Profiles, configuration, dconf backups and existing GNOME settings are retained. Dependencies are not removed. See [User guide](User-guide.txt) and [Security](SECURITY.md).

## Performance

Author's local idle measurements (0.7.1 vs 0.7.5, after repeated GUI use and closure):

| Metric | Before | After | Reduction |
|---|---:|---:|---:|
| CPU (% of one logical CPU) | 11.0 | 1.2 | 89.1% |
| RSS (MiB, summed) | 213.78 | 91.26 | 57.3% |
| PSS (MiB) | 107.22 | 54.98 | 48.7% |
| USS (MiB) | 87.49 | 50.48 | 42.3% |

These are short local measurements, not cross-platform benchmarks or new measurements of 0.9. Summed RSS includes shared pages. On-demand windows take roughly one second longer to appear in the author's informal observation.

## Limitations and roadmap

Extended mode intercepts physical pad events; application-defined native actions are not available in that mode. Shortcuts depend on the focused application. Automatic application profiles and additional tablet models are deferred until after 1.0. See [release checklist](docs/RELEASE-CHECKLIST.md).

## License

Licensed under GPL-3.0-only. See [LICENSE](LICENSE). Independent project; not affiliated with Huion.
