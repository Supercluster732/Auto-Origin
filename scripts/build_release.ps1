$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Push-Location $projectRoot
$stagingRoot = Join-Path ([IO.Path]::GetTempPath()) ('auto-origin-release-' + [guid]::NewGuid())
try {
    uv run pytest tests/test_launcher.py -q
    if ($LASTEXITCODE -ne 0) { throw 'Launcher compilation check failed' }
    uv build
    if ($LASTEXITCODE -ne 0) { throw 'uv build failed' }
    $versionLine = Select-String -Path pyproject.toml -Pattern '^version = "([^"]+)"$'
    $version = $versionLine.Matches[0].Groups[1].Value
    $releaseName = "Auto-Origin-$version"
    $staging = Join-Path $stagingRoot $releaseName
    New-Item -ItemType Directory -Path $staging -Force | Out-Null
    foreach ($name in @('README.md', 'CHANGELOG.md', 'pyproject.toml', 'uv.lock', 'start.vbs', 'start.bat')) {
        # Copy bytes to preserve the launcher's UTF-16 LE BOM.
        Copy-Item -LiteralPath (Join-Path $projectRoot $name) -Destination $staging
    }
    foreach ($name in @('auto_origin', 'scripts', 'tests', 'dist')) {
        $source = Join-Path $projectRoot $name
        foreach ($file in Get-ChildItem -LiteralPath $source -Recurse -File) {
            $relative = $file.FullName.Substring($projectRoot.Length + 1)
            if ($name -eq 'dist' -and $file.Name -notin @("auto_origin-$version.tar.gz", "auto_origin-$version-py3-none-any.whl")) { continue }
            if ($relative -match '(^|[\\/])(__pycache__|\.pytest_cache|\.ruff_cache)([\\/]|$)' -or
                $file.Extension -in @('.pyc', '.dat', '.gph', '.opj', '.opju', '.log', '.zip') -or $file.Name -eq '.gitignore') { continue }
            $destination = Join-Path $staging $relative
            New-Item -ItemType Directory -Path (Split-Path $destination -Parent) -Force | Out-Null
            Copy-Item -LiteralPath $file.FullName -Destination $destination
        }
    }
    $releaseDir = Join-Path $projectRoot 'release'
    New-Item -ItemType Directory -Path $releaseDir -Force | Out-Null
    Compress-Archive -LiteralPath $staging -DestinationPath (Join-Path $releaseDir "$releaseName.zip") -Force
    Copy-Item -LiteralPath $staging -Destination $releaseDir -Recurse -Force
    Write-Output "Built release/$releaseName.zip"
}
finally {
    Pop-Location
    # Only remove this invocation's verified temporary staging directory.
    $resolved = [IO.Path]::GetFullPath($stagingRoot)
    $tempPrefix = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
    if ($resolved.StartsWith($tempPrefix, [StringComparison]::OrdinalIgnoreCase) -and
        (Split-Path $resolved -Leaf) -like 'auto-origin-release-*' -and
        (Test-Path -LiteralPath $resolved)) {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
