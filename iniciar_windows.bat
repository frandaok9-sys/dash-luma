@echo off
rem Abre Dash Luma. Doble clic en este archivo (o en un acceso directo a este archivo).
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (py -3 dash_luma.py %*) else (python dash_luma.py %*)
pause
