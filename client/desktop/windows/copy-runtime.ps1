#Requires -Version 7.0
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Source, [Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference = 'Stop'
$sourceDir = (Resolve-Path -LiteralPath $Source).Path.TrimEnd('\')
$appDir = [IO.Path]::GetFullPath($Destination).TrimEnd('\')
if ($appDir -eq $sourceDir -or $appDir.StartsWith($sourceDir + '\',[StringComparison]::OrdinalIgnoreCase)) {
    throw 'Choose a build directory separate from the runtime source.'
}
$manifest = Join-Path $sourceDir 'Cage.install-files.json'
# The entire upstream v0.2.5 Windows x64 manifest is pinned, including the embedded web UI, ConPTY and QEMU.
if ((Get-FileHash -LiteralPath $manifest).Hash -ne '0BE98B012F5F4C7BBC25494D5BF94643373E737A1FDD75947E360F62B05DA86E') {
    throw 'The runtime does not match the pinned Windows release manifest.'
}
$assets = @((Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json).files | Where-Object { $_.path -match '^resources[\\/]' })
foreach ($asset in $assets) {
    $relative = $asset.path.Replace('/','\')
    $target = [IO.Path]::GetFullPath((Join-Path $appDir $relative))
    if (!$target.StartsWith($appDir + '\resources\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Invalid runtime file path.' }
    if ([IO.File]::Exists($target) -and (Get-FileHash -LiteralPath $target).Hash -eq $asset.sha256) { continue }
    $origin = Join-Path $sourceDir $relative
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
    $temp = $target + '.' + [Guid]::NewGuid().ToString('N') + '.part'
    try {
        [IO.File]::Copy($origin,$temp)
        if ((Get-FileHash -LiteralPath $temp).Hash -ne $asset.sha256) { throw "Runtime integrity check failed for $relative" }
        [IO.File]::Move($temp,$target,$true)
    } finally { if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) } }
}
Write-Output "Verified and packaged $($assets.Count) runtime files."
