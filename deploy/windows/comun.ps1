# Rutas, nombres y funciones que comparten los scripts de deploy/windows.
# No se ejecuta solo: lo cargan los demás con  . "$PSScriptRoot\comun.ps1"

$ErrorActionPreference = 'Stop'

# --- Rutas del servidor (para probar en otra carpeta: $env:GESTIONRH_RAIZ) ---
$Raiz      = if ($env:GESTIONRH_RAIZ) { $env:GESTIONRH_RAIZ } else { 'C:\GestionRH' }
$App       = Join-Path $Raiz 'app'            # copia (git clone) del repositorio, solo para producción
$Src       = Join-Path $App 'src'
$EnvProd   = Join-Path $App 'deploy\.env'      # configuración de producción (no se versiona)
$Venv      = Join-Path $Raiz 'venv'
$Py        = Join-Path $Venv 'Scripts\python.exe'
$Herr      = Join-Path $Raiz 'herramientas'    # nssm.exe y caddy.exe
$Logs      = Join-Path $Raiz 'logs'
$Respaldos = Join-Path $Raiz 'respaldos'
$CaddyDir  = Join-Path $Raiz 'caddy'
$Media     = Join-Path $Src 'media'

# --- Servicios de Windows ---
$SvcWeb    = 'GestionRH-web'      # waitress (Django)
$SvcCaddy  = 'GestionRH-caddy'    # Caddy (HTTPS)
$PuertoWeb = 8000                 # solo escucha en 127.0.0.1; desde la red se entra por Caddy (443)

# --- PostgreSQL 17 (con PostGIS). El puerto cambia de una PC a otra: ver Get-PuertoPostgres ---
$PgBin     = 'C:\Program Files\PostgreSQL\17\bin'

# --- Clave privada de intercambio de Licencias (una por PC, fuera del repositorio) ---
$ClaveDir  = Join-Path $Raiz 'config'
$ClaveLic  = Join-Path $ClaveDir 'licencias-clave-privada.pem'
$SedesLic  = 'PLANTA-BAJA', 'PISO-4', 'PISO-3'

# Puerto de PostgreSQL 17: lo anota su instalador en el registro; si no, está en postgresql.conf.
function Get-PuertoPostgres {
    $reg = Get-ItemProperty 'HKLM:\SOFTWARE\PostgreSQL\Services\postgresql-x64-17' -ErrorAction SilentlyContinue
    if ($reg.Port) { return [int]$reg.Port }
    $conf = Join-Path (Split-Path $PgBin) 'data\postgresql.conf'
    $linea = Select-String -Path $conf -Pattern '^\s*port\s*=\s*(\d+)' -ErrorAction SilentlyContinue | Select-Object -Last 1
    if ($linea) { return [int]$linea.Matches[0].Groups[1].Value }
    throw 'No se pudo saber el puerto de PostgreSQL 17; indique -PgPuerto.'
}

# DLL de GDAL y GEOS: las de QGIS si está instalado; si no, las que PostGIS deja junto a PostgreSQL.
function Find-LibreriasGeo {
    $carpetas = Get-ChildItem "$env:ProgramFiles\QGIS*" -Directory -ErrorAction SilentlyContinue |
        Sort-Object { [version]([regex]::Match($_.Name, '\d+(\.\d+)+').Value) } -Descending
    foreach ($bin in @($carpetas | ForEach-Object { Join-Path $_.FullName 'bin' }) + $PgBin) {
        $gdal = Get-ChildItem (Join-Path $bin '*gdal*.dll') -ErrorAction SilentlyContinue |
            Where-Object Name -match '^(gdal|libgdal-)\d+\.dll$' | Sort-Object Name -Descending | Select-Object -First 1
        $geos = 'geos_c.dll', 'libgeos_c.dll' | ForEach-Object { Join-Path $bin $_ } |
            Where-Object { Test-Path $_ } | Select-Object -First 1
        if ($gdal -and $geos) { return @{ Gdal = $gdal.FullName; Geos = $geos } }
    }
    throw 'No se encontraron GDAL ni GEOS: instale PostGIS para PostgreSQL 17 (o QGIS) y vuelva a correr.'
}

# Python para crear el entorno: el del .venv de desarrollo si existe; si no, el instalado (3.13 o 3.12).
function Find-Python([string]$Origen) {
    $cfg = Join-Path $Origen '.venv\pyvenv.cfg'
    if (Test-Path $cfg) {
        $base = ((Get-Content $cfg | Where-Object { $_ -match '^home\s*=' }) -split '=', 2)[1].Trim()
        $exe = Join-Path $base 'python.exe'
        if (Test-Path $exe) { return $exe }
    }
    foreach ($v in '3.13', '3.12') {
        foreach ($raizReg in 'HKCU:', 'HKLM:') {
            $reg = Get-ItemProperty "$raizReg\SOFTWARE\Python\PythonCore\$v\InstallPath" -ErrorAction SilentlyContinue
            if ($reg.ExecutablePath -and (Test-Path $reg.ExecutablePath)) { return $reg.ExecutablePath }
        }
    }
    throw 'No se encontró Python 3.13 ni 3.12; instálelo o indique -Python.'
}

# Pregunta la sede de esta PC.
function Read-Sede {
    Write-Host ''
    Write-Host '¿En qué sede está esta PC?'
    for ($i = 0; $i -lt $SedesLic.Count; $i++) { Write-Host "  $($i + 1). $($SedesLic[$i])" }
    do { $n = (Read-Host "Número (1-$($SedesLic.Count))") -as [int] } until ($n -ge 1 -and $n -le $SedesLic.Count)
    $SedesLic[$n - 1]
}

# Agrega al .env la identidad de Licencias que falte. Lo que ya está escrito no se cambia.
function Add-IdentidadLicencias([string]$ruta, [string]$Sede) {
    $actual = Read-ArchivoEnv $ruta
    $nuevos = [ordered]@{
        LICENCIAS_INSTANCIA_ID  = [guid]::NewGuid().ToString()
        LICENCIAS_SEDE          = $Sede
        LICENCIAS_CLAVE_PRIVADA = $ClaveLic
    }
    $lineas = @($nuevos.Keys | Where-Object { -not $actual[$_] } | ForEach-Object { "$_=$($nuevos[$_])" })
    if (-not $lineas) { return }
    $texto = [IO.File]::ReadAllText($ruta).TrimEnd()
    Write-TextoUtf8 $ruta (($texto, '', '# Identidad de esta PC para el intercambio de Licencias', ($lineas -join "`r`n")) -join "`r`n")
}

function Test-Admin {
    ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Assert-Admin {
    if (-not (Test-Admin)) {
        throw 'Este script necesita PowerShell "Ejecutar como administrador".'
    }
}

# IP de la conexión de red activa (la que tiene puerta de enlace). Avisa si la da el DHCP.
function Get-IPLocal {
    $c = Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } |
        Select-Object -First 1
    if (-not $c) { throw 'No se encontró una conexión de red activa; indique -IP.' }
    if ((Get-NetIPInterface -InterfaceIndex $c.InterfaceIndex -AddressFamily IPv4).Dhcp -eq 'Enabled') {
        Write-Warning 'La IP la asigna el DHCP y podría cambiar: pida a Infraestructura una IP fija o reservada.'
    }
    $c.IPv4Address[0].IPAddress
}

function Write-Paso([string]$texto) {
    Write-Host ''
    Write-Host "==> $texto" -ForegroundColor Cyan
}

# Ejecuta un programa externo y corta si termina con error. En Windows PowerShell 5.1, con
# ErrorActionPreference=Stop, cualquier línea que un programa escriba en stderr (git, pip y
# pg_dump informan progreso ahí) se volvería un error fatal; por eso se relaja solo aquí.
function Invoke-Programa {
    param([Parameter(Mandatory)][string]$Exe, [string[]]$Argumentos = @())
    $previo = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Exe @Argumentos 2>&1 | ForEach-Object { Write-Host "    $_" }
        $codigo = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previo
    }
    if ($codigo -ne 0) {
        throw "Falló: $Exe $($Argumentos -join ' ') (código $codigo)"
    }
}

# Igual que Invoke-Programa pero devuelve la salida (para consultas cortas a psql).
function Get-SalidaPrograma {
    param([Parameter(Mandatory)][string]$Exe, [string[]]$Argumentos = @())
    $previo = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $salida = & $Exe @Argumentos 2>&1
        $codigo = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previo
    }
    if ($codigo -ne 0) {
        throw "Falló: $Exe $($Argumentos -join ' ') (código $codigo): $salida"
    }
    ($salida | Out-String).Trim()
}

# Lee un .env (CLAVE=valor) igual que config/settings.py.
function Read-ArchivoEnv([string]$ruta) {
    $valores = @{}
    if (-not (Test-Path $ruta)) { return $valores }
    foreach ($linea in [IO.File]::ReadAllLines($ruta)) {
        $linea = $linea.Trim()
        if (-not $linea -or $linea.StartsWith('#') -or -not $linea.Contains('=')) { continue }
        $i = $linea.IndexOf('=')
        $valores[$linea.Substring(0, $i).Trim()] = $linea.Substring($i + 1).Trim().Trim('"', "'")
    }
    $valores
}

# UTF-8 sin BOM: Python (settings.py) y Caddy lo leen tal cual.
function Write-TextoUtf8([string]$ruta, [string]$texto) {
    [IO.File]::WriteAllText($ruta, $texto, (New-Object Text.UTF8Encoding $false))
}

function New-Secreto([int]$bytes = 32) {
    $buffer = New-Object byte[] $bytes
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    -join ($buffer | ForEach-Object { $_.ToString('x2') })
}

# Corre manage.py con el Python de producción (lee deploy\.env de la copia de producción).
function Invoke-Manage([string[]]$Argumentos) {
    Push-Location $Src
    try { Invoke-Programa $Py (@('manage.py') + $Argumentos) } finally { Pop-Location }
}

# Tarea «GestionRH-respaldo»: corre cada hora (como SYSTEM) y respaldar.ps1 -UnoPorDia solo
# respalda la primera vez del día. La PC no siempre está encendida a una hora fija, y «Apagar»
# en Windows 11 hiberna (inicio rápido): una tarea diaria a hora fija se pierde esos días.
function Register-TareaRespaldo([string]$CarpetaRed) {
    $script = Join-Path $App 'deploy\windows\respaldar.ps1'
    $argumentos = "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -UnoPorDia"
    if ($CarpetaRed) { $argumentos += " -CarpetaRed `"$CarpetaRed`"" }
    $accion  = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argumentos
    $disparo = New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddHours(7) -RepetitionInterval (New-TimeSpan -Hours 1)
    $ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName 'GestionRH-respaldo' -Action $accion -Trigger $disparo -Settings $ajustes `
        -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
}

# Arma el Caddyfile: HTTPS en el puerto indicado hacia waitress en 127.0.0.1.
function New-Caddyfile {
    param(
        [Parameter(Mandatory)][string[]]$Sitios,   # nombres o IP por los que se entra
        [string]$Certificado,                       # vacío = certificado propio de Caddy (tls internal)
        [string]$Clave,
        [int]$PuertoHttps = 443,
        [int]$PuertoDestino = $PuertoWeb,
        [string]$Log = (Join-Path $Logs 'caddy.log')
    )
    $direcciones = ($Sitios | ForEach-Object { "https://${_}:$PuertoHttps" }) -join ', '
    $tls = if ($Certificado) { "tls `"$($Certificado -replace '\\','/')`" `"$($Clave -replace '\\','/')`"" } else { 'tls internal' }
@"
# Generado por deploy/windows/2-servicios.ps1. Se regenera al volver a correrlo.
{
	# Sin API de administración (no hace falta: los cambios se aplican reiniciando el servicio).
	admin off
	# Solo HTTPS: no abre el puerto 80 (el firewall tampoco lo permite).
	auto_https disable_redirects
	# Corre como servicio: no intenta instalar su certificado raíz en Windows.
	skip_install_trust
	https_port $PuertoHttps
	log {
		output file "$($Log -replace '\\','/')" {
			roll_size 10MiB
			roll_keep 5
		}
	}
}

$direcciones {
	$tls
	encode gzip
	# Registro de accesos (IP de cada visita) en el mismo archivo.
	log
	# waitress confía en estas cabeceras solo si vienen de 127.0.0.1 (ver servir.py).
	reverse_proxy 127.0.0.1:$PuertoDestino
}
"@
}
