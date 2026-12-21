param(
    [string]$BaseUrl = "http://127.0.0.1:8001"
)

$ErrorActionPreference = "Stop"
Write-Host "=== Probing GonoAMR Hybrid FastAPI backend at $BaseUrl ===" -ForegroundColor Cyan

try {
    $health = Invoke-RestMethod -Uri "$BaseUrl/health" -TimeoutSec 5
} catch {
    Write-Host "FAIL: Could not reach $BaseUrl/health — $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

if ($health.service -ne "gonoamr-hybrid-backend" -and $null -eq $health.trainedModels) {
    Write-Host "FAIL: Service at $BaseUrl responded on /health, but it is NOT GonoAMR Hybrid FastAPI!" -ForegroundColor Red
    Write-Host ($health | ConvertTo-Json -Depth 4)
    Write-Host "Tip: Another service may be occupying this port (e.g., 8000). Try port 8001." -ForegroundColor Yellow
    exit 2
}

Write-Host "OK: Genuine GonoAMR Hybrid backend detected." -ForegroundColor Green
$health | ConvertTo-Json -Depth 4

Write-Host "`n=== /models/info ===" -ForegroundColor Cyan
Invoke-RestMethod -Uri "$BaseUrl/models/info" | ConvertTo-Json -Depth 4

Write-Host "`n=== /validate-text ===" -ForegroundColor Cyan
$payload = @{
    fileName = "smoke_test.fasta"
    content = ">contig1`nACGTACGTGCGCGCGTACGTACGT"
    abstainThreshold = 0.65
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$BaseUrl/validate-text" -ContentType "application/json" -Body $payload | ConvertTo-Json -Depth 4

Write-Host "`n=== /infer-text (expect 503 if untrained, 200 if checkpoints exist) ===" -ForegroundColor Cyan
try {
    Invoke-RestMethod -Method Post -Uri "$BaseUrl/infer-text" -ContentType "application/json" -Body $payload | ConvertTo-Json -Depth 5
} catch {
    $code = $_.Exception.Response.StatusCode.value__
    Write-Host "HTTP $code (expected 503 before training)" -ForegroundColor Yellow
}

Write-Host "`n=== /benchmarks (expect 404 before training, 200 after) ===" -ForegroundColor Cyan
try {
    Invoke-RestMethod -Uri "$BaseUrl/benchmarks" | ConvertTo-Json -Depth 3
} catch {
    $code = $_.Exception.Response.StatusCode.value__
    Write-Host "HTTP $code (expected 404 before training)" -ForegroundColor Yellow
}
