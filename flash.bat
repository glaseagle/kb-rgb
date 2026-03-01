@echo off
echo Flashing cxt_studio_kb_rgb.hex to keyboard...
echo Make sure keyboard is in bootloader mode (hold ESC while plugging in).
echo.
set MSYSTEM=MINGW64
set MSYS2_PATH_TYPE=inherit
set HOME=C:\Users\Microsoft
C:\QMK_MSYS\usr\bin\bash.exe -l -c "dfu-programmer atmega32u4 erase --force && dfu-programmer atmega32u4 flash /c/Users/Microsoft/qmk_firmware/cxt_studio_kb_rgb.hex && dfu-programmer atmega32u4 reset && echo DONE - keyboard rebooting"
pause
