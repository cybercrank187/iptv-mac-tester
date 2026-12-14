# IPTV MAC Tester

Prüft IPTV-Portale serverseitig per Stalker/Ministra-Handshake. Ein Eintrag gilt
als funktionierend, wenn das Profil gültig ist, Sender vorhanden sind und
FFmpeg ein Foto aus einem Live-Stream aufnehmen kann.

➡️ [Zur Seite öffnen](https://cybercrank187.github.io/iptv-mac-tester/)

## Nutzung

1. Liste auf der Webseite als Datei auswaehlen oder einfuegen
2. Mit dem Button "Liste als Testauftrag einreichen" wird die Liste direkt an den Azure-Upload-Dienst gesendet
3. Der Dienst speichert die Liste in einem privaten Blob-Container und loescht sie nach spaetestens 24 Stunden
4. Ergebnisse erscheinen im Tab "Ergebnisse"

## Testmodus

| Modus | Max. Sender pro MAC | Start |
|-------|----------------|-------|
| Normal (Standard) | 3 | automatisch beim Upload oder manuell ohne Häkchen |
| Intensiv | 15 | manuell mit aktiviertem `intensive` |

Für den manuellen Start den [Test-Workflow auf GitHub](https://github.com/cybercrank187/iptv-mac-tester/actions/workflows/test-macs.yml)
öffnen und **Run workflow** wählen. Dafür ist Schreibzugriff auf das Repository
nötig. In beiden Modi werden die Kandidaten über die Kanalliste verteilt.
Sobald ein Foto gelingt, endet der Sendertest für diesen Eintrag.

## Ergebnisdateien

Alle Ergebnisse liegen im Ordner `results/`:

- `all_results.json` – alle Ergebnisse des letzten Laufs inkl. Gründe
- `working.json` / `working.txt` – nur funktionierende MACs des letzten Laufs
- `last_run.json` – Zeitpunkt und Anzahl der Tests
- `thumbnails/` – Sichttest-Fotos der funktionierenden MACs

## Dateien

```
incoming/           Eingabelisten
scripts/test_macs.py  Test-Skript (Handshake, Kanalliste, Foto)
.github/workflows/  GitHub-Actions-Workflows
Repository-Wurzel   Webseite (index.html, script.js, style.css)
results/            Testergebnisse
```
