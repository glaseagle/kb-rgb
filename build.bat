@echo off
set MSYSTEM=MINGW64
set MSYS2_PATH_TYPE=inherit
set HOME=C:\Users\Microsoft
set USERPROFILE=C:\Users\Microsoft
C:\QMK_MSYS\usr\bin\bash.exe -l -c "cd /c/Users/Microsoft/qmk_firmware && make cxt_studio:kb_rgb"
