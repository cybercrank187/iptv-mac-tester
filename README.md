# IPTV MAC Tester

Prüft IPTV-Portale serverseitig per Stalker/Ministra-Handshake. Der erste Lauf
prüft Profil, Sender und einen gültigen Stream-Link. Beim Öffnen der
Ergebnisseite wird für die Treffer zusätzlich ein Bild aus dem Live-Stream
aufgenommen.

➡️ [Zur Seite öffnen](https://cybercrank187.github.io/iptv-mac-tester/)

## Nutzung

1. Liste auf der Webseite als Datei auswaehlen oder direkt einfuegen
2. Mit **"Liste hochladen und testen"** wird die Liste direkt an den Azure-Upload-Dienst gesendet
3. Kein GitHub-Konto und kein Repository-Schreibzugriff sind fuer Benutzer erforderlich
4. Die Eingabeliste wird nach der Verarbeitung entfernt.
5. Nach Abschluss erscheinen die Treffer direkt unter dem Teststatus; der Bildtest startet erst beim Öffnen der Ergebnisseite. Die Bilder werden nur vorübergehend zur Übertragung gespeichert, beim Abruf gelöscht und im Browser bis zum Leeren der Ergebnisse angezeigt.
6. Auf der Ergebnisseite enthalten die **TXT**- und **JSON**-Downloads nur Einträge mit erfolgreichem Bildtest und abrufbarer Vorschau, die den Filtern entsprechen. Der Download auf der ersten Seite enthält weiterhin die Stream-Link-Treffer.
7. Erst nach erfolgreichem Bildtest werden Treffer im Admin-Pool gespeichert.
   Die Veröffentlichung und Anzeige im Pool kann danach noch etwas dauern.
   Zum Aktualisieren auf eine andere Registerkarte und zurück zum Pool wechseln;
   beim Neuladen der Browser-Seite gehen die aktuellen Testergebnisse verloren.
   Der Pool wird stündlich erneut mit einem Bildtest geprüft; nicht bestätigte
   Einträge werden entfernt. GitHub kann geplante Läufe verzögern oder auslassen.
   Vor der Umstellung vorhandene, nicht eindeutig bildbestätigte Einträge liegen
   getrennt in `results/pool_unverified_legacy.json` und werden einmalig erneut
   geprüft. Nur dabei bildbestätigte Treffer kommen zurück in den aktiven Pool.

Auf der Ergebnisseite zeigt ein rotes Kreuz, wenn kein geeignetes Bild gefunden
wurde oder die Bildvorschau nicht abgerufen werden konnte. Ein Bild gilt als
schwarz, wenn mindestens 98 % der Bildpunkte sehr dunkel sind; dann wird ein
anderer Sender versucht. Ein einzelnes nicht schwarzes Bild beweist weder, dass
der Stream dauerhaft funktioniert, noch dass es sich nicht um ein andersfarbiges
Fehler- oder Standbild handelt. Sehr dunkle echte Szenen können abgelehnt werden.

Nach dem Upload wird der Test sofort bei GitHub Actions angefordert, sofern
der Sofortstart eingerichtet ist. GitHub muss dafuer einen Runner bereitstellen
und kann den Start verzoegern. Der Zeitplan alle 5 Minuten dient als
Absicherung; wenn der Sofortstart nicht bestaetigt werden kann, zeigt die App
eine Warnung. In diesem Fall kann ein manueller Start noetig sein.
Pro Upload werden bis zu acht Eintraege gleichzeitig auf Stream-Links geprueft.
Der separate Bildtest wird nur beim Öffnen der Ergebnisseite angefordert. Bei
Portalen mit Rate-Limits koennen Wiederholungsversuche die Verarbeitung
verlaengern. Sobald Ergebnisse vorliegen, zeigt die Webseite den Fortschritt,
die bisherige Testlaufzeit und eine ungefaehre Restzeit. Die Restzeit ist keine
exakte Messung; die Wartezeit auf einen freien GitHub-Runner ist nicht
vorhersagbar.

Zur Übertragung liegen die Bilder kurzzeitig im privaten Azure-Speicher. Beim
Abruf werden sie dort gelöscht; nicht abgerufene Bilder entfernt der Testlauf
60 Sekunden nach Abschluss. Für abgebrochene Läufe prüft ein separater
GitHub-Workflow alle fünf Minuten auf Bilder, die mindestens zehn Minuten alt
sind, und entfernt diese. GitHub kann geplante Läufe verzögern oder auslassen;
die Bereinigung ist deshalb nicht minutengenau garantiert.
Früher bereits im Repository veröffentlichte Bilder und dessen Git-Historie
werden dadurch nicht automatisch gelöscht.

## Als Android-App installieren

Die Webseite ist als installierbare PWA eingerichtet. Oeffne sie in Chrome auf
Android und waehle **App installieren** (oder im Browser-Menue **App installieren** /
**Zum Startbildschirm hinzufuegen**). Die Oberflaeche kann offline geoeffnet
werden; Uploads und Live-Tests benoetigen weiterhin eine Internetverbindung.

Unterstuetzte Formate:

- Einfaches Format: erste Zeile Portal, danach eine MAC-Adresse pro Zeile
- Block-Format aus IPTV-Scanner-Hits-Dateien
- Pipe-Format: `MAC|Portal|Laufzeit`
- Freitext, z.B. eine Provider-E-Mail mit einer HTTP(S)-Portal-URL und einer
  oder mehreren MAC-Adressen (mit Doppelpunkt oder Bindestrich). Bei mehreren
  unterschiedlichen Links die Portal-Adresse mit `Portal:` kennzeichnen oder
  die anderen Links entfernen; sonst ist die Zuordnung nicht eindeutig.
  Mehrere `Portal:`- und `MAC:`-Bloecke koennen ohne Trennlinien aufeinanderfolgen;
  zusaetzliche Playlist-Links innerhalb der Bloecke werden ignoriert.

Der gesamte eingefuegte Text wird zum Upload-Dienst gesendet und dort
gespeichert. Entferne daher vorher Informationen, die nicht hochgeladen
werden sollen. Ein Upload darf maximal 1 MiB (1.048.576 UTF-8-Bytes) und
100 MAC-Adressen enthalten. Beim Einfuegen wird nur Text, nicht die
Bilddatei selbst, uebernommen.

Wenn keine Eintraege erkannt werden, enthalten die Workflow-Logs eine
Formatdiagnose mit Zaehlern und anonymisierten Zeilenpositionen und
Beziehungen zwischen URLs, Hosts und MACs, aber nicht deren Werte.

Bei einer bestehenden Azure Function App muss neben dem Code auch die
App-Einstellung `MAX_UPLOAD_BYTES` auf `1048576` aktualisiert werden; die
Infrastrukturvorlagen enthalten den neuen Wert bereits.

Fuer den Sofortstart muss ein GitHub-Fine-grained-Personal-Access-Token als
Azure-App-Einstellung `GITHUB_DISPATCH_TOKEN` hinterlegt werden. Das Token
benoetigt fuer dieses Repository die Berechtigung **Actions: Read and write**.
Es darf nicht im Repository oder im Browser hinterlegt werden. Laeuft das
Token ab oder fehlt die Berechtigung, muss es erneuert werden.

## Desktop-Versionen

Die Windows- und macOS-Desktop-Apps oeffnen die veroeffentlichte PWA in einem
sicheren Desktop-Fenster. Fuer Uploads und Live-Tests ist weiterhin eine
Internetverbindung erforderlich.

## Downloads

Die gebauten Pakete stehen in den [GitHub Releases](https://github.com/cybercrank187/iptv-mac-tester/releases/latest):

- [Windows-Installer fuer 64-Bit-Windows](https://github.com/cybercrank187/iptv-mac-tester/releases/latest/download/iptv-mac-tester-windows-setup-1.0.0.exe) – deutschsprachiger Inno-Setup-Installer mit Deinstallation
- [macOS DMG fuer Intel](https://github.com/cybercrank187/iptv-mac-tester/releases/latest/download/iptv-mac-tester-macos-x64-1.0.0.dmg)
- [macOS DMG fuer Apple Silicon](https://github.com/cybercrank187/iptv-mac-tester/releases/latest/download/iptv-mac-tester-macos-arm64-1.0.0.dmg)
- [macOS ZIP fuer Intel](https://github.com/cybercrank187/iptv-mac-tester/releases/latest/download/iptv-mac-tester-macos-x64-1.0.0.zip)
- [macOS ZIP fuer Apple Silicon](https://github.com/cybercrank187/iptv-mac-tester/releases/latest/download/iptv-mac-tester-macos-arm64-1.0.0.zip)
- [Signierte Android-APK fuer Huawei/AppGallery-Tests](https://github.com/cybercrank187/iptv-mac-tester/releases/latest/download/iptv-mac-tester-huawei-signed-1.0.0.apk) – Paket-ID `io.github.cybercrank187.twa`, Android 7.0 oder neuer; Signatur geprueft. Vor einer AppGallery-Einreichung auf Huawei-Geraeten testen
- [iOS-Xcode-Projekt von PWABuilder](https://github.com/cybercrank187/iptv-mac-tester/releases/latest/download/iptv-mac-tester-ios-xcode-project-1.0.0.zip) – Quellprojekt, keine installierbare IPA; benoetigt macOS und Xcode
- [Komplettpaket fuer Entwickler](https://github.com/cybercrank187/iptv-mac-tester/releases/latest/download/iptv-mac-tester-developer-package-1.0.0.zip) – Projektdateien, deutsche Anleitung und alle App-Pakete zusammen

Die direkten Windows- und macOS-Installationspakete sind derzeit nicht signiert.
Die iOS-Datei ist ein Xcode-Projekt und wurde weder von Apple signiert noch
freigegeben. Eine genaue Anleitung fuer Geraetetests und die App-Store-Einreichung
steht in [docs/ios-app-store-guide.md](docs/ios-app-store-guide.md).

Mit Node.js lassen sich die Pakete lokal bauen:

```text
npm install
npm start
npm run dist:win
```

Fuer den Windows-Installer muss Inno Setup 6 unter dem Standardpfad installiert
sein. `dist:win` erstellt zuerst die Electron-App und baut daraus mit Inno Setup
eine deutschsprachige Setup-`.exe` in `desktop-dist/`. Der Installer legt eine
Startmenue-Verknuepfung an, bietet optional eine Desktop-Verknuepfung, erstellt
einen Deinstallations-Eintrag im Startmenue und registriert die Deinstallation
in Windows.

Das macOS-`.dmg` und die `.zip` werden ueber den GitHub-Workflow
**Build desktop packages** auf einem macOS-Runner erstellt.

Die macOS-Pakete sind ohne Apple-Developer-ID nicht signiert oder notarisiert.
macOS kann deshalb beim ersten Oeffnen eine Sicherheitswarnung anzeigen. Eine
Apple-Developer-ID ist erforderlich, um diese Warnung fuer eine Verteilung zu
vermeiden.

## Testmodus

| Modus | Max. Sender pro MAC | Start |
|-------|----------------|-------|
| Normal (Standard) | 3 Stream-Links; Bildtest separat | automatisch nach Azure-Upload; Bildtest beim Öffnen der Ergebnisseite |
| Intensiv | 15 Bilder | manueller Administratorlauf mit aktiviertem `intensive` |

Die Kandidaten werden gleichmaessig ueber die Kanalliste verteilt. Beim normalen
Azure-Upload genügt ein gueltiger Stream-Link fuer den ersten Trefferstatus.
Der Bildtest wird anschließend separat angefordert.

## Ergebnisdateien

Alle Ergebnisse liegen im Ordner `results/`:

- `all_results.json` – alle Ergebnisse des letzten Laufs inkl. Gründe
- `working.json` / `working.txt` – nur funktionierende MACs des letzten Laufs
- `last_run.json` – Zeitpunkt und Anzahl der Tests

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
desktop/             Electron-Wrapper fuer Windows und macOS
results/             Oeffentlich sichtbare Testergebnisse
```
