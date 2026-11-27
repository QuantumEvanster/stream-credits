@echo off
cd /d "%~dp0"
echo Setting up VS Code and GitHub files...
xcopy "dev-setup\vscode" ".vscode\" /E /I /Y >nul
xcopy "dev-setup\github" ".github\" /E /I /Y >nul
rmdir /s /q "dev-setup"
echo Done. Now open this folder in VS Code.
pause
(goto) 2>nul & del "%~f0"
