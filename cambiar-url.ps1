# Cambia la direccion que aparece en los enlaces de los correos (FRONTEND_URL) y reinicia solo el backend.
# Uso:  powershell -ExecutionPolicy Bypass -File .\cambiar-url.ps1 -Url http://192.168.1.50:5173
#       powershell -ExecutionPolicy Bypass -File .\cambiar-url.ps1 -Url https://algo.trycloudflare.com
#       powershell -ExecutionPolicy Bypass -File .\cambiar-url.ps1 -Url http://localhost:5173     (volver al modo local)
param([Parameter(Mandatory = $true)][string]$Url)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if ($Url -notmatch '^https?://[^\s/]+(:\d+)?/?$') {
    Write-Host "La direccion debe verse asi: http://192.168.1.50:5173 o https://algo.trycloudflare.com (sin nada despues)." -ForegroundColor Red
    exit 1
}
$Url = $Url.TrimEnd('/')
$envPath = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $envPath)) {
    Write-Host "No existe .env. Primero ejecuta .\configurar-correo.ps1" -ForegroundColor Red
    exit 1
}
$lineas = @(Get-Content $envPath | Where-Object { $_ -notmatch '^FRONTEND_URL=' })
$lineas += "FRONTEND_URL=$Url"
[IO.File]::WriteAllText($envPath, ($lineas -join "`n") + "`n", (New-Object Text.UTF8Encoding($false)))

docker compose up -d backend
if ($LASTEXITCODE -ne 0) { Write-Host "docker compose fallo." -ForegroundColor Red; exit 1 }
Write-Host "Listo. Los enlaces de los correos ahora apuntan a $Url" -ForegroundColor Green
