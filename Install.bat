@echo off
chcp 65001 >nul
mode con cols=150 lines=40 >nul
cd /d "%~dp0"
title %~n0

echo Этот скрипт создаст виртуальное окружение (.venv) и установит необходимые пакеты.
echo.
set /p choice="Вы действительно хотите запустить установку? (Да/Нет): "

if /i not "%choice%"=="Да" (
    echo.
    echo Установка отменена пользователем.
    pause
    exit /b 0
)

if not exist "requirements.txt" (
    echo.
    echo ОШИБКА: файл requirements.txt не найден.
    goto :error
)

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo ОШИБКА: Python не найден. Установите Python и добавьте его в PATH.
    goto :error
)

echo.
echo Создание виртуального окружения...
python -m venv .venv
if errorlevel 1 goto :error

echo.
echo Установка зависимостей...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo.
echo Установка успешно завершена.
pause
exit /b 0

:error
echo.
echo Установка не завершена. Проверьте сообщение об ошибке выше.
pause
exit /b 1
