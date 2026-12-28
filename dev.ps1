$ErrorActionPreference = 'Stop'

$backendDir = Join-Path $PSScriptRoot 'backend'
$frontendDir = Join-Path $PSScriptRoot 'frontend'
$python = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    $python = Join-Path $backendDir 'venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Python virtual environment missing. Create one with python -m venv venv, then install backend/requirements.txt.'
}

$node = Get-Command node.exe -ErrorAction Stop
if (-not (Test-Path -LiteralPath (Join-Path $frontendDir 'node_modules/vite/bin/vite.js'))) {
    throw 'Frontend dependencies missing. Run npm install inside frontend.'
}

$backend = $null
$frontend = $null
try {
    Write-Host 'Starting QuickNote backend on http://localhost:8000'
    $backend = Start-Process -FilePath $python -ArgumentList '-m', 'uvicorn', 'main:app', '--reload', '--port', '8000' -WorkingDirectory $backendDir -NoNewWindow -PassThru
    $null = $backend.Handle

    Write-Host 'Starting QuickNote frontend on http://localhost:5173'
    $frontend = Start-Process -FilePath $node.Source -ArgumentList 'node_modules/vite/bin/vite.js', '--strictPort', '--clearScreen', 'false' -WorkingDirectory $frontendDir -NoNewWindow -PassThru
    $null = $frontend.Handle

    Write-Host 'Forward port 5173 in VS Code to access QuickNote on your phone. Press Ctrl+C to stop both servers.'
    while (-not $backend.HasExited -and -not $frontend.HasExited) {
        Start-Sleep -Milliseconds 500
    }

    if ($backend.HasExited -and $backend.ExitCode -ne 0) {
        throw "Backend exited with code $($backend.ExitCode)."
    }
    if ($frontend.HasExited -and $frontend.ExitCode -ne 0) {
        throw "Frontend exited with code $($frontend.ExitCode)."
    }
} finally {
    foreach ($server in @($frontend, $backend)) {
        if ($null -ne $server -and -not $server.HasExited) {
            # Stop the whole process tree, including the Uvicorn reload worker.
            try {
                & taskkill.exe /PID $server.Id /T /F 2>&1 | Out-Null
            } catch {
                # A child can exit while taskkill is enumerating the tree.
            }
            if (-not $server.HasExited) {
                Stop-Process -InputObject $server -Force -ErrorAction SilentlyContinue
            }
        }
    }
}
