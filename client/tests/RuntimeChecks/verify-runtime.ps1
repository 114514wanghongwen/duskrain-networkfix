#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$RuntimeSource,
    [string]$ScratchRoot = [IO.Path]::GetTempPath()
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$copyRuntime = Join-Path $root 'desktop/windows/copy-runtime.ps1'
$source = (Resolve-Path -LiteralPath $RuntimeSource).Path
$manifestPath = Join-Path $source 'Cage.install-files.json'
$assets = @((Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json).files | Where-Object { $_.path -match '^resources[\\/]' })
if (!$assets.Count) { throw 'No runtime resources in fixture.' }
$scratch = [IO.Directory]::CreateDirectory((Join-Path ([IO.Path]::GetFullPath($ScratchRoot)) ('duskrain-runtime-test-' + [Guid]::NewGuid().ToString('N')))).FullName

function Expect-Rejection([string]$Fixture, [string]$Destination, [string]$Message) {
    $rejected = $false
    try { & $copyRuntime -Source $Fixture -Destination $Destination | Out-Null }
    catch {
        if ($_.Exception.Message -ne $Message) { throw }
        $rejected = $true
    }
    if (!$rejected) { throw "Unexpected acceptance: $Fixture" }
}

$valid = Join-Path $scratch 'valid'
& $copyRuntime -Source $source -Destination $valid
foreach ($asset in $assets) {
    if ((Get-FileHash -LiteralPath (Join-Path $valid $asset.path)).Hash -ne $asset.sha256) {
        throw "Packaged runtime mismatch: $($asset.path)"
    }
}

# The first manifest resource is enough to exercise rejection before any other copy.
$tampered = [IO.Directory]::CreateDirectory((Join-Path $scratch 'tampered-source')).FullName
Copy-Item -LiteralPath $manifestPath -Destination $tampered
$relative = $assets[0].path.Replace('/','\')
$corrupt = Join-Path $tampered $relative
[void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($corrupt))
[IO.File]::WriteAllText($corrupt, 'intentionally corrupted runtime fixture')
$rejectedOutput = Join-Path $scratch 'rejected-copy'
Expect-Rejection $tampered $rejectedOutput "Runtime integrity check failed for $relative"
if (Test-Path -LiteralPath (Join-Path $rejectedOutput $relative)) { throw 'Corrupt resource was published.' }
if (@(Get-ChildItem -LiteralPath $rejectedOutput -Recurse -File -Filter '*.part').Count) { throw 'Partial resource leaked.' }

# An untrusted manifest cannot grant permission to write outside resources.
$escape = [IO.Directory]::CreateDirectory((Join-Path $scratch 'escape-source')).FullName
@{ version = 1; files = @(@{ path = 'resources/../../escaped.txt'; sha256 = '0' * 64 }) } |
    ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $escape 'Cage.install-files.json') -Encoding utf8
$escapedOutput = Join-Path $scratch 'escape-copy'
Expect-Rejection $escape $escapedOutput 'The runtime does not match the pinned Windows release manifest.'
if ((Test-Path -LiteralPath $escapedOutput) -or (Test-Path -LiteralPath (Join-Path $scratch 'escaped.txt'))) {
    throw 'Untrusted manifest created output.'
}
Expect-Rejection $source (Join-Path $source 'nested-output') 'Choose a build directory separate from the runtime source.'
Write-Output "Runtime checks passed: $($assets.Count) valid resources, corrupt source rejected without publication, path escape manifest rejected, nested output rejected. Fixture: $scratch"
