; Inno Setup 6 installer script for Edifier M60 Control (Windows 11 x64)

#define MyAppName "Edifier M60 Control"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Edifier M60 Community"
#define MyAppExeName "EdifierM60Control.exe"

[Setup]
AppId={{8F64D873-2539-4E53-A19E-2F5B480C8E60}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\EdifierM60Control
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\release
OutputBaseFilename=EdifierM60Control-Setup-v{#MyAppVersion}
SetupIconFile=..\assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
CloseApplicationsFilter={#MyAppExeName}
InfoAfterFile=POST_INSTALL_NOTES.txt
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoDescription=Installer for Edifier M60 Control (USB-C + BLE Desktop App)

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "widgeticon"; Description: "Create a ""Edifier M60 &Widget"" Desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked
Name: "autostart"; Description: "&Start Edifier M60 Control with Windows (minimized to system tray)"; GroupDescription: "Startup:" ; Flags: unchecked

[Files]
Source: "..\dist\EdifierM60Control\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\Edifier M60 Speaker Widget"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--widget"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{autodesktop}\Edifier M60 Widget"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--widget"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: widgeticon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "EdifierM60Control"; ValueData: """{app}\{#MyAppExeName}"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart
; Also ensure uninstall cleans up autostart entry if the user toggled it inside the app.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "EdifierM60Control"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
