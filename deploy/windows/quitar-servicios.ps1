<#
.SYNOPSIS
    Deshace 2-servicios.ps1: quita los servicios, la regla del firewall y la tarea de respaldo.

.DESCRIPTION
    NO borra C:\GestionRH (código, respaldos, documentos) ni la base de datos de producción.
    Sirve para volver atrás o antes de mudar el sistema a la máquina virtual definitiva.
#>
. "$PSScriptRoot\comun.ps1"
Assert-Admin

if ((Read-Host 'Se quitarán los servicios de Gestión RH de esta PC. Escriba QUITAR para continuar') -cne 'QUITAR') {
    Write-Host 'Cancelado.'; return
}
$nssm = Join-Path $Herr 'nssm.exe'
foreach ($s in $SvcCaddy, $SvcWeb) {
    if (Get-Service $s -ErrorAction SilentlyContinue) {
        Stop-Service $s -Force -ErrorAction SilentlyContinue
        if (Test-Path $nssm) { Invoke-Programa $nssm @('remove', $s, 'confirm') } else { Invoke-Programa sc.exe @('delete', $s) }
        Write-Host "    Servicio quitado: $s"
    }
}
Get-NetFirewallRule -Group 'Gestion RH' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Write-Host '    Regla de firewall quitada.'
if (Get-ScheduledTask -TaskName 'GestionRH-respaldo' -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName 'GestionRH-respaldo' -Confirm:$false
    Write-Host '    Tarea de respaldo quitada.'
}
Write-Host ''
Write-Host "Listo. Quedan intactos $Raiz y la base de datos." -ForegroundColor Green
