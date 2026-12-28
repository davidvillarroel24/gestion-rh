# Servidor en Windows (sin Docker): waitress + Caddy + PostgreSQL

Convierte una PC con Windows en el servidor del sistema dentro de la red de la Gobernación.
Todo arranca al encender la PC, sin que nadie inicie sesión.

```
navegador ──HTTPS 443──> GestionRH-caddy ──> GestionRH-web (waitress, 127.0.0.1:8000) ──> PostgreSQL 17
             (solo desde las redes autorizadas)
```

| Pieza | Qué es |
|---|---|
| `C:\GestionRH\app` | Copia (git clone) del repositorio, solo para producción. Lo que se edite en la carpeta de desarrollo no llega aquí hasta correr `actualizar.ps1`, y solo lo que tenga commit. |
| `C:\GestionRH\app\deploy\.env` | Configuración de producción: DEBUG apagado, secretos propios, base `gestionrh_prod`. No se sube a git. |
| `C:\GestionRH\venv` | Python de producción (+ waitress). |
| `GestionRH-web` | Servicio: Django con waitress, solo escucha en 127.0.0.1. |
| `GestionRH-caddy` | Servicio: HTTPS en el 443 hacia el anterior. |
| `C:\GestionRH\logs` | `web.log`, `caddy.log` (incluye cada visita), `respaldos.log`. |
| `C:\GestionRH\respaldos` | Respaldo diario (base + documentos), 14 días. La tarea revisa cada hora y respalda la primera vez del día que encuentra la PC encendida. |

Cada servicio corre con su propia cuenta virtual (`NT SERVICE\...`), sin privilegios de
administrador. Los usuarios comunes de la PC no pueden leer ni cambiar `C:\GestionRH`.

## Antes de empezar

- **Hacer commit** de esta carpeta (`deploy/windows`): la copia de producción se hace con `git clone`.
- **Pedir a Infraestructura** (ver el informe, anexo A): IP fija, nombre interno y las redes
  autorizadas (piso 4, planta baja, Wi-Fi institucional). Si tienen CA interna, un certificado
  para ese nombre.
- **Cuenta de administrador** de la PC: los pasos 1 y 2 la necesitan (después, el operador
  actualiza sin ella).
- La contraseña del usuario `postgres` de PostgreSQL 17.
- Instalados: Git, Python 3.13, y PostgreSQL 17 con **PostGIS**. QGIS no es obligatorio.
- Internet durante la instalación (paquetes de Python, Caddy y NSSM).

El instalador detecta el puerto de PostgreSQL, las DLL de GDAL/GEOS (QGIS o PostGIS) y Python.
Pregunta la sede (`PLANTA-BAJA`, `PISO-4` o `PISO-3`; o con `-Sede`) y crea la identidad de
Licencias de esa PC: UUID, sede y clave privada en `C:\GestionRH\config`.

## Instalación

En PowerShell **como administrador**, desde esta carpeta.

**Solo la red local de la PC** (lo más simple): se entra con el nombre de la PC o su IP, solo
desde la misma red, y quien tiene la sesión abierta queda como operador.

```powershell
Set-ExecutionPolicy -Scope Process Bypass
git clone https://github.com/davidvillarroel24/gestion-rh.git
cd gestion-rh\deploy\windows
.\instalar.ps1 -CopiarDatos     # sin -CopiarDatos: base vacía (luego createsuperuser)
```

Para abrirlo después a otras redes basta volver a correr `.\2-servicios.ps1 -Redes ...`
(si cambia el nombre o la IP, corregir `DJANGO_ALLOWED_HOSTS` y `DJANGO_CSRF_TRUSTED_ORIGINS`
en el `.env` de producción antes).

**Paso a paso**, con nombre, IP y redes propios:

```powershell
# 1. Copia de producción, Python, base de datos, migraciones
.\1-preparar.ps1 -Nombre gestionrh.cochabamba.gob.bo -IP 10.10.4.25

# (opcional) Pasar los datos ya cargados en desarrollo. BORRA la base de producción.
.\copiar-datos-desarrollo.ps1
#   ...o empezar vacío con un administrador:
#   cd C:\GestionRH\app\src ; C:\GestionRH\venv\Scripts\python.exe manage.py createsuperuser

# 2. Servicios, HTTPS, permisos, firewall, respaldo diario
.\2-servicios.ps1 -Redes 10.10.4.0/24,10.10.0.0/24,10.20.0.0/22 -Operador PC04
```

Los nombres, la IP y las redes de los ejemplos son inventados: usar los de Infraestructura.
`-Operador` es el usuario de Windows que podrá actualizar y reiniciar sin ser administrador.

Con certificado de la CA interna: añadir `-Certificado C:\ruta\cert.crt -Clave C:\ruta\cert.key` (PEM).
Sin él, Caddy usa uno propio y los navegadores muestran un aviso hasta que se instale
`C:\GestionRH\caddy\datos\caddy\pki\authorities\local\root.crt` como «Entidad de certificación
raíz de confianza» (en cada PC o por GPO). Cuando el certificado sea de confianza, subir
`DJANGO_HSTS_SEGUNDOS` a `31536000` en el `.env` de producción y reiniciar `GestionRH-web`.

## Uso diario

| Tarea | Cómo |
|---|---|
| Llevar cambios al servidor | commit en desarrollo, luego `.\actualizar.ps1` (respalda, trae el código, migra, reinicia). |
| Reiniciar | `Restart-Service GestionRH-web` |
| Ver si está bien | `Get-Service GestionRH-*` y abrir `https://<nombre>/salud/` |
| Ver errores | `C:\GestionRH\logs\web.log` |
| Respaldo a mano | `.\respaldar.ps1` (o `-CarpetaRed \\servidor\carpeta`) |
| Quitar todo | `.\quitar-servicios.ps1` (no borra datos ni `C:\GestionRH`) |

Después de cambiar el `.env` de producción hay que reiniciar `GestionRH-web`: si no, sigue
con la configuración anterior (lo mismo pasa con el código si no se usa `actualizar.ps1`).

## Restaurar un respaldo

Con el servicio detenido (`Stop-Service GestionRH-web`), como administrador:

```powershell
$env:PGPASSWORD = '<POSTGRES_PASSWORD del .env de producción>'
& 'C:\Program Files\PostgreSQL\17\bin\pg_restore.exe' -h 127.0.0.1 -p <DB_PORT del .env> -U gestionrh_prod `
    -d gestionrh_prod --clean --if-exists --no-owner C:\GestionRH\respaldos\gestionrh_AAAAMMDD_HHMM.dump
Expand-Archive C:\GestionRH\respaldos\media_AAAAMMDD_HHMM.zip C:\GestionRH\app\src\media -Force
Start-Service GestionRH-web
```

Los avisos sobre la extensión `postgis` o `spatial_ref_sys` (son del superusuario) se pueden ignorar.

## Varias sedes

Las bases deben salir de **una misma copia** (cada trámite tiene un identificador que se
conserva al copiar):

1. En la PC que tiene los datos: `.\instalar.ps1 -CopiarDatos` y luego `.\respaldar.ps1`.
2. En las otras: `.\instalar.ps1` (sin datos) y «Restaurar un respaldo» con esos archivos.

El `.env` y la clave de cada PC son propios: no se copian. Los respaldos **no incluyen la clave**;
si una PC se reinstala tendrá una nueva y habrá que volver a registrar ese destino en los celulares.

## A tener en cuenta

- **GDAL/GEOS**: GeoDjango usa las DLL de QGIS o de PostGIS (`GDAL_LIBRARY_PATH` en el `.env`). Si
  se actualiza o desinstala ese programa, corregir esas rutas o el sistema no arranca.
- **La PC no debe apagarse** en horario de trabajo; el script quita la suspensión. Conviene una
  UPS y programar Windows Update fuera de horario.
- **Respaldo fuera de la PC**: con `-CarpetaRed` en `2-servicios.ps1`. La tarea corre como SYSTEM,
  así que la carpeta debe dar escritura a la cuenta de equipo (`<NOMBRE-PC>$`).
- **PostgreSQL 17 escucha en todas las interfaces** (`listen_addresses='*'`); el firewall de
  Windows lo bloquea desde la red. `2-servicios.ps1` avisa si encuentra una regla que lo abra.
- Probar con otra carpeta (sin tocar `C:\GestionRH`): `$env:GESTIONRH_RAIZ = 'D:\prueba'`.
