; Inno Setup script for Calendro (Windows 10 / 11, per-user install, no admin UAC needed)
; Build via: iscc /DAppVersion=0.2.0 packaging\windows\calendro.iss

#ifndef AppVersion
  #define AppVersion "0.2.0"
#endif

[Setup]
AppId={{8E9A7B2C-6F41-4A1E-9C3A-2D5B7F1E4A90}
AppName=Calendro
AppVersion={#AppVersion}
AppPublisher=Calendro
AppComments=Lightweight, offline-first desktop calendar and task manager
DefaultDirName={localappdata}\Programs\Calendro
DefaultGroupName=Calendro
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\releases
OutputBaseFilename=Calendro-{#AppVersion}-windows-x86_64-setup
SetupIconFile=..\..\resources\icons\calendro.ico
UninstallDisplayIcon={app}\calendro.exe
LicenseFile=..\..\LICENSE
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\..\dist\calendro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Calendro"; Filename: "{app}\calendro.exe"; IconFilename: "{app}\calendro.exe"
Name: "{group}\Uninstall Calendro"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Calendro"; Filename: "{app}\calendro.exe"; IconFilename: "{app}\calendro.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\calendro.exe"; Description: "Launch Calendro"; Flags: nowait postinstall skipifsilent

