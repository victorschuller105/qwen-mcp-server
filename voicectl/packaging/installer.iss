; Inno Setup: iscc packaging\installer.iss  (nach PyInstaller)
; Installiert nur für den aktuellen Benutzer, ohne Adminrechte.
[Setup]
AppId={{8E0C5F0B-3B5A-4F0E-9C43-6B1D6E6F2A71}
AppName=voicectl
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\voicectl
DefaultGroupName=voicectl
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=voicectl-setup
Compression=lzma2
SolidCompression=yes
DisableProgramGroupPage=yes
AppMutex=voicectl-single-instance
UninstallDisplayIcon={app}\voicectl.exe

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "autostart"; Description: "Mit Windows starten"

[Files]
Source: "..\dist\voicectl\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\voicectl"; Filename: "{app}\voicectl.exe"
Name: "{autodesktop}\Sprachsteuerung"; Filename: "{app}\voicectl.exe"; Parameters: "--umschalten"; Comment: "Ein- und ausschalten"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "voicectl"; ValueData: """{app}\voicectl.exe"""; Tasks: autostart; Flags: uninsdeletevalue
; Auch entfernen, wenn der Autostart erst später im Tray-Menü eingeschaltet wurde
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "voicectl"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\voicectl.exe"; Description: "voicectl jetzt starten"; Flags: nowait postinstall skipifsilent
