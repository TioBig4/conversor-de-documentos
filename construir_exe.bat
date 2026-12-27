@echo off
rem ====================================================================
rem  Gera o ConversorDeDocumentos.exe
rem
rem  Uso:  construir_exe.bat            -> uma pasta com o .exe (RECOMENDADO)
rem        construir_exe.bat onefile    -> um unico arquivo .exe (abre mais devagar)
rem
rem  Precisa de: Python instalado e internet (para baixar as bibliotecas).
rem  Na primeira vez demora alguns minutos.
rem ====================================================================
setlocal
cd /d "%~dp0"

set MODO=--onedir
if /i "%~1"=="onefile" set MODO=--onefile

echo.
echo [1/5] Criando um ambiente limpo (pasta build_venv)...
if not exist build_venv\Scripts\python.exe (
    py -m venv build_venv
    if errorlevel 1 python -m venv build_venv
    if not exist build_venv\Scripts\python.exe goto erro
)
call build_venv\Scripts\activate.bat

echo.
echo [2/5] Instalando as bibliotecas (pode demorar)...
python -m pip install --upgrade pip
if errorlevel 1 goto erro
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto erro

echo.
echo [3/5] Preparando o leitor de icones do Windows (comtypes)...
python -c "import comtypes.client; comtypes.client.GetModule('UIAutomationCore.dll'); print('ok')"
if errorlevel 1 goto erro

echo.
echo [4/5] Gerando o .exe...
pyinstaller --noconfirm --clean --windowed %MODO% ^
  --name ConversorDeDocumentos --icon icone.ico ^
  --collect-all pywinauto --collect-all comtypes --collect-all pdf2docx ^
  --collect-data docx --collect-data reportlab ^
  --hidden-import comtypes.gen.UIAutomationClient ^
  --hidden-import pystray._win32 ^
  --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 ^
  gesto.py
if errorlevel 1 goto erro

echo.
echo [5/5] Compactando para compartilhar...
if "%MODO%"=="--onedir" (
    copy /y LEIA-ME.txt "dist\ConversorDeDocumentos\LEIA-ME.txt" >nul
    powershell -NoProfile -Command "Compress-Archive -Path 'dist\ConversorDeDocumentos\*' -DestinationPath 'ConversorDeDocumentos.zip' -Force"
    set PROGRAMA=dist\ConversorDeDocumentos\ConversorDeDocumentos.exe
) else (
    copy /y LEIA-ME.txt "dist\LEIA-ME.txt" >nul
    powershell -NoProfile -Command "Compress-Archive -Path 'dist\ConversorDeDocumentos.exe','dist\LEIA-ME.txt' -DestinationPath 'ConversorDeDocumentos.zip' -Force"
    set PROGRAMA=dist\ConversorDeDocumentos.exe
)
if errorlevel 1 goto erro

echo.
echo ====================================================================
echo  PRONTO!
echo    Programa:             %PROGRAMA%
echo    Para compartilhar:    ConversorDeDocumentos.zip
echo.
echo  ANTES de compartilhar, teste no seu computador:
echo    %PROGRAMA% --verificar
echo  (aparece uma caixa dizendo o que esta funcionando e o que nao)
echo ====================================================================
pause
exit /b 0

:erro
echo.
echo *** ALGO DEU ERRADO. Copie as mensagens acima e envie para quem esta ajudando. ***
pause
exit /b 1
