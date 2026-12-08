#Requires -Version 7.0
[CmdletBinding()]
param([string]$DotNet='dotnet',[string]$ScratchRoot=[IO.Path]::GetTempPath())
$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$dir=Join-Path ([IO.Path]::GetFullPath($ScratchRoot)) ('duskrain-test-'+[Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($dir)
[IO.File]::WriteAllText((Join-Path $dir 'fixture.marker'),'local release integration fixture')
Push-Location $root
try {
    & $DotNet tool restore
    if ($LASTEXITCODE) {throw 'Packaging tool unavailable'}
    foreach ($version in '1.0.0','1.0.1') {
        $app=Join-Path $dir "$version/app"
        $feed=Join-Path $dir "$version/releases"
        & $DotNet publish (Join-Path $PSScriptRoot 'UpdateChecks.csproj') -c Release -r win-x64 --no-self-contained "-p:Version=$version" -p:DebugType=None -o $app
        if ($LASTEXITCODE) {throw 'Fixture build failed'}
        & $DotNet tool run vpk -- pack --runtime win-x64 --packId DuskRain --mainExe DuskRain.ReleaseChecks.exe --packVersion $version --packDir $app --outputDir $feed --noInst
        if ($LASTEXITCODE) {throw 'Fixture packaging failed'}
    }
    $portable=Get-ChildItem (Join-Path $dir '1.0.0/releases') -Filter '*Portable.zip' -File
    $installed=Join-Path $dir 'portable'
    [IO.Compression.ZipFile]::ExtractToDirectory($portable.FullName,$installed)
    $app=Get-ChildItem -LiteralPath $installed -Recurse -File -Filter DuskRain.ReleaseChecks.exe | Where-Object {$_.Directory.Name -eq 'current'} | Select-Object -First 1
    if (!$app) {throw 'No portable test application was found'}
    $start=[Diagnostics.ProcessStartInfo]::new($app.FullName)
    $start.UseShellExecute=$false; $start.CreateNoWindow=$true; $start.WorkingDirectory=$installed
    $start.Environment['DUSKRAIN_TEST_FIXTURE']=$dir
    [Diagnostics.Process]::Start($start).Dispose()
    $deadline=[DateTime]::UtcNow.AddMinutes(2)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (Test-Path -LiteralPath (Join-Path $dir 'failed.txt')) {throw (Get-Content -LiteralPath (Join-Path $dir 'failed.txt') -Raw)}
        if (Test-Path -LiteralPath (Join-Path $dir 'done.txt')) {
            $versions=[IO.File]::ReadAllLines((Join-Path $dir 'versions.txt')) -join ' -> '
            if ($versions -ne '1.0.0 -> 1.0.1 -> 1.0.0') {throw 'Unexpected version sequence'}
            Write-Output "Verified $versions"
            return
        }
        Start-Sleep -Milliseconds 300
    }
    throw "Timed out. Fixture logs: $dir"
} finally { Pop-Location }
