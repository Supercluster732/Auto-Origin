#ifndef AppVersion
  #define AppVersion "1.0.4"
#endif
[Setup]
AppId={{9B830D5E-6DB8-4FF0-B51E-34DCB3F811A8}
AppName=Auto Origin
AppVersion={#AppVersion}
AppPublisher=Auto Origin
DefaultDirName={localappdata}\Programs\Auto Origin
DefaultGroupName=Auto Origin
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\release
OutputBaseFilename=Auto-Origin-{#AppVersion}-Windows-x64-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\AutoOrigin.exe
InfoBeforeFile=..\INSTALL.txt
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\AutoOrigin\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\INSTALL.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Auto Origin"; Filename: "{app}\AutoOrigin.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Auto Origin"; Filename: "{app}\AutoOrigin.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\AutoOrigin.exe"; Description: "Launch Auto Origin"; Flags: nowait postinstall skipifsilent
