#define MyAppVersion GetEnv("APP_VERSION")
#if MyAppVersion == ""
  #define MyAppVersion "2.2.0"
#endif

[Setup]
AppName=Dolphin HTTPS NAS
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\DolphinNAS
DefaultGroupName=Dolphin HTTPS NAS
OutputDir=..\dist
OutputBaseFilename=DolphinNAS-{#MyAppVersion}-Windows-Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=admin
InfoBeforeFile=INSTALL_LICENSE_NOTICE.txt

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"

[Files]
Source: "..\dist\DolphinNAS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Dolphin HTTPS NAS"; Filename: "{app}\DolphinNAS.exe"
Name: "{autodesktop}\Dolphin HTTPS NAS"; Filename: "{app}\DolphinNAS.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\DolphinNAS.exe"; Parameters: "--trust-cert --apply-firewall --install-service"; Description: "Trust local HTTPS certificate, configure LAN firewall, and start NAS on login"; Flags: nowait postinstall skipifsilent
