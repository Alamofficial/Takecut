; Build with Inno Setup 6.7.4 after scripts/build.py creates dist/TakeCut.
#ifndef AppSource
  #define AppSource "..\dist\TakeCut"
#endif
#define AppVersion GetStringFileInfo(AppSource + "\TakeCut.exe", "ProductVersion")
#if AppVersion == ""
  #error Missing versioned TakeCut.exe
#endif
#if !FileExists(AppSource + "\resources\app\backend\voice\turbo\model.bin")
  #error Missing Whisper Large v3 Turbo
#endif
#if !FileExists(AppSource + "\resources\app\backend\voice\small\model.bin")
  #error Missing Whisper Small
#endif

[Setup]
AppId={{8F04E6C9-8FB1-4E8D-A8CA-B9A1F0D60F3A}
AppName=TakeCut
AppVersion={#AppVersion}
AppVerName=TakeCut {#AppVersion}
AppPublisher=Alamofficial
AppPublisherURL=https://github.com/Alamofficial/Takecut
AppSupportURL=https://github.com/Alamofficial/Takecut/issues
AppUpdatesURL=https://github.com/Alamofficial/Takecut/releases/latest
DefaultDirName={localappdata}\Programs\TakeCut
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
MinVersion=10.0.17763
DisableProgramGroupPage=yes
DisableDirPage=auto
DisableWelcomePage=no
WizardStyle=modern dynamic
SetupIconFile=..\assets\TakeCut.ico
VersionInfoVersion={#AppVersion}
VersionInfoDescription=TakeCut Voiceover Studio Setup
VersionInfoCompany=Alamofficial
VersionInfoProductName=TakeCut
Uninstallable=yes
UninstallDisplayName=TakeCut
UninstallDisplayIcon={app}\TakeCut.exe
UninstallFilesDir={app}\uninstall
UsePreviousAppDir=yes
CloseApplications=yes
RestartApplications=no
SetupMutex=TakeCutSetup-8F04E6C9
Compression=zip/1
SolidCompression=no
OutputDir=..\dist
OutputBaseFilename=TakeCut-{#AppVersion}-Setup-x64

[Messages]
WelcomeLabel1=Install TakeCut
WelcomeLabel2=Edit voiceovers on this PC with Whisper Large v3 Turbo and Whisper Small. Both models are included and work offline.%n%nSave any active edits and close TakeCut before continuing.
FinishedHeadingLabel=TakeCut is ready
FinishedLabel=Open TakeCut from your shortcuts. Add a recording and your script, then choose Analyze takes to review suggested cuts.

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts"
Name: "startmenuicon"; Description: "Add TakeCut to the &Start menu"; GroupDescription: "Shortcuts"

[Files]
Source: "{#AppSource}\*"; DestDir: "{app}"; Excludes: "__pycache__,*.pyc,*.log,*.aup3,*.raw,*.docx,*.tcw,installed-files.txt,uninstall"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{userdesktop}\TakeCut"; Filename: "{app}\TakeCut.exe"; WorkingDir: "{app}"; AppUserModelID: "studio.takecut.editor"; Tasks: desktopicon
Name: "{userprograms}\TakeCut"; Filename: "{app}\TakeCut.exe"; WorkingDir: "{app}"; AppUserModelID: "studio.takecut.editor"; Tasks: startmenuicon

[Run]
Filename: "{app}\TakeCut.exe"; Description: "Launch TakeCut"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
