# Configura el correo REAL para la recuperación de contraseña (Gmail con "contraseña de aplicación").
# Uso (PowerShell, dentro de la carpeta sedeges-platform):   .\configurar-correo.ps1
# Si Windows bloquea el script:   powershell -ExecutionPolicy Bypass -File .\configurar-correo.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host ""
Write-Host "=== Configurar correo real para recuperar contraseña ===" -ForegroundColor Cyan
Write-Host "Necesitas una 'contraseña de aplicación' de Google (16 letras):"
Write-Host "  1) Activa la verificacion en dos pasos en tu cuenta de Google"
Write-Host "  2) Crea la clave en https://myaccount.google.com/apppasswords"
Write-Host "La clave solo se guarda en el archivo .env de ESTE equipo."
Write-Host ""

# --- Docker listo? ---
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Docker Desktop no esta corriendo. Abrelo, espera 'Engine running' y vuelve a ejecutar este script." -ForegroundColor Red
    exit 1
}

# --- Datos ---
$correo = (Read-Host "Tu correo de Gmail (enviara y recibira los enlaces)").Trim().ToLower()
if ($correo -notmatch '^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$') {
    Write-Host "Ese correo no parece valido." -ForegroundColor Red; exit 1
}
$secure = Read-Host "Contrasena de aplicacion de Google (no se vera al escribir)" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
$clave = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
$clave = $clave -replace '\s', ''
if ($clave.Length -lt 8) { Write-Host "La clave es muy corta. Debe tener 16 letras." -ForegroundColor Red; exit 1 }

$usuario = (Read-Host "A que usuario del sistema le asignas este correo? (Enter = tecnico)").Trim().ToLower()
if ([string]::IsNullOrWhiteSpace($usuario)) { $usuario = "tecnico" }
if ($usuario -notmatch '^[a-z0-9_]+$') { Write-Host "Usuario no valido." -ForegroundColor Red; exit 1 }

# --- Escribir .env (UTF-8 sin BOM, para que Docker Compose lo lea bien) ---
$envPath = Join-Path $PSScriptRoot ".env"
if (Test-Path $envPath) { Copy-Item $envPath "$envPath.bak" -Force; Write-Host "Se guardo una copia del .env anterior en .env.bak" }
$lineas = @(
    "SMTP_HOST=smtp.gmail.com",
    "SMTP_PORT=587",
    "SMTP_STARTTLS=true",
    "SMTP_USER=$correo",
    "SMTP_PASSWORD=$clave",
    "SMTP_FROM=""SEDEGES Adopciones <$correo>""",
    "FRONTEND_URL=http://localhost:5173"
)
[IO.File]::WriteAllText($envPath, ($lineas -join "`n") + "`n", (New-Object Text.UTF8Encoding($false)))
Write-Host ".env creado." -ForegroundColor Green

# --- Arrancar / reiniciar ---
Write-Host "Arrancando el sistema (la primera vez tarda varios minutos)..."
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { Write-Host "docker compose fallo. Revisa el mensaje de arriba." -ForegroundColor Red; exit 1 }

# --- Asignar el correo al usuario (espera a que la API cree las tablas) ---
$sql = "UPDATE users SET email='$correo' WHERE username='$usuario';"
$resultado = ""
for ($i = 1; $i -le 40; $i++) {
    $resultado = (docker compose exec -T db psql -U sedeges -d sedeges -tA -c $sql 2>&1 | Out-String).Trim()
    if ($resultado -match '^UPDATE \d+') { break }
    Start-Sleep -Seconds 3
}
if ($resultado -match '^UPDATE 1') {
    Write-Host "Listo: el usuario '$usuario' ahora tiene el correo $correo" -ForegroundColor Green
} elseif ($resultado -match '^UPDATE 0') {
    Write-Host "No existe el usuario '$usuario'. Usuarios demo: tecnico, supervisor, auditor, familia1, familia2, familia3." -ForegroundColor Red
    exit 1
} else {
    Write-Host "No se pudo asignar el correo todavia. Espera 1 minuto y vuelve a correr este script. Detalle: $resultado" -ForegroundColor Red
    exit 1
}

# --- Correo de prueba ---
Write-Host "Enviando un correo de prueba a $correo ..."
docker compose exec -T backend python -m app.send_test_mail $correo

Write-Host ""
Write-Host "Ahora abre http://localhost:5173 -> 'Olvidaste tu contrasena?' -> escribe '$usuario' y revisa tu correo (mira tambien el spam)." -ForegroundColor Cyan
