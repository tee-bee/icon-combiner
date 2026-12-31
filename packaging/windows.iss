; Inno Setup script. Installs for the current user, so no administrator password is needed.
[Setup]
AppId={{6E0B2C57-7E1B-4C0B-9D1E-2F3A5C9B7A41}
AppName=Icon Combiner
AppVersion={#Version}
AppPublisher=tee-bee
AppPublisherURL=https://github.com/tee-bee/icon-combiner
DefaultDirName={autopf}\Icon Combiner
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SourceDir=..
OutputDir=dist
OutputBaseFilename=IconCombiner-{#Version}-windows-setup
SetupIconFile=build\icons\icon.ico
UninstallDisplayIcon={app}\Icon Combiner.exe
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "Add a desktop shortcut"; Flags: unchecked

[Files]
Source: "dist\Icon Combiner\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Icon Combiner"; Filename: "{app}\Icon Combiner.exe"
Name: "{autodesktop}\Icon Combiner"; Filename: "{app}\Icon Combiner.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Icon Combiner.exe"; Description: "Open Icon Combiner"; Flags: nowait postinstall skipifsilent
; The app's own updater runs this installer silently and needs the app opened again afterwards.
Filename: "{app}\Icon Combiner.exe"; Flags: nowait; Check: IsUpdate

[Code]
function IsUpdate: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:update|no}') = 'yes');
end;
