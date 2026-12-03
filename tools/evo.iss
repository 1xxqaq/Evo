; Evo 的 exe 安装程序（Inno Setup 7；2026-11-30 用户定的做法，见 docs/底座.md「安装程序」）。
; 一般不直接用：python tools/installer.py（release.py 会调用），它传下面这些参数给 ISCC：
;   /DAppVersion=0.7.7       版本号（"应用和功能"里显示）
;   /DNumVersion=0.7.7.0     只有数字的版本号（exe 文件属性里的；测试版的 b 去掉）
;   /DSourceDir=...\Evo      解开的压缩包里的 Evo 文件夹：安装的文件和压缩包里的一模一样
;                            （一键更新的补丁包、Mirror酱 的增量包靠 evo_files.json 逐个核对，少一个就拼不出新版本）
;   /DOutputDir=... /DOutputName=Evo-0.7.7-setup /DIconFile=...\evo.ico /DSmallImage=...\setup-small.png
;   /DREGISTER_ONLY          编"只登记"的小安装程序：不装任何文件，只加开始菜单、"应用和功能"登记和卸载程序。
;                            压缩包版一键更新以后用它原地变成安装版（code/installed.py；用户定的：位置不动、不搬家）
; 用户定的：不要管理员（装在 HKCU、默认 %LOCALAPPDATA%\Programs\Evo Tracker，可以改到 D 盘），不给装 Program Files
; （一键更新、内置 OBS 的设置都要程序文件夹能写）；桌面快捷方式让玩家选；数据照旧放在程序旁边的 Evo Tracker Data，
; 卸载时有"同时删除战绩数据"的勾选框、默认不勾。AppId 和 code/installed.py 的 APP_ID 一样，不能改。

#ifndef AppVersion
  #error 要用 /DAppVersion=x.y.z（python tools/installer.py 会传）
#endif
#ifndef NumVersion
  #define NumVersion "0.0.0.0"
#endif

[Setup]
AppId={{864667DF-EE54-46F2-8CA2-F68A64044F8F}
AppName=Evo Tracker
AppVersion={#AppVersion}
AppVerName=Evo Tracker {#AppVersion}
AppPublisher=Evo
AppPublisherURL=https://evotracker.cn
AppSupportURL=https://evotracker.cn
UninstallDisplayName=Evo Tracker
UninstallDisplayIcon={app}\Evo.exe
VersionInfoVersion={#NumVersion}
VersionInfoProductName=Evo Tracker
DefaultDirName={autopf}\Evo Tracker
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
ShowLanguageDialog=no
UsePreviousAppDir=yes
UsePreviousTasks=yes
DirExistsWarning=no
Compression=lzma2/max
SolidCompression=yes
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
#ifdef IconFile
SetupIconFile={#IconFile}
#endif
#ifdef SmallImage
WizardSmallImageFile={#SmallImage}
#endif
#ifdef REGISTER_ONLY
; 只登记：Evo 自己静默运行（/VERYSILENT /DIR=程序文件夹），这时 Evo 正开着，不能等它退出
DisableDirPage=yes
DisableReadyPage=yes
DisableFinishedPage=yes
CloseApplications=no
#else
; Evo 开着时先请玩家退出（code/evo_app.py 的 APP_MUTEX_NAME）；旧版本没有这个标记，靠 Windows 的"重启管理器"看文件被谁占着
AppMutex=Local\EvoTrackerApp
CloseApplications=yes
RestartApplications=no
#endif

[Languages]
Name: "chs"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Messages]
chs.ConfirmUninstall=确定要卸载 Evo Tracker 吗？

[Tasks]
#ifdef REGISTER_ONLY
Name: "desktopicon"; Description: "在桌面创建快捷方式"; Flags: unchecked
#else
Name: "desktopicon"; Description: "在桌面创建快捷方式"
; 2026-12-02 用户定的：默认勾上（约一半玩家没开开机自启，忘了先打开 Evo 就漏记）。写注册表见 [Code] 的 ApplyAutostart；
; 重新安装时勾不勾照现在实际的样子（InitAutostartTask），不按上次装的时候勾的
Name: "autostart"; Description: "开机时自动启动 Evo（在后台等 Apex 开启，自动记录战绩）"
#endif

#ifndef REGISTER_ONLY
[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

[Icons]
Name: "{autoprograms}\Evo"; Filename: "{app}\Evo.exe"; WorkingDir: "{app}"; Comment: "Evo：Apex Legends 战绩记录"
Name: "{autodesktop}\Evo"; Filename: "{app}\Evo.exe"; WorkingDir: "{app}"; Comment: "Evo：Apex Legends 战绩记录"; Tasks: desktopicon

#ifndef REGISTER_ONLY
[Run]
Filename: "{app}\Evo.exe"; Description: "打开 Evo"; Flags: nowait postinstall skipifsilent
#endif

[UninstallDelete]
; 一键更新换上的、运行时写出来的东西不在安装记录里（只登记的小安装程序一个文件都没装），这里逐个列出来删。
; 不整个删 {app}：玩家可能把 D:\Games 这种放着别的东西的文件夹选成了安装位置
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\_update"
Type: filesandordirs; Name: "{app}\_old_version*"
Type: filesandordirs; Name: "{app}\ffmpeg"
Type: filesandordirs; Name: "{app}\obs"
Type: filesandordirs; Name: "{app}\licenses"
Type: files; Name: "{app}\Evo.exe"
Type: files; Name: "{app}\LICENSE.txt"
Type: files; Name: "{app}\使用说明（先看这个）.txt"
Type: files; Name: "{app}\data_location.txt"
Type: dirifempty; Name: "{app}"

[Code]
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{864667DF-EE54-46F2-8CA2-F68A64044F8F}_is1';
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  ApprovedKey = 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run';
  RunName = 'Evo Tracker';
  DataName = 'Evo Tracker Data';
  EvoMutex = 'Local\EvoTrackerApp';

var
  DataDir: String;
  DeleteData: Boolean;

{ ---------- 安装：不让装进普通用户写不进去的文件夹 ---------- }

function CanWrite(const Dir: String): Boolean;
var
  Probe: String;
  Made: Boolean;
begin
  Made := not DirExists(Dir);
  if Made and not ForceDirectories(Dir) then begin
    Result := False;
    Exit;
  end;
  Probe := AddBackslash(Dir) + '.evo-write-test';
  Result := SaveStringToFile(Probe, 'x', False);
  DeleteFile(Probe);
  if Made then
    RemoveDir(Dir);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and not CanWrite(WizardDirValue) then begin
    MsgBox('这个文件夹要管理员权限才能写入（比如 C:\Program Files）。' + #13#10 +
      'Evo 的一键更新和录像都要往程序文件夹里写东西，请换一个文件夹，比如 D:\Evo Tracker。', mbError, MB_OK);
    Result := False;
  end;
end;

{ ---------- 卸载 ---------- }

{ 战绩数据在哪：Evo 每次打开时记在"应用和功能"的登记里（EvoDataDir，code/installed.py）；
  没记过（装好还没打开过）时看程序旁边的 Evo Tracker Data。里面没有数据库就当作没有数据。 }
function FindDataDir(): String;
var
  S: String;
begin
  Result := '';
  if RegQueryStringValue(HKCU, UninstallKey, 'EvoDataDir', S) and FileExists(AddBackslash(S) + 'data\evo.db') then begin
    Result := RemoveBackslash(S);
    Exit;
  end;
  S := AddBackslash(ExtractFileDir(RemoveBackslash(ExpandConstant('{app}')))) + DataName;
  if FileExists(S + '\data\evo.db') then
    Result := S;
end;

function AskDeleteData(): Boolean;
var
  Form: TSetupForm;
  Info, PathText: TNewStaticText;
  Box: TNewCheckBox;
  OkButton, CancelButton: TNewButton;
begin
  Form := CreateCustomForm(ScaleX(460), ScaleY(170), False, False);
  try
    Form.Caption := '卸载 Evo Tracker';
    Info := TNewStaticText.Create(Form);
    Info.Parent := Form;
    Info.Left := ScaleX(16);
    Info.Top := ScaleY(16);
    Info.Width := Form.ClientWidth - ScaleX(32);
    Info.AutoSize := False;
    Info.WordWrap := True;
    Info.Height := ScaleY(36);
    Info.Caption := '将删除 Evo 的程序文件。战绩数据默认保留，以后重新安装 Evo 还能接着用。';
    Box := TNewCheckBox.Create(Form);
    Box.Parent := Form;
    Box.Left := ScaleX(16);
    Box.Top := ScaleY(60);
    Box.Width := Form.ClientWidth - ScaleX(32);
    Box.Height := ScaleY(20);
    Box.Caption := '同时删除战绩数据（数据库、截图、录像、日志）';
    Box.Checked := False;
    PathText := TNewStaticText.Create(Form);
    PathText.Parent := Form;
    PathText.Left := ScaleX(34);
    PathText.Top := ScaleY(84);
    PathText.Width := Form.ClientWidth - ScaleX(50);
    PathText.AutoSize := False;
    PathText.WordWrap := True;
    PathText.Height := ScaleY(36);
    PathText.Caption := '数据文件夹：' + DataDir;
    OkButton := TNewButton.Create(Form);
    OkButton.Parent := Form;
    OkButton.Caption := '下一步';
    OkButton.Width := ScaleX(90);
    OkButton.Height := ScaleY(26);
    OkButton.Left := Form.ClientWidth - ScaleX(16 + 90 + 8 + 90);
    OkButton.Top := Form.ClientHeight - ScaleY(26 + 14);
    OkButton.ModalResult := mrOk;
    OkButton.Default := True;
    CancelButton := TNewButton.Create(Form);
    CancelButton.Parent := Form;
    CancelButton.Caption := '取消';
    CancelButton.Width := ScaleX(90);
    CancelButton.Height := ScaleY(26);
    CancelButton.Left := Form.ClientWidth - ScaleX(16 + 90);
    CancelButton.Top := Form.ClientHeight - ScaleY(26 + 14);
    CancelButton.ModalResult := mrCancel;
    CancelButton.Cancel := True;
    Result := Form.ShowModal() = mrOk;
    DeleteData := Result and Box.Checked;
  finally
    Form.Free();
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := True;
  { 只登记的小安装程序没有 AppMutex（它是 Evo 开着时运行的），卸载时自己看一眼 Evo 是不是开着 }
  while CheckForMutexes(EvoMutex) do
    if UninstallSilent or (MsgBox('Evo 正在运行。请先右键任务栏右下角的 Evo 图标，点"退出"，再点"重试"。',
        mbError, MB_RETRYCANCEL) <> IDRETRY) then begin
      Result := False;
      Exit;
    end;
  DataDir := FindDataDir();
  if (not UninstallSilent) and (DataDir <> '') then
    Result := AskDeleteData();
end;

{ 开机自启：只删指向这个程序文件夹的（另一个位置的 Evo 不动），见 code/autostart.py }
procedure RemoveAutostart();
var
  Cmd: String;
begin
  if RegQueryStringValue(HKCU, RunKey, RunName, Cmd) and
     (Pos(Lowercase(AddBackslash(ExpandConstant('{app}')) + 'evo.exe'), Lowercase(Cmd)) > 0) then begin
    RegDeleteValue(HKCU, RunKey, RunName);
    RegDeleteValue(HKCU, ApprovedKey, RunName);
  end;
end;

#ifndef REGISTER_ONLY
{ ---------- 安装时的"开机时自动启动 Evo"（2026-12-02）：写法和 code/autostart.py 一样 ---------- }

{ 开机会不会打开这个程序文件夹里的 Evo：启动项指向它，而且没在任务管理器的"启动应用"里关掉（第一个字节单数 = 关掉了） }
function AutostartOn(const AppDir: String): Boolean;
var
  Cmd: String;
  Flag: AnsiString;
begin
  Result := RegQueryStringValue(HKCU, RunKey, RunName, Cmd) and
    (Pos(Lowercase(AddBackslash(AppDir) + 'evo.exe'), Lowercase(Cmd)) > 0);
  if Result and RegQueryBinaryValue(HKCU, ApprovedKey, RunName, Flag) and (Length(Flag) > 0) then
    Result := (Ord(Flag[1]) mod 2) = 0;
end;

var
  AutostartTaskReady: Boolean;

{ 重新安装（装过、"应用和功能"里有登记）时，勾选框照现在实际的样子：玩家在 Evo 里关掉过就不勾，免得重装又给打开。
  只在第一次看到这一页时设，玩家自己改了勾、退回去再进来不覆盖。静默安装时 Inno 也会走到这里（实测），
  那时不改，照命令行的 /TASKS、/MERGETASKS }
procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpSelectTasks) and not WizardSilent() and not AutostartTaskReady then begin
    AutostartTaskReady := True;
    if RegKeyExists(HKCU, UninstallKey) then begin
      if AutostartOn(WizardDirValue) then
        WizardSelectTasks('autostart')
      else
        WizardSelectTasks('!autostart');
    end;
  end;
end;

{ 勾了：开机打开这个 Evo（指向别处的 Evo 的启动项换成这个，和 Evo 设置页的开关一样）；没勾：只去掉指向这个程序文件夹的 }
procedure ApplyAutostart();
begin
  if WizardIsTaskSelected('autostart') then begin
    Log('开机自启：勾了，写启动项');
    RegWriteStringValue(HKCU, RunKey, RunName, '"' + AddBackslash(ExpandConstant('{app}')) + 'Evo.exe" --background');
    RegDeleteValue(HKCU, ApprovedKey, RunName);  { 以前在任务管理器里关掉过：这次勾了，就是要它开机启动 }
  end else begin
    Log('开机自启：没勾，去掉指向这个程序文件夹的启动项');
    RemoveAutostart();
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    ApplyAutostart();
end;
#endif

procedure RemoveData();
var
  Pointer: String;
begin
  DelTree(DataDir + '\data', True, True, True);
  DelTree(DataDir + '\captures', True, True, True);
  DelTree(DataDir + '\recordings', True, True, True);
  DelTree(DataDir + '\logs', True, True, True);
  DelTree(DataDir + '\sounds', True, True, True);
  DelTree(DataDir + '\webview', True, True, True);
  DeleteFile(DataDir + '\settings.json');
  DeleteFile(DataDir + '\_moved_from.json');
  RemoveDir(DataDir);
  { C 盘的指路文件（code/data_move.py 的 remember_location）也删掉；%LOCALAPPDATA%\Evo 空了就删掉 }
  Pointer := ExpandConstant('{localappdata}\Evo\data_location.txt');
  DeleteFile(Pointer);
  RemoveDir(ExpandConstant('{localappdata}\Evo'));
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RemoveAutostart();
  if (CurUninstallStep = usPostUninstall) and DeleteData and (DataDir <> '') then
    RemoveData();
end;
