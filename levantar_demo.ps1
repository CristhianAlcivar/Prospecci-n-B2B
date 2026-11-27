# Levanta el stack completo y deja la base de conocimiento en 520 documentos
# para la demo RAG + CAG. Es idempotente: se puede ejecutar varias veces.
#   powershell -ExecutionPolicy Bypass -File .\levantar_demo.ps1
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root

Write-Host "`n[1/4] Levantando Docker (postgres + backend + frontend)..." -ForegroundColor Cyan
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { throw "docker compose fallo" }

Write-Host "`n[2/4] Esperando al backend en http://localhost:8000 ..." -ForegroundColor Cyan
$ok = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        Invoke-WebRequest -Uri 'http://localhost:8000/docs' -UseBasicParsing -TimeoutSec 3 | Out-Null
        $ok = $true; break
    } catch { Start-Sleep -Seconds 2 }
}
if (-not $ok) { throw "El backend no respondio en 2 minutos" }
Write-Host "Backend listo." -ForegroundColor Green

Write-Host "`n[3/4] Cargando base de conocimiento hasta 520 documentos..." -ForegroundColor Cyan
$env:PYTHONIOENCODING = 'utf-8'
Push-Location (Join-Path $root 'research_evaluation')
& .\.venv\Scripts\python.exe -m harness.build_demo_corpus --target 520
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 0) { throw "La carga del corpus fallo" }

Write-Host "`n[4/4] Verificando en Postgres..." -ForegroundColor Cyan
docker exec prospeccin-b2b-postgres-1 psql -U prospeccion -d prospeccion -c "SELECT count(*) AS documentos, sum(chunk_count) AS vectores FROM knowledge_documents;"

Write-Host "`n=============================================" -ForegroundColor Green
Write-Host " Demo lista (local)" -ForegroundColor Green
Write-Host " App:      http://localhost:4300" -ForegroundColor Green
Write-Host " Login:    admin@seteinfo.local / changeme123" -ForegroundColor Green
Write-Host " La URL PUBLICA es la linea 'Forwarding' de ngrok, abajo." -ForegroundColor Yellow
Write-Host " NO cierres esta ventana: cerrarla apaga el tunel." -ForegroundColor Yellow
Write-Host "=============================================`n" -ForegroundColor Green
Start-Sleep -Seconds 3

# ngrok en primer plano: la ventana muestra la URL publica y el trafico.
Get-Process ngrok -ErrorAction SilentlyContinue | Stop-Process -Force
ngrok http 4300
