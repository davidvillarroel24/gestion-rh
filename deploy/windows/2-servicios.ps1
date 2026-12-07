<#
.SYNOPSIS
    Paso 2 de 2: servicios de Windows (waitress + Caddy), HTTPS, permisos, firewall y respaldo diario.

.DESCRIPTION
    - Descarga nssm.exe y caddy.exe a C:\GestionRH\herramientas si no están.
    - Registra dos servicios que arrancan al encender la PC (sin iniciar sesión) y se
      reinician solos si se caen:
        GestionRH-web    Django con waitress, solo en 127.0.0.1:8000
        GestionRH-caddy  HTTPS en el puerto 443 hacia el anterior
      Cada uno corre con su propia cuenta virtual (NT SERVICE\...), sin privilegios de administrador.
    - Restringe permisos de C:\GestionRH (los usuarios comunes de la PC no pueden leer ni cambiar
      el código, la configuración ni los respaldos).
    - Firewall: el 443 queda abierto solo para las redes indicadas.
    - Desactiva la suspensión y programa un respaldo diario.

    Se puede volver a correr (por ejemplo, para cambiar las redes o el certificado).

.EXAMPLE
    .\2-servicios.ps1                    # solo la red local de esta PC; operador = quien tiene la sesión abierta

.EXAMPLE
    .\2-servicios.ps1 -Redes 10.10.4.0/24,10.10.0.0/24,10.20.0.0/22 -Operador PC04

.EXAMPLE
    # Con el certificado que entregue Infraestructura (en vez del propio de Caddy):
    .\2-servicios.ps1 -Redes 10.10.4.0/24 -Operador PC04 -Certificado C:\certs\gestionrh.crt -Clave C:\certs\gestionrh.key
#>
param(
    # Redes desde las que se permite entrar, en formato 10.10.4.0/24. Por defecto, solo la red
    # local de esta PC (LocalSubnet). Más adelante: piso 4, planta baja, Wi-Fi institucional.
    [string[]]$Redes = @('LocalSubnet'),
    # Usuario de Windows que podrá actualizar y reiniciar el sistema sin ser administrador.
    # Por defecto, quien tiene la sesión abierta en la PC. '' = ninguno.
    [string]$Operador = (Get-CimInstance Win32_ComputerSystem).UserName,
    # Certificado y clave (PEM) emitidos por la CA interna. Sin ellos se usa el certificado propio de Caddy.
    [string]$Certificado,
    [string]$Clave,
    # Hora del respaldo diario (cuando la PC suele estar encendida) y carpeta de red opcional para una copia.
    [string]$HoraRespaldo = '12:30',
    [string]$CarpetaRed
)

. "$PSScriptRoot\comun.ps1"
Assert-Admin
if (-not (Test-Path $EnvProd)) { throw "Falta $EnvProd. Corra primero 1-preparar.ps1." }
if ([bool]$Certificado -ne [bool]$Clave) { throw 'Indique -Certificado y -Clave juntos.' }

$nssm  = Join-Path $Herr 'nssm.exe'
$caddy = Join-Path $Herr 'caddy.exe'

Write-Paso 'Herramientas (nssm, caddy)'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
if (-not (Test-Path $nssm)) {
    $zip = Join-Path $env:TEMP 'nssm-2.24.zip'
    try {
        Invoke-WebRequest 'https://nssm.cc/release/nssm-2.24.zip' -OutFile $zip -UseBasicParsing
    } catch {
        throw "No se pudo descargar NSSM. Bájelo de https://nssm.cc/download y copie win64\nssm.exe a $nssm"
    }
    $tmp = Join-Path $env:TEMP 'nssm-2.24'
    Expand-Archive $zip $tmp -Force
    Copy-Item (Join-Path $tmp 'nssm-2.24\win64\nssm.exe') $nssm
    Remove-Item $zip, $tmp -Recurse -Force
}
if (-not (Test-Path $caddy)) {
    try {
        Invoke-WebRequest 'https://caddyserver.com/api/download?os=windows&arch=amd64' -OutFile $caddy -UseBasicParsing
    } catch {
        throw "No se pudo descargar Caddy. Bájelo de https://caddyserver.com/download (Windows amd64) y cópielo como $caddy"
    }
}
Write-Host "    $(Get-SalidaPrograma $caddy @('version'))"

Write-Paso 'Caddyfile (HTTPS)'
$envp = Read-ArchivoEnv $EnvProd
$sitios = $envp['DJANGO_ALLOWED_HOSTS'].Split(',') | ForEach-Object { $_.Trim() } |
    Where-Object { $_ -and $_ -notin @('127.0.0.1', 'localhost') }
if ($Certificado) {
    Copy-Item $Certificado (Join-Path $CaddyDir 'certificado.crt') -Force
    Copy-Item $Clave (Join-Path $CaddyDir 'certificado.key') -Force
    $cfg = New-Caddyfile -Sitios $sitios -Certificado (Join-Path $CaddyDir 'certificado.crt') -Clave (Join-Path $CaddyDir 'certificado.key')
} else {
    $cfg = New-Caddyfile -Sitios $sitios
}
$caddyfile = Join-Path $CaddyDir 'Caddyfile'
Write-TextoUtf8 $caddyfile $cfg
# Las mismas carpetas que usará el servicio (allí queda la autoridad del certificado propio).
$env:XDG_DATA_HOME = "$CaddyDir\datos"; $env:XDG_CONFIG_HOME = "$CaddyDir\config"
Invoke-Programa $caddy @('validate', '--config', $caddyfile, '--adapter', 'caddyfile')
Write-Host "    Sitios: $($sitios -join ', ')"

Write-Paso 'Servicios de Windows'
function Set-Servicio {
    param($Nombre, $Programa, $Parametros, $Carpeta, $Descripcion, [string[]]$Entorno, $Log)
    if (Get-Service $Nombre -ErrorAction SilentlyContinue) {
        Stop-Service $Nombre -Force -ErrorAction SilentlyContinue
    } else {
        Invoke-Programa $nssm @('install', $Nombre, $Programa)
    }
    Invoke-Programa $nssm @('set', $Nombre, 'Application', $Programa)
    Invoke-Programa $nssm @('set', $Nombre, 'AppParameters', $Parametros)
    Invoke-Programa $nssm @('set', $Nombre, 'AppDirectory', $Carpeta)
    Invoke-Programa $nssm @('set', $Nombre, 'DisplayName', $Nombre)
    Invoke-Programa $nssm @('set', $Nombre, 'Description', $Descripcion)
    Invoke-Programa $nssm @('set', $Nombre, 'Start', 'SERVICE_AUTO_START')
    Invoke-Programa $nssm @('set', $Nombre, 'AppExit', 'Default', 'Restart')
    Invoke-Programa $nssm @('set', $Nombre, 'AppRestartDelay', '5000')
    Invoke-Programa $nssm @('set', $Nombre, 'AppStdout', $Log)
    Invoke-Programa $nssm @('set', $Nombre, 'AppStderr', $Log)
    Invoke-Programa $nssm @('set', $Nombre, 'AppRotateFiles', '1')
    Invoke-Programa $nssm @('set', $Nombre, 'AppRotateOnline', '1')
    Invoke-Programa $nssm @('set', $Nombre, 'AppRotateBytes', '10485760')
    Invoke-Programa $nssm (@('set', $Nombre, 'AppEnvironmentExtra') + $Entorno)
    # Cuenta virtual propia del servicio (sin contraseña, sin privilegios de administrador).
    Invoke-Programa sc.exe @('config', $Nombre, 'obj=', "NT SERVICE\$Nombre")
}

Set-Servicio -Nombre $SvcWeb -Programa $Py `
    -Parametros (Join-Path $App 'deploy\windows\servir.py') -Carpeta $Src `
    -Descripcion 'Gestión RH (SDMAyRH): Django con waitress en 127.0.0.1' `
    -Entorno @('PYTHONUNBUFFERED=1', "GESTIONRH_PUERTO=$PuertoWeb") -Log (Join-Path $Logs 'web.log')

Set-Servicio -Nombre $SvcCaddy -Programa $caddy `
    -Parametros "run --config $caddyfile --adapter caddyfile" -Carpeta $CaddyDir `
    -Descripcion 'Gestión RH (SDMAyRH): HTTPS (Caddy) hacia GestionRH-web' `
    -Entorno @("XDG_DATA_HOME=$CaddyDir\datos", "XDG_CONFIG_HOME=$CaddyDir\config") -Log (Join-Path $Logs 'caddy-servicio.log')

Write-Paso "Permisos de $Raiz"
$web = "NT SERVICE\$SvcWeb"; $cad = "NT SERVICE\$SvcCaddy"
$adm = '*S-1-5-32-544'; $sys = '*S-1-5-18'
foreach ($d in "$CaddyDir\datos", "$CaddyDir\config", $Media) { New-Item -ItemType Directory -Force $d | Out-Null }
# Raíz: sin herencia de C:\ (allí «Usuarios autenticados» pueden modificar). Solo administradores,
# sistema, el operador y lectura para los servicios.
$raizAcl = @($Raiz, '/inheritance:r', '/grant:r', "${adm}:(OI)(CI)F", "${sys}:(OI)(CI)F",
    "${web}:(OI)(CI)RX", "${cad}:(OI)(CI)RX")
if ($Operador) {
    $sidOp = (New-Object Security.Principal.NTAccount $Operador).Translate([Security.Principal.SecurityIdentifier]).Value
    $raizAcl += "*${sidOp}:(OI)(CI)M"
}
Invoke-Programa icacls.exe ($raizAcl + '/Q')
# Escritura solo donde hace falta.
Invoke-Programa icacls.exe @($Media, '/grant', "${web}:(OI)(CI)M", '/Q')
Invoke-Programa icacls.exe @($Logs, '/grant', "${web}:(OI)(CI)M", "${cad}:(OI)(CI)M", '/Q')
Invoke-Programa icacls.exe @("$CaddyDir\datos", '/grant', "${cad}:(OI)(CI)M", '/Q')
Invoke-Programa icacls.exe @("$CaddyDir\config", '/grant', "${cad}:(OI)(CI)M", '/Q')
# Secretos: el .env solo para web; Caddy no entra a respaldos ni a la clave del certificado de otros.
$envAcl = @($EnvProd, '/inheritance:r', '/grant:r', "${adm}:F", "${sys}:F", "${web}:R")
if ($Operador) { $envAcl += "*${sidOp}:M" }
Invoke-Programa icacls.exe ($envAcl + '/Q')
$respAcl = @($Respaldos, '/inheritance:r', '/grant:r', "${adm}:(OI)(CI)F", "${sys}:(OI)(CI)F")
if ($Operador) { $respAcl += "*${sidOp}:(OI)(CI)M" }
Invoke-Programa icacls.exe ($respAcl + '/Q')
# El entorno de Python apunta al Python base: el servicio necesita leerlo.
$pyHome = ((Get-Content (Join-Path $Venv 'pyvenv.cfg') | Where-Object { $_ -match '^home\s*=' }) -split '=', 2)[1].Trim()
Invoke-Programa icacls.exe @($pyHome, '/grant', "${web}:(OI)(CI)RX", '/Q')

if ($Operador) {
    Write-Paso "Permiso a $Operador para detener e iniciar los servicios"
    foreach ($s in $SvcWeb, $SvcCaddy) {
        $sddl = Get-SalidaPrograma sc.exe @('sdshow', $s)
        $ace = "(A;;RPWPLCLOCRRC;;;$sidOp)"
        if ($sddl -notlike "*$sidOp*") {
            $nuevo = if ($sddl -match 'S:') { $sddl -replace 'S:', "${ace}S:" } else { $sddl + $ace }
            Invoke-Programa sc.exe @('sdset', $s, $nuevo)
        }
    }
}

Write-Paso 'Firewall de Windows'
Get-NetFirewallRule -Group 'Gestion RH' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName 'Gestion RH - HTTPS (443)' -Group 'Gestion RH' -Direction Inbound `
    -Protocol TCP -LocalPort 443 -RemoteAddress $Redes -Action Allow -Profile Any | Out-Null
Write-Host "    443/TCP permitido solo desde: $($Redes -join ', ')"
# Aviso si PostgreSQL quedó accesible desde la red (debe ser solo local).
$abiertas = @(Get-NetFirewallPortFilter -All | Where-Object { $_.LocalPort -in '5432', '5433' } | Get-NetFirewallRule) +
    @(Get-NetFirewallApplicationFilter -All | Where-Object { $_.Program -match 'PostgreSQL' } | Get-NetFirewallRule) |
    Where-Object { $_ -and $_.Direction -eq 'Inbound' -and $_.Enabled -eq 'True' -and $_.Action -eq 'Allow' }
foreach ($r in $abiertas) { Write-Warning "Regla que expone PostgreSQL a la red: '$($r.DisplayName)'. Deshabilítela salvo que se necesite." }

Write-Paso 'Energía: sin suspensión ni hibernación con corriente'
Invoke-Programa powercfg.exe @('/change', 'standby-timeout-ac', '0')
Invoke-Programa powercfg.exe @('/change', 'hibernate-timeout-ac', '0')

Write-Paso "Respaldo diario a las $HoraRespaldo"
$argsResp = "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $App 'deploy\windows\respaldar.ps1')`""
if ($CarpetaRed) { $argsResp += " -CarpetaRed `"$CarpetaRed`"" }
$accion = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argsResp
$disparo = New-ScheduledTaskTrigger -Daily -At $HoraRespaldo
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName 'GestionRH-respaldo' -Action $accion -Trigger $disparo -Settings $ajustes `
    -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
if ($CarpetaRed) { Write-Host "    La carpeta de red debe dar escritura a la cuenta de equipo $env:COMPUTERNAME$ (la tarea corre como SYSTEM)." }

Write-Paso 'Arrancando'
Start-Service $SvcWeb
Start-Service $SvcCaddy
$ok = $false
for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
    Start-Sleep -Seconds 2
    try { $ok = (Invoke-WebRequest "http://127.0.0.1:$PuertoWeb/salud/" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200 } catch {}
}
if (-not $ok) { throw "GestionRH-web no responde. Revise $Logs\web.log" }
for ($i = 0; $i -lt 15; $i++) {
    # La primera vez Caddy genera su certificado: puede tardar unos segundos.
    $https = & curl.exe -sk -o NUL -w '%{http_code}' "https://$($sitios[0])/salud/" --resolve "$($sitios[0]):443:127.0.0.1"
    if ($https -eq '200') { break }
    Start-Sleep -Seconds 2
}
if ($https -ne '200') { throw "Caddy no responde por HTTPS (código $https). Revise $Logs\caddy.log y $Logs\caddy-servicio.log" }

Write-Host ''
Write-Host 'Servidor listo.' -ForegroundColor Green
Write-Host "  Dirección: https://$($sitios[0])/"
if (-not $Certificado) {
    $raizCert = Join-Path $CaddyDir 'datos\caddy\pki\authorities\local\root.crt'
    Write-Host "  Certificado propio de Caddy: los navegadores mostrarán un aviso hasta que se instale"
    Write-Host "  $raizCert como 'Entidad de certificación raíz de confianza' en cada PC (o por GPO, Infraestructura)."
}
