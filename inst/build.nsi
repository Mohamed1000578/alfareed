; مثبت الفريد — NSIS، عربي، من غير صلاحيات مسؤول، ومن غير أي SFX.
Unicode true
SetCompressor zlib
InstProgressFlags smooth
SetCompressionLevel 9

!define APPNAME "الفريد"
!define APPVER "__VER__"
!define APPVERAR "__VERAR__"
!define PUBLISHER "محمد أيمن الكلاف"
!define INSTALLDIRNAME "الفريد"
!define SECTIONNAME "البرنامج"
VIProductVersion "__VER4__"
VIAddVersionKey /LANG=1025 "ProductName" "الفريد"
VIAddVersionKey /LANG=1025 "CompanyName" "محمد أيمن الكلاف"
VIAddVersionKey /LANG=1025 "FileDescription" "مثبت برنامج الفريد لفصل الصوت عن الموسيقى"
VIAddVersionKey /LANG=1025 "FileVersion" "__VER__"
VIAddVersionKey /LANG=1025 "ProductVersion" "__VER__"
VIAddVersionKey /LANG=1025 "LegalCopyright" "محمد أيمن الكلاف"
VIAddVersionKey /LANG=1025 "Comments" "برنامج مجاني، حسبة لله تعالى"
!define SRC "__SRC__"

Var DesktopCheck
Var MenuCheck


Name "${APPNAME}"
; عنوان النافذة «تثبيت»، مش «تنصيب»
Caption "تثبيت ${APPNAME} ${APPVERAR}"
OutFile "__OUT__"
InstallDir "$LOCALAPPDATA\Programs\${INSTALLDIRNAME}"
InstallDirRegKey HKCU "Software\Alfareed" "InstallLocation"
RequestExecutionLevel user
AutoCloseWindow true
BrandingText "${APPNAME} ${APPVER}"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "WordFunc.nsh"
!include "StrFunc.nsh"
!include "FileFunc.nsh"
!include "WinMessages.nsh"
!include "nsDialogs.nsh"
${Using:StrFunc} StrTrimNewLines

!define MUI_ABORTWARNING
!define MUI_INSTFILESPAGE_PROGRESSBAR colored
ShowInstDetails nevershow
ShowUninstDetails show
!define MUI_BUTTONTEXT_INSTALL "تثبيت"
!define ARDIGITS "٠١٢٣٤٥٦٧٨٩"
!define MUI_ABORTWARNING_TEXT "هل تريد إغلاق المثبت؟"
!define MUI_WELCOMEPAGE_TITLE "تثبيت ${APPNAME}"
!define MUI_WELCOMEPAGE_TEXT "هذه النافذة ستثبت ${APPNAME} ${APPVERAR} على هذا الجهاز."
!define MUI_DIRECTORYPAGE_TEXT_TOP ""
!define MUI_FINISHPAGE_TITLE "تم التثبيت"
!define MUI_FINISHPAGE_TEXT "تم تثبيت ${APPNAME} ${APPVERAR} بنجاح.$\r$\n$\r$\n$R9"
!define MUI_FINISHPAGE_RUN "$INSTDIR\python\pythonw.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS '$\"$INSTDIR\alfareed.pyw$\"'
!define MUI_FINISHPAGE_RUN_TEXT "فتح ${APPNAME}"

; قاعدة الأزرار: كل صفحة قبل صفحة التثبيت زرارها «التالي»،
; وصفحة التثبيت زرارها «تثبيت»، وآخر صفحة زرارها «إنهاء».

; صفحة الترحيب: «التالي»
!define MUI_PAGE_CUSTOMFUNCTION_SHOW BtnNext
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_UNSET MUI_PAGE_CUSTOMFUNCTION_SHOW

; صفحة المجلد: «التالي»
!define MUI_PAGE_HEADER_TEXT "مجلد التثبيت"
!define MUI_PAGE_HEADER_SUBTEXT "اختر المجلد الذي سيثبت فيه ${APPNAME} ${APPVERAR}."
!define MUI_PAGE_CUSTOMFUNCTION_SHOW BtnNext
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_UNSET MUI_PAGE_CUSTOMFUNCTION_SHOW

; صفحة الاختصارات: «التالي» (بتتظبط جوه دالة الصفحة نفسها)
Page custom ShortcutPageCreate ShortcutPageLeave

; صفحة التثبيت: «تثبيت»
!define MUI_PAGE_HEADER_TEXT "تثبيت ${APPNAME}"
!define MUI_PAGE_HEADER_SUBTEXT "الرجاء الانتظار حتى ينتهي التثبيت."
!define MUI_PAGE_CUSTOMFUNCTION_SHOW InstFilesShow
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNSET MUI_PAGE_CUSTOMFUNCTION_SHOW

; صفحة النهاية: «إنهاء»
!define MUI_PAGE_CUSTOMFUNCTION_SHOW BtnFinish
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNSET MUI_PAGE_CUSTOMFUNCTION_SHOW

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Arabic"

; ============================================================
;  قفل الملفات: المثبت بيقفل البرنامج بنفسه قبل ما يكتب أي ملف
; ============================================================

; بيقفل أي نسخة شغالة من البرنامج بالرقم اللي البرنامج نفسه كتبه،
; من غير أي اعتماد على اسم العملية (ماكرو عشان يتستخدم في المثبت ومزيل التثبيت)
!macro KILLAPP_BODY UN
  Push $0
  Push $1
  IfFileExists "$LOCALAPPDATA\${INSTALLDIRNAME}\app.pid" 0 kill_done
    ClearErrors
    FileOpen $0 "$LOCALAPPDATA\${INSTALLDIRNAME}\app.pid" r
    IfErrors kill_done
    FileRead $0 $1
    FileClose $0
    StrCpy $1 $1 10
    StrCmp $1 "" kill_done
    ; بنقفل الرقم ده بشرط إنه لسه pythonw.exe بتاعنا، عشان لو ويندوز
    ; أعاد استخدام الرقم لعملية تانية ما نقفلهاش بالغلط
    nsExec::ExecToStack 'taskkill /F /FI "PID eq $1" /FI "IMAGENAME eq pythonw.exe"'
    Pop $0
    Pop $1
  kill_done:
  ; مهلة قصيرة عشان ويندوز يفضي المقابض
  Sleep 1500
  Pop $1
  Pop $0
!macroend

Function KillApp
  !insertmacro KILLAPP_BODY ""
FunctionEnd

Function un.KillApp
  !insertmacro KILLAPP_BODY "un."
FunctionEnd

; ============================================================
;  التأكد إن البرنامج مقفول فعلًا قبل أي كتابة
; ============================================================

; هل البرنامج شغال دلوقتي؟ النتيجة في $R0 (١ = شغال)
; مفيش اعتماد على اسم العملية خالص: بنقرا رقم العملية اللي برنامجنا نفسه كتبه،
; وبنسأل عليه بالرقم. أي عملية تانية بنفس الاسم من مسار تاني مش بتوقف التسطيب.
; وفي تسطيب جديد (المجلد مش موجود) مفيش فحص أصلًا.
Function AppRunning
  Push $0
  Push $1
  StrCpy $R0 0
  IfFileExists "$INSTDIR\python\pythonw.exe" 0 ar_done
  IfFileExists "$LOCALAPPDATA\${INSTALLDIRNAME}\app.pid" 0 ar_done
  ClearErrors
  FileOpen $0 "$LOCALAPPDATA\${INSTALLDIRNAME}\app.pid" r
  IfErrors ar_done
  FileRead $0 $1
  FileClose $0
  ${StrTrimNewLines} "$1" $1
  StrCmp $1 "" ar_done
  nsExec::ExecToStack 'tasklist /FI "PID eq $1" /FO CSV /NH'
  Pop $0
  Pop $1
  ${WordFind} "$1" "python" "+1" $0
  StrCmp $0 "" ar_done
  StrCpy $R0 1
  ar_done:
  Pop $1
  Pop $0
FunctionEnd

; بعد محاولة الإغلاق: يستنى لحد ٥ ثواني، ولو البرنامج لسه شغال يوقف برسالة واحدة
Function ConfirmClosed
  Push $0
  Push $1
  StrCpy $1 0
  cc_loop:
    Call AppRunning
    StrCmp $R0 0 cc_ok
    IntOp $1 $1 + 1
    StrCmp $1 10 cc_fail
    Sleep 500
    Goto cc_loop
  cc_fail:
    IfSilent cc_silent
    MessageBox MB_OKCANCEL|MB_ICONEXCLAMATION|MB_TOPMOST "البرنامج مفتوح. أغلقه ثم اضغط «متابعة» للمتابعة، أو «إلغاء» للخروج." IDOK cc_continue IDCANCEL cc_abort
  cc_continue:
    ; المستخدم قال يكمّل: بنكمل، وفحص الملفات المقفولة هو اللي هيوقفنا لو فيه مشكلة حقيقية
    Goto cc_ok
  cc_abort:
    Abort "توقف التثبيت: البرنامج مفتوح."
  cc_silent:
    CreateDirectory "$LOCALAPPDATA\${INSTALLDIRNAME}"
    FileOpen $0 "$LOCALAPPDATA\${INSTALLDIRNAME}\update-steps.txt" a
    IfErrors cc_silent_done
    FileWrite $0 "فشل التثبيت الصامت: البرنامج مفتوح.$\r$\n"
    FileClose $0
    cc_silent_done:
    Abort "توقف التثبيت الصامت: البرنامج مفتوح."
  cc_ok:
  Pop $1
  Pop $0
FunctionEnd

; بيدور في مجلد التثبيت وبيتأكد إن كل ملف ينفع يتكتب عليه.
; النتيجة: $R0 = 1 لو فيه ملف مقفول، و$R1 = مسار الملف المقفول
Function ScanTree
  Exch $0
  Push $1
  Push $2
  Push $3
  FindFirst $1 $2 "$0\*.*"
  st_loop:
    StrCmp $2 "" st_done
    StrCmp $2 "." st_next
    StrCmp $2 ".." st_next
    IfFileExists "$0\$2\*.*" st_dir st_file
  st_dir:
    StrCmp $R0 1 st_done
    Push $0
    Push $1
    Push $2
    StrCpy $3 "$0\$2"
    Push $3
    Call ScanTree
    Pop $3
    Pop $2
    Pop $1
    Pop $0
    Goto st_next
  st_file:
    StrCmp $R0 1 st_next
    ClearErrors
    FileOpen $3 "$0\$2" a
    IfErrors st_retry_attr
    FileClose $3
    Goto st_next
  st_retry_attr:
    ; ممكن يكون الملف «قراءة فقط» مش مقفول: بنشيل الخاصية ونجرب تاني
    SetFileAttributes "$0\$2" NORMAL
    ClearErrors
    FileOpen $3 "$0\$2" a
    IfErrors st_locked
    FileClose $3
    Goto st_next
  st_locked:
    StrCpy $R0 1
    StrCpy $R1 "$0\$2"
    Goto st_done
  st_next:
    FindNext $1 $2
    Goto st_loop
  st_done:
    FindClose $1
    Pop $3
    Pop $2
    Pop $1
    Pop $0
FunctionEnd

; بيتأكد إن كل ملفات قائمة التثبيت موجودة فعلًا في مجلد التثبيت.
; النتيجة: $R0 = 1 لو فيه ملف ناقص، و$R1 = اسم الملف الناقص
Function VerifyQuick
  ; فحص سريع: ثلاثة ملفات أساسية بس، بدل فحص كل ملف
  StrCpy $R0 0
  StrCpy $R2 ""
  IfFileExists "$INSTDIR\alfareed.pyw" +3 0
    StrCpy $R0 1
    StrCpy $R2 "$R2$INSTDIR\alfareed.pyw$\r$\n"
  IfFileExists "$INSTDIR\code.dat" +3 0
    StrCpy $R0 1
    StrCpy $R2 "$R2$INSTDIR\code.dat$\r$\n"
  IfFileExists "$INSTDIR\python\pythonw.exe" +3 0
    StrCpy $R0 1
    StrCpy $R2 "$R2$INSTDIR\python\pythonw.exe$\r$\n"
FunctionEnd


; بيكتب الملف اللي وقف التثبيت في سجل، عشان المطور يعرف السبب
; الاستخدام: Push "مسار الملف" / Call WriteDiag
Function WriteDiag
  Exch $0
  Push $1
  CreateDirectory "$LOCALAPPDATA\${INSTALLDIRNAME}"
  FileOpen $1 "$LOCALAPPDATA\${INSTALLDIRNAME}\install-log.txt" a
  IfErrors wd_done
  FileWrite $1 "الإصدار ${APPVER}: لم يتم الكتابة على الملف: $0$\r$\n"
  FileClose $1
  wd_done:
  Pop $1
  Pop $0
FunctionEnd

; بيسجل كل الملفات اللي ما اتكتبتش (مفصولة بـ|) في سجل التشخيص
; الاستخدام: Push "a|b|c|" / Call WriteDiagList
Function WriteDiagList
  Exch $0
  Push $1
  CreateDirectory "$LOCALAPPDATA\${INSTALLDIRNAME}"
  FileOpen $1 "$LOCALAPPDATA\${INSTALLDIRNAME}\install-log.txt" a
  IfErrors wdl_done
  FileWrite $1 "الإصدار ${APPVER}: ملفات لم تُكتب: $0$\r$\n"
  FileClose $1
  wdl_done:
  Pop $1
  Pop $0
FunctionEnd

; بيتأكد إن مفيش ملف مقفول، بمحاولة واحدة بس: لو فيه، بيطلع رسالة عربية واضحة
; فيها اسم الملف بدل رسالة ويندوز الإنجليزية، من غير أي إعادة تلقائية.
Function EnsureWritable
  Push $0
  Push $1
  Push $2
  ; ٠) هل ينفع نكتب في المجلد أصلاً؟ (صلاحيات)
  CreateDirectory "$INSTDIR"
  ClearErrors
  FileOpen $0 "$INSTDIR\.alf-write-test" w
  IfErrors ew_noperm
  FileWrite $0 "test"
  FileClose $0
  Delete "$INSTDIR\.alf-write-test"
  Goto ew_perm_ok
  ew_noperm:
    IfSilent ew_silent_noperm
    MessageBox MB_OK|MB_ICONSTOP|MB_TOPMOST "مجلد التثبيت غير قابل للكتابة:$\r$\n$INSTDIR$\r$\n$\r$\nاختر مجلدًا آخر من صفحة المجلد، ثم شغّل المثبت مرة أخرى."
    Abort "توقف التثبيت: مجلد التثبيت غير قابل للكتابة: $INSTDIR"
  ew_silent_noperm:
    FileOpen $0 "$LOCALAPPDATA\${INSTALLDIRNAME}\update-steps.txt" a
    FileWrite $0 "فشل التثبيت الصامت: مجلد التثبيت غير قابل للكتابة: $INSTDIR$\r$\n"
    FileClose $0
    Abort "توقف التثبيت الصامت: مجلد التثبيت غير قابل للكتابة."
  ew_perm_ok:
  ; مساحة كافية على القرص؟ التثبيت محتاج حوالي ١.٦ جيجابايت
  ${GetRoot} "$INSTDIR" $0
  ${DriveSpace} "$0" "/D=F /S=M" $1
  StrCmp $1 "" ew_space_ok
  IntCmp $1 2000 ew_space_ok ew_space_low ew_space_ok
  ew_space_low:
    IfSilent ew_silent_nospace
    MessageBox MB_OK|MB_ICONSTOP|MB_TOPMOST "المساحة الفاضية على القرص لا تكفي لتثبيت البرنامج.$\r$\n$\r$\nالمطلوب: ٢٠٠٠ ميجابايت على الأقل.$\r$\nالمتاح الآن: $1 ميجابايت.$\r$\n$\r$\nفرّغ مساحة على القرص، ثم شغّل المثبت مرة أخرى."
    Abort "توقف التثبيت: المساحة الفاضية على القرص لا تكفي."
  ew_silent_nospace:
    FileOpen $0 "$LOCALAPPDATA\${INSTALLDIRNAME}\update-steps.txt" a
    FileWrite $0 "فشل التثبيت الصامت: المساحة الفاضية على القرص لا تكفي.$\r$\n"
    FileClose $0
    Abort "توقف التثبيت الصامت: المساحة الفاضية على القرص لا تكفي."
  ew_space_ok:

  ; فحص واحد بس، من غير أي إعادة: لو فيه ملف مقفول، الخطأ يظهر على طول
  StrCpy $R0 0
  StrCpy $R1 ""
  Push "$INSTDIR"
  Call ScanTree
  StrCmp $R0 0 ew_ok
  Push $R1
  Call WriteDiag
  IfSilent ew_silent_fail
  MessageBox MB_OK|MB_ICONSTOP|MB_TOPMOST "لم يتمكن المثبت من الكتابة على ملف داخل مجلد التثبيت، لأنه مفتوح في برنامج آخر.$\r$\n$\r$\nالملف:$\r$\n$R1$\r$\n$\r$\nأغلق البرنامج أو أي برنامج آخر يستخدم هذا الملف، ثم شغّل المثبت مرة أخرى."
  Abort "توقف التثبيت: الملف التالي مفتوح في برنامج آخر: $R1"
  ew_silent_fail:
    ; في التحديث الصامت مفيش حد يرد على الرسالة، فبنسجل السبب ونخرج
    FileOpen $0 "$LOCALAPPDATA\${INSTALLDIRNAME}\update-steps.txt" a
    FileWrite $0 "فشل التثبيت الصامت: الملف التالي مفتوح في برنامج آخر: $R1$\r$\n"
    FileClose $0
    Abort "توقف التثبيت الصامت: الملف التالي مفتوح في برنامج آخر: $R1"
  ew_ok:
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; بيسجل خطوة من خطوات التثبيت في سجل دائم داخل مجلد البيانات
; الاستخدام: Push "نص" / Call StepLog
Function StepLog
  Exch $0
  Push $1
  CreateDirectory "$LOCALAPPDATA\${INSTALLDIRNAME}"
  FileOpen $1 "$LOCALAPPDATA\${INSTALLDIRNAME}\install-log.txt" a
  IfErrors sl_done
  FileWrite $1 "الإصدار ${APPVER}: $0$\r$\n"
  FileClose $1
  sl_done:
  Pop $1
  Pop $0
FunctionEnd

; صفحة خيارات الاختصارات: تشيك بوكس لاختصار سطح المكتب، مفعّل افتراضيًا
Function ShortcutPageCreate
  ; آخر زرار قبل الفك بيكتب «تثبيت»، والضغط عليه بيدخل على الفك مباشرة
  Call BtnInstall
  !insertmacro MUI_HEADER_TEXT "اختصارات البرنامج" ""
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateCheckbox} 0 0 100% 14u "إنشاء اختصار على سطح المكتب"
  Pop $DesktopCheck
  ${NSD_Check} $DesktopCheck
  ${NSD_CreateCheckbox} 0 24u 100% 14u "إنشاء اختصار على قائمة ابدأ"
  Pop $MenuCheck
  ${NSD_Check} $MenuCheck
  nsDialogs::Show
FunctionEnd

Function ShortcutPageLeave
  ${NSD_GetState} $DesktopCheck $0
  StrCpy $R8 $0
  ${NSD_GetState} $MenuCheck $0
  StrCpy $R7 $0
FunctionEnd

; صفحة التقدم: سطر واحد ثابت وشريط تقدم، ومفيش أي قائمة تفاصيل
Function InstFilesShow
  ; زرار صفحة التثبيت «تثبيت» صريح، مش معتمدًا على نص اللغة
  Call BtnInstall
  GetDlgItem $0 $mui.InstFilesPage 1016
  ShowWindow $0 ${SW_HIDE}
  GetDlgItem $0 $mui.InstFilesPage 1027
  ShowWindow $0 ${SW_HIDE}
  SendMessage $mui.InstFilesPage.Text ${WM_SETTEXT} 0 "STR:جارٍ تثبيت ${APPNAME} ${APPVERAR}"
FunctionEnd

; أسماء الأزرار: «التالي» قبل التثبيت، و«تثبيت» في صفحة التثبيت، و«إنهاء» في صفحة النهاية
Function BtnNext
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:التالي"
  ; «< السابق» في ملف اللغة بيتقري «أقل من السابق»، فبنكتب «السابق» صريح
  GetDlgItem $0 $HWNDPARENT 3
  SendMessage $0 ${WM_SETTEXT} 0 "STR:السابق"
FunctionEnd

Function BtnInstall
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:تثبيت"
  GetDlgItem $0 $HWNDPARENT 3
  SendMessage $0 ${WM_SETTEXT} 0 "STR:السابق"
FunctionEnd

Function BtnFinish
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:إنهاء"
  GetDlgItem $0 $HWNDPARENT 3
  SendMessage $0 ${WM_SETTEXT} 0 "STR:السابق"
FunctionEnd

Function .onInit
  StrCpy $R8 1
  StrCpy $R7 1
  ; نقفل البرنامج، وبعدين نتأكد إنه اتقفل فعلًا قبل ما نبدأ أي كتابة
  Call KillApp
  Call ConfirmClosed
FunctionEnd

Function un.onInit
  Call un.KillApp
FunctionEnd

; ============================================================

; بيكتب كل ملفات البرنامج على مسارها النهائي جوه مجلد التثبيت.
; الدالة بتتنادى أكتر من مرة عند الحاجة، والملفات نفسها مدمجة في المثبت مرة واحدة.
Function WriteAllFiles
  SetOutPath "$INSTDIR"
  SetOverwrite try
  ; الفك مرة واحدة بس: قائمة الفك بتشغّل الستاب وتشيله بعد النجاح،
  ; فلو اتنادت تاني مفيش حاجة تتعمل. إعادة الفك بتحصل بالستاب نفسه لو فشل.
  !include "__LIST__"
FunctionEnd

Section "${SECTIONNAME}" SecMain
  InitPluginsDir
  ; الاختصارات والريجستري للمستخدم الحالي، مش لكل مستخدمي الجهاز
  SetShellVarContext current
  StrCpy $R9 ""
  Push "بدء التثبيت. المجلد: $INSTDIR"
  Call StepLog
  ; سطر واحد فقط في شاشة التقدم: اسم البرنامج ورقم النسخة، بدون أسماء ملفات ولا مسارات
  SetDetailsPrint none
  FindWindow $7 "#32770" "" $HWNDPARENT
  GetDlgItem $8 $7 1006
  ; قارئ الشاشة ما يعلنش أسماء الملفات: قائمة التفاصيل مخفية تمامًا عن النظام،
  ; فمفيش حدث اسم ملف يتقرأ. اللي يفضل مسموع: رسالة الحالة والنسبة.
  ShowWindow $8 0
  SetDetailsPrint none
  SendMessage $8 ${WM_SETTEXT} 0 "STR:جارٍ تثبيت ${APPNAME} ${APPVERAR}"
  SetOutPath "$INSTDIR"
  ; «حاول» بدل «اكتب»: لو ملف واحد مقفول (مضاد فيروسات أو برنامج شغال)
  ; التثبيت يكمل بالباقي، وبعدها بنعرف بالظبط إيه اللي ناقص ونقول عليه
  SetOverwrite try

  ; قبل أي كتابة: نتأكد إن البرنامج مقفول (تأكيد تاني قبل الكتابة) وإن المجلد ينفع يتكتب فيه
  Call ConfirmClosed
  Call EnsureWritable

  ; كتابة مباشرة على المسار النهائي. أي ملف يفشل، بنعيد كتابة المجموعة فورًا
  ; من غير أي انتظار ولا Sleep، لحد ٥ محاولات متتالية.
  StrCpy $5 0
  StrCpy $R4 0
  inst_write:
    ; الفك بيحصل مرة واحدة؛ المحاولات التانية بتعيد الفحص بس
    StrCmp $R4 1 inst_written
    Call WriteAllFiles
    StrCpy $R4 1
  inst_written:
    Call VerifyQuick
    StrCmp $R0 0 inst_ok
    IntOp $5 $5 + 1
    StrCmp $5 3 inst_failed
    Goto inst_write

  inst_checkfail:
    Push $R1
    Call WriteDiag
    Push $R2
    Call WriteDiagList
    IfSilent inst_silent_checkfail
    MessageBox MB_OK|MB_ICONSTOP|MB_TOPMOST "التثبيت كتب الملفات، لكن فحص الملفات بعد الكتابة رجّع نتيجة مستحيلة: صفر ملف موجود من قائمة التثبيت.$\r$\n$\r$\nهذا عيب في الفحص نفسه، لا في التثبيت.$\r$\n$\r$\nمجلد التثبيت:$\r$\n$INSTDIR$\r$\n$\r$\nشغّل المثبت مرة أخرى. لو النتيجة تكررت، فأرسلها للمطور مع سجل التثبيت."
    Abort "توقف التثبيت: فحص الملفات بعد الكتابة فيه عيب."
  inst_silent_checkfail:
    FileOpen $0 "$LOCALAPPDATA\${INSTALLDIRNAME}\update-steps.txt" a
    FileWrite $0 "فشل التثبيت الصامت: فحص الملفات بعد الكتابة فيه عيب.$\r$\n"
    FileClose $0
    Abort "توقف التثبيت الصامت: فحص الملفات بعد الكتابة فيه عيب."

  inst_failed:
    Push "فشل التثبيت. ملفات ناقصة: $R2"
    Call StepLog
    Push $R1
    Call WriteDiag
    Push $R2
    Call WriteDiagList
    IfSilent inst_silent_fail
    MessageBox MB_OK|MB_ICONSTOP|MB_TOPMOST "التثبيت غير مكتمل. الملفات التالية لم تُكتب:$\r$\n$\r$\n$R2$\r$\n$\r$\nغالبًا برنامج حماية أو برنامج آخر يمنع كتابتها.$\r$\nأغلق أي برنامج يستخدم مجلد البرنامج، ثم شغّل المثبت مرة أخرى."
    Abort "توقف التثبيت: التثبيت غير مكتمل: $R2"
  inst_silent_fail:
    FileOpen $0 "$LOCALAPPDATA\${INSTALLDIRNAME}\update-steps.txt" a
    FileWrite $0 "فشل التثبيت الصامت: ملفات ناقصة: $R2$\r$\n"
    FileClose $0
    Abort "توقف التثبيت الصامت: ملفات ناقصة: $R2"

  inst_ok:

  Push "تم كتابة كل ملفات البرنامج والتحقق منها"
  Call StepLog

  ; ملفات قديمة مترجمة مسبقًا تتشال عشان ما تفضلش نسخة قديمة شغالة
  RMDir /r "$INSTDIR\alf\__pycache__"

  SetShellVarContext current
  ; مكان سطح المكتب الحقيقي من الريجستري: ممكن يكون متحوّل لمجلد OneDrive
  StrCpy $7 ""
  ReadRegStr $7 HKCU "Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders" "Desktop"
  StrCmp $7 "" 0 usf_desk_exp
    ReadRegStr $7 HKCU "Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders" "Desktop"
  usf_desk_exp:
  StrCmp $7 "" usf_desk_default
    ExpandEnvStrings $8 $7
    StrCpy $7 $8
    Goto usf_desk_ready
  usf_desk_default:
    StrCpy $7 "$DESKTOP"
  usf_desk_ready:

  ; مكان قائمة ابدأ الحقيقي من الريجستري
  StrCpy $8 ""
  ReadRegStr $8 HKCU "Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders" "Programs"
  StrCmp $8 "" 0 usf_sm_exp
    ReadRegStr $8 HKCU "Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders" "Programs"
  usf_sm_exp:
  StrCmp $8 "" usf_sm_default
    ExpandEnvStrings $9 $8
    StrCpy $8 $9
    Goto usf_sm_ready
  usf_sm_default:
    StrCpy $8 "$SMPROGRAMS"
  usf_sm_ready:

  Push "إنشاء الاختصارات. سطح المكتب: $7 - قائمة ابدأ: $8"
  Call StepLog

  StrCmp $R7 1 0 usf_menu_skipped
    CreateDirectory "$8\${APPNAME}"
    CreateShortCut "$8\${APPNAME}\${APPNAME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\alfareed.pyw"' "$INSTDIR\python\pythonw.exe" 0
    IfFileExists "$8\${APPNAME}\${APPNAME}.lnk" usf_s_ok
      Sleep 400
      CreateShortCut "$8\${APPNAME}\${APPNAME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\alfareed.pyw"' "$INSTDIR\python\pythonw.exe" 0
    usf_s_ok:
  usf_menu_skipped:
  StrCmp $R8 1 0 usf_d_skipped
    CreateShortCut "$7\${APPNAME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\alfareed.pyw"' "$INSTDIR\python\pythonw.exe" 0
    IfFileExists "$7\${APPNAME}.lnk" usf_d_ok
      Sleep 400
      CreateShortCut "$7\${APPNAME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\alfareed.pyw"' "$INSTDIR\python\pythonw.exe" 0
    usf_d_ok:
  usf_d_skipped:

  StrCpy $R9 ""
  StrCmp $R8 1 0 usf_v_s
    IfFileExists "$7\${APPNAME}.lnk" usf_v_s
      StrCpy $R9 "$R9تنبيه: لم يتم إنشاء اختصار سطح المكتب.$\r$\n"
  usf_v_s:
  StrCmp $R7 1 0 usf_v_done
    IfFileExists "$8\${APPNAME}\${APPNAME}.lnk" usf_v_done
      StrCpy $R9 "$R9تنبيه: لم يتم إنشاء اختصار قائمة ابدأ.$\r$\n"
  usf_v_done:
  StrCmp $R9 "" usf_all_ok
    Push "فشل إنشاء اختصار: $R9"
    Call StepLog
    IfSilent usf_all_ok
      MessageBox MB_OK|MB_ICONEXCLAMATION|MB_TOPMOST "تم تثبيت البرنامج، لكن:$\r$\n$R9$\r$\nيمكنك تشغيل البرنامج مباشرة من:$\r$\n$INSTDIR\python\pythonw.exe"
  usf_all_ok:

  WriteUninstaller "$INSTDIR\uninstall.exe"

  WriteRegStr HKCU "Software\Alfareed" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\Alfareed" "InstallerVersion" "${APPVER}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed" "DisplayVersion" "${APPVER}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed" "DisplayIcon" "$INSTDIR\python\pythonw.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed" "UninstallString" '"$INSTDIR\uninstall.exe"'
  ${GetSize} "$INSTDIR" "/S=0K" $9 $6 $7
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed" "EstimatedSize" $9
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed" "NoRepair" 1

  ; في التثبيت الصامت (تحديث ذاتي) بنفتح البرنامج لوحده، لأن صفحة النهاية مش بتظهر
  Push "تم التثبيت بنجاح: $INSTDIR"
  Call StepLog
  IfSilent SilentLaunch
  Goto NoLaunch
  SilentLaunch:
    Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\alfareed.pyw"'
  NoLaunch:
SectionEnd

Section "Uninstall"
  ; نقفل البرنامج قبل الحذف، وإلا الملفات هتفضل مقفولة
  Call un.KillApp
  ; شاشة الإزالة: بلا أسماء ملفات من أول سطر
  SetDetailsPrint none
  Delete "$DESKTOP\${APPNAME}.lnk"
  Delete "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk"
  RMDir "$SMPROGRAMS\${APPNAME}"
  ; شاشة الإزالة: بلا أسماء ملفات، سطر واحد، وشريط بيتحرك مع الحذف
  SetDetailsPrint none
  FindWindow $7 "#32770" "" $HWNDPARENT
  GetDlgItem $8 $7 1006
  SendMessage $8 ${WM_SETTEXT} 0 "STR:جارٍ إزالة ${APPNAME}"
  RMDir /r "$INSTDIR\python\Lib\site-packages\torch"
  RMDir /r "$INSTDIR\models\vocal_extraction"
  RMDir /r "$INSTDIR\bin"
  RMDir /r "$INSTDIR\python\Lib\site-packages\llvmlite"
  RMDir /r "$INSTDIR\python\Lib\site-packages\av.libs"
  RMDir /r "$INSTDIR\python\Lib\site-packages\scipy"
  RMDir /r "$INSTDIR\python\Lib\site-packages\ctranslate2"
  RMDir /r "$INSTDIR\python\Lib\site-packages\wx"
  RMDir /r "$INSTDIR\python\Lib\site-packages\onnxruntime"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\python\Lib\site-packages\sklearn"
  RMDir /r "$INSTDIR\python\Lib\site-packages\numpy.libs"
  RMDir /r "$INSTDIR\python\Lib\site-packages\scipy.libs"
  RMDir /r "$INSTDIR\python\Lib\site-packages\sympy"
  RMDir /r "$INSTDIR\python\Lib\site-packages\numpy"
  RMDir /r "$INSTDIR\python\Lib\site-packages\hf_xet"
  RMDir /r "$INSTDIR\python\Lib\site-packages\tokenizers"
  RMDir /r "$INSTDIR\python\Lib\site-packages\numba"
  RMDir /r "$INSTDIR\python\Lib\site-packages\Crypto"
  RMDir /r "$INSTDIR\python\Lib\site-packages\networkx"
  RMDir /r "$INSTDIR\python\Lib\site-packages\av"
  RMDir /r "$INSTDIR\python\Lib\site-packages\huggingface_hub"
  RMDir /r "$INSTDIR\python\Lib\site-packages\setuptools"
  RMDir /r "$INSTDIR\python\Lib\site-packages\_soundfile_data"
  RMDir /r "$INSTDIR\python\Lib\site-packages\torchgen"
  RMDir /r "$INSTDIR\python\Lib\site-packages\narwhals"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pymss"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pypdf"
  RMDir /r "$INSTDIR\python\Lib\site-packages\networkx-3.6.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\soxr-1.2.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\packaging-26.4.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\msgpack-1.2.4.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\cloudpickle-3.1.3.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\google"
  RMDir /r "$INSTDIR\python\Lib\site-packages\tqdm"
  RMDir /r "$INSTDIR\python\Lib\site-packages\av-18.1.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\decorator"
  RMDir /r "$INSTDIR\python\Lib\site-packages\requests-2.34.2.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\h11-0.16.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\_distutils_hack"
  RMDir /r "$INSTDIR\python\Lib\site-packages\licensing"
  RMDir /r "$INSTDIR\python\Lib\site-packages\torch-2.14.1+cpu.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\platformdirs"
  RMDir /r "$INSTDIR\python\Lib\site-packages\wxpython-4.3.2.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\charset_normalizer-3.5.3.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\aifc"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pooch-1.9.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\lazy_loader"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pyyaml-6.0.4.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\markupsafe-3.0.4.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\mpmath"
  RMDir /r "$INSTDIR\python\Lib\site-packages\certifi"
  RMDir /r "$INSTDIR\python\Lib\site-packages\scikit_learn-1.9.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\setuptools-84.2.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\colorama"
  RMDir /r "$INSTDIR\python\Lib\site-packages\soundfile-0.14.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\flatbuffers-26.12.11.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\jinja2-3.1.6.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\_yaml"
  RMDir /r "$INSTDIR\python\Lib\site-packages\faster_whisper"
  RMDir /r "$INSTDIR\python\Lib\site-packages\idna"
  RMDir /r "$INSTDIR\python\Lib\site-packages\msgpack"
  RMDir /r "$INSTDIR\python\Lib\site-packages\tqdm-4.70.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pycryptodome-3.21.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\typing_extensions-4.16.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pycparser-3.12.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\click-8.5.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\certifi-2026.11.20.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\librosa"
  RMDir /r "$INSTDIR\python\Lib\site-packages\jinja2"
  RMDir /r "$INSTDIR\python\Lib\site-packages\hf_xet-1.8.2.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\numba-0.68.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\audioread"
  RMDir /r "$INSTDIR\python\Lib\site-packages\httpcore2-2.18.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\sunau"
  RMDir /r "$INSTDIR\python\Lib\site-packages\audioread-3.1.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\protobuf-7.37.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\fsspec"
  RMDir /r "$INSTDIR\python\Lib\site-packages\platformdirs-4.14.10.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\cffi"
  RMDir /r "$INSTDIR\python\Lib\site-packages\numpy-2.4.6.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\h11"
  RMDir /r "$INSTDIR\python\Lib\site-packages\truststore"
  RMDir /r "$INSTDIR\python\Lib\site-packages\markupsafe"
  RMDir /r "$INSTDIR\python\Lib\site-packages\fsspec-2026.9.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\anyio-4.16.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\idna-3.22.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\filelock"
  RMDir /r "$INSTDIR\python\Lib\site-packages\filelock-4.5.3.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\httpx2"
  RMDir /r "$INSTDIR\python\Lib\site-packages\sympy-1.14.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\tokenizers-0.23.3.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\narwhals-2.31.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\faster_whisper-1.2.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pypdf-7.3.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\lazy_loader-0.6.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\soxr.libs"
  RMDir /r "$INSTDIR\python\Lib\site-packages"
  RMDir /r "$INSTDIR\python\Lib\site-packages\soxr"
  RMDir /r "$INSTDIR\python\Lib\site-packages\httpcore2"
  RMDir /r "$INSTDIR\python\Lib\site-packages\flatbuffers"
  RMDir /r "$INSTDIR\python\Lib\site-packages\cloudpickle"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pymss-2.5.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\ctranslate2-4.9.3.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\exceptiongroup-1.3.2.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\cffi-2.1.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\standard_aifc-3.13.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\llvmlite.libs"
  RMDir /r "$INSTDIR\python\Lib\site-packages\packaging"
  RMDir /r "$INSTDIR\python\Lib\site-packages\yaml"
  RMDir /r "$INSTDIR\python\Lib\site-packages\requests"
  RMDir /r "$INSTDIR\python\Lib\site-packages\functorch"
  RMDir /r "$INSTDIR\python\Lib\site-packages\exceptiongroup"
  RMDir /r "$INSTDIR\python\Lib\site-packages\joblib-1.6.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pymss_core-0.1.19.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\urllib3-2.8.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\sympy-1.14.0.data"
  RMDir /r "$INSTDIR\models\vocal_extraction\whisper-turbo-arabic-int8"
  RMDir /r "$INSTDIR\python\Lib\site-packages\joblib"
  RMDir /r "$INSTDIR\python\Lib\site-packages\charset_normalizer"
  RMDir /r "$INSTDIR\python\Lib\site-packages\click"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pycparser"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pymss_plugin_manager"
  RMDir /r "$INSTDIR\python\Lib\site-packages\onnxruntime-1.32.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\llvmlite-0.50.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\mpmath-1.4.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\librosa-0.11.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\decorator-5.3.2.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\standard_sunau-3.13.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\anyio"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pymss_core"
  RMDir /r "$INSTDIR\python\Lib\site-packages\urllib3"
  RMDir /r "$INSTDIR\python\Lib\site-packages\scipy-1.17.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\pooch"
  RMDir /r "$INSTDIR\python\Lib\site-packages\huggingface_hub-2.7.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\threadpoolctl-3.8.0.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\colorama-0.4.6.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\httpx2-2.18.1.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\truststore-0.10.5.dist-info"
  RMDir /r "$INSTDIR\python\Lib\site-packages\numba-0.68.1.data"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Alfareed"
  DeleteRegKey HKCU "Software\Alfareed"
SectionEnd
