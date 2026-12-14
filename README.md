# IPTV MAC Tester

Prüft IPTV-Portale serverseitig per Stalker/Ministra-Handshake. Ein Eintrag gilt
als funktionierend, wenn das Profil gültig ist, Sender vorhanden sind und
FFmpeg ein Foto aus einem Live-Stream aufnehmen kann.

➡️ [Zur Seite öffnen](https://cybercrank187.github.io/iptv-mac-tester/)

## Nutzung

1. Liste auf der Webseite als Datei auswaehlen oder direkt einfuegen
2. Mit **"Liste hochladen und testen"** wird die Liste direkt an den Azure-Upload-Dienst gesendet
3. Kein GitHub-Konto und kein Repository-Schreibzugriff sind fuer Benutzer erforderlich
4. Die Liste wird im privaten Azure Blob Storage gespeichert und nach 24 Stunden automatisch geloescht
5. Nach Abschluss erscheinen nur die Treffer des aktuellen Tests auf der Ergebnisseite; bei einem neuen Test wird diese Ansicht geleert
6. Funktionierende MACs koennen als **TXT** oder **JSON** heruntergeladen werden
7. Der gespeicherte Pool bleibt im Admin-Bereich verfuegbar

## Als Android-App installieren

Die Webseite ist als installierbare PWA eingerichtet. Oeffne sie in Chrome auf
Android und waehle **App installieren** (oder im Browser-Menue **App installieren** /
**Zum Startbildschirm hinzufuegen**). Die Oberflaeche kann offline geoeffnet
werden; Uploads und Live-Tests benoetigen weiterhin eine Internetverbindung.

Unterstuetzte Formate:

- Einfaches Format: erste Zeile Portal, danach eine MAC-Adresse pro Zeile
- Block-Format aus IPTV-Scanner-Hits-Dateien
- Pipe-Format: `MAC|Portal|Laufzeit`

## Testmodus

| Modus | Max. Sender pro MAC | Start |
|-------|----------------|-------|
| Normal (Standard) | 3 | automatisch nach jedem Azure-Upload |
| Intensiv | 15 | manueller Administratorlauf mit aktiviertem `intensive` |

In beiden Modi werden die Kandidaten gleichmaessig ueber die Kanalliste verteilt.
Sobald ein Foto aus einem Live-Stream gelingt, gilt der Eintrag als funktionierend.

## Ergebnisdateien

Alle Ergebnisse liegen im Ordner `results/`:

- `all_results.json` – alle Ergebnisse des letzten Laufs inkl. Gründe
- `working.json` / `working.txt` – nur funktionierende MACs des letzten Laufs
- `last_run.json` – Zeitpunkt und Anzahl der Tests
- `thumbnails/` – Sichttest-Fotos der funktionierenden MACs

## Dateien

```
function-app/        Anonymes Azure-Upload-/Status-Backend
infra/               Azure-Infrastrukturvorlagen
scripts/test_macs.py Test-Skript (Handshake, Kanalliste, Foto)
.github/workflows/   Automatische Verarbeitung und Ergebnisse
Repository-Wurzel    Webseite (index.html, script.js, style.css)
manifest.webmanifest Installationsname, Startpfad und Android-Icons
service-worker.js    Offline-App-Shell, ohne Ergebnis- oder API-Cache
icons/               App-Icons fuer Android
results/             Oeffentlich sichtbare Testergebnisse
```
