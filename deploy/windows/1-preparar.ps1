<#
.SYNOPSIS
    Paso 1 de 2 para usar esta PC como servidor: copia de producción, Python, base de datos.

.DESCRIPTION
    - Crea C:\GestionRH con una copia (git clone) del repositorio, separada de la carpeta
      de desarrollo: lo que se edite en desarrollo no llega al servidor hasta actualizar.
    - Crea el entorno de Python de producción e instala las dependencias (+ waitress).
    - Crea deploy\.env de producción (DEBUG apagado, secretos nuevos).
    - Crea la base y el usuario de PostgreSQL de producción (distintos de los de desarrollo).
    - Aplica migraciones, carga los límites territoriales y junta los archivos estáticos.
    - Da a la PC su identidad para el intercambio de Licencias (sede, UUID y clave privada).

    Detecta solo el puerto de PostgreSQL, las DLL de GDAL/GEOS y Python.
    Se puede volver a correr: lo que ya existe no se toca (la base, el .env y la clave no se recrean).

.EXAMPLE
    .\1-preparar.ps1                     # pregunta la sede; nombre de la PC e IP actual
    .\1-preparar.ps1 -Sede PISO-4 -Nombre gestionrh.cochabamba.gob.bo -IP 10.10.4.25
#>
param(
    # Nombre con el que se entrará. Por defecto, el nombre de esta PC.
    [string[]]$Nombre = @($env:COMPUTERNAME),
    # IP fija de esta PC. Por defecto, la de la conexión de red activa.
    [string]$IP,
    # Repositorio de origen (por defecto, la carpeta de desarrollo donde está este script).
    [string]$Origen = (Resolve-Path "$PSScriptRoot\..\..").Path,
    # Python con el que se crea el entorno (por defecto, el del .venv de desarrollo o el instalado).
    [string]$Python,
    # Por defecto, el puerto en que esté instalado PostgreSQL 17.
    [int]$PgPuerto,
    [string]$Base = 'gestionrh_prod',
    [string]$UsuarioBase = 'gestionrh_prod',
    # PLANTA-BAJA, PISO-4 o PISO-3. Si falta y la PC aún no la tiene, se pregunta.
    [string]$Sede
)

. "$PSScriptRoot\comun.ps1"
Assert-Admin
if ($Sede -and $Sede -notin $SedesLic) { throw "La sede debe ser una de: $($SedesLic -join ', ')." }
$sedeGuardada = (Read-ArchivoEnv $EnvProd)['LICENCIAS_SEDE']
if ($sedeGuardada) {
    if ($Sede -and $Sede -ne $sedeGuardada) { Write-Warning "Esta PC ya es $sedeGuardada; no se cambia (ver $EnvProd)." }
    $Sede = $sedeGuardada
} elseif (-not $Sede) {
    $Sede = Read-Sede
}

Write-Paso 'Verificando requisitos'
if (-not $IP) { $IP = Get-IPLocal }
Write-Host "    Nombre: $($Nombre -join ', ')   IP: $IP"
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'No se encontró git.' }
if (-not $Python) { $Python = Find-Python $Origen }
if (-not $PgPuerto) { $PgPuerto = Get-PuertoPostgres }
Write-Host "    Sede: $Sede   PostgreSQL: puerto $PgPuerto"
if (-not (Test-Path $Python)) { throw "No existe $Python" }
$psql = Join-Path $PgBin 'psql.exe'
if (-not (Test-Path $psql)) { throw "No existe $psql (ajuste `$PgBin en comun.ps1)." }
Write-Host "    Python: $Python"
Write-Host "    Origen: $Origen"

Write-Paso "Carpetas en $Raiz"
foreach ($d in $Raiz, $Herr, $Logs, $Respaldos, $CaddyDir) {
    New-Item -ItemType Directory -Force $d | Out-Null
}

Write-Paso 'Copia de producción del código'
if (Test-Path (Join-Path $App '.git')) {
    Write-Host '    Ya existe; para traer cambios use actualizar.ps1.'
} else {
    Invoke-Programa git @('-c', 'safe.directory=*', 'clone', $Origen, $App)
}
$reqs = Join-Path $App 'deploy\windows\requirements-windows.txt'
if (-not (Test-Path $reqs)) {
    throw "La copia no tiene deploy\windows (¿se hizo commit de estos scripts?). Haga commit y luego: git -C $App pull"
}

Write-Paso 'Entorno de Python'
if (-not (Test-Path $Py)) { Invoke-Programa $Python @('-m', 'venv', $Venv) }
Invoke-Programa $Py @('-m', 'pip', 'install', '--upgrade', 'pip', '--quiet')
Invoke-Programa $Py @('-m', 'pip', 'install', '-r', $reqs, '--quiet')

Write-Paso 'Configuración de producción (deploy\.env)'
$creado = $false
if (Test-Path $EnvProd) {
    Write-Host '    Ya existe; no se modifica.'
} else {
    $dev = Read-ArchivoEnv (Join-Path $Origen 'deploy\.env')
    $gdal = $dev['GDAL_LIBRARY_PATH']; $geos = $dev['GEOS_LIBRARY_PATH']
    if (-not $gdal -or -not (Test-Path $gdal) -or -not $geos -or -not (Test-Path $geos)) {
        $geo = Find-LibreriasGeo
        $gdal = $geo.Gdal; $geos = $geo.Geos
    }
    $hosts   = @($Nombre) + $IP + '127.0.0.1' + 'localhost'
    $origins = (@($Nombre) + $IP | ForEach-Object { "https://$_" }) -join ','
    $texto = @"
# Producción en esta PC (generado por deploy/windows/1-preparar.ps1). NO se sube a git.
POSTGRES_DB=$Base
POSTGRES_USER=$UsuarioBase
POSTGRES_PASSWORD=$(New-Secreto 24)
DB_HOST=127.0.0.1
DB_PORT=$PgPuerto

DJANGO_SECRET_KEY=$(New-Secreto 32)
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=$($hosts -join ',')
DJANGO_CSRF_TRUSTED_ORIGINS=$origins
# HSTS en 0 mientras los navegadores no confíen en el certificado (con HSTS no dejarían
# «continuar» ante el aviso). Subir a 31536000 cuando el certificado sea de confianza.
DJANGO_HSTS_SEGUNDOS=0
DJANGO_EXIGIR_2FA=0
DJANGO_CSP_SOLO_INFORME=1
DJANGO_SESION_HORAS=12
DJANGO_ACCESOS_MESES=12

# GeoDjango en Windows: DLL de PostGIS o QGIS. Si se actualizan, corregir estas rutas.
GDAL_LIBRARY_PATH=$gdal
GEOS_LIBRARY_PATH=$geos
"@
    Write-TextoUtf8 $EnvProd $texto
    $creado = $true
    Write-Host "    Creado: $EnvProd"
}
Add-IdentidadLicencias $EnvProd $Sede
$envp = Read-ArchivoEnv $EnvProd

Write-Paso "Base de datos $($envp['POSTGRES_DB']) en PostgreSQL (puerto $($envp['DB_PORT']))"
$clavePg = Read-Host 'Contraseña del usuario "postgres" de PostgreSQL 17' -AsSecureString
$env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($clavePg))
try {
    $pg = @('-h', '127.0.0.1', '-p', $envp['DB_PORT'], '-U', 'postgres', '-v', 'ON_ERROR_STOP=1', '-tA')
    $hayPostgis = Get-SalidaPrograma $psql ($pg + @('-d', 'postgres', '-c', "select count(*) from pg_available_extensions where name='postgis'"))
    if ($hayPostgis -ne '1') { throw "PostgreSQL del puerto $($envp['DB_PORT']) no tiene PostGIS." }

    $u = $envp['POSTGRES_USER']; $b = $envp['POSTGRES_DB']
    $existeRol = Get-SalidaPrograma $psql ($pg + @('-d', 'postgres', '-c', "select count(*) from pg_roles where rolname='$u'"))
    if ($existeRol -eq '0') {
        Invoke-Programa $psql ($pg + @('-d', 'postgres', '-c', "create role $u login password '$($envp['POSTGRES_PASSWORD'])'"))
    } elseif ($creado) {
        # El .env es nuevo: la contraseña del rol existente debe coincidir con la nueva.
        Invoke-Programa $psql ($pg + @('-d', 'postgres', '-c', "alter role $u password '$($envp['POSTGRES_PASSWORD'])'"))
    }
    $existeBase = Get-SalidaPrograma $psql ($pg + @('-d', 'postgres', '-c', "select count(*) from pg_database where datname='$b'"))
    if ($existeBase -eq '0') {
        Invoke-Programa $psql ($pg + @('-d', 'postgres', '-c', "create database $b owner $u encoding 'UTF8' template template0"))
    } else {
        Write-Host '    La base ya existe; no se recrea.'
    }
    Invoke-Programa $psql ($pg + @('-d', $b, '-c', 'create extension if not exists postgis'))
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}

Write-Paso 'Migraciones, límites territoriales y archivos estáticos'
New-Item -ItemType Directory -Force $Media | Out-Null
Invoke-Manage @('migrate', '--noinput')
Invoke-Manage @('cargar_limites', '--si-vacio')
Invoke-Manage @('collectstatic', '--noinput', '--verbosity', '0')

Write-Paso 'Clave de intercambio de Licencias'
if (Test-Path $envp['LICENCIAS_CLAVE_PRIVADA']) {
    Write-Host '    Ya existe; no se cambia (los celulares y las otras sedes la conocen).'
} else {
    New-Item -ItemType Directory -Force (Split-Path $envp['LICENCIAS_CLAVE_PRIVADA']) | Out-Null
    # Solo administradores y sistema; 2-servicios.ps1 da lectura al servicio web.
    if (Test-Path $ClaveDir) {
        Invoke-Programa icacls.exe @($ClaveDir, '/inheritance:r', '/grant:r', '*S-1-5-32-544:(OI)(CI)F', '*S-1-5-18:(OI)(CI)F', '/Q')
    }
    Invoke-Manage @('generar_clave_intercambio')
}

Write-Paso 'Revisión de seguridad de Django (check --deploy)'
Invoke-Manage @('check', '--deploy')

Write-Host ''
Write-Host 'Paso 1 listo.' -ForegroundColor Green
Write-Host 'Siguiente:'
Write-Host '  - Datos: base vacía -> crear el primer administrador:'
Write-Host "        cd $Src ; $Py manage.py createsuperuser"
Write-Host '    o traer los datos de desarrollo: .\copiar-datos-desarrollo.ps1'
Write-Host '  - Servicios, HTTPS y firewall: .\2-servicios.ps1 -Redes <redes que indique Infraestructura> -Operador <su usuario>'
