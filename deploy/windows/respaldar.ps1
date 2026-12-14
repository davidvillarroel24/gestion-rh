<#
.SYNOPSIS
    Respaldo de la base de producción y de los documentos subidos (media).

.DESCRIPTION
    Deja en C:\GestionRH\respaldos:
      gestionrh_AAAAMMDD_HHMM.dump   (pg_dump, formato custom: se restaura con pg_restore)
      media_AAAAMMDD_HHMM.zip
    Borra los de más de -Dias días y, si se indica, copia los nuevos a una carpeta de red.
    Lo ejecuta la tarea programada «GestionRH-respaldo» (2-servicios.ps1) cada hora con
    -UnoPorDia: respalda la primera vez que encuentra la PC encendida en el día y las demás
    veces no hace nada (la PC no siempre está encendida a una hora fija). También lo ejecuta
    actualizar.ps1 antes de cada actualización, y se puede correr a mano.

    Restaurar (con el servicio GestionRH-web detenido), ver LEEME.md.
#>
param(
    [string]$CarpetaRed,
    [int]$Dias = 14,
    [string]$Etiqueta = '',
    # Salir sin hacer nada si ya hay un respaldo de la base de hoy.
    [switch]$UnoPorDia
)

. "$PSScriptRoot\comun.ps1"
New-Item -ItemType Directory -Force $Respaldos, $Logs | Out-Null
if ($UnoPorDia -and (Get-ChildItem $Respaldos -Filter "gestionrh_$(Get-Date -Format 'yyyyMMdd')_*.dump" -ErrorAction SilentlyContinue)) {
    exit 0
}
$registro = Join-Path $Logs 'respaldos.log'
function Write-Registro([string]$t) {
    $linea = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $t"
    Add-Content -Path $registro -Value $linea -Encoding UTF8
    Write-Host $linea
}

try {
    $envp = Read-ArchivoEnv $EnvProd
    if (-not $envp['POSTGRES_DB']) { throw "No se pudo leer $EnvProd" }
    $marca = Get-Date -Format 'yyyyMMdd_HHmm'
    if ($Etiqueta) { $marca += "_$Etiqueta" }

    $dump = Join-Path $Respaldos "gestionrh_$marca.dump"
    $env:PGPASSWORD = $envp['POSTGRES_PASSWORD']
    try {
        Invoke-Programa (Join-Path $PgBin 'pg_dump.exe') @('-h', $envp['DB_HOST'], '-p', $envp['DB_PORT'],
            '-U', $envp['POSTGRES_USER'], '-d', $envp['POSTGRES_DB'], '-Fc', '-f', $dump)
    } finally {
        Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    }
    $nuevos = @($dump)
    Write-Registro "Base: $dump ($([math]::Round((Get-Item $dump).Length / 1MB, 1)) MB)"

    if ((Test-Path $Media) -and (Get-ChildItem $Media -Recurse -File | Select-Object -First 1)) {
        $zip = Join-Path $Respaldos "media_$marca.zip"
        Compress-Archive -Path (Join-Path $Media '*') -DestinationPath $zip -Force
        $nuevos += $zip
        Write-Registro "Documentos: $zip"
    }

    $limite = (Get-Date).AddDays(-$Dias)
    Get-ChildItem $Respaldos -File | Where-Object { $_.Name -match '^(gestionrh|media)_' -and $_.LastWriteTime -lt $limite } |
        ForEach-Object { Remove-Item $_.FullName -Force; Write-Registro "Borrado (más de $Dias días): $($_.Name)" }

    if ($CarpetaRed) {
        foreach ($f in $nuevos) { Copy-Item $f $CarpetaRed -Force }
        Write-Registro "Copiado a $CarpetaRed"
    }
} catch {
    Write-Registro "ERROR: $_"
    exit 1
}
