#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$RuntimeSource,
    [string]$OutputRoot,
    [string]$Version,
    [string]$DotNet = 'dotnet',
    [switch]$Package
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (!$Version) { $Version = [IO.File]::ReadAllText((Join-Path $root 'VERSION')).Trim() }
if ($Version -cnotmatch '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9a-z-]+(?:\.[0-9a-z-]+)*)?$') { throw 'Use a SemVer version such as 1.1.0 or 1.2.0-beta.1.' }
if (!$OutputRoot) { $OutputRoot = Join-Path $root 'artifacts' }
$output = [IO.Path]::GetFullPath($OutputRoot)
$runtime = (Resolve-Path -LiteralPath $RuntimeSource).Path
[void][IO.Directory]::CreateDirectory($output)
# A fresh folder per build prevents any local settings, model caches or debug files from entering a package.
$build = Join-Path $output ("v$Version-" + [Guid]::NewGuid().ToString('N').Substring(0,8))
$app = Join-Path $build 'app'
$release = Join-Path $build 'Releases'
[void][IO.Directory]::CreateDirectory($app)
$project = Join-Path $root 'desktop/windows/Cage.Windows.csproj'
Push-Location $root
try {
    & $DotNet restore $project --locked-mode --source 'https://api.nuget.org/v3/index.json'
    if ($LASTEXITCODE) { throw 'Locked NuGet restore failed.' }
    & $DotNet publish $project -c Release --no-restore -o $app "-p:Version=$Version" -p:DebugType=None -p:DebugSymbols=false
    if ($LASTEXITCODE) { throw 'Windows publish failed.' }
    & (Join-Path $root 'desktop/windows/copy-runtime.ps1') -Source $runtime -Destination $app
    foreach ($file in 'LICENSE','NOTICE','THIRD_PARTY_LICENSES') {
        Copy-Item -LiteralPath (Join-Path $root $file) -Destination $app
    }
    Copy-Item -LiteralPath (Join-Path $root 'licenses/Velopack-LICENSE.txt') -Destination $app
    if ($Package) {
        & $DotNet tool restore --add-source 'https://api.nuget.org/v3/index.json'
        if ($LASTEXITCODE) { throw 'Pinned packaging tool restore failed.' }
        & $DotNet tool run vpk -- pack --runtime win-x64 --packId DuskRain --packVersion $Version --packDir $app --mainExe DuskRain.exe --packTitle DuskRain --packAuthors 'DuskRain contributors' --icon (Join-Path $PSScriptRoot 'Cage.ico') --channel win --noPortable --outputDir $release
        if ($LASTEXITCODE) { throw 'Windows packaging failed.' }
        $setup = @(Get-ChildItem -LiteralPath $release -Filter '*-Setup.exe' -File)
        $archive = Get-Item -LiteralPath (Join-Path $release "DuskRain-$Version-full.nupkg")
        if ($setup.Count -ne 1 -or $setup[0].Name -notin 'DuskRain-win-Setup.exe','DuskRain-Setup.exe') { throw 'Unexpected installer filename.' }
        $hashes = @($setup[0],$archive) | ForEach-Object { (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() + '  ' + $_.Name }
        [IO.File]::WriteAllLines((Join-Path $release 'SHA256SUMS.txt'),[string[]]$hashes)
        $upload = [IO.Directory]::CreateDirectory((Join-Path $build 'upload')).FullName
        foreach ($file in $setup[0].FullName,$archive.FullName,(Join-Path $release 'SHA256SUMS.txt')) {
            Copy-Item -LiteralPath $file -Destination $upload
        }
        Write-Output "Manual upload folder: $upload"
    }
    Write-Output "Workbench: $(Join-Path $app 'DuskRain.exe')"
} finally { Pop-Location }
