#define MyAppId "{{FBA1F8CC-5F1B-4660-9638-3E8D8296EB86}"
#define MyAppName "IPTV MAC Tester"
#define MyAppVersion "1.0.0"
#define MyAppExeName "IPTV MAC Tester.exe"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=IPTV MAC Tester
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=admin
OutputDir=desktop-dist
OutputBaseFilename=IPTV MAC Tester Setup 1.0.0
SetupIconFile=icons\iptv-mac-tester.ico
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
VersionInfoVersion=1.0.0.0

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "Desktopverknuepfung erstellen"; GroupDescription: "Zusaetzliche Symbole:"; Flags: unchecked

[Files]
Source: "desktop-dist\win-unpacked\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autoprograms}\{#MyAppName}\Deinstallieren"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,IPTV MAC Tester}"; Flags: nowait postinstall skipifsilent
