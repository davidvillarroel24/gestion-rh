# Inventario de componentes y licencias (SBOM simplificado)

Actualizado el 6 de diciembre de 2026. Las licencias salen de los proyectos de origen y deben **verificarse con herramientas** antes de entregar a un cliente:

```
pip install pip-licenses && pip-licenses --format=markdown --with-urls     # Python
```

Las versiones exactas de Python están en `requirements.txt`; las de JavaScript en `src/static/vendor/LEEME.md`.

## Python (aplicación)

| Componente | Versión | Licencia | Nota |
|---|---|---|---|
| Django (con GeoDjango) | 5.2.8 | BSD-3-Clause | |
| psycopg (binary) | 3.2.10 | LGPL-3.0 | Se usa como biblioteca, sin modificarla |
| gunicorn | 23.0.0 | MIT | |
| whitenoise | 6.9.0 | MIT | |
| django-simple-history | 3.10.1 | BSD-3-Clause | |
| openpyxl | 3.1.5 | MIT | Trae `et_xmlfile` (MIT) |

## JavaScript (copias locales en `src/static/vendor/`)

| Componente | Versión | Licencia |
|---|---|---|
| Leaflet | 1.9.4 | BSD-2-Clause |
| Leaflet-Geoman (versión libre) | 2.17.0 | MIT (la versión Pro es comercial: no usarla sin licencia) |
| proj4js | 2.11.0 | MIT |
| Turf.js | 7.1.0 | MIT |
| Bootstrap Icons | 1.11.3 | MIT |
| Chart.js | 4.4.4 | MIT |

## Imagen y base de datos

| Componente | Licencia | Nota |
|---|---|---|
| Python 3.12 | PSF | |
| PostgreSQL 17 | PostgreSQL License | |
| **PostGIS 3.5** | **GPL-2.0-o-posterior** | Prestar el servicio **no** obliga a liberar la aplicación. Si se **entrega** a un cliente una imagen o un servidor con PostGIS, esa copia debe cumplir la GPL (ofrecer el código fuente de PostGIS, que ya es público) |
| GDAL / PROJ | MIT/X | |
| GEOS | LGPL-2.1 | |
| Caddy (proxy compartido) | Apache-2.0 | No forma parte de este repositorio |

## Datos de terceros

| Dato | Licencia | Obligación |
|---|---|---|
| Mapa base de OpenStreetMap | ODbL 1.0 | Atribución visible «© OpenStreetMap contributors» (el visor, la ficha y la imagen exportada la incluyen) y respetar la política de uso de los mosaicos (sin descargas masivas) |
| Límites municipales (`territorio/datos/municipios.geojson`) | Fuente a confirmar | **Referenciales, no oficiales** (Ley 339). Documentar la fuente y quién los corrigió |

## Cómo actualizar este inventario

1. Cambiar una dependencia en `requirements.txt` o en `static/vendor/`.
2. Correr `pip-licenses` y revisar que la licencia siga siendo compatible.
3. Actualizar esta tabla y `src/static/vendor/LEEME.md`.
