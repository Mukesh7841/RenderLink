# RenderLink - one-step setup for the Windows render PC (Windows 10/11). Nothing to install first.
# Double-click RenderLink-Setup.bat, or paste in PowerShell:
#   irm https://raw.githubusercontent.com/Mukesh7841/RenderLink/main/install.ps1 | iex
# Asks once where to install (default D:\RenderLink when there is a D: drive). App, settings and renders all live
# in that one folder. Run again any time to repair or to move RenderLink to another drive; settings are kept.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"          # makes Invoke-WebRequest much faster
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Repo = "Mukesh7841/RenderLink"
$PyUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16+20261215-x86_64-pc-windows-msvc-install_only.tar.gz"
$RegKey = "HKCU:\Software\RenderLink"
$OldLocations = @((Join-Path $env:USERPROFILE "RenderLink"))     # where versions before 1.0.2 put the data
$Tmp = Join-Path $env:TEMP ("rl-setup-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$Src = if ($PSCommandPath) { Split-Path -Parent $PSCommandPath } else { "" }
$H = @{ "User-Agent" = "renderlink-installer" }

function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Get($url, $out) { Invoke-WebRequest -UseBasicParsing -Headers $H -Uri $url -OutFile $out }

function Pick-Folder($default) {
  Add-Type -AssemblyName System.Windows.Forms
  $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
  $dlg.Description = "Where should RenderLink go? A RenderLink folder is made inside the drive or folder you pick. Renders are saved there too, so pick a drive with free space."
  $dlg.ShowNewFolderButton = $true
  $dlg.SelectedPath = $default
  $owner = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true }   # keeps the dialog in front
  $r = $dlg.ShowDialog($owner)
  $owner.Dispose()
  if ($r -ne [System.Windows.Forms.DialogResult]::OK) { return $null }
  return $dlg.SelectedPath
}
function Swap-Path($file, $old, $new, $json) {
  if (-not (Test-Path $file)) { return }
  $t = [IO.File]::ReadAllText($file)
  if ($json) { $o = $old.Replace("\", "\\"); $n = $new.Replace("\", "\\") } else { $o = $old; $n = $new }
  $t = $t.Replace($o, $n)
  [IO.File]::WriteAllText($file, $t, (New-Object Text.UTF8Encoding($false)))
}

try {
Write-Host "RenderLink setup - render node for Blender  (takes 1-3 minutes)" -ForegroundColor Yellow

Step "Install location"
$prev = (Get-ItemProperty $RegKey -ErrorAction SilentlyContinue).InstallDir
if ($prev) { $suggest = Split-Path -Parent $prev }
elseif (Test-Path "D:\") { $suggest = "D:\" }
else { $suggest = $env:USERPROFILE }
Write-Host "Choose the drive or folder in the window that just opened..."
$pick = Pick-Folder $suggest
if (-not $pick) { Write-Host "Setup cancelled. Nothing was changed."; return }
$Base = if ((Split-Path -Leaf $pick) -eq "RenderLink") { $pick } else { Join-Path $pick "RenderLink" }
$Base = [IO.Path]::GetFullPath($Base).TrimEnd("\")
$AppDir = Join-Path $Base "app"
$DataDir = $Base
$BinDir = Join-Path $DataDir "bin"
Write-Host "RenderLink goes to $Base and only uses that folder. It never reads your other files."
New-Item -ItemType Directory -Force -Path $AppDir, $BinDir, $Tmp | Out-Null

# stop a running copy (and its Syncthing) so its files can be replaced or moved
try { Invoke-WebRequest -UseBasicParsing -Method Post -Uri "http://127.0.0.1:47822/api/quit" -Body "{}" -TimeoutSec 3 | Out-Null; Start-Sleep 3 } catch {}
Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -match "launch\.py|renderlink" -and $_.CommandLine -match "worker" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Get-Process syncthing -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path -like "*RenderLink*" } |
  Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep 1

# move an earlier install (settings, link to the Mac, renders) into the new folder and clean up the old place
$olds = @($OldLocations) + @($prev) | Where-Object { $_ } | Select-Object -Unique
foreach ($old in $olds) {
  $old = [IO.Path]::GetFullPath($old).TrimEnd("\")
  if ($old -ieq $Base -or -not (Test-Path $old)) { continue }
  if ($Base.StartsWith($old + "\", [StringComparison]::OrdinalIgnoreCase)) { continue }
  Step "Moving the earlier install from $old"
  if (-not (Test-Path (Join-Path $Base "config.json"))) {
    robocopy $old $Base /E /MOVE /XD (Join-Path $old "app") /NFL /NDL /NJH /NJS /NP | Out-Null
    Swap-Path (Join-Path $Base "config.json") $old $Base $true
    Swap-Path (Join-Path $Base "syncthing\config.xml") $old $Base $false
    Write-Host "Settings and the link to the Mac were kept."
  }
  Remove-Item -Recurse -Force $old -ErrorAction SilentlyContinue
  if (Test-Path $old) { Write-Host "Could not remove everything in $old (a file is in use). You can delete that folder later." -ForegroundColor Yellow }
  else { Write-Host "Removed $old" }
}
$oldApp = Join-Path $env:LOCALAPPDATA "RenderLink"                  # program files of versions before 1.0.2
if ((Test-Path $oldApp) -and -not ($Base -ieq $oldApp)) {
  Remove-Item -Recurse -Force $oldApp -ErrorAction SilentlyContinue
  if (-not (Test-Path $oldApp)) { Write-Host "Removed $oldApp" }
}
$startup = Join-Path ([Environment]::GetFolderPath("Startup")) "RenderLink.vbs"
$hadAutostart = Test-Path $startup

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
[IO.File]::WriteAllText((Join-Path $AppDir "data_home.txt"), $DataDir, (New-Object Text.UTF8Encoding($false)))
New-Item -Force $RegKey | Out-Null
Set-ItemProperty $RegKey -Name InstallDir -Value $Base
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
& $Py -m pip install -q --disable-pip-version-check --no-warn-script-location --no-cache-dir -r (Join-Path $AppDir "requirements.txt")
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

if ($hadAutostart) {   # "Start with Windows" was on: point it at the new place
  & $Py -c "import sys; sys.path.insert(0, r'$AppDir'); from renderlink import app; app.set_autostart(True, 'worker')"
}

Write-Host ""
Write-Host "Installed in $Base" -ForegroundColor Green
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
