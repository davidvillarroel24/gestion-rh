@echo off
rem ---------------------------------------------------------------------------
rem  Gestion RH - levanta Django (runserver 127.0.0.1:8001) y Caddy (HTTPS :8443)
rem  Doble clic. Para detener: Ctrl+C en esta ventana (tambien se cierra Caddy).
rem
rem  Antes de arrancar:
rem   - aplica migraciones pendientes (por si se restauro un respaldo o se
rem     actualizo el codigo);
rem   - copia los archivos estaticos (sin esto, con DJANGO_DEBUG=0 el navegador
rem     recibe el visor viejo, sin la capa de licencias);
rem   - muestra a que base se conecta y cuantas licencias tienen punto en el mapa.
rem ---------------------------------------------------------------------------
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"

if not exist "%PY%" (
    echo No se encuentra el entorno de Python: %PY%
    goto :fallo
)
if not exist "%~dp0caddy.exe" (
    echo No se encuentra caddy.exe en %~dp0
    goto :fallo
)

rem IP de esta PC en la red (la interfaz con puerta de enlace) para Caddy y Django.
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "(Get-NetIPConfiguration | Where-Object IPv4DefaultGateway | Select-Object -First 1).IPv4Address.IPAddress"`) do set "IP_SERVIDOR=%%i"
if "%IP_SERVIDOR%"=="" set "IP_SERVIDOR=127.0.0.1"

cd /d "%~dp0src"
echo.
echo [1/3] Migraciones...
"%PY%" manage.py migrate --noinput || goto :fallo
echo [2/3] Archivos estaticos...
"%PY%" manage.py collectstatic --noinput -v 0 || goto :fallo
echo [3/3] Datos:
"%PY%" manage.py shell --no-imports -c "from django.db import connection as c; from licencias.models import AOP, Tramite; from proyectos.models import Proyecto; print('   Base de datos:', c.settings_dict['NAME'], '| tramites:', Tramite.objects.filter(eliminado=False).count(), '| licencias con punto en el mapa:', AOP.objects.filter(eliminado=False, ubicacion__isnull=False).count(), '| proyectos:', Proyecto.objects.count())" || goto :fallo

rem Caddy en su propia ventana (si ya habia uno corriendo, se detiene antes).
cd /d "%~dp0"
caddy.exe stop >nul 2>&1
start "Caddy - Gestion RH (no cerrar)" /min caddy.exe run --config Caddyfile.dev --adapter caddyfile

echo.
echo  Abrir en el navegador:
echo     https://%IP_SERVIDOR%:8443    (desde otras PCs de la red)
echo     https://localhost:8443         (desde esta PC)
echo  La primera vez el navegador avisa del certificado: "Avanzado" y "Continuar".
echo  Si no se ve algo nuevo: Ctrl+F5.
echo  Para detener: Ctrl+C en esta ventana.
echo.

cd /d "%~dp0src"
"%PY%" manage.py runserver 127.0.0.1:8001 --noreload

cd /d "%~dp0"
caddy.exe stop >nul 2>&1
endlocal
exit /b 0

:fallo
echo.
echo No se pudo iniciar. Revise el mensaje de arriba.
pause
endlocal
exit /b 1
