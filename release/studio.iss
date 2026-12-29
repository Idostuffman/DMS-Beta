; The setup. Made by build_release.py, which passes Version and Stage.
[Setup]
; This number says "the same program" to Windows. Never change it.
AppId={{6B0C7E52-3D0E-4C8A-9C41-7F2E5B1DA0C3}
AppName=Deadlock Modding Studio
AppVersion={#Version}
AppPublisher=Deadlock Modding Studio (a fan project, not made by Valve)
DefaultDirName={localappdata}\Programs\Deadlock Modding Studio
DisableDirPage=auto
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile={#Stage}\studio\app\pictures\logo.ico
UninstallDisplayIcon={app}\studio\app\pictures\logo.ico
UninstallDisplayName=Deadlock Modding Studio
AppMutex=DeadlockModdingStudio
OutputBaseFilename=Deadlock Modding Studio Setup {#Version}

[Tasks]
Name: desktopicon; Description: "Put an icon on the desktop"

[InstallDelete]
; An update: nothing old may stay. The user's mods are not in here, they are in {localappdata}\DeadlockStudio
; Only when an earlier version is there, never in some other folder that was picked. "studio" is last, as it is what IsOurs looks for.
Type: filesandordirs; Name: "{app}\runtime"; Check: IsOurs
Type: filesandordirs; Name: "{app}\licences"; Check: IsOurs
Type: filesandordirs; Name: "{app}\studio"; Check: IsOurs

[Files]
Source: "{#Stage}\runtime\*"; DestDir: "{app}\runtime"; Flags: recursesubdirs ignoreversion
Source: "{#Stage}\studio\*"; DestDir: "{app}\studio"; Flags: recursesubdirs ignoreversion
Source: "{#Stage}\licences\*"; DestDir: "{app}\licences"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\Deadlock Modding Studio"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\studio\DeadlockTauntStudio.pyw"""; WorkingDir: "{userdocs}"; IconFilename: "{app}\studio\app\pictures\logo.ico"; AppUserModelID: "DeadlockModdingStudio"
Name: "{userdesktop}\Deadlock Modding Studio"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\studio\DeadlockTauntStudio.pyw"""; WorkingDir: "{userdocs}"; IconFilename: "{app}\studio\app\pictures\logo.ico"; AppUserModelID: "DeadlockModdingStudio"; Tasks: desktopicon

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\studio\DeadlockTauntStudio.pyw"""; WorkingDir: "{userdocs}"; Description: "Start Deadlock Modding Studio"; Flags: postinstall nowait skipifsilent

[Code]
function IsOurs: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\studio\installed.json'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Link: String;
begin
  { An older studio may have put an icon of the same name on the desktop. It says where the older mods are. }
  Link := ExpandConstant('{userdesktop}\Deadlock Modding Studio.lnk');
  if (CurStep = ssInstall) and not IsOurs and FileExists(Link) then
    if ForceDirectories(ExpandConstant('{localappdata}\DeadlockStudio')) then
      CopyFile(Link, ExpandConstant('{localappdata}\DeadlockStudio\old_icon.lnk'), False);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
    if DirExists(ExpandConstant('{localappdata}\DeadlockStudio\cache')) then
      if MsgBox('Your mods stay on this PC, in' + #13#10 + ExpandConstant('{localappdata}\DeadlockStudio') + #13#10#13#10 + 'Should I also clear the working files of the studio? They only take up space. Your mods are not touched.', mbConfirmation, MB_YESNO) = IDYES then
        DelTree(ExpandConstant('{localappdata}\DeadlockStudio\cache'), True, True, True);
end;
