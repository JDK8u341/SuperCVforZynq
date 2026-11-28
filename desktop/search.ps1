$python = $env:LIFE_PYTHON
if (-not $python) {
    $command = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($command) {
        $python = $command.Source
    } else {
        $runtime = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
        if (Test-Path -LiteralPath $runtime -PathType Leaf) {
            $python = $runtime
        } else {
            throw 'Set LIFE_PYTHON to a Python 3 executable, or add python.exe to PATH.'
        }
    }
}
# Preserve the caller's directory so relative query paths work from any folder.
$previous = $env:PYTHONPATH
try {
    $project = Split-Path -Parent $PSScriptRoot
    $env:PYTHONPATH = if ($previous) { "$project;$previous" } else { $project }
    & $python -m desktop.search @args
    $status = $LASTEXITCODE
} finally {
    $env:PYTHONPATH = $previous
}
exit $status
