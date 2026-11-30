#define MyAppName "LocalShare"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "LocalShare"
#define MyAppExeName "LocalShare.exe"
#ifdef OnlineSetup
#define WebViewInstaller "MicrosoftEdgeWebView2Setup.exe"
#define SetupOutputFilename "LocalShare-Setup-Online"
#define WebViewInstallHelp "Check the internet connection and try again."
#else
#define WebViewInstaller "MicrosoftEdgeWebView2RuntimeInstallerX64.exe"
#define SetupOutputFilename "LocalShare-Setup"
#define WebViewInstallHelp "Restart Windows if requested, then run LocalShare Setup again."
#endif

[Setup]
AppId={{A52CB9C1-2E7F-4B2E-92D5-100A5A4E1001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\LocalShare
DefaultGroupName=LocalShare
DisableProgramGroupPage=yes
OutputDir=..\dist\installer
OutputBaseFilename={#SetupOutputFilename}
SetupIconFile=..\localshare_assets\localshare.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=admin
WizardStyle=modern
Compression=lzma2/ultra64
SolidCompression=yes
UsePreviousAppDir=yes
CloseApplications=yes
RestartApplications=no
Uninstallable=yes
ChangesAssociations=no
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\LocalShare.exe"; DestDir: "{app}"; Flags: ignoreversion
; The selected Microsoft installer is extracted only when WebView2 is missing.
Source: "prerequisites\{#WebViewInstaller}"; Flags: dontcopy

[Icons]
Name: "{autoprograms}\LocalShare"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\LocalShare"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""LocalShare Private TCP 8000"" dir=in action=allow program=""{app}\{#MyAppExeName}"" enable=yes profile=private protocol=TCP localport=8000"; Flags: runhidden waituntilterminated; StatusMsg: "Configuring LocalShare for private networks..."
Filename: "{app}\{#MyAppExeName}"; Description: "Launch LocalShare"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""LocalShare Private TCP 8000"""; Flags: runhidden waituntilterminated; RunOnceId: "RemoveLocalShareFirewallRule"

[Code]
const
  WebView2ClientId = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasWebView2Runtime(RootKey: Integer; KeyPath: String): Boolean;
var
  Version: String;
begin
  Version := '';
  Result := RegQueryStringValue(RootKey, KeyPath, 'pv', Version) and
    (Version <> '') and (Version <> '0.0.0.0');
end;

function WebView2Installed: Boolean;
begin
  { Microsoft documents these locations for 64-bit Windows. }
  Result := HasWebView2Runtime(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\' + WebView2ClientId) or
    HasWebView2Runtime(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\' + WebView2ClientId);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  RuntimePath: String;
begin
  Result := '';

  { Evergreen is shared by all apps. Reuse an existing runtime; Microsoft Edge Update
    services keep it current independently of LocalShare. }
  if WebView2Installed then
    Exit;

  if not FileExists(ExpandConstant('{tmp}\{#WebViewInstaller}')) then
    ExtractTemporaryFile('{#WebViewInstaller}');

  RuntimePath := ExpandConstant('{tmp}\{#WebViewInstaller}');
  if not FileExists(RuntimePath) then
  begin
    Result := 'The bundled Microsoft WebView2 installer could not be extracted. Setup cannot continue.';
    Exit;
  end;

  WizardForm.StatusLabel.Caption := 'Installing Microsoft Edge WebView2 Runtime...';
  if not Exec(RuntimePath, '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
  begin
    Result := 'The Microsoft WebView2 Runtime installer could not be started. Setup cannot continue.';
    Exit;
  end;

  if (ResultCode = 3010) or (ResultCode = 1641) then
    NeedsRestart := True;

  if not WebView2Installed then
    Result := 'Microsoft WebView2 Runtime installation failed or was not detected (exit code ' + IntToStr(ResultCode) + '). {#WebViewInstallHelp}';
end;
