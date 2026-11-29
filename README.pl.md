# Huion Tablet Manager

**1.0.0** · [English](README.md)

Panel GTK 4 / Libadwaita dla Huion Kamvas Pro 20 (GT1901, USB `256c:006e`) w GNOME. Autor, koncepcja i testy: Waldemar Hawro (it-sensei.pl). Współpraca przy implementacji: ChatGPT (OpenAI).

## Zrzuty ekranu

![Dynamic overview](docs/screenshots/overview.png)

[Gallery / Galeria](docs/screenshots/README.md)

## Funkcje

- Przypisanie monitora, krzywa nacisku i test pióra, konfiguracja przycisków pióra.
- Tryb natywny GNOME lub rozszerzony: 16 przycisków i osiem warstw Shift/Ctrl/Alt.
- Paski dotykowe: przewijanie, powiększanie, głośność, skróty i inne działania. Oba paski mają wspólne ustawienia, ponieważ wysyłają identyczne raporty.
- Profile, import i eksport JSON, szablony, globalna warstwa zarządzania profilami i szybki wybór profilu.
- Dynamiczny podgląd przypisań, język polski i angielski, diagnostyka, interfejs uruchamiany na żądanie.

## Zgodność

Testy autora: Ubuntu 26.04.1 LTS, GNOME 50 / Wayland, jądro 7.0.0-44, DIGImend 13, libinput 1.31.1 i GT1901. Inne dystrybucje, modele, X11 i sterowniki wbudowane w jądro nie zostały zweryfikowane. Program nie instaluje sterownika, nie zastępuje GNOME i nie zmienia reguł udev. Instalacja dla jednego użytkownika; konfiguracja w `~/.config/huion-tablet-manager/`.

## Instalacja i aktualizacja

Rozpakuj zaufane archiwum, otwórz terminal w jego katalogu i wykonaj:

```sh
sudo bash install.sh
```

Instalator korzysta z apt, zapisuje pliki w `/opt/huion-tablet-manager`, tworzy dwie usługi systemd, ograniczoną regułę Polkit, ikonę i autostart użytkownika. Uruchom program z menu aplikacji. Backendami zarządzaj w zakładce Tablet → Obsługa urządzenia. Aktualizacja zatrzymuje procesy, zachowuje profile, tworzy kopię plików instalacji i przywraca wcześniej aktywne usługi. Po ponownym zalogowaniu działa autostart. Nie uruchamiaj GUI jako root.

Odinstalowanie:

```sh
sudo bash /opt/huion-tablet-manager/uninstall.sh
```

Profile, konfiguracja, kopie dconf i ustawienia GNOME pozostają. Zależności nie są usuwane. Zobacz [instrukcję](Instrukcja-obslugi.txt) oraz [informacje o bezpieczeństwie](SECURITY.md).

## Wydajność

Pomiary autora w spoczynku, po wielokrotnym otwieraniu i zamykaniu GUI (0.7.1 → 0.7.5): CPU 11,0 → 1,2% jednego logicznego procesora; RSS 213,78 → 91,26 MiB; PSS 107,22 → 54,98 MiB; USS 87,49 → 50,48 MiB. Są to krótkie pomiary lokalne, nie nowe pomiary 0.9. RSS sumuje także pamięć współdzieloną. Okna otwierają się według orientacyjnej oceny autora około sekundy wolniej.

## Ograniczenia

Tryb rozszerzony przechwytuje przyciski tabletu, więc natywne funkcje definiowane przez aplikację nie są w nim dostępne. Skróty zależą od aktywnego programu. Automatyczne profile aplikacji i kolejne modele planowane są po 1.0.

## Licencja

Licencja GPL-3.0-only. Zobacz [LICENSE](LICENSE). Projekt niezależny od Huion.
