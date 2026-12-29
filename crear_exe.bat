@echo off
cd /d "%~dp0"
echo Instalando PyInstaller...
python -m pip install --upgrade pyinstaller
echo.
echo Creando Nanix.exe (tarda unos minutos)...
python -m PyInstaller --noconfirm --clean --onefile --noconsole --uac-admin --name Nanix --icon nanix.ico --add-data "ui;ui" --add-data "nanix.ico;." main.py
echo.
if exist dist\Nanix.exe (
  copy /y dist\Nanix.exe "%USERPROFILE%\Desktop\Nanix.exe" >nul
  echo LISTO: Nanix.exe esta en tu Escritorio.
) else (
  echo ALGO HA FALLADO. Copia el texto de arriba y mandamelo.
)
pause
