param([string]$InnoCompiler = '')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Push-Location $projectRoot
try {
    $python = Join-Path $projectRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) { throw 'Run uv sync --dev first.' }
    if (-not $InnoCompiler) {
        $candidates = @(
            (Join-Path $projectRoot 'artifacts\installer-tools\Inno\ISCC.exe'),
            "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
            "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
        )
        $InnoCompiler = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    }
    if (-not $InnoCompiler) { throw 'Install Inno Setup 6 or pass -InnoCompiler.' }
    & $python -m PyInstaller --noconfirm --workpath artifacts\pyinstaller scripts\AutoOrigin.spec
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
    $report = Join-Path $projectRoot ('artifacts\package-check-' + [guid]::NewGuid() + '.json')
    $exe = Join-Path $projectRoot 'dist\AutoOrigin\AutoOrigin.exe'
    $check = Start-Process -FilePath $exe -ArgumentList '--self-test', ('"' + $report + '"') -WindowStyle Hidden -PassThru
    if (-not $check.WaitForExit(90000)) { $check.Kill(); throw 'Executable smoke check timed out.' }
    if ($check.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $report)) { throw 'Executable smoke check failed.' }
    if (-not (Get-Content -LiteralPath $report -Raw | ConvertFrom-Json).passed) { throw 'Package check did not pass.' }
    $version = (Select-String -Path pyproject.toml -Pattern '^version = "([^"]+)"$').Matches[0].Groups[1].Value
    & $InnoCompiler "/DAppVersion=$version" scripts\installer.iss
    if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed.' }
    Copy-Item -LiteralPath INSTALL.txt -Destination dist\AutoOrigin\INSTALL.txt -Force
    $portable = "release\Auto-Origin-$version-Windows-x64-Portable.zip"
    Compress-Archive -LiteralPath dist\AutoOrigin -DestinationPath $portable -Force
    Get-FileHash -Algorithm SHA256 -LiteralPath $portable, "release\Auto-Origin-$version-Windows-x64-Setup.exe" |
        ForEach-Object { "$($_.Hash)  $(Split-Path $_.Path -Leaf)" } |
        Set-Content -Encoding ascii "release\Auto-Origin-$version-Windows-x64-SHA256.txt"
    Write-Output "Installer and portable package created in release/. Smoke report: $report"
}
finally { Pop-Location }
