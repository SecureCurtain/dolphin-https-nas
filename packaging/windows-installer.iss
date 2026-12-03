#define MyAppVersion GetEnv("APP_VERSION")
#if MyAppVersion == ""
  #define MyAppVersion "1.6.0"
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

[Files]
Source: "..\dist\DolphinNAS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Start Dolphin NAS"; Filename: "{app}\DolphinNAS.exe"

[Run]
Filename: "{app}\DolphinNAS.exe"; Parameters: "--apply-firewall --install-service"; Description: "Configure Windows Firewall (LAN only) and start NAS on login"; Flags: nowait postinstall skipifsilent
