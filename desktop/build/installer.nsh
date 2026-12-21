; Skip a whole subtree if an older installation put a library or junction inside.
!macro removeDisposable folder
  Push "$INSTDIR\UserData\${folder}"
  Call un.checkScoreFolder
  Pop $R8
  StrCmp $R8 "safe" 0 +2
  RMDir /r "$INSTDIR\UserData\${folder}"
!macroend

!ifdef BUILD_UNINSTALLER
Function un.checkScoreFolder
  Exch $R0
  Push $R1
  Push $R2
  Push $R3
  Push $R4
  StrCpy $R4 "keep"
  System::Call 'kernel32::GetFileAttributesW(w "$R0") i.r13'
  IntOp $R3 $R3 & 0x400
  IntCmp $R3 0 0 finish finish
  IfFileExists "$R0\work\history.db" finish
  IfFileExists "$R0\.score-trans.json" finish
  IfFileExists "$R0\settings.db" finish
  IfFileExists "$R0\history.db" finish
  IfFileExists "$R0\storage-paths.json" finish
  FindFirst $R1 $R2 "$R0\*.*"
  loop:
    StrCmp $R2 "" done
    StrCmp $R2 "." next
    StrCmp $R2 ".." next
    System::Call 'kernel32::GetFileAttributesW(w "$R0\$R2") i.r13'
    IntOp $R3 $R3 & 0x410
    IntCmp $R3 0 next
    IntCmp $R3 16 folder stop stop
  folder:
    Push "$R0\$R2"
    Call un.checkScoreFolder
    Pop $R3
    StrCmp $R3 "safe" next stop
  next:
    FindNext $R1 $R2
    Goto loop
  done:
    StrCpy $R4 "safe"
  stop:
    FindClose $R1
  finish:
    StrCpy $R0 $R4
    Pop $R4
    Pop $R3
    Pop $R2
    Pop $R1
    Exch $R0
FunctionEnd
!endif

; Only remove known application folders. Never recursively remove the install root.
!macro customRemoveFiles
  RMDir /r "$INSTDIR\resources"
  RMDir /r "$INSTDIR\locales"
  Delete "$INSTDIR\${APP_EXECUTABLE_FILENAME}"
  Delete "$INSTDIR\d3dcompiler_47.dll"
  Delete "$INSTDIR\ffmpeg.dll"
  Delete "$INSTDIR\libEGL.dll"
  Delete "$INSTDIR\libGLESv2.dll"
  Delete "$INSTDIR\vk_swiftshader.dll"
  Delete "$INSTDIR\vulkan-1.dll"
  Delete "$INSTDIR\chrome_100_percent.pak"
  Delete "$INSTDIR\chrome_200_percent.pak"
  Delete "$INSTDIR\resources.pak"
  Delete "$INSTDIR\snapshot_blob.bin"
  Delete "$INSTDIR\v8_context_snapshot.bin"
  Delete "$INSTDIR\icudtl.dat"
  Delete "$INSTDIR\vk_swiftshader_icd.json"
  Delete "$INSTDIR\LICENSE.electron.txt"
  Delete "$INSTDIR\LICENSES.chromium.html"
  ${ifNot} ${isUpdated}
    ; Retain legacy uploads until every library has imported its originals.
    !insertmacro removeDisposable "cache\electron-session"
    !insertmacro removeDisposable "cache\render-navigation"
    !insertmacro removeDisposable "cache\pipeline"
    !insertmacro removeDisposable "cache\audiveris"
    !insertmacro removeDisposable "temp"
    !insertmacro removeDisposable "engines"
    !insertmacro removeDisposable "downloads\engines"
  ${endIf}
!macroend
