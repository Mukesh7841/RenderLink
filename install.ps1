# RenderLink - one-step setup for the Windows render PC (Windows 10/11). No questions, nothing to install first.
# Double-click RenderLink-Setup.bat, or paste in PowerShell:
#   irm https://raw.githubusercontent.com/Mukesh7841/RenderLink/main/install.ps1 | iex
# Run again any time to repair. Settings and renders in %USERPROFILE%\RenderLink are kept.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"          # makes Invoke-WebRequest much faster
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Repo = "Mukesh7841/RenderLink"
$PyUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16+20261215-x86_64-pc-windows-msvc-install_only.tar.gz"
$AppDir = Join-Path $env:LOCALAPPDATA "RenderLink\app"
$DataDir = Join-Path $env:USERPROFILE "RenderLink"
$BinDir = Join-Path $DataDir "bin"
$Tmp = Join-Path $env:TEMP ("rl-setup-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$Src = if ($PSCommandPath) { Split-Path -Parent $PSCommandPath } else { "" }
$H = @{ "User-Agent" = "renderlink-installer" }

function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Get($url, $out) { Invoke-WebRequest -UseBasicParsing -Headers $H -Uri $url -OutFile $out }

try {
Write-Host "RenderLink setup - render node for Blender  (takes 1-3 minutes)" -ForegroundColor Yellow
Write-Host "RenderLink only uses the folder $DataDir. It never reads your other files."
New-Item -ItemType Directory -Force -Path $AppDir, $BinDir, $Tmp | Out-Null

# stop a running copy so its files can be replaced
try { Invoke-WebRequest -UseBasicParsing -Method Post -Uri "http://127.0.0.1:47822/api/quit" -Body "{}" -TimeoutSec 3 | Out-Null; Start-Sleep 3 } catch {}
Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -match "launch\.py|renderlink" -and $_.CommandLine -match "worker" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Step "App"
if ($Src -and (Test-Path (Join-Path $Src "renderlink\__init__.py"))) {
  $Pkg = $Src
} else {
  $rel = Invoke-RestMethod -Headers $H "https://api.github.com/repos/$Repo/releases/latest"
  $asset = $rel.assets | Where-Object { $_.name -like "renderlink-app-*.zip" } | Select-Object -First 1
  if (-not $asset) { throw "Could not find the latest RenderLink release." }
  Get $asset.browser_download_url "$Tmp\app.zip"
  Expand-Archive "$Tmp\app.zip" "$Tmp\app"
  $Pkg = "$Tmp\app"
}
Remove-Item -Recurse -Force (Join-Path $AppDir "renderlink"), (Join-Path $AppDir "update\staged"), (Join-Path $AppDir ".venv") -ErrorAction SilentlyContinue
Copy-Item -Recurse -Force (Join-Path $Pkg "renderlink") $AppDir
Copy-Item -Force (Join-Path $Pkg "launch.py"), (Join-Path $Pkg "requirements.txt") $AppDir
Get-ChildItem -Recurse -Directory -Filter "__pycache__" $AppDir -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
$Launch = Join-Path $AppDir "launch.py"

Step "Python (private copy, only for RenderLink)"
$Py = Join-Path $AppDir "python\python.exe"
$Pyw = Join-Path $AppDir "python\pythonw.exe"
$ok = $false
if (Test-Path $Py) { try { $ok = ((& $Py -c "import sys; print(sys.version_info[:2] == (3, 12))") -eq "True") } catch {} }
if (-not $ok) {
  Get $PyUrl "$Tmp\py.tgz"
  Remove-Item -Recurse -Force (Join-Path $AppDir "python") -ErrorAction SilentlyContinue
  tar -xzf "$Tmp\py.tgz" -C $AppDir
  if ($LASTEXITCODE -ne 0) { throw "Could not unpack Python." }
}
& $Py -m pip install -q --disable-pip-version-check -r (Join-Path $AppDir "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Could not install the Python packages (check the internet connection)." }
New-Item -ItemType Directory -Force (Join-Path $AppDir "update") | Out-Null
(Get-FileHash -Algorithm SHA1 (Join-Path $AppDir "requirements.txt")).Hash.ToLower() | Set-Content -NoNewline (Join-Path $AppDir "update\requirements.sha1")

Step "Syncthing (moves files between the computers)"
$st = Join-Path $BinDir "syncthing.exe"
if (-not (Test-Path $st)) {
  $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "amd64" }
  $rel = Invoke-RestMethod -Headers $H "https://api.github.com/repos/syncthing/syncthing/releases/latest"
  $asset = $rel.assets | Where-Object { $_.name -like "syncthing-windows-$arch-*.zip" } | Select-Object -First 1
  Get $asset.browser_download_url "$Tmp\st.zip"
  Expand-Archive "$Tmp\st.zip" "$Tmp\st"
  Copy-Item (Get-ChildItem -Recurse "$Tmp\st" -Filter syncthing.exe | Select-Object -First 1).FullName $st
}

Step "Blender"
$bl = Get-ChildItem "C:\Program Files\Blender Foundation\*\blender.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
if ($bl) { Write-Host "Found: $($bl.FullName)" } else { Write-Host "Blender not found. Install the SAME version as the Mac from blender.org; RenderLink will tell you." -ForegroundColor Yellow }

Step "Shortcuts"
$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))) {
  $lnk = $ws.CreateShortcut((Join-Path $dir "RenderLink.lnk"))
  $lnk.TargetPath = $Pyw
  $lnk.Arguments = "`"$Launch`" worker"
  $lnk.WorkingDirectory = $AppDir
  $ico = Join-Path $AppDir "renderlink\ui\icon.ico"
  if (Test-Path $ico) { $lnk.IconLocation = $ico }
  $lnk.Save()
}

Write-Host ""
Write-Host "Done. RenderLink is opening - paste the code from the Mac and press Link PC." -ForegroundColor Green
Write-Host "If Windows Firewall asks, press Allow access."
Start-Process -FilePath $Pyw -ArgumentList "`"$Launch`"", "worker" -WorkingDirectory $AppDir
} catch {
  Write-Host ""
  Write-Host "Setup failed: $($_.Exception.Message)" -ForegroundColor Red
  Write-Host "Take a screenshot of this window and send it to the person who sent you RenderLink."
} finally {
  Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
}
