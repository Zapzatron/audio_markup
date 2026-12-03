@echo off
chcp 65001 >nul
mode con cols=150 lines=40 >nul
cd /d "%~dp0"
title %~n0

if not exist "audio_app.py" (
    echo ОШИБКА: файл audio_app.py не найден.
    goto :error
)

if not exist ".venv\Scripts\python.exe" (
    echo Виртуальное окружение не найдено.
    echo Сначала запустите Install.bat.
    goto :error
)

".venv\Scripts\python.exe" -m streamlit run "audio_app.py" --server.showEmailPrompt=false --browser.gatherUsageStats=false
if errorlevel 1 goto :error
pause
exit /b 0

:error
echo.
echo Не удалось запустить приложение.
pause
exit /b 1
