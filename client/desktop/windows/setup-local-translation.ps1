#Requires -Version 7.0
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'DuskRain\translation'
$model = Join-Path $root 'model'
$venv = Join-Path $root 'venv'
$python = Join-Path $venv 'Scripts\python.exe'
New-Item -ItemType Directory -Path $model -Force | Out-Null

$source = 'https://huggingface.co/gn64/M2M100_418M_CTranslate2/resolve/18e406c615ef2991fa74d53734bf66b0a6b10cb4'
$hashes = [ordered]@{
    'config.json' = '8F6496ADFC930CBFECBE8281112197705C488FAB47D34B4829B06D7F478909AF'
    'sentencepiece.bpe.model' = 'D8F7C76ED2A5E0822BE39F0A4F95A55EB19C78F4593CE609E2EDBC2AEA4D380A'
    'shared_vocabulary.json' = '7EB5D0FF184C6095C7C10F9911C0AEA492250ABD12854F9C3D787C64B1C6397E'
    'model.bin' = 'A1826980FC5C037E69C7AC94FCB56C03001A66F380EB71863CC0A3879E71421B'
}

foreach ($name in $hashes.Keys) {
    $path = Join-Path $model $name
    if ((Test-Path -LiteralPath $path -PathType Leaf) -and (Get-FileHash -LiteralPath $path).Hash -eq $hashes[$name]) {
        continue
    }
    $part = "$path.partial"
    Write-Host "下载并校验 $name"
    & curl.exe --fail --location --retry 2 --connect-timeout 30 --max-time 1800 --continue-at - --output $part "$source/${name}?download=true"
    if ($LASTEXITCODE -ne 0) { throw "下载失败：$name，可重试以继续下载。" }
    if ((Get-FileHash -LiteralPath $part).Hash -ne $hashes[$name]) {
        Remove-Item -LiteralPath $part
        throw "文件校验失败：$name，请重新运行安装脚本。"
    }
    Move-Item -LiteralPath $part -Destination $path -Force
}

$previousCache = $env:UV_CACHE_DIR
$previousLinkMode = $env:UV_LINK_MODE
try {
    $env:UV_CACHE_DIR = Join-Path $root 'uv-cache'
    $env:UV_LINK_MODE = 'copy'
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        & uv venv --offline --python 3.12 $venv
        if ($LASTEXITCODE -ne 0) { throw '创建翻译运行环境失败，请检查 uv 和本机 Python 3.12。' }
    }
    & uv pip install --python $python --default-index 'https://pypi.org/simple' --only-binary ':all:' `
        'ctranslate2==4.6.2' 'sentencepiece==0.2.1' 'numpy==2.5.5' 'PyYAML==6.0.4' 'setuptools==84.2.1'
    if ($LASTEXITCODE -ne 0) { throw '安装翻译运行依赖失败。' }
} finally {
    $env:UV_CACHE_DIR = $previousCache
    $env:UV_LINK_MODE = $previousLinkMode
}

Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'duskrain_translate.py') -Destination $root -Force
& $python -I -c 'import ctranslate2, sentencepiece; assert "int8" in ctranslate2.get_supported_compute_types("cpu")'
if ($LASTEXITCODE -ne 0) { throw '当前 Python 或 CPU 无法运行本地翻译引擎。' }
Write-Output '本地中韩翻译引擎已准备就绪。'
