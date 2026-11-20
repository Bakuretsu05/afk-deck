# Builds python\: the embeddable Python from python.org with Flask from requirements.txt, so the
# deck runs on its own Python. Needs the internet once; git ignores python\. Run it again after a
# change to requirements.txt:
#   powershell -NoProfile -ExecutionPolicy Bypass -File make-python.ps1
param([string]$Version = '3.13.14')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$here = $PSScriptRoot
$python = Join-Path $here 'python'
$download = Join-Path $env:TEMP "afk-deck-python-$([guid]::NewGuid())"
New-Item -ItemType Directory $download | Out-Null
try {
    $zip = Join-Path $download 'python.zip'
    Invoke-WebRequest -UseBasicParsing "https://www.python.org/ftp/python/$Version/python-$Version-embed-amd64.zip" -OutFile $zip
    if (Test-Path $python) { Remove-Item -Recurse -Force $python }
    Expand-Archive $zip $python

    # The ._pth file is the whole of sys.path: the standard library, python\ itself, its
    # site-packages, and the folder holding python\, where deck\ and tests\ sit. `import site` lets
    # pip run. PYTHONPATH and PYTHONHOME are ignored, so no other Python leaks in.
    $tag = ($Version -split '\.')[0..1] -join ''
    Set-Content -Encoding ascii (Join-Path $python "python$tag._pth") @"
python$tag.zip
.
Lib\site-packages
..
import site
"@

    $getPip = Join-Path $download 'get-pip.py'
    Invoke-WebRequest -UseBasicParsing 'https://bootstrap.pypa.io/get-pip.py' -OutFile $getPip
    & "$python\python.exe" -B $getPip --no-warn-script-location
    if ($LASTEXITCODE) { throw "get-pip.py failed ($LASTEXITCODE)" }
    & "$python\python.exe" -B -m pip install --no-warn-script-location --no-compile -r (Join-Path $here 'requirements.txt')
    if ($LASTEXITCODE) { throw "pip install failed ($LASTEXITCODE)" }
    & "$python\python.exe" -B -m pip uninstall -y pip
    if ($LASTEXITCODE) { throw "pip uninstall failed ($LASTEXITCODE)" }
    Get-ChildItem $python -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
} finally {
    Remove-Item -Recurse -Force $download
}
"python\ ready: Python $Version, $((Get-ChildItem $python -Recurse -File).Count) files"
