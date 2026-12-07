<#
.SYNOPSIS
    Reemplaza la base de PRODUCCIÓN con una copia de la base de DESARROLLO (y copia los documentos).

.DESCRIPTION
    Pensado para la puesta en marcha: los datos ya cargados en desarrollo pasan al servidor.
    BORRA lo que haya en la base de producción (antes deja un respaldo). Pide confirmación.

    - Lee la conexión de desarrollo de <carpeta de desarrollo>\deploy\.env y la de producción
      de C:\GestionRH\app\deploy\.env.
    - Recrea la base de producción (vacía + PostGIS) y restaura en ella la copia, con el
      usuario de producción como dueño de todo.
    - Copia src\media de desarrollo a producción (sin borrar lo que ya haya).
    - Aplica las migraciones que falten.
#>
param(
    [string]$Origen = (Resolve-Path "$PSScriptRoot\..\..").Path
)

. "$PSScriptRoot\comun.ps1"
Assert-Admin

$dev  = Read-ArchivoEnv (Join-Path $Origen 'deploy\.env')
$prod = Read-ArchivoEnv $EnvProd
if (-not $dev['POSTGRES_DB'])  { throw "No se pudo leer $Origen\deploy\.env" }
if (-not $prod['POSTGRES_DB']) { throw "No se pudo leer $EnvProd (corra 1-preparar.ps1)" }
if ($dev['POSTGRES_DB'] -eq $prod['POSTGRES_DB'] -and $dev['DB_PORT'] -eq $prod['DB_PORT']) {
    throw 'Desarrollo y producción apuntan a la misma base; no hay nada que copiar.'
}

Write-Host ''
Write-Host "Desarrollo:  $($dev['POSTGRES_DB']) (puerto $($dev['DB_PORT']))" -ForegroundColor Yellow
Write-Host "Producción:  $($prod['POSTGRES_DB']) (puerto $($prod['DB_PORT']))  <- SE BORRA Y SE REEMPLAZA" -ForegroundColor Yellow
if ((Read-Host 'Escriba COPIAR para continuar') -cne 'COPIAR') { Write-Host 'Cancelado.'; return }

$pgDump = Join-Path $PgBin 'pg_dump.exe'; $pgRestore = Join-Path $PgBin 'pg_restore.exe'; $psql = Join-Path $PgBin 'psql.exe'
$marca = Get-Date -Format 'yyyyMMdd_HHmm'
$servicio = Get-Service $SvcWeb -ErrorAction SilentlyContinue

if ($servicio) {
    Write-Paso 'Deteniendo GestionRH-web'
    Stop-Service $SvcWeb
}
try {
    Write-Paso 'Respaldo de la base de producción actual'
    & (Join-Path $PSScriptRoot 'respaldar.ps1') -Etiqueta 'antes_copiar_desarrollo'
    if ($LASTEXITCODE) { throw 'Falló el respaldo; no se continúa.' }

    Write-Paso 'Copia de la base de desarrollo'
    $dump = Join-Path $Respaldos "desarrollo_$marca.dump"
    $env:PGPASSWORD = $dev['POSTGRES_PASSWORD']
    Invoke-Programa $pgDump @('-h', $dev['DB_HOST'], '-p', $dev['DB_PORT'], '-U', $dev['POSTGRES_USER'],
        '-d', $dev['POSTGRES_DB'], '-Fc', '-f', $dump)

    Write-Paso 'Recreando la base de producción'
    $clavePg = Read-Host 'Contraseña del usuario "postgres" de PostgreSQL 17' -AsSecureString
    $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($clavePg))
    $b = $prod['POSTGRES_DB']; $u = $prod['POSTGRES_USER']
    $pg = @('-h', '127.0.0.1', '-p', $prod['DB_PORT'], '-U', 'postgres', '-v', 'ON_ERROR_STOP=1')
    Invoke-Programa $psql ($pg + @('-d', 'postgres', '-c', "drop database if exists $b with (force)"))
    Invoke-Programa $psql ($pg + @('-d', 'postgres', '-c', "create database $b owner $u encoding 'UTF8' template template0"))
    Invoke-Programa $psql ($pg + @('-d', $b, '-c', 'create extension postgis'))

    Write-Paso 'Restaurando en producción'
    # Sin la extensión (ya creada) ni su tabla spatial_ref_sys: son del superusuario.
    $lista = Join-Path $Respaldos "desarrollo_$marca.lista"
    $todo = Get-SalidaPrograma $pgRestore @('-l', $dump)
    ($todo -split "`r?`n" | Where-Object { $_ -notmatch ' EXTENSION |spatial_ref_sys' }) | Set-Content $lista -Encoding ASCII
    $env:PGPASSWORD = $prod['POSTGRES_PASSWORD']
    Invoke-Programa $pgRestore @('-h', '127.0.0.1', '-p', $prod['DB_PORT'], '-U', $u, '-d', $b,
        '--no-owner', '--no-privileges', '--exit-on-error', '-L', $lista, $dump)
    Remove-Item $lista
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}

Write-Paso 'Documentos (media)'
$mediaDev = Join-Path $Origen 'src\media'
if (Test-Path $mediaDev) {
    & robocopy.exe $mediaDev $Media /E /NFL /NDL /NJH /NP | Out-Host
    if ($LASTEXITCODE -ge 8) { throw "robocopy falló (código $LASTEXITCODE)" }
}

Write-Paso 'Migraciones pendientes'
Invoke-Manage @('migrate', '--noinput')

if ($servicio) {
    Write-Paso 'Iniciando GestionRH-web'
    Start-Service $SvcWeb
}
Write-Host ''
Write-Host 'Datos copiados. Los usuarios y contraseñas son los mismos que en desarrollo.' -ForegroundColor Green
Write-Host "La copia de desarrollo queda en $dump (bórrela si no la necesita)."
