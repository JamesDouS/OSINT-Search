Unicode true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
RequestExecutionLevel user
ManifestDPIAware true

!define NOMBRE "OSINT Search"
!define ANTES "Panel OSINT 2"
!define CLAVES "Software\Microsoft\Windows\CurrentVersion\Uninstall"
!define CLAVE "${CLAVES}\OSINTSearch"
Name "${NOMBRE}"
OutFile "salida\OSINT-Search-instalador.exe"
InstallDir "$LOCALAPPDATA\Programs\${NOMBRE}"

!include MUI2.nsh
!define MUI_ICON "panel.ico"
!define MUI_UNICON "panel.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${NSISDIR}\Contrib\Graphics\Wizard\nsis3-metro.bmp"
!define MUI_WELCOMEPAGE_TITLE "Instalar ${NOMBRE}"
!define MUI_WELCOMEPAGE_TEXT "Incluye todas sus herramientas, también la red Tor. No hay que instalar nada más ni ser administrador.$\r$\n$\r$\nOcupa unos 600 MB y tarda uno o dos minutos.$\r$\n$\r$\nSi ya estaba instalado, se actualiza y conserva el historial y las fichas."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Abrir ${NOMBRE}"
!define MUI_FINISHPAGE_RUN_FUNCTION Abrir
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Function Abrir
  ExecShell "" "$DESKTOP\${NOMBRE}.lnk"
FunctionEnd

!macro CERRADO CARPETA QUIEN
  IfFileExists "${CARPETA}\herramientas\python311\pythonw.exe" 0 +7
    ClearErrors
    FileOpen $0 "${CARPETA}\herramientas\python311\pythonw.exe" a
    IfErrors 0 +3
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "${QUIEN} está abierto. Hay que cerrarlo y pulsar Reintentar." /SD IDCANCEL IDRETRY -3
      Abort "No se hizo ningún cambio: ${QUIEN} está abierto."
    FileClose $0
!macroend

!macro MUDAR
  IfFileExists "$INSTDIR\*.*" mudada
  IfFileExists "$LOCALAPPDATA\Programs\${ANTES}\*.*" 0 mudada
    !insertmacro CERRADO "$LOCALAPPDATA\Programs\${ANTES}" "${ANTES}"
    ClearErrors
    Rename "$LOCALAPPDATA\Programs\${ANTES}" "$INSTDIR"
    IfErrors 0 +3
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Hay archivos de ${ANTES} en uso. Hay que cerrarlos y pulsar Reintentar." /SD IDCANCEL IDRETRY -3
      Abort "No se hizo ningún cambio: hay archivos de ${ANTES} en uso."
    Delete "$DESKTOP\${ANTES}.lnk"
    Delete "$SMPROGRAMS\${ANTES}.lnk"
    DeleteRegKey HKCU "${CLAVES}\PanelOSINT2"
  mudada:
!macroend

Section
  !insertmacro MUDAR
  !insertmacro CERRADO "$INSTDIR" "${NOMBRE}"
  RMDir /r "$INSTDIR\herramientas"
  SetOutPath "$INSTDIR"
  File panel.py red.py guardado.py cuentas.py sitios.py padron.py perfil.py index.html app.js guardado.js pistas.js style.css panel.ico README.md LICENCIAS.txt
  File /r /x __pycache__ guardia
  File /r /x __pycache__ herramientas
  File /r /x __pycache__ /x keys.db /x workspaces datos
  CreateShortcut "$DESKTOP\${NOMBRE}.lnk" "$INSTDIR\herramientas\python311\pythonw.exe" '"$INSTDIR\panel.py"' "$INSTDIR\panel.ico"
  CreateShortcut "$SMPROGRAMS\${NOMBRE}.lnk" "$INSTDIR\herramientas\python311\pythonw.exe" '"$INSTDIR\panel.py"' "$INSTDIR\panel.ico"
  WriteUninstaller "$INSTDIR\desinstalar.exe"
  WriteRegStr HKCU "${CLAVE}" "DisplayName" "${NOMBRE}"
  WriteRegStr HKCU "${CLAVE}" "DisplayIcon" "$INSTDIR\panel.ico"
  WriteRegStr HKCU "${CLAVE}" "UninstallString" '"$INSTDIR\desinstalar.exe"'
  WriteRegDWORD HKCU "${CLAVE}" "NoModify" 1
  WriteRegDWORD HKCU "${CLAVE}" "NoRepair" 1
SectionEnd

Section Uninstall
  !insertmacro CERRADO "$INSTDIR" "${NOMBRE}"
  RMDir /r "$INSTDIR\herramientas"
  RMDir /r "$INSTDIR\guardia"
  RMDir /r "$INSTDIR\__pycache__"
  Delete "$INSTDIR\*.py"
  Delete "$INSTDIR\*.js"
  Delete "$INSTDIR\index.html"
  Delete "$INSTDIR\style.css"
  Delete "$INSTDIR\panel.ico"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\LICENCIAS.txt"
  Delete "$INSTDIR\desinstalar.exe"
  Delete "$DESKTOP\${NOMBRE}.lnk"
  Delete "$SMPROGRAMS\${NOMBRE}.lnk"
  DeleteRegKey HKCU "${CLAVE}"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "¿Borrar también el historial, las fichas y lo guardado en SpiderFoot y Recon-ng? No se puede deshacer.$\r$\n$\r$\nCon No, se conservan en:$\r$\n$INSTDIR" /SD IDNO IDNO +3
    RMDir /r "$INSTDIR\mis-datos"
    RMDir /r "$INSTDIR\datos"
  RMDir "$INSTDIR"
SectionEnd
