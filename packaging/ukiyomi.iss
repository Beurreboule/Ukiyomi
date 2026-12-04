; Installateur d'Ukiyomi (Inno Setup 6) : à partir du dossier dist\app\Ukiyomi construit par PyInstaller.
;
;     ISCC.exe /DAppVersion=1.0.0 packaging\ukiyomi.iss      (packaging\build.ps1 le fait)
;
; Installation pour l'utilisateur seul (sans droits d'administrateur) dans %LOCALAPPDATA%\Programs\Ukiyomi ;
; raccourci du menu Démarrer avec l'identité des notifications d'Ukiyomi ; bureau et démarrage avec Windows
; au choix. La désinstallation retire le pont Yomitan d'Ukiyomi mais garde les réglages (AppData\Roaming\Ukiyomi).

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define Root ".."

[Setup]
AppId={{6F1C2B7E-4E0A-4B8E-9C35-2D7A1E9B5C10}
AppName=Ukiyomi
AppVersion={#AppVersion}
AppVerName=Ukiyomi {#AppVersion}
AppPublisher=Ukiyomi
DefaultDirName={autopf}\Ukiyomi
DefaultGroupName=Ukiyomi
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#Root}\dist
OutputBaseFilename=Ukiyomi-{#AppVersion}-setup
SetupIconFile={#Root}\assets\ukiyomi.ico
UninstallDisplayIcon={app}\Ukiyomi.exe
UninstallDisplayName=Ukiyomi
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[CustomMessages]
en.AutoStart=Start Ukiyomi when signing in to Windows
fr.AutoStart=Lancer Ukiyomi à l'ouverture de session Windows
en.Launch=Start Ukiyomi now
fr.Launch=Lancer Ukiyomi maintenant

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "{cm:AutoStart}"

[Files]
Source: "{#Root}\dist\app\Ukiyomi\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Root}\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "{#Root}\THIRD_PARTY.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; même chemin et même identité que le raccourci qu'Ukiyomi écrit lui-même (notifications à son nom)
Name: "{userprograms}\Ukiyomi"; Filename: "{app}\Ukiyomi.exe"; WorkingDir: "{app}"; AppUserModelID: "Ukiyomi"
Name: "{userdesktop}\Ukiyomi"; Filename: "{app}\Ukiyomi.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
; même valeur que l'option « Lancer Ukiyomi à l'ouverture de session » des réglages
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Ukiyomi"; \
  ValueData: """{app}\Ukiyomi.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\Ukiyomi.exe"; Description: "{cm:Launch}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\ukiyomi-bridge.exe"; Parameters: "--uninstall"; Flags: runhidden waituntilterminated; \
  RunOnceId: "RemoveYomitanBridge"

[UninstallDelete]
Type: files; Name: "{userprograms}\Ukiyomi.lnk"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { démarrage avec Windows activé plus tard depuis les réglages d'Ukiyomi : retiré aussi }
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Ukiyomi');
end;
