@echo off
title RenderLink setup
echo Setting up RenderLink. This takes 1-3 minutes...
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/Mukesh7841/RenderLink/main/install.ps1 | iex"
echo.
pause
