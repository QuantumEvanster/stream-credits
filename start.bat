@echo off
title Stream Credits
cd /d "%~dp0"
where py >nul 2>nul && (py credits_server.py & goto :end)
where python >nul 2>nul && (python credits_server.py & goto :end)
echo Python is not installed. Get it from https://www.python.org/downloads/
echo (tick "Add python.exe to PATH" during install), then run this again.
pause
:end
