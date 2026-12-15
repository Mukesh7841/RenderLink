# RenderLink - render node installer for Windows 10/11.
# Double-click "Install RenderLink.bat"; it runs this script.
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppDir = Join-Path $env:LOCALAPPDATA "RenderLink\app"
$DataDir = Join-Path $env:USERPROFILE "RenderLink"
$BinDir = Join-Path $DataDir "bin"

function Say($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }

Write-Host "RenderLink setup - render node for Blender" -ForegroundColor Yellow
Write-Host "RenderLink only uses the folder $DataDir. It never reads your other files."
Write-Host ""
$ok = Read-Host "Install now? (Y/N)"
if ($ok -notmatch "^[Yy]") { exit }

# 1. Python
Say "Checking Python"
$py = $null
foreach ($c in @("py -3", "python")) {
  try { $v = & cmd /c "$c --version" 2>$null; if ($v -match "Python 3\.(\d+)" -and [int]$Matches[1] -ge 10) { $py = $c; break } } catch {}
}
if (-not $py) {
  Write-Host "Python not found, installing it with winget..."
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
  $py = "py -3"
}
Write-Host "Python: $py"

# 2. App files + venv
Say "Copying the app"
New-Item -ItemType Directory -Force -Path $AppDir, $BinDir | Out-Null
# stop a running copy so its files can be replaced (re-install / repair)
try { Invoke-WebRequest -UseBasicParsing -Method Post -Uri "http://127.0.0.1:47822/api/quit" -Body "{}" -TimeoutSec 3 | Out-Null; Start-Sleep 3 } catch {}
Remove-Item -Recurse -Force (Join-Path $AppDir "renderlink") -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force (Join-Path $AppDir "update\staged") -ErrorAction SilentlyContinue
Copy-Item -Recurse -Force (Join-Path $Here "renderlink") $AppDir
Copy-Item -Force (Join-Path $Here "launch.py"), (Join-Path $Here "requirements.txt") $AppDir
$Launch = Join-Path $AppDir "launch.py"
if (-not (Test-Path (Join-Path $AppDir ".venv"))) { & cmd /c "$py -m venv `"$AppDir\.venv`"" }
$VPy = Join-Path $AppDir ".venv\Scripts\python.exe"
$VPyw = Join-Path $AppDir ".venv\Scripts\pythonw.exe"
& $VPy -m pip install -q --upgrade pip
& $VPy -m pip install -q -r (Join-Path $AppDir "requirements.txt")

# 3. Syncthing (moves files between the machines; official GitHub release)
Say "Syncthing"
$st = Join-Path $BinDir "syncthing.exe"
if (-not (Test-Path $st)) {
  $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "amd64" }
  $rel = Invoke-RestMethod "https://api.github.com/repos/syncthing/syncthing/releases/latest" -Headers @{ "User-Agent" = "renderlink-installer" }
  $asset = $rel.assets | Where-Object { $_.name -like "syncthing-windows-$arch-*.zip" } | Select-Object -First 1
  $zip = Join-Path $env:TEMP $asset.name
  Write-Host "Downloading $($asset.name)"
  Invoke-WebRequest $asset.browser_download_url -OutFile $zip
  $tmp = Join-Path $env:TEMP "rl-syncthing"
  Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
  Expand-Archive $zip $tmp
  Copy-Item (Get-ChildItem -Recurse $tmp -Filter syncthing.exe | Select-Object -First 1).FullName $st
}
Write-Host "Syncthing: $st"

# 4. Blender
Say "Checking Blender"
$bl = Get-ChildItem "C:\Program Files\Blender Foundation\*\blender.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
if ($bl) { Write-Host "Found: $($bl.FullName)" } else { Write-Host "Blender not found. Install the SAME version the Mac uses from blender.org, then pick blender.exe in the app (Choose Blender)." -ForegroundColor Yellow }

# 5. Shortcuts
Say "Creating shortcuts"
$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))) {
  $lnk = $ws.CreateShortcut((Join-Path $dir "RenderLink.lnk"))
  $lnk.TargetPath = $VPyw
  $lnk.Arguments = "`"$Launch`" worker"
  $lnk.WorkingDirectory = $AppDir
  $ico = Join-Path $AppDir "renderlink\ui\icon.ico"
  if (Test-Path $ico) { $lnk.IconLocation = $ico }
  $lnk.Save()
}

# 6. Auto start (sirf aapki marzi se)
Write-Host ""
$auto = Read-Host "Start RenderLink in the background when Windows starts? Renders then run on their own; you can Pause any time. (Y/N)"
if ($auto -match "^[Yy]") {
  & $VPy -c "import sys; sys.path.insert(0, r'$AppDir'); from renderlink import app; app.set_autostart(True, 'worker')"
  Write-Host "Start with Windows is ON (turn it off inside the app)."
}

Say "Done"
Write-Host "If Windows Firewall asks, press Allow access (needed for the connection)."
Write-Host "RenderLink is opening now. Paste the connect code you were sent."
Start-Process -FilePath $VPyw -ArgumentList "`"$Launch`"", "worker" -WorkingDirectory $AppDir
