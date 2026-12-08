#Requires -Version 7.0
[CmdletBinding()]
param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$dir = [IO.Directory]::CreateDirectory([IO.Path]::GetFullPath($OutputDirectory)).FullName
$origin = 'https://github.com/Lee-xeo/Claude-Cage/releases/download/v0.2.5'
$assets = @(
    @{ Name='qemu-11.1.0-windows-full-source.tar.gz'; Size=415651012L; Hash='7c11f44bd0dc560009e85e81b728c28aa384db469e4a5646cb562916a08b0fab' }
    @{ Name='mihomo-v1.19.33-source.tar.gz'; Size=1282993L; Hash='e7c596b37ff27ec487d19b1920f73e0c97a78067ea35766530ee9659ade72711' }
)
$client = [Net.Http.HttpClient]::new()
$client.DefaultRequestHeaders.UserAgent.ParseAdd('DuskRain-release-builder/1.1')
try {
    foreach ($asset in $assets) {
        $out = Join-Path $dir $asset.Name
        if ([IO.File]::Exists($out)) {
            if ((Get-FileHash -LiteralPath $out).Hash -ne $asset.Hash) { throw "Existing file failed verification: $($asset.Name)" }
            continue
        }
        $part = $out + '.partial'
        $file = [IO.File]::Open($part, 'OpenOrCreate', 'ReadWrite', 'None')
        try {
            if ($file.Length -gt $asset.Size) { throw 'Invalid partial download size.' }
            $file.Position = $file.Length
            while ($file.Position -lt $asset.Size) {
                $first = $file.Position
                $last = [Math]::Min($asset.Size - 1, $first + 1MB - 1)
                $url = "$origin/$($asset.Name)?range=$first-$last"
                for ($attempt = 1; $attempt -le 4; $attempt++) {
                    $request = [Net.Http.HttpRequestMessage]::new([Net.Http.HttpMethod]::Get, ($url + "&attempt=$attempt"))
                    $request.Headers.Range = [Net.Http.Headers.RangeHeaderValue]::new($first,$last)
                    $deadline = [Threading.CancellationTokenSource]::new([TimeSpan]::FromMinutes(3))
                    $response = $null
                    try {
                        $response = $client.SendAsync($request,[Net.Http.HttpCompletionOption]::ResponseHeadersRead,$deadline.Token).GetAwaiter().GetResult()
                        [void]$response.EnsureSuccessStatusCode()
                        $range = $response.Content.Headers.ContentRange
                        $full = $response.StatusCode -eq 200 -and $first -eq 0 -and $last -eq $asset.Size - 1
                        if (!$full -and ($response.StatusCode -ne 206 -or $range.From -ne $first -or $range.To -ne $last -or $range.Length -ne $asset.Size)) { throw 'Upstream returned an unexpected byte range.' }
                        $response.Content.CopyToAsync($file,$deadline.Token).GetAwaiter().GetResult() | Out-Null
                        if ($file.Position -ne ($last + 1)) { throw 'Incomplete source range.' }
                        $file.Flush()
                        break
                    } catch {
                        $file.SetLength($first); $file.Position = $first
                        if ($attempt -eq 4) { throw }
                        Start-Sleep -Seconds $attempt
                    } finally { if ($response) { $response.Dispose() }; $request.Dispose(); $deadline.Dispose() }
                }
                Write-Progress -Activity $asset.Name -PercentComplete ([int](100 * $file.Position / $asset.Size))
            }
        } finally { $file.Dispose() }
        if ((Get-FileHash -LiteralPath $part).Hash -ne $asset.Hash) {
            Remove-Item -LiteralPath $part
            throw "Source checksum mismatch: $($asset.Name)"
        }
        [IO.File]::Move($part,$out)
        Write-Progress -Activity $asset.Name -Completed
        Write-Output ("Verified " + $asset.Name)
    }
} finally { $client.Dispose() }
