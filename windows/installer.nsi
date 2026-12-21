!include "MUI2.nsh"

Name "PocketMedia Studio 2.3.0"
OutFile "dist/PocketMedia-Studio-Windows-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\PocketMedia Studio"
InstallDirRegKey HKCU "Software\PocketMedia Studio" "InstallDir"
RequestExecutionLevel user
SetCompressor zlib

!define MUI_ABORTWARNING
!define MUI_ICON "app_icon.ico"
!define MUI_UNICON "app_icon.ico"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES

!define MUI_FINISHPAGE_RUN "$INSTDIR\PocketMedia Studio.exe"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

Section "PocketMedia Studio" SecMain
  SetOutPath "$INSTDIR"
  File /r "dist/PocketMedia Studio/*"

  WriteRegStr HKCU "Software\PocketMedia Studio" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PocketMediaStudio" "DisplayName" "PocketMedia Studio"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PocketMediaStudio" "DisplayVersion" "2.3.0"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PocketMediaStudio" "Publisher" "Shades Production (Krishna)"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PocketMediaStudio" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PocketMediaStudio" "DisplayIcon" '"$INSTDIR\PocketMedia Studio.exe"'

  CreateDirectory "$SMPROGRAMS\PocketMedia Studio"
  CreateShortcut "$SMPROGRAMS\PocketMedia Studio\PocketMedia Studio.lnk" "$INSTDIR\PocketMedia Studio.exe"
  CreateShortcut "$SMPROGRAMS\PocketMedia Studio\Uninstall PocketMedia Studio.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\PocketMedia Studio.lnk" "$INSTDIR\PocketMedia Studio.exe"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\PocketMedia Studio.lnk"
  RMDir /r "$SMPROGRAMS\PocketMedia Studio"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "Software\PocketMedia Studio"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PocketMediaStudio"
SectionEnd
