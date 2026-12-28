<#
.SYNOPSIS
    Instalación completa en un paso: 1-preparar + (opcional) copiar datos + 2-servicios.

.DESCRIPTION
    Con los valores por defecto: se entra con el nombre de esta PC o su IP, solo desde la red
    local de la PC, y quien tiene la sesión abierta queda como operador (puede actualizar y
    reiniciar sin ser administrador). Para algo distinto, use los parámetros o los scripts por separado.

.EXAMPLE
    .\instalar.ps1 -CopiarDatos      # pasa también los datos cargados en desarrollo
    .\instalar.ps1                   # base vacía (luego: createsuperuser)
    .\instalar.ps1 -Sede PISO-4      # sin preguntar la sede
#>
param(
    [switch]$CopiarDatos,
    [string]$Sede,
    [string[]]$Nombre = @($env:COMPUTERNAME),
    [string]$IP,
    [string[]]$Redes = @('LocalSubnet')
)

. "$PSScriptRoot\comun.ps1"
Assert-Admin

$p = @{ Nombre = $Nombre }
if ($IP) { $p.IP = $IP }
if ($Sede) { $p.Sede = $Sede }
& "$PSScriptRoot\1-preparar.ps1" @p
if ($CopiarDatos) { & "$PSScriptRoot\copiar-datos-desarrollo.ps1" }
& "$PSScriptRoot\2-servicios.ps1" -Redes $Redes
