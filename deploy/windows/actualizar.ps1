<#
.SYNOPSIS
    Lleva al servidor la última versión con commit de la carpeta de desarrollo.

.DESCRIPTION
    1. Respaldo de la base y documentos (por si la migración sale mal).
    2. git pull de la carpeta de desarrollo (solo lo que tiene commit; lo no guardado no pasa).
    3. Dependencias, migraciones y archivos estáticos.
    4. Reinicia GestionRH-web (si no se reinicia, sigue corriendo el código viejo).

    Lo puede correr el usuario indicado en -Operador de 2-servicios.ps1, sin ser administrador.
#>
param(
    # Saltar el respaldo previo (no recomendado).
    [switch]$SinRespaldo
)

. "$PSScriptRoot\comun.ps1"
if (-not (Test-Path $EnvProd)) { throw "No existe $EnvProd. ¿Está corriendo desde el servidor?" }

if (-not $SinRespaldo) {
    Write-Paso 'Respaldo previo'
    & (Join-Path $PSScriptRoot 'respaldar.ps1') -Etiqueta 'antes_actualizar'
    if ($LASTEXITCODE) { throw 'Falló el respaldo; no se actualiza.' }
}

Write-Paso 'Código'
$antes = Get-SalidaPrograma git @('-c', 'safe.directory=*', '-C', $App, 'rev-parse', '--short', 'HEAD')
Invoke-Programa git @('-c', 'safe.directory=*', '-C', $App, 'pull', '--ff-only')
$despues = Get-SalidaPrograma git @('-c', 'safe.directory=*', '-C', $App, 'rev-parse', '--short', 'HEAD')
if ($antes -eq $despues) { Write-Host "    Sin cambios ($despues)." } else {
    Invoke-Programa git @('-c', 'safe.directory=*', '-C', $App, 'log', '--oneline', "$antes..$despues")
}

Write-Paso 'Dependencias'
Invoke-Programa $Py @('-m', 'pip', 'install', '-r', (Join-Path $App 'deploy\windows\requirements-windows.txt'), '--quiet')

Write-Paso 'Deteniendo GestionRH-web'
Stop-Service $SvcWeb

try {
    Write-Paso 'Migraciones y archivos estáticos'
    Invoke-Manage @('migrate', '--noinput')
    Invoke-Manage @('collectstatic', '--noinput', '--verbosity', '0')
    Invoke-Manage @('check', '--deploy', '--fail-level', 'ERROR')
} finally {
    Write-Paso 'Iniciando GestionRH-web'
    Start-Service $SvcWeb
}

$ok = $false
for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
    Start-Sleep -Seconds 2
    try { $ok = (Invoke-WebRequest "http://127.0.0.1:$PuertoWeb/salud/" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200 } catch {}
}
if (-not $ok) { throw "GestionRH-web no responde. Revise $Logs\web.log" }
Write-Host ''
Write-Host "Actualizado a $despues y funcionando." -ForegroundColor Green
