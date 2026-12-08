# Runs the MLOps checks from the Jenkinsfile on this machine, without Jenkins.
# Usage (from the repo root):  powershell -ExecutionPolicy Bypass -File scripts\run_mlops_local.ps1
# Add -WithTests to also run the backend and RL test suites (slower).
param([switch]$WithTests)

$ErrorActionPreference = 'Continue'
$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$py = Join-Path $root '.venv312\Scripts\python.exe'
$backend = Join-Path $root 'backend\django_backend'
$backendRoot = Join-Path $root 'backend'
$results = @()

function Invoke-Stage($name, [scriptblock]$action) {
    Write-Host "`n=== $name" -ForegroundColor Cyan
    & $action
    $code = $LASTEXITCODE
    $script:results += [pscustomobject]@{ Stage = $name; Result = $(if ($code -eq 0) { 'PASS' } else { 'FAIL' }) }
    if ($code -eq 0) { Write-Host "PASS" -ForegroundColor Green } else { Write-Host "FAIL (exit $code)" -ForegroundColor Red }
}

if (-not (Test-Path $py)) { Write-Host "Python venv not found at $py"; exit 2 }

Push-Location $backend
Invoke-Stage 'Validate training data' { & $py manage.py mlops_ci_check --phase data }
Invoke-Stage 'Data shift diagnostic' { & $py manage.py mlops_ci_check --phase drift }
Invoke-Stage 'Explainability report' { & $py manage.py mlops_ci_check --phase explainability }
Invoke-Stage 'Model quality gates and manifest' { & $py manage.py mlops_ci_check --phase quality }
if ($WithTests) {
    Invoke-Stage 'Backend tests' { & $py manage.py test --noinput }
}
Pop-Location

Push-Location $backendRoot
Invoke-Stage 'RL routing tests' { & $py -m pytest rl\tests -q -p no:cacheprovider }
Pop-Location

Write-Host "`n=== Summary" -ForegroundColor Cyan
$results | Format-Table -AutoSize | Out-String | Write-Host
if ($results | Where-Object { $_.Result -eq 'FAIL' }) { exit 1 } else { exit 0 }
