#define MyAppVersion GetEnv('APP_VERSION')
#if MyAppVersion == ""
#define MyAppVersion "0.0.0"
#endif

[Setup]
AppName=BERA Tools
AppPublisher=Applied Geospatial Research Group
AppPublisherURL=https://github.com/BERATool/beratools
AppSupportURL=https://github.com/BERATool/beratools/issues
AppUpdatesURL=https://github.com/BERATool/beratools/releases/latest
WizardImageFile=..\beratools\gui\assets\BERA_WizardImage.png
AppVersion={#MyAppVersion}
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany=Applied Geospatial Research Group
VersionInfoDescription=BERA Tools Installer
VersionInfoCopyright=Copyright (c) 2026 Applied Geospatial Research Group
VersionInfoProductName=BERA Tools
VersionInfoProductVersion={#MyAppVersion}
VersionInfoProductTextVersion={#MyAppVersion}
; 64-bit Python inside: install in 64-bit mode, so {commonpf} is Program Files, not Program Files (x86)
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={commonpf}\BERA Tools
DefaultGroupName=BERA Tools
OutputDir=dist
OutputBaseFilename=beratools-installer-{#MyAppVersion}
AllowNoIcons=yes
SetupIconFile=..\beratools\gui\assets\BERALogo.ico
UninstallDisplayIcon={app}\BERALogo.ico

[Files]
Source: "..\beratools\gui\assets\BERALogo.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\beratools.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs ignoreversion
Source: "build\beratools\*"; DestDir: "{app}\beratools"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{commondesktop}\BERA Tools"; Filename: "{app}\beratools.exe"; WorkingDir: "{app}"; IconFilename: "{app}\BERALogo.ico"
Name: "{group}\BERA Tools"; Filename: "{app}\beratools.exe"; WorkingDir: "{app}"; IconFilename: "{app}\BERALogo.ico"

[Run]
Filename: "{app}\beratools.exe"; Description: "Launch BERA Tools"; Flags: nowait postinstall skipifsilent

[Messages]
WelcomeLabel2=This will install [name/ver] on your computer.%n%n[name] is developed by the Applied Geospatial Research Group as part of the Boreal Ecosystem Recovery and Assessment (BERA) Project.%n%nIt is recommended that you close all other applications before continuing.

[Code]
// Setup up to 0.7.0 installed in 32-bit mode: to Program Files (x86), registered in the 32-bit
// registry. This setup installs in 64-bit mode and doesn't see that install, so it would stay
// beside the new one. Remove it first. (The AppId is the AppName, so the key is "BERA Tools_is1".)
const
  OldUninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\BERA Tools_is1';

function OldInstallLocation(): String;
begin
  Result := '';
  if RegKeyExists(HKLM32, OldUninstallKey) then
    if not RegQueryStringValue(HKLM32, OldUninstallKey, 'InstallLocation', Result) then
      Result := '(unknown folder)';
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo,
  MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
var
  OldLocation: String;
begin
  Result := MemoDirInfo;
  if MemoGroupInfo <> '' then
    Result := Result + NewLine + NewLine + MemoGroupInfo;
  OldLocation := OldInstallLocation();
  if OldLocation <> '' then
    Result := Result + NewLine + NewLine + 'Earlier version to remove first:' + NewLine + Space + OldLocation;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  OldLocation, UninstallString: String;
  ResultCode, Waited: Integer;
begin
  Result := '';
  OldLocation := OldInstallLocation();
  if OldLocation = '' then
    Exit;
  if not RegQueryStringValue(HKLM32, OldUninstallKey, 'UninstallString', UninstallString) then
  begin
    Result := 'Setup could not remove the earlier BERA Tools in ' + OldLocation +
      '. Uninstall it in Settings > Apps, then run Setup again.';
    Exit;
  end;
  Log('Removing the earlier BERA Tools in ' + OldLocation);
  if not Exec(RemoveQuotes(UninstallString), '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '',
    SW_HIDE, ewWaitUntilTerminated, ResultCode) or (ResultCode <> 0) then
  begin
    Result := 'Setup could not remove the earlier BERA Tools in ' + OldLocation +
      '. Uninstall it in Settings > Apps, then run Setup again.';
    Exit;
  end;
  // The uninstaller hands over to a copy of itself in the temp folder and returns at once:
  // wait until its entry is gone (at most a minute)
  Waited := 0;
  while RegKeyExists(HKLM32, OldUninstallKey) and (Waited < 120) do
  begin
    Sleep(500);
    Waited := Waited + 1;
  end;
  if RegKeyExists(HKLM32, OldUninstallKey) then
    Result := 'The earlier BERA Tools in ' + OldLocation + ' is still being removed. ' +
      'Wait until it is gone from Settings > Apps, then run Setup again.';
end;
