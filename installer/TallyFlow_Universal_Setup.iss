; ==============================================================================
; TallyFlow - Universal Windows 1-Click Installer
; Inno Setup 6 Script
; ==============================================================================

#define MyAppName "TallyFlow"
; Name used up to v2.0.5 (old shortcuts with this name are removed on upgrade)
#define OldAppName "TallyFlow Enterprise"
; Version is passed by build_release.ps1 via ISCC /DMyAppVersion=x.y.z
#ifndef MyAppVersion
  #define MyAppVersion "2.0.1"
#endif
#define MyAppPublisher "TallyFlow Systems"
#define MyAppURL "https://tallyflow.local"
#define MyAppExeName "TallyFlow.exe"

[Setup]
; Unique App Id
AppId={{9F57C2A1-348B-4A63-9A4B-B937A0B2C981}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}

; Install to Local AppData so user never needs Windows Administrator rights
DefaultDirName={localappdata}\Programs\TallyFlow
DisableDirPage=yes
DefaultGroupName={#MyAppName}
; Always use the new Start-menu folder name, not the one from an older install
UsePreviousGroup=no
SetupIconFile=..\assets\app_icon.ico
UninstallDisplayIcon={app}\TallyFlow.ico
UninstallDisplayName={#MyAppName}
DisableProgramGroupPage=yes

; Output settings
OutputDir=..\release
OutputBaseFilename=TallyFlow_Universal_Setup_v{#MyAppVersion}
Compression=lzma2/ultra64
SolidCompression=yes

; UI & Wizard styling
WizardStyle=modern
PrivilegesRequired=lowest

; Auto-update support: close a running TallyFlow before replacing files
CloseApplications=force
RestartApplications=no
VersionInfoVersion={#MyAppVersion}
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; All bundled files produced by PyInstaller
Source: "..\dist\TallyFlow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Separate icon file for the shortcuts. Windows caches icons by file path, and
; TallyFlow.exe's path never changes, so after a logo change Windows can keep
; showing the old cached picture for the exe. A shortcut that points at this
; .ico file always shows the current logo.
Source: "..\assets\app_icon.ico"; DestDir: "{app}"; DestName: "TallyFlow.ico"; Flags: ignoreversion

[InstallDelete]
; TallyFlow must only start when the user opens it: remove the Windows-startup
; shortcut that older versions could create.
Type: files; Name: "{userstartup}\{#MyAppName}.lnk"
Type: files; Name: "{userstartup}\{#OldAppName}.lnk"
; Shortcuts from the old product name (they also kept the old cached icon)
Type: files; Name: "{autodesktop}\{#OldAppName}.lnk"
Type: files; Name: "{userdesktop}\{#OldAppName}.lnk"
Type: filesandordirs; Name: "{autoprograms}\{#OldAppName}"
Type: filesandordirs; Name: "{userprograms}\{#OldAppName}"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\TallyFlow.ico"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\TallyFlow.ico"; Tasks: desktopicon

[Run]
; "Launch TallyFlow" box on the last setup page (ticked by default; untick it to finish without opening the app)
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
; Make Windows redraw shortcut icons (otherwise it may keep showing a cached old icon)
Filename: "{sys}\ie4uinit.exe"; Parameters: "-show"; Flags: runhidden nowait skipifdoesntexist
; Auto-update (silent install): relaunch TallyFlow automatically when done
Filename: "{app}\{#MyAppExeName}"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\TallyFlow\temp"

; ==============================================================================
; Pascal Script for Prerequisite Detection (Visual C++ & WebView2)
; ==============================================================================
[Code]
// Check if Microsoft Visual C++ 2015-2022 x64 Redistributable is installed
function IsVCRedistInstalled: Boolean;
var
  Installed: Cardinal;
begin
  Result := False;
  if RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64', 'Installed', Installed) then
    Result := (Installed = 1);
end;

// Check if Microsoft Edge WebView2 Evergreen Runtime is installed
function IsWebView2Installed: Boolean;
var
  Version: String;
begin
  Result := False;
  // Check 64-bit or 32-bit registry keys
  if RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-F559-4195-A2B8-30E791275273}', 'pv', Version) then
    Result := (Length(Version) > 0)
  else if RegQueryStringValue(HKCU, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-F559-4195-A2B8-30E791275273}', 'pv', Version) then
    Result := (Length(Version) > 0);
end;

// Pre-installation checks
function InitializeSetup(): Boolean;
begin
  Result := True;
end;
