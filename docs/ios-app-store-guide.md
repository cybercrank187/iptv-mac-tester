# iOS-Projekt testen und im Apple App Store veroeffentlichen

## Was im iOS-Paket enthalten ist

`iptv-mac-tester-ios-xcode-project-1.0.0.zip` ist der experimentelle
PWABuilder-iOS-Export. Es enthaelt Swift-/Xcode-Quelldateien, aber **keine
installierbare IPA und keine Apple-Signatur**. Zum Bauen und Installieren wird
ein Mac mit Xcode benoetigt. Das ZIP allein kann nicht in App Store Connect
hochgeladen werden.

Der derzeitige Export hat folgende Startwerte, die der Entwickler vor einer
Veroeffentlichung kontrollieren und anpassen muss:

- Anzeigename: `MAC Tester`
- Bundle Identifier: `io.github.cybercrank187`
- Mindestversion laut Projekt: iOS 15
- PWA-Adresse: `https://cybercrank187.github.io/iptv-mac-tester/`

Der Bundle Identifier muss eindeutig sein und dem Apple-Developer-Team gehoeren,
das die App veroeffentlicht. Wenn dein befreundeter Entwickler die App in seinem
Konto veroeffentlicht, sollte er vor dem ersten Upload selbst eine dauerhafte
Bundle-ID waehlen und sie sowohl im Xcode-Projekt als auch im App-Store-Connect-
Eintrag verwenden.

Der generierte Export enthaelt ausserdem Firebase-Push-Konfiguration mit
Platzhalterwerten sowie allgemeine Kamera-, Mikrofon-, Standort- und
Hintergrundberechtigungen. Die App darf solche Funktionen nur behalten, wenn sie
wirklich gebraucht werden. Unnoetige Berechtigungen und Capabilities entfernen;
Firebase-Konfiguration nur mit echten, eigenen Firebase-Daten verwenden.
`WKAppBoundDomains` enthaelt im Export eine URL mit Pfad; falls diese Einstellung
benoetigt wird, muss sie auf einen gueltigen Hostnamen wie
`cybercrank187.github.io` angepasst werden. Die App laedt HTTPS-Inhalte; eine
globale Freigabe beliebiger HTTP-Verbindungen sollte der Entwickler entfernen.

## Schnelltest auf dem iPhone des Entwicklers

Das ist der passende Weg, wenn dein Freund die App erst auf seinem eigenen iPhone
ausprobieren soll. Dafuer muss sie noch nicht im oeffentlichen App Store sein.

1. Auf einem Mac die aktuelle Xcode-Version aus dem Mac App Store installieren.
2. Das iOS-Xcode-Projekt-ZIP entpacken.
3. Im Terminal in den entpackten Ordner `src` wechseln und CocoaPods installieren,
   weil das Projekt Firebase Messaging als Pod auffuehrt:

   ```sh
   cd "MAC Tester/src"
   pod install
   ```

4. Das danach erzeugte `MAC Tester.xcworkspace` in Xcode oeffnen. Nicht nur die
   `.xcodeproj` oeffnen, wenn CocoaPods verwendet wird.
5. In Xcode unter **Signing & Capabilities** das eigene Team auswaehlen und den
   Bundle Identifier auf eine eindeutige ID des Entwicklers setzen. Unnoetige
   Push-, Kamera-, Mikrofon- und Standort-Capabilities entfernen.
6. Ein iPhone per Kabel oder aktiviertem Wireless Debugging verbinden, das iPhone
   als Run-Ziel auswaehlen und **Run** druecken. Auf dem iPhone eventuelle
   Entwickler-Vertrauensabfragen bestaetigen.
7. Mit der Testinstallation Upload, Statusanzeige, Downloads, Navigation und
   Verhalten bei fehlender Internetverbindung pruefen.

Eine Xcode-Entwicklerinstallation ist ein lokaler Test-Build, keine App-Store-
Veroeffentlichung. Fuer laengerfristige oder externe Tests ist TestFlight der
einfachere Weg. TestFlight-Builds sind laut Apple bis zu 90 Tage testbar; der
erste externe Test-Build kann eine Beta-Pruefung benoetigen.

## Voraussetzungen fuer den oeffentlichen App Store

- Der Entwickler benoetigt eine aktive Mitgliedschaft im
  [Apple Developer Program](https://developer.apple.com/programs/enroll/).
  Apple nennt 99 USD pro Mitgliedschaftsjahr; der tatsaechliche Preis wird in
  Landeswaehrung angezeigt. Fuer eine Organisation gelten zusaetzliche
  Nachweise, unter anderem eine rechtlich registrierte Organisation und
  gegebenenfalls eine D-U-N-S-Nummer.
- Der Account Holder muss die aktuellen Apple-Vertraege in App Store Connect
  akzeptieren. Xcode kann die passenden Entwicklungs- und
  Distributionsprofile anschliessend fuer das Team verwalten.
- Ein Mac mit der von App Store Connect aktuell akzeptierten Xcode-Version ist
  erforderlich. Apple aendert die Mindestversionen regelmaessig.
- Vor der Einreichung muessen eine Support-Seite, eine passende
  Datenschutzerklaerung und korrekte Angaben zu Datenerhebung, Altersfreigabe,
  Export-/Verschluesselungsfragen und App-Funktionen vorhanden sein.

## Schritt fuer Schritt: vom Projekt zum App-Store-Eintrag

1. **Projekt pruefen und bereinigen.** Das Xcode-Projekt oeffnen, App-Name,
   Bundle Identifier, Version und Build-Nummer setzen. Nicht verwendete
   Berechtigungen, Hintergrundmodi, Push-Code und Platzhalter-Konfiguration
   entfernen. Pruefen, dass nur notwendige Domains und HTTPS-Verbindungen
   verwendet werden.
2. **App-Store-Tauglichkeit pruefen.** Der Export ist im Kern ein WebView um die
   bestehende PWA. Apple kann reine Website-Verpackungen nach
   [Richtlinie 4.2 (Minimum Functionality)](https://developer.apple.com/app-store/review/guidelines/#minimum-functionality)
   ablehnen. Vor einer Einreichung sollte der Entwickler nachweisbare,
   app-gerechte Funktionalitaet, gute iPhone-/iPad-Bedienbarkeit und
   aussagekraeftige native Integration sicherstellen. Eine Annahme durch Apple
   kann nicht zugesichert werden.
3. **Bundle-ID festlegen.** In Xcode beim App-Target unter **Signing &
   Capabilities** eine eindeutige Bundle-ID eintragen. Diese ID spaeter
   unveraendert beim App-Store-Connect-Datensatz und beim Signieren verwenden.
4. **App-Datensatz erstellen.** Bei
   [App Store Connect](https://appstoreconnect.apple.com/) anmelden, **Apps**
   oeffnen, **+ > New App** waehlen, iOS als Plattform auswaehlen und Name,
   Primaersprache, Bundle-ID sowie eine interne SKU eintragen. Apple beschreibt
   den Ablauf unter [Add a new app](https://developer.apple.com/help/app-store-connect/create-an-app-record/add-a-new-app/).
5. **Signing einrichten.** In Xcode **Automatically manage signing**
   einschalten und das richtige Entwickler-Team waehlen. Fuer App Store Connect
   wird ein Distributions-Build erstellt; private Zertifikate oder
   Provisioning-Profile niemals in ein oeffentliches Repository oder das
   Entwickler-Komplettpaket legen.
6. **Datenschutz und Store-Seite vorbereiten.** In App Store Connect
   Beschreibung, Untertitel, Kategorie, Altersfreigabe, Preis/Verfuegbarkeit,
   Support-URL, Datenschutzerklaerung, App-Privacy-Angaben und Screenshots
   ergaenzen. Beschreiben, dass die App Daten an den Azure-Dienst sendet und
   laut aktuellem Projekt Uploads nach 24 Stunden loescht; diese Angaben muessen
   mit dem tatsaechlichen Backend und der Datenschutzerklaerung uebereinstimmen.
7. **Reviewer-Zugang bereitstellen.** Wenn ein Login oder ein geschuetzter
   Bereich noetig ist, einen separaten, funktionsfaehigen Testzugang und klare
   Pruefschritte in den App-Review-Informationen hinterlegen. Keine privaten
   Admin-Zugangsdaten in README, Quell-ZIP oder Release-Dateien aufnehmen.
   Backend und Testfunktion muessen waehrend der Pruefung erreichbar sein.
8. **Archiv erstellen und hochladen.** In Xcode ein reales iPhone oder **Any
   iOS Device** als Ziel waehlen, dann **Product > Archive**. Im Organizer das
   Archiv validieren und **Distribute App > App Store Connect > Upload**
   auswaehlen. Apple beschreibt Upload-Optionen unter
   [Upload builds](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds/).
   Alternativ kann ein passender Transporter-Workflow genutzt werden.
9. **Zuerst TestFlight pruefen.** Nach der Verarbeitung des Uploads den Build
   unter **TestFlight** einer internen Gruppe zuweisen. Fuer externe Tester eine
   Gruppe anlegen und gegebenenfalls Apples Beta-Pruefung abwarten. Den Freund
   per E-Mail oder TestFlight-Link einladen; er installiert TestFlight und nimmt
   die Einladung auf seinem iPhone an. Siehe
   [TestFlight overview](https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview/).
10. **Zur App-Pruefung einreichen.** In App Store Connect die passende
    App-Version anlegen, den verarbeiteten Build auswaehlen, alle fehlenden
    Metadaten und Review-Informationen vervollstaendigen und **Submit for
    Review** ausloesen. Auf Rueckfragen oder Ablehnungsgruende reagieren und
    einen korrigierten Build hochladen. Nach Freigabe kann die Veroeffentlichung
    manuell, automatisch oder – sofern angeboten – gestaffelt erfolgen.

Apple kann Anforderungen und Xcode-Mindestversionen aendern. Vor jedem Release
die aktuellen [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)
und App-Store-Connect-Hinweise pruefen. Der PWABuilder-iOS-Export ist ein
Startprojekt, keine Zusage einer erfolgreichen App-Store-Pruefung.
