# IPTV MAC Tester

Testet MAC-Adressen echt per Stalker/Ministra-Handshake (server-seitig, keine
Browser-Simulation) und sammelt bestätigt funktionierende MACs in einem Pool.

➡️ [Zur Seite öffnen](https://cybercrank187.github.io/iptv-mac-tester/)

## Nutzung

1. Liste (Block-Format oder einfaches URL+MAC-Format) im `incoming/`-Ordner
   hochladen
2. Automatischer Test startet via GitHub Actions
3. Ergebnisse erscheinen auf der Seite im Tab "Ergebnisse"
4. Admin-Bereich (Code erforderlich) für Export einer Auswahl von 1–100 MACs

Der Pool wird alle 6 Stunden automatisch neu geprüft; nicht mehr
funktionierende MACs werden sofort entfernt.
