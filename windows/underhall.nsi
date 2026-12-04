; Underhåll – installationsprogram för Windows (NSIS)
; Bygg: makensis -DVERSION=1.3.0 -DSTAGE=<mapp med python\ app\ Underhall.pyw> underhall.nsi
Unicode true
SetCompressor /SOLID lzma
RequestExecutionLevel user
ManifestDPIAware true

!include "MUI2.nsh"
!include "LogicLib.nsh"

!ifndef VERSION
  !define VERSION "1.3.0"
!endif
!define APPNAME "Underhåll"
!define APPKEY "Underhall"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPKEY}"

Name "${APPNAME}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\Underhall"
InstallDirRegKey HKCU "${UNINSTKEY}" "InstallLocation"
BrandingText "${APPNAME} ${VERSION}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1053 "ProductName" "${APPNAME}"
VIAddVersionKey /LANG=1053 "FileDescription" "${APPNAME} – installationsprogram"
VIAddVersionKey /LANG=1053 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1053 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1053 "LegalCopyright" "Underhåll"

!define MUI_ICON "${STAGE}\underhall.ico"
!define MUI_UNICON "${STAGE}\underhall.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Välkommen till ${APPNAME}"
!define MUI_WELCOMEPAGE_TEXT "Underhållssystem för huset och dina saker: objekt, underhållsplaner, arbetsordrar, felanmälan och reservdelar, med koppling till Home Assistant.$\r$\n$\r$\nProgrammet installeras bara för dig och kräver inga administratörsrättigheter. Allt som behövs följer med.$\r$\n$\r$\nKlicka Nästa för att fortsätta."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Starta ${APPNAME} nu"
!define MUI_FINISHPAGE_RUN_FUNCTION StartApp

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Swedish"

!macro StopRunning
  ; Stäng en körande Underhåll från installationsmappen (annars är filerna låsta)
  nsExec::Exec `powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Process pythonw,python -ErrorAction SilentlyContinue | Where-Object { $$_.Path -like '$INSTDIR\*' } | Stop-Process -Force"`
  Pop $0
  Sleep 800
!macroend

Function StartApp
  Exec '"$INSTDIR\python\pythonw.exe" -E -s "$INSTDIR\Underhall.pyw"'
FunctionEnd

Section "Underhåll" SecMain
  SectionIn RO
  !insertmacro StopRunning
  ; Byt ut programfilerna helt vid uppdatering (data ligger i %LOCALAPPDATA%\Underhall och rörs inte)
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  SetOutPath "$INSTDIR"
  File /r "${STAGE}\*.*"

  WriteUninstaller "$INSTDIR\Avinstallera.exe"

  CreateShortcut "$SMPROGRAMS\${APPNAME}.lnk" "$INSTDIR\python\pythonw.exe" '-E -s "$INSTDIR\Underhall.pyw"' "$INSTDIR\underhall.ico" 0 SW_SHOWNORMAL "" "Underhållssystem för huset"
  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\python\pythonw.exe" '-E -s "$INSTDIR\Underhall.pyw"' "$INSTDIR\underhall.ico" 0 SW_SHOWNORMAL "" "Underhållssystem för huset"

  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "Underhåll"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\underhall.ico"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Avinstallera.exe"'
  WriteRegStr HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Avinstallera.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" ${SIZE_KB}
SectionEnd

Section "Uninstall"
  !insertmacro StopRunning
  Delete "$SMPROGRAMS\${APPNAME}.lnk"
  Delete "$DESKTOP\${APPNAME}.lnk"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  Delete "$INSTDIR\Underhall.pyw"
  Delete "$INSTDIR\installerad.txt"
  Delete "$INSTDIR\underhall.ico"
  Delete "$INSTDIR\LICENS.txt"
  Delete "$INSTDIR\Avinstallera.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTKEY}"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${APPKEY}"
  IfSilent done
  MessageBox MB_YESNO|MB_ICONQUESTION "Vill du också ta bort din data (objekt, arbetsordrar, bilder och dokument)?$\r$\n$\r$\nVälj Nej om du vill behålla den till en senare installation.$\r$\n$\r$\nMappen: $LOCALAPPDATA\Underhall" /SD IDNO IDNO done
    RMDir /r "$LOCALAPPDATA\Underhall"
  done:
SectionEnd
