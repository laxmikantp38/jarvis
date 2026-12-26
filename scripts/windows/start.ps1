# Starts the assistant in this terminal (Ctrl-C stops it). `start.ps1 app` opens its window.
Set-Location (Join-Path $PSScriptRoot '..\..')
& '.venv\Scripts\python.exe' 'run.py' @args
exit $LASTEXITCODE
