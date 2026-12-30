# SDMAyRH — Sistema de Gestión y Seguimiento (Django + PostGIS)

> Documento de diseño, plan de trabajo y **fuente única de verdad** del nuevo sistema de la Secretaría Departamental de Medio Ambiente y Recursos Hídricos (Gobernación de Cochabamba). Actualizar acá; no crear documentos de estado paralelos.
>
> Desde 2026-12-09 está en el repositorio (`gestion-rh/docs/diseno.md`); antes era `D:\Gestion SDMAyRH\README.md`. Las rutas que menciona (`gestion-rh/…`, `Migracion/…`, `informes/…`, `planos/…`) son relativas a la carpeta de trabajo `D:\Gestion SDMAyRH`.
>
> Estado (2026-12-09): **Fases 0–3, 5–8 y 10 terminadas**, Fase 11 (licencias) en curso (11.1–11.4 hechas), en `gestion-rh/` (189 pruebas pasando). **En producción dentro de la red de la Gobernación** desde el 2026-12-07: esta PC (`JESUS-UGA`, 172.16.34.58) es el servidor, con servicios de Windows (waitress + Caddy + PostgreSQL 17), sin Docker, solo para la red local y con respaldo diario (D34–D36, §12.0). El **VPS deja de usarse para datos reales** (revisión legal, D34). **Siguen**: Fase 11 (11.5 revisor, 11.6 alertas, 11.7 vínculo con proyectos), Fase 9 (endurecimiento, abrir a más redes, capacitación) y la línea de salida cartográfica. Ver §13 «Siguientes fases». Modelos y migraciones serán provisionales hasta que el modelo se declare estable.
>
> Última actualización: 2026-12-09 (D34–D36: servidor dentro de la Gobernación, respaldo diario, verificación en dos pasos opcional). Ampliación 2026-12-29: D39–D47 (Licencias en un solo servidor web sin PWA, roles, cuentas, seguimiento de carpetas, mapa, plazos y licencias aprobadas; reemplazan a D37–D38).

---

## Índice

1. [Contexto y objetivo](#1-contexto-y-objetivo)
2. [Decisiones tomadas](#2-decisiones-tomadas)
3. [Estado actual de los sistemas existentes](#3-estado-actual-de-los-sistemas-existentes)
4. [Límites territoriales (carpeta `planos/`)](#4-límites-territoriales-carpeta-planos)
5. [Arquitectura](#5-arquitectura)
6. [Modelo de datos (3FN)](#6-modelo-de-datos-3fn)
7. [Visor tipo ArcGIS](#7-visor-tipo-arcgis)
8. [Importador KML / KMZ / GeoJSON / Excel](#8-importador-kml--kmz--geojson--excel)
9. [Funcionalidades y reportes](#9-funcionalidades-y-reportes)
10. [Usuarios, roles y alcance](#10-usuarios-roles-y-alcance)
11. [Módulo Licencias ambientales](#11-módulo-licencias-ambientales)
12. [Despliegue](#12-despliegue)
13. [Plan de trabajo por fases](#13-plan-de-trabajo-por-fases)
14. [Referencias](#14-referencias)
15. [Pendientes](#15-pendientes)

---

## 1. Contexto y objetivo

Hoy existen dos aplicaciones en Google Apps Script con Google Sheets como base de datos:

| Carpeta | Sistema | Uso |
|---|---|---|
| `Version appscript/` | **Motor SIG** | Seguimiento de proyectos por unidad (Riego, Residuos Sólidos, Forestación…) con mapa Leaflet |
| `Gestion licencias/` | **Gestión de licencias** | Recepción y seguimiento de trámites ambientales (IRAP) |
| `Ficha tecnica/` | Plantilla `1FICHA TECNICA.xlsx` | Formato de ficha técnica (se implementa al final, Fase 10) |
| `planos/` | Shapefiles de límites | Fuente de municipios / provincias / regiones / departamento |

Objetivo: reemplazar ambos por **una sola plataforma** en **Django + GeoDjango + PostgreSQL/PostGIS**, alojada **dentro de la red de la Gobernación** (D34; el plan inicial era Docker en un VPS de Contabo), con mapas base **gratuitos** (OpenStreetMap y similares), una **interfaz tipo ArcGIS** (cinta de herramientas, tabla de contenidos, tabla de atributos) y un modelo de datos en 3FN que permita escalar a nuevas unidades sin agregar columnas.

---

## 2. Decisiones tomadas

| # | Decisión | Fecha |
|---|---|---|
| D1 | Stack: Django + GeoDjango + PostgreSQL/PostGIS + Docker | 2026-10-14 |
| D2 | **No se migran datos** del Motor SIG: la base arranca desde cero | 2026-10-14 |
| D3 | El área del departamento (~**63.294 km²**, límites de `planos/Municipios`) **es la oficial** (trámite de límites en curso; las páginas del Estado aún muestran ~55.631 km²) | 2026-10-14 |
| D4 | Carga de geometrías con **importador desde la interfaz** (KML/KMZ/GeoJSON/SHP), sin código ni comandos | 2026-10-14 |
| D5 | Modelo en **3FN**; modelos y migraciones provisionales hasta estabilizar (se pueden regenerar desde cero) | 2026-10-14 |
| D6 | Un proyecto **puede abarcar varios municipios** (N:M) | 2026-10-14 |
| D7 | Beneficiarios con unidad variable (familias, hombres, mujeres, personas…) e indicadores productivos → **indicadores/mediciones** | 2026-10-14 |
| D8 | Un proyecto tiene **varias geometrías con rol** (toma, área de riego, bombeo, atajado, cámara, canal…) | 2026-10-14 |
| D9 | **Encargados municipales**: ingresan datos requeridos (producción, mediciones…) solo de su(s) municipio(s) | 2026-10-14 |
| D10 | **El dinero nunca se repite**: financiamiento por proyecto, desglosado por entidad (externo, Gobernación, municipio como contraparte) | 2026-10-14 |
| D11 | **Sin fotos** de avance | 2026-10-14 |
| D12 | La licencia ambiental de los proyectos se tramita en la Secretaría → Licencias se vincula a Proyectos (FK) | 2026-10-14 |
| D13 | **Todos los documentos son opcionales**: lo central son los registros; si hay documentación, se sube. No existe "documentación requerida/faltante" | 2026-10-19 |
| D14 | **Licencias comienza de cero**: no se importan los 1016 trámites existentes | 2026-10-19 |
| D15 | Se registran **desembolsos** (fecha, monto, entidad) | 2026-10-19 |
| D16 | Ficha técnica (`Ficha tecnica/1FICHA TECNICA.xlsx`) se aborda **después de completar la migración** a Django | 2026-10-19 |
| D17 | Visualización **tipo ArcGIS** con cinta de herramientas | 2026-10-19 |
| D18 | Catálogos (indicadores, entidades financiadoras, tipos…) **no se precargan**: crecen con el uso, con alta en línea desde los formularios | 2026-10-19 |
| D19 | Despliegue en **VPS Contabo** con Docker; mapas base **gratuitos** (OpenStreetMap — libre hasta cierto tráfico — y similares) | 2026-10-19 |
| D20 | Los documentos **no aparecen en la ficha técnica**: solo se consultan y descargan desde la página del proyecto | 2026-10-19 |
| D21 | **Exportar a Excel** cualquier tabla con los **joins resueltos** (nombres legibles, no IDs de FK) | 2026-10-19 |
| D22 | **Importador Excel/CSV para todas las tablas**, con **plantilla descargable** por tabla (encabezados a rellenar) | 2026-10-19 |
| D23 | El mapa permite **dibujar a mano** (puntos, líneas, polígonos, varios por proyecto) además de importar KML — paridad con la versión Apps Script | 2026-10-19 |
| D24 | ~~**Respaldo automático diario: futuro avance**, no se programa todavía~~ — reemplazada por D35 | 2026-10-19 |
| D25 | VPS: **Contabo Cloud VPS 4** — 4 vCPU, 8 GB RAM, 100 GB disco. Dominio: **`gestion-rh.duckdns.org`** | 2026-10-19 |
| D26 | Pruebas **en local**; un solo dominio. El VPS es **compartido** con otros proyectos (proxy Caddy común, ver `Docker example/`): el stack no abre puertos y usa límites de recursos. Proyecto en la carpeta `gestion-rh/`; el usuario maneja git/GitHub y el build en el VPS | 2026-10-19 |
| D27 | **Reemplaza a D2**: los datos existentes (Excel del Motor SIG y otros) **sí se cargan**, pero usando las **plantillas del importador** (Fase 7), no con scripts aparte. Así pasan por las mismas validaciones, quedan auditados y se pueden revertir | 2026-10-28 |
| D28 | La **ficha técnica** se genera sobre un **grupo** de proyectos (filtros o selección; un proyecto es un grupo de uno), en conjunto o una por proyecto. Título y objetivo se escriben al generarla y no se guardan. PDF desde el navegador; Excel con el formato de la plantilla | 2026-11-04 |
| D29 | Las opciones de administración (pestaña Administración del visor, página Usuarios) las ve **solo el rol Administrador** (o un superusuario), no cualquier «staff»: los técnicos son staff para editar sus proyectos en la administración de Django. «Staff» se fija solo según el rol al crear el usuario (todos menos Consulta). Cada usuario entra a su página principal según el rol | 2026-11-04 |
| D30 | **Reemplaza el dominio de D25**: `gestion-rh.modaldevj.com` (dominio propio `modaldevj.com`, DNS en Cloudflare, registro en «DNS only»). DuckDNS queda descartado porque el firewall de la Gobernación bloquea la categoría «DNS dinámico». En el VPS solo cambia `DOMINIO` en `deploy/.env` | 2026-11-17 |
| D31 | **Licencias sin mapa**: el área de Fiscalización trabaja solo con tablas en rutas propias (`/licencias/…`) y entra directo ahí; IRAP y Consultas de categoría se unifican en un único modelo `Tramite` armado por significado (las columnas de la planilla actual no dicen lo que contienen) — **corregida por D43** (mapa de licencias) | 2026-11-17 |
| D32 | Licencias: dos roles propios (Administrador de licencias, distinto del de proyectos, y Funcionario); técnicos y legales como texto; ID interno + número de folder editable; no se generan licencias (registro de trámites en circulación); categorías como lista libre con sus días, que llena el área, y alertas de vencido por categoría; revisor de datos que compara lo escrito con la configuración; toda la configuración editable por el Administrador de licencias en pantallas propias; funcionario con las columnas de la app actual; un proyecto puede tener muchos trámites; carga por Excel y por grilla de pegado | 2026-11-17 |
| D33 | **Edición del proyecto dentro del sistema**: «Editar proyecto» y «Nuevo proyecto» ocultan el mapa y muestran la página del proyecto con pestañas (todo lo que tenía /admin, más historial); /admin queda para catálogos y casos especiales. Esas páginas se permiten dentro del visor con `X-Frame-Options: SAMEORIGIN` | 2026-11-18 |
| D34 | **Reemplaza a D19/D25 en cuanto a dónde se aloja**: tras la revisión legal (`informes/Informe_legal_alojamiento_y_app_sin_conexion.docx`: los datos no públicos deben estar en infraestructura del Estado), el sistema con datos reales se aloja **dentro de la red de la Gobernación**. Ahora: esta PC como servidor, con **servicios de Windows sin Docker** (waitress + Caddy + PostgreSQL 17 local; `gestion-rh/deploy/windows/`), abierto **solo a la red local** (172.16.34.0/24). Meta: una máquina virtual de la Unidad de Sistemas. El VPS no guarda datos reales. Docker queda para el VPS y la futura VM (el `Dockerfile` y el compose se mantienen) | 2026-12-07 |
| D35 | **Reemplaza a D24**: respaldo automático diario en el servidor de Windows (`pg_dump` + `media`, 14 días, tarea programada a las 12:30) y antes de cada actualización | 2026-12-07 |
| D36 | La **verificación en dos pasos es opcional**: cada usuario la activa en «Mi cuenta»; no se exige a nadie (`DJANGO_EXIGIR_2FA=0`; con 1 sería obligatoria para quienes administran) | 2026-12-09 |
| D37 | **Amplía D34 — tres PCs, una por sede**: Planta baja (`PLANTA-BAJA`), Piso 4 (`PISO-4`) y, después del piloto, Piso 3 (`PISO-3`). Cada PC tiene su propia instalación con la misma versión del sistema (`deploy/windows/instalar.ps1`), su base PostgreSQL/PostGIS, su UUID de instalación (`LICENCIAS_INSTANCIA_ID`) y su clave privada de intercambio, que no se copia entre PCs ni entra en los respaldos. Las bases **no se conectan entre sí**: los trámites de Licencias pasan de una sede a otra como eventos (`CREADO`/`EDITADO`, con UUID global y valores antes/después) dentro de paquetes cifrados `.sdlic`, que se pueden entregar en cualquier orden y se deduplican y aplican sin pisar conflictos. Las tres bases deben **salir de una misma copia** inicial, para que los UUID de los trámites coincidan. Todos los datos siguen en equipos de la Gobernación (D34). Plan y detalle: `docs/plan_mvp_pwa_licencias.md` (borrado en la Fase 1 de D39; queda en el historial de git) — reemplazada por D39 | 2026-12-28 |
| D38 | **Los archivos `.sdlic` se llevan entre sedes en una memoria USB de la institución**, no por WhatsApp ni otros servicios externos, para que los datos no públicos no salgan de la infraestructura del Estado (D34). El cifrado (AES-256-GCM + RSA-OAEP, solo la sede destinataria lo abre y se detecta cualquier alteración) protege el archivo si la memoria se pierde. Después de importar, el archivo se borra de la memoria — reemplazada por D39 | 2026-12-28 |
| D39 | **Reemplaza a D37 y D38 — un solo servidor web para Licencias, sin PWA**: Piso 4 y Planta baja ya están conectados por la red, así que no se llevan datos entre sedes ni en dispositivos. Una PC **nueva** sirve Licencias a ambos pisos con **waitress + Caddy** (HTTPS). **JESUS-UGA queda en Piso 3 como instalación independiente**, sin intercambio. Se quitan la PWA, los paquetes `.sdlic`, las identidades por sede y las claves. Plan: [`docs/plan_licencias_servidor_unico.md`](plan_licencias_servidor_unico.md) | 2026-12-29 |
| D40 | **Roles de Licencias**: Administrador (ve y edita todo), **Director** (ve todo y saca informes, no edita) y Funcionario (recibe solicitudes y archivadores: **crea trámites** y edita las columnas que permite el administrador; ve todos los trámites con esas columnas y marca si el documento ya fue entregado al cliente o sigue en curso) | 2026-12-29 |
| D41 | **Cuentas**: dos administradores (el del desarrollador, para mantenimiento, restablecer contraseñas y desactivar cuentas, y el del responsable del área). Las cuentas no se borran, se desactivan, para conservar el registro de quién usó el sistema. **Todo borrado pide un motivo** | 2026-12-29 |
| D42 | **Seguimiento de carpetas**: se genera la «Hoja de registro de biblioteca» (`informes/Scan SEGUIMIENTO.pdf`) **con los datos que ya existen**, más el registro de préstamo y devolución de cada carpeta (fecha, técnico/legal, motivo, CI/CE del informe). Los campos de la cabecera que no existen (inicio de actividades, C.R.L., copia legalizada, actualización) se agregan más adelante | 2026-12-29 |
| D43 | **Corrige D31 — mapa de licencias**: los tres roles de Licencias ven un mapa con un punto por AOP y su licencia. La ubicación (punto) y el sector se guardan en la AOP | 2026-12-29 |
| D44 | **Sección «Plazos y alertas»**: el administrador de licencias fija los días de cada tipo de licencia y de documento (hábiles o calendario, desde cuándo, aviso previo) con su **base legal**, y los días de préstamo de carpetas. El Director la consulta | 2026-12-29 |
| D45 | **Licencias aprobadas**: se importa `informes/LICENCIAS APROBADAS GESTION 2026 - UCyFA.xlsx` (181 licencias, con coordenadas UTM zonas 19S/20S) desde la interfaz, con revisión previa y reversión, sobre la copia de los datos de JESUS-UGA. Sirve también para las planillas de años siguientes | 2026-12-29 |
| D46 | **Licencias en el visor, no en un mapa propio** (corrige D43): las AOP con licencia son una capa del visor dentro de la unidad dueña de los trámites, **Fiscalización** (`LICENCIAS_UNIDAD`). La ven los roles de licencias y quien ve esa unidad (Consulta, Administrador, técnicos de Fiscalización; el encargado municipal, solo sus municipios), para que un Director general vea todas las unidades en un solo mapa. Quien la ve sin rol de licencias no ve datos personales (representante) ni la ficha de la AOP. Se aplican los filtros del visor (unidad, región, provincia, municipio, gestión, texto) | 2026-12-29 |
| D47 | **Coordenadas en tres formatos**: donde se escribe una ubicación (ficha de la AOP, visor: «Ir a coordenada», punto por coordenadas y editor de geometrías; importación de geometrías de proyectos) se acepta UTM 19S/20S (o zona automática), grados decimales y grados-minutos-segundos. Se guarda siempre WGS84 decimal; las fichas, la identificación del visor y los Excel de licencias muestran los tres formatos (`core/coordenadas.py`). En la ficha, grados sin signo ni hemisferio se entienden Sur/Oeste; en la importación, el decimal se toma tal como viene | 2026-12-29 |

---

## 3. Estado actual de los sistemas existentes

### 3.1 Motor SIG (`Version appscript/`)

Detalle completo en `Version appscript/README.md`.

| Funcionalidad | Estado | ¿Se porta? |
|---|---|---|
| Esquema dinámico (`CONFIGURACION_COLUMNAS`), tabla, filtros en cascada, tarjetas | ✅ | Sí, sobre el modelo normalizado (sin esquema dinámico por hoja) |
| Mapa con popups geometría ↔ registro, capas por unidad, ribbon | ✅ / 🔶 | Sí, ampliado a visor tipo ArcGIS |
| CRUD de registros y geometrías, borrado lógico | ✅ | Sí |
| Gráficas | 🔶 | Sí, con agrupaciones |
| Reportes / PDF | ⬜ | Sí (Fase 10) |
| Seguridad | ⬜ | Sí (Fase 3) |

Problemas estructurales que el nuevo modelo resuelve:

| Problema | Ejemplo | Regla violada |
|---|---|---|
| Región/provincia guardadas en el proyecto | `REGIONES_ID`, `PROVINCIAS_ID`, `DEPARTAMENTOS` | 3FN (transitiva vía municipio) |
| FKs que son texto, con convención distinta por hoja | `MINICIPIOS_ID` (texto), `MUNICIPIOS` (texto), `MUNICIPIO` (ID) | Integridad referencial |
| Montos por fuente como columnas | `COSTO_TOTAL`, `CONTRAPARTE_GADC`, `COTRAPARTE_GAM` | 1FN |
| Materiales como columnas | `CEMENTO`, `FIERRO`, `GEOMEMBRANA_M2` | 1FN |
| Avance como valor único sobrescrito | `EJECUCION_FISICA (%)`, `EJECUCION_FINANCIERA(%)` | Sin historial; el financiero es derivable |
| Catálogos como texto libre | `ESTADO_DEL_PROYECTO`, `TIPO_DE_PROYECTO`, `PROGRAMA` | Inconsistencia |
| Campos derivables | `PLAZO`, `TOTAL_TONELADAS` | Redundancia |

### 3.2 Gestión de licencias (`Gestion licencias/`)

App con login/sesiones, roles Admin/Funcionario, columnas visibles por rol, importador Excel con normalización de encabezados, papelera. Se **porta la funcionalidad**, no los datos (D14).

Lecciones de su hoja `IRAP` (1016 filas) que el diseño evita: municipio en texto libre (63 variantes para 47 municipios), tipo de documento con 98 variantes, estado mezclado con tipo de documento, campos que combinan bandera + número + fecha (`"SI-REC.24/02/2026-0202"`), técnicos como apellidos en texto, fechas en formatos mezclados, columnas corridas, IDs faltantes, contraseñas con hash sin sal. → Todo dato categórico será **catálogo con FK**, toda fecha **campo fecha**, toda persona **usuario o Persona**.

---

## 4. Límites territoriales (carpeta `planos/`)

### 4.1 Diagnóstico

| Carpeta | Contenido real | ¿Sirve? |
|---|---|---|
| `Municipios/` | 48 **polígonos** válidos (47 municipios + TIOC Raqaypampa) con `NOM_MUN`, `NOM_PROV`, `regiones`, `CODIGO` (INE) | ✅ **Única fuente** |
| `PROVINCIAS/` | 16 de 17 son **POLYLINE** fragmentadas; falta Arani, sobra "Totora" | ❌ |
| `departamental/` | 42 **POLYLINE** | ❌ |

**Provincias, regiones y departamento se derivan por unión (dissolve) de municipios.**

### 4.2 Correcciones antes de cargar

| # | Problema | Corrección |
|---|---|---|
| 1 | CRS Lambert Conformal Conic propio (CM −66, SP −15/−19, origen −19, FE 200000), sin EPSG | Reproyectar a **EPSG:4326** |
| 2 | ~~El DBF es Windows-1252~~ — **corregido 2026-10-21**: el DBF es UTF-8, como dice el `.cpg` (el análisis inicial se confundió por la consola). Leerlo como 1252 rompía "Santivañez" y "Bolívar" | Leer en UTF-8 |
| 3 | Totora con `NOM_PROV = "Totora"` | → **Carrasco** |
| 4 | Raqaypampa con `NOM_MUN = "Mizque"` y código de Mizque | Nombre propio, código propio, `es_tioc = true` |
| 5 | Villa Tunari con código `301003` | → `031003` |
| 6 | "Shinaotha", "Sipesipe", "Cuchumuela (V. G.Villarroel)" | Shinahota, Sipe Sipe, nombre oficial |
| 7 | 885 huecos entre municipios (24 km² total, máx. ≈3 km²); solape Aiquile/Raqaypampa 0,05 km² | Limpieza topológica / eliminar anillos interiores pequeños al disolver |

### 4.3 Regla de modelo

**La región es atributo del municipio, no de la provincia** (Chapare: Sacaba = Metropolitana, Villa Tunari = Trópico; Carrasco: Pojo = Cono Sur, Chimoré = Trópico). `Municipio` tiene FK a `Provincia` **y** FK independiente a `Region`.

---

## 5. Arquitectura

### 5.1 Componentes

**Producción actual (D34)** — esta PC con Windows, dentro de la red de la Gobernación (detalle en §12.0):

```
   PC de la red local (172.16.34.0/24)
                 │ HTTPS 443 (firewall: solo esa red)
   ┌─────────────▼──────────────┐
   │ GestionRH-caddy            │  certificado propio (tls internal)
   └─────────────┬──────────────┘
                 │ 127.0.0.1:8000
   ┌─────────────▼──────────────┐
   │ GestionRH-web              │  Django + waitress (servicio de Windows)
   └─────────────┬──────────────┘
   ┌─────────────▼──────────────┐
   │ PostgreSQL 17 + PostGIS    │  puerto 5433, base gestionrh_prod
   └────────────────────────────┘
```

**Diseño original (VPS, sin datos reales desde D34)** — el VPS es **compartido entre varios proyectos** (ver `Docker example/`): un único proxy Caddy en `/srv/proxy` tiene los puertos 80/443 y enruta por dominio leyendo etiquetas de los contenedores.

```
                       Internet (80/443)
                              │
                ┌─────────────▼──────────────┐
                │  Proxy compartido (Caddy)  │  /srv/proxy — HTTPS automático por dominio
                └──┬─────────────────────┬───┘
     red "proxy"   │                     │
          ┌────────▼─────────┐     ┌─────▼──────┐
          │ gestion-rh / web │     │ otros      │
          │ Django + gunicorn│     │ proyectos  │
          └────────┬─────────┘     └────────────┘
   red "interna"   │ (solo gestion-rh)
          ┌────────▼─────────┐
          │ db PostGIS       │  sin puertos publicados
          └──────────────────┘
```

Estáticos servidos por Django con **WhiteNoise** (no hace falta servidor web propio). Documentos subidos: volumen `media`, descargados por una vista de Django que verifica permisos.

(Respaldo automático diario en el servidor de Windows — D35, §12.0.)

### 5.2 Tecnología

| Capa | Elección | Motivo |
|---|---|---|
| Lenguaje / framework | Python 3.12 + **Django 5.2 LTS** + GeoDjango | Soporte largo; ORM espacial nativo; admin incluido |
| API | Django REST Framework + `djangorestframework-gis` | GeoJSON para el mapa y JSON para la tabla |
| Base de datos | **PostgreSQL 17 + PostGIS 3.5** (imagen `postgis/postgis:17-3.5`) | Espacial, consultas de agrupación, integridad; misma versión mayor que los otros proyectos del VPS |
| Frontend | Plantillas Django + JavaScript modular (patrón `SIG.*` del Motor SIG) + Bootstrap 5 | Reutiliza la experiencia ya construida; sin build complejo |
| Mapa | **Leaflet 1.9** + **Leaflet-Geoman** (edición/dibujo) | Ya conocido en el proyecto; Geoman cubre dibujo, edición, corte y snapping |
| Tabla | DataTables (ya usado) | Paridad con el Motor SIG |
| Gráficas | Chart.js (ya usado) | Paridad |
| Selectores con alta en línea | Tom Select | Catálogos que crecen con el uso (D18) |
| Auditoría | `django-simple-history` | Historial de cambios sin programarlo a mano |
| Reportes | openpyxl (Excel) + WeasyPrint (PDF) | Ficha técnica (Fase 10) |
| Servidor de aplicación | **waitress** en Windows (D34); gunicorn en Docker | gunicorn no funciona en Windows; waitress es Python puro |
| HTTPS | **Caddy** como servicio de Windows (D34); en el VPS, el proxy Caddy compartido (etiquetas `caddy`) | Un solo `.exe`; certificado propio o el de la CA interna |
| Estáticos | WhiteNoise | Sin servidor web adicional |

### 5.3 Apps de Django

| App | Responsabilidad |
|---|---|
| `territorio` | Región, Provincia, Municipio; departamento derivado; API de límites simplificados por zoom |
| `core` | Catálogos, Entidad, Persona, Documento, Evento (bitácora), usuarios/roles/alcance |
| `visor` | Interfaz tipo ArcGIS (cinta, TOC, tabla de atributos, herramientas) |
| `importador` | Importación espacial y tabular con vista previa y reversión |
| `proyectos` | Proyecto, financiamiento, desembolsos, avances, mediciones, geometrías, detalles por unidad |
| `reportes` | Resumen, gráficas, alertas, ficha técnica |
| `licencias` | Trámites ambientales |

### 5.4 Estructura del repositorio

Carpeta `gestion-rh/` (repositorio; el usuario inicia el git, lo sube a GitHub y lo clona en el VPS en `/srv/gestion-rh`):

```
gestion-rh/
├─ Dockerfile                    imagen de la app (Python 3.12 + GDAL/GEOS/PROJ)
├─ requirements.txt              versiones exactas
├─ deploy/
│  ├─ docker-compose.yml         VPS: db + web, red interna + red proxy, etiquetas caddy
│  ├─ docker-compose.local.yml   PC: runserver, DEBUG, código montado, BD en localhost:5433
│  ├─ .env.example               copiar a .env (no se versiona)
│  └─ entrypoint.sh              migra al arrancar
├─ src/
│  ├─ config/                    settings único por variables de entorno, urls, wsgi
│  ├─ core/  (luego territorio/ visor/ importador/ proyectos/ reportes/ licencias/)
│  ├─ templates/  static/
│  └─ manage.py
├─ datos/limites/municipios.geojson   límites limpios (Fase 2)
└─ README.md                     instrucciones de desarrollo y despliegue
```

---

## 6. Modelo de datos (3FN)

> Borrador; los nombres se ajustan al escribir los modelos.

### 6.1 Territorio

```
Region(id, nombre)
Provincia(id, nombre, codigo)
Municipio(id, codigo_ine, nombre, es_tioc, provincia_fk, region_fk, geom MultiPolygon 4326)
Departamento → consulta/vista con ST_Union de Municipio
```

### 6.2 Catálogos (sin precarga; crecen con el uso — D18)

```
Unidad(id, nombre)                          Riego, Residuos Sólidos, Forestación, Cuencas…
Programa(id, unidad_fk, nombre)
TipoProyecto(id, unidad_fk, nombre)
EstadoProyecto(id, nombre, orden)
TipoElemento(id, unidad_fk, nombre, tipo_geom)   Toma, Área de riego, Bombeo, Atajado, Cámara, Canal…
Material(id, nombre, unidad_medida)
Indicador(id, nombre, unidad_medida, categoria)
Desagregacion(id, nombre)                    Hombres, Mujeres
TipoEvento(id, nombre)                       Cambio de estado, Observación, Paralización, Ampliación de plazo…
TipoDocumento(id, nombre)
TipoFuente(id, nombre)                       Externo, Gobernación, Municipio
```

Regla anti-duplicados: al dar de alta un valor nuevo se compara normalizado (sin mayúsculas, tildes ni espacios extra) contra los existentes y se sugiere el parecido antes de crear ("Cbba" ≈ "Cochabamba"). Solo roles autorizados crean valores.

Datos mínimos de arranque (no son catálogo de negocio): las 5 unidades actuales y los 3 tipos de fuente.

### 6.3 Personas y entidades

```
Entidad(id, nombre, tipo_fuente_fk, municipio_fk NULL)
        GADC (Gobernación) · GAM Sacaba (municipio_fk = Sacaba) · financiadores externos
Persona(id, nombre, ci, telefono, correo)
```

### 6.4 Proyectos

```
Proyecto(id, codigo UNIQUE, unidad_fk, programa_fk, tipo_fk, estado_fk, entidad_ejecutora_fk,
         nombre, sisin, comunidad, gestion, fecha_orden_proceder, fecha_conclusion,
         observaciones, creado_por, creado_en, eliminado)

ProyectoMunicipio(proyecto_fk, municipio_fk)                       D6

Financiamiento(id, proyecto_fk, entidad_fk, monto_comprometido)    D10
Desembolso(id, financiamiento_fk, fecha, monto, comprobante, descripcion, registrado_por)  D15

Avance(proyecto_fk, fecha, fisico_pct, observacion)                historial (curva S)
ProyectoMaterial(proyecto_fk, material_fk, cantidad)
Medicion(proyecto_fk, indicador_fk, desagregacion_fk NULL,
         momento [LINEA_BASE | META | SEGUIMIENTO], fecha, valor, fuente, registrado_por)  D7
Geometria(id, proyecto_fk, tipo_elemento_fk, geom, nombre, importacion_fk NULL)        D8
Evento(proyecto_fk, tipo_evento_fk, fecha, descripcion, estado_nuevo_fk NULL, usuario_fk)
Documento(id, proyecto_fk, tipo_documento_fk, archivo, fecha, subido_por)   opcional — D13
        solo consulta y descarga en la página del proyecto; NO va en la ficha (D20)
```

`Proyecto.codigo` es un **código legible y único** generado por el sistema (ej. `RIE-2026-0001`). Sirve de clave natural para relacionar filas en las plantillas de importación Excel (§8.2), donde el usuario no conoce los IDs internos.

Valores **calculados** (no se guardan, se derivan):

| Valor | Cálculo |
|---|---|
| Costo total | `SUM(Financiamiento.monto_comprometido)` |
| Monto desembolsado | `SUM(Desembolso.monto)` (total y por entidad) |
| **Avance financiero %** | desembolsado / comprometido — por eso `Avance` ya no guarda `financiero_pct` |
| Saldo por desembolsar | comprometido − desembolsado |
| Estado actual | último `Evento` con `estado_nuevo` (se puede reflejar en `Proyecto.estado_fk` para filtrar rápido, actualizado solo por la bitácora) |
| Plazo | `fecha_conclusion − fecha_orden_proceder` |
| Región / provincia | vía `ProyectoMunicipio → Municipio` |

### 6.5 Detalle por unidad (1:1 con Proyecto)

```
DetalleResiduos(proyecto_fk, botadero, licencia, riesgo, ton_urbano, ton_rural)
DetalleForestacion(proyecto_fk, proposito_fk, campaña, plantines, tipo_planta_fk)
```

Unidad nueva = catálogos + (si hace falta) una tabla de detalle pequeña.

### 6.6 Reglas de financiamiento (D10, D15)

- El compromiso vive **una sola vez** por proyecto y entidad; los desembolsos cuelgan de ese compromiso.
- Contraparte municipal = `Financiamiento` cuya entidad es el GAM del municipio.
- Por municipio: **cantidad de proyectos** vía `ProyectoMunicipio` (un mancomunado cuenta en cada uno); **aporte del municipio** = sus contrapartes; **inversión total** siempre sobre proyectos distintos, nunca sumando por municipio.
- Validación: la suma de desembolsos de un compromiso no puede superar su monto sin confirmación explícita.

---

## 7. Visor tipo ArcGIS

Pantalla principal del sistema, inspirada en ArcGIS Pro / ArcGIS Web: mapa al centro, **cinta de herramientas** arriba, **tabla de contenidos** a la izquierda, **tabla de atributos** acoplable abajo y **barra de estado**.

```
┌────────────────────────────────────────────────────────────────────────────┐
│ [Mapa] [Selección] [Edición] [Datos] [Análisis] [Reportes] [Administración] │ ← pestañas
│ ┌Navegar─────────┐┌Mapa base──┐┌Consultar──────────┐┌Medir─────┐            │ ← grupos
│ │🔍+ 🔍− ⤢ ◀ ▶ 🔖││ 🗺 galería ││ ⓘ Identificar 🔎 ││ 📏 📐    │            │
├────────────────┬───────────────────────────────────────────────────────────┤
│ CONTENIDO      │                                                           │
│ ☑ Proyectos    │                                                           │
│   ☑ Riego      │                       MAPA                                │
│   ☐ Residuos   │                                                           │
│ ☑ Límites      │                                                           │
│   ☑ Municipios │                                                           │
│   ☐ Provincias │                                                           │
│ Leyenda ▾      │                                                           │
├────────────────┴───────────────────────────────────────────────────────────┤
│ TABLA DE ATRIBUTOS — Riego (128)  [filtro] [zoom a selección] [exportar]   │
├────────────────────────────────────────────────────────────────────────────┤
│ -17.3895, -66.1568 │ Escala 1:250.000 │ Mapa base: OpenStreetMap │ usuario │ ← estado
└────────────────────────────────────────────────────────────────────────────┘
```

### 7.1 Cinta de herramientas (pestañas y grupos)

| Pestaña | Grupos / herramientas |
|---|---|
| **Mapa** | Navegar (acercar, alejar, extensión total, vista anterior/siguiente, marcadores espaciales) · Mapa base (galería) · Capas (agregar/quitar) · Salida (leyenda, exportar imagen) |
| **Selección** | Seleccionar por rectángulo / polígono / clic · Seleccionar por atributos (filtro) · Seleccionar por ubicación (ej. proyectos dentro de un municipio) · Limpiar selección · Zoom a la selección |
| **Edición** | Dibujar a mano punto / varios puntos / línea / polígono / rectángulo · Ingresar por coordenadas · Editar vértices · Mover · Cortar · Eliminar · Ajuste (snapping) — con Leaflet-Geoman (§7.5) |
| **Datos** | Abrir tabla de atributos · Nuevo registro · Importar (KML/KMZ/GeoJSON/SHP/Excel) · Descargar plantilla Excel · Historial de importaciones · Exportar (Excel con joins resueltos, GeoJSON, KML) |
| **Análisis** | Identificar · Medir distancia / área · Coordenadas (ir a coordenada, WGS84/UTM 19S/20S) · Resumen (tarjetas y gráficas agrupadas) · Alertas |
| **Reportes** | Ficha técnica · Reportes por municipio / fuente / estado · Imprimir mapa · Exportar imagen (PNG con leyenda) · Leyenda |
| **Administración** | Catálogos · Usuarios y roles · Auditoría (según rol) |

La cinta se construye desde una **configuración declarativa** (pestaña → grupos → botones con `accion`, `icono`, `permiso`, `activo()`), como `script_ribbon_config.html` del Motor SIG; los botones se ocultan según el rol del usuario.

### 7.2 Paneles

- **Tabla de contenidos (TOC)**: grupos de capas, casillas de visibilidad, opacidad, leyenda por capa, orden por arrastre, zoom a capa, filtros por campo (patrón de `SIG.DataLayers`).
- **Tabla de atributos** acoplable: **sincronizada con el mapa** (seleccionar fila ↔ resaltar geometría), filtro, orden, exportar, editar fila.
- **Panel de identificación**: al hacer clic muestra los atributos del proyecto, municipios, financiamiento resumido, último evento, **documentos (consulta y descarga)** y enlaces a ficha/edición.
- **Barra de estado**: coordenadas del cursor, escala, mapa base activo, usuario.

### 7.3 Mapas base (gratuitos)

| Mapa base | Uso | Nota |
|---|---|---|
| **OpenStreetMap** (estándar) | Predeterminado | Atribución obligatoria; respetar su política de uso de tiles (tráfico bajo/moderado, identificación de la app). Si el uso crece, cambiar a un proveedor o tiles propios |
| OpenTopoMap | Relieve / curvas de nivel (útil en riego y cuencas) | Atribución obligatoria |
| CARTO Positron / Dark Matter | Fondo neutro para resaltar datos | Revisar condiciones de uso gratuito |
| Esri World Imagery | Satélite | Revisar condiciones de uso y atribución antes de producción |

Los proveedores se definen en configuración (no en el código), para poder cambiarlos sin desplegar.

### 7.4 Rendimiento del mapa

- Límites servidos **simplificados según zoom** (`ST_SimplifyPreserveTopology`) y cacheados.
- Proyectos: GeoJSON filtrado por **extensión visible (bbox)** y por los filtros activos; agrupación de puntos (clustering) en zoom bajo.
- Si el volumen crece mucho: tiles vectoriales desde PostGIS (`ST_AsMVT`) — no necesario al inicio.

### 7.5 Dibujo y edición en el mapa (D23)

Paridad con el Motor SIG (Dibujar → modal → vincular a registro), ampliada:

1. Elegir el **proyecto** (o crear uno nuevo) y el **tipo de elemento** (toma, área de riego, bombeo, atajado, cámara, canal…); el tipo define si se dibuja punto, línea o polígono.
2. **Dibujar a mano** sobre el mapa — se pueden marcar **varios puntos/geometrías seguidos** para el mismo proyecto sin reabrir el formulario — o **ingresar coordenadas** (WGS84 o UTM 19S/20S).
3. Validación inmediata: geometría válida y dentro del departamento; el sistema **propone los municipios** según dónde cae la geometría.
4. Guardar → aparece en el TOC bajo su unidad, en la tabla de atributos y en el panel de identificación.
5. Editar después: vértices, mover, cortar, cambiar de tipo de elemento o de proyecto, eliminar (borrado lógico + auditoría).

Dibujo, importación KML y plantilla Excel con coordenadas terminan en la **misma tabla** `Geometria`.

---

## 8. Importación y exportación

Todo pasa por Datos → Importar / Exportar. Cada importación queda registrada en `Importacion(id, usuario, fecha, archivo, tipo, destino, cantidad, estado)`; cada fila creada guarda `importacion_fk` → **reversión completa** de una importación equivocada.

### 8.1 Importador espacial (KML / KMZ / GeoJSON / SHP)

Para geometrías de proyectos y **actualización de límites** (D3).

1. **Subir** `.kml`, `.kmz`, `.geojson`, `.zip` (shapefile). Lectura con GDAL (`django.contrib.gis.gdal.DataSource`).
2. **Detección**: CRS (si falta: WGS84 / UTM 19S / UTM 20S / Lambert departamental — ya hubo casos reales de zona equivocada), tipo de geometría, cantidad, atributos (incluido `ExtendedData` de KML).
3. **Vista previa** en mapa + tabla, con validaciones: geometría inválida (con opción de reparar), fuera del departamento, duplicados.
4. **Asignación**: proyecto (existente o nuevo) y tipo de elemento, o límites; mapeo atributo → campo. Municipio faltante → **asignación automática por ubicación**.
5. **Confirmar** en una sola transacción.

### 8.2 Importador tabular con plantillas (Excel / CSV) — todas las tablas (D22)

Como las tablas son relacionales, el usuario **nunca escribe IDs**: descarga una **plantilla por tabla** y rellena **nombres o códigos legibles** (claves naturales), que el sistema traduce a FK al importar.

**Plantilla descargable** (`.xlsx`, generada desde el modelo — siempre al día con la base):

| Hoja | Contenido |
|---|---|
| `Datos` | Encabezados a rellenar, con nombres legibles; columnas obligatorias marcadas; formato de celda según tipo (fecha, número, texto) |
| `Instrucciones` | Qué es cada columna, si es obligatoria, formato esperado, ejemplo |
| `Listas` | Valores vigentes de cada catálogo relacionado (municipios, estados, entidades…); las celdas de `Datos` tienen **lista desplegable** (validación de datos) apuntando a estas listas |

Claves naturales usadas en las plantillas:

| Relación | Se escribe | Ejemplo |
|---|---|---|
| Proyecto | `codigo` del proyecto | `RIE-2026-0001` |
| Municipio | nombre o código INE | `Sacaba` / `031001` |
| Catálogos (estado, programa, indicador, tipo…) | nombre | `En ejecución` |
| Entidad | nombre | `GAM Sacaba` |
| Usuario | nombre de usuario | `jperez` |

Tablas con plantilla: Proyectos, Proyecto–Municipios, Financiamiento, Desembolsos, Avances, Materiales, Mediciones, Geometrías (con columnas de coordenadas X/Y + sistema de coordenadas, para puntos), Eventos, Entidades, Personas y cada catálogo. Las relaciones N:M (ej. proyecto en 2 municipios) se cargan con **una fila por relación** en su propia plantilla.

Flujo:
1. Descargar plantilla → rellenar → subir (`.xlsx` o `.csv`).
2. **Validación fila por fila** antes de guardar: obligatorios, tipos, claves naturales inexistentes, duplicados. Se muestra un reporte con fila, columna y motivo; se puede descargar el Excel con los errores marcados para corregir y volver a subir.
3. Valor de catálogo no reconocido → sugerencia del más parecido o alta (D18, según rol).
4. Confirmar → todo o nada (transacción única). Orden sugerido para cargas grandes: catálogos → entidades → proyectos → tablas dependientes.

### 8.3 Exportación a Excel con joins resueltos (D21)

- Cualquier tabla o vista se exporta con las **relaciones resueltas a nombres legibles** (ej. `Municipio = Sacaba`, `Entidad = GAM Sacaba`, `Proyecto = RIE-2026-0001 – Sistema de riego X`), nunca con IDs de FK.
- Respeta los **filtros activos** y los **permisos** del usuario (un encargado municipal solo exporta su municipio).
- Exportación completa de proyectos: libro con una hoja por tabla relacionada (Proyectos, Municipios, Financiamiento, Desembolsos, Avances, Mediciones, Geometrías con coordenadas/WKT…), todas enlazadas por `codigo` de proyecto, con totales calculados (costo total, desembolsado, avance financiero).
- Las columnas exportadas coinciden con las de la plantilla de importación → un Excel exportado puede **corregirse y volver a importarse**.
- Geometrías también exportables a GeoJSON / KML.

---

## 9. Funcionalidades y reportes

| Acción | Cómo se resuelve |
|---|---|
| Proyectos y financiamiento por municipio | Reglas §6.6 |
| Desembolsos | Registro por compromiso; avance financiero calculado; saldo por desembolsar |
| Estado actual / qué ocurrió | Bitácora `Evento` |
| Documentación | Opcional (D13): se sube si existe; **consulta y descarga en la página del proyecto**, no aparece en la ficha técnica (D20) |
| Exportar a Excel | Joins resueltos a nombres legibles, respetando filtros y permisos (§8.3) |
| Carga masiva | Plantillas Excel por tabla (§8.2) |
| Gráficas con agrupaciones | Consulta genérica agrupable por municipio, provincia, región, estado, programa, gestión, fuente, unidad |
| Antes / después de producción | `Medicion` línea base vs seguimiento |
| Curva S | Avance físico (registrado) vs financiero (desembolsos) en el tiempo |
| Alertas | Plazo vencido; sin avance en N días; financiero muy por delante del físico; sin mediciones de seguimiento; (Licencias) IMA anual no presentado |
| Auditoría | `django-simple-history` |
| Ficha técnica Excel/PDF | Fase 10, basada en `Ficha tecnica/1FICHA TECNICA.xlsx` |

---

## 10. Usuarios, roles y alcance

Usuarios y grupos de Django (hash de contraseña seguro).

| Rol | Alcance |
|---|---|
| Administrador | Todo: catálogos, usuarios, importaciones, auditoría |
| Técnico de unidad | Proyectos de su(s) unidad(es): crear, editar, financiamiento, desembolsos, geometrías |
| **Encargado municipal** | Solo proyectos de su(s) municipio(s) (`UsuarioMunicipio`); registra mediciones (producción, beneficiarios) y eventos; no modifica financiamiento ni catálogos |
| Funcionario de licencias | Módulo Licencias |
| Consulta | Solo lectura |

Los permisos filtran **filas** (por unidad / municipio) y **herramientas de la cinta** (§7.1).

**Gestión de usuarios (2026-11-04, D29)** — `/usuarios/`, solo Administrador (en el visor: Administración → Usuarios; enlace «Usuarios» en la barra de las páginas):
- Lista con búsqueda y filtros por rol y estado; crear / editar: nombre, usuario, correo, **rol**, **áreas** que gestiona (unidades: Riego, Residuos Sólidos, Forestación, Fiscalización…) o **municipios** (encargado municipal), activo, contraseña.
- Validaciones: técnico con al menos un área, encargado con al menos un municipio; el administrador no puede desactivarse ni quitarse su rol; un Administrador no edita superusuarios. No se borran: se desactivan (auditoría con `simple_history`).
- **Página principal según el rol** (`core.alcance.pagina_inicio`; después del login se va a `/`, que redirige): hoy todos al visor, que ya muestra solo su área; los funcionarios de licencias irán al módulo de licencias (Fase 11).
- La pestaña Administración se oculta a quien no tiene ningún botón visible; «Salir» pasó a la barra de estado (junto al nombre y rol).
- Reemplaza la vista de usuarios de la app «Gestión licencias» (Apps Script), que tenía roles Admin/Funcionario, auto-registro por DNI y activación por el admin.

---

## 11. Módulo Licencias ambientales (área de Fiscalización)

Comienza **desde cero** (D14), pero toma como referencia de pantallas y datos la app **«Gestión licencias»** (Apps Script, carpeta `Gestion licencias/`) y su planilla real `Gestion licencias/GoogleSheet/RECEPCIÓN UCyFA.xlsx`. Reutiliza el núcleo (Municipio, Persona, Usuarios, roles, auditoría, importador). Se vincula a Proyectos (D12). **Sin mapa**: el personal de licencias trabaja solo con tablas (D31).

### 11.1 Qué hay hoy (análisis 2026-11-17)

| Hoja | Filas | Qué es |
|---|---:|---|
| `IRAP` | 1.016 | Cada fila = **un ingreso de documento** (IMA, MA, FNCA, PPM-PASA, LASP…) de una AOP. 750 AOP distintas (170 con varios ingresos: IMA anuales, reingresos) |
| `Consulta_Categoria` | 251 | Consultas de nivel de categorización (**CNCA**): mismo concepto, otro tipo de documento |
| `Usuarios` / `Sesiones` | 2 / 63 | Login propio (DNI + contraseña, roles Admin / Funcionario, columnas visibles por usuario) → lo reemplaza `/usuarios/` y el login de Django |
| `Tipo_IRAP` | 0 | Catálogo vacío |

Funciones de la app: tabla con búsqueda (DataTables), **Agregar / Editar** en ventana, **Importar** Excel con mapeo de columnas, **Papelera** (borrado lógico y restaurar), columnas elegidas por cada usuario y **columnas ocultas por rol** (el «Funcionario» —recepción— no ve técnico, legal, estado ni firma; el «Admin» ve todo).

**Hallazgos que cambian el diseño:**
- **Las columnas no dicen lo que contienen**. En `IRAP`, «Entrega» trae el *tipo de ingreso* (INICIO 656, REINGRESO 203, FUERA DE PLAZO 77, REINICIO 24, RENOVACIÓN…) y «Estado_Doc» el *resultado* (IMA, OBS 149, DAA, CAT III, CARÁCTER PREVIO, RECHAZO…); «Firma» trae «SI-REC.23/02/2026-0120» (entregado + fecha + número de recepción). En `Consulta_Categoria` «Salida» es el tipo de ingreso, «Entrega» el resultado (CAT 4, OBS, CAT 3…), «Estado_Doc» una **fecha** y «Recepción» el «SI-REC…». Entrada, Salida y Recepción de IRAP están vacías. El modelo nuevo se arma por **significado**, no por encabezado.
- Texto libre muy desordenado: 63 formas de escribir 40 municipios («Cbba», «CERCADO», «Cochabamba»), **99 variantes** de tipo de documento («IMA», «INFORME DE MONITOREO AMBIENTAL (IMA)»…), errores en tipo de ingreso («IGRESO», «REINCRESO»), gestión del IMA escrita de 20 formas («IMA 2025-2026», «IMA GESTION 2025/2026»).
- Fechas mezcladas: texto en formato **mes/día/año** («1/22/2026») y fechas de Excel; algunas parecen con día y mes invertidos (fechas futuras en `Consulta_Categoria`). Hay que convertirlas con cuidado y listar las dudosas.
- Técnicos y legales se escriben por apellido (25 técnicos, 5 legales con variantes: «ALQUIZALET», «AQUIZALET»…).
- Medición de variantes (2026-11-17), escrituras distintas → tras quitar mayúsculas y tildes: municipio 78 → 57; tipo de documento 104 → 87; resultado/categoría 57 → 48; tipo de ingreso 21 → 19; técnico 28; legal 9. Municipios que el sistema no reconoce: «Cbba» (45), «CBBA.», «COCHABMABA», «CHAPARE» (es una provincia), «COLCAPIRUHA», y celdas con **varios municipios** («CHAPARE, TIRAQUE, ESTEBAN ARCE Y CAPINOTA») → una AOP puede abarcar varios municipios.
- «Resultado / categoría» mezcla categorías ambientales (CAT 4 156, CAT III 49, CD CAT III 37), instrumentos (DAA, LASP, MA), estados (OBS 188, IMA PROCESO, RECHAZO) y tipos de ingreso (REINICIO, RENOVACIÓN).
- **Fechas**: de 1.267 fechas de presentación, 796 son texto en mes/día/año y 471 fechas de Excel; **129 caen después de la fecha de la planilla** (11/09/2026), o sea con día y mes invertidos. En IRAP la columna «Mes_Ingreso» permite resolver las ambiguas.

### 11.2 Decisiones del área (2026-11-17)

| Tema | Decisión |
|---|---|
| Roles | **Separados**: «Administrador de licencias» (ve **todas** las columnas, edita todo y **toda la configuración** del módulo) y «Funcionario de licencias» (recepción, columnas limitadas). El Administrador de licencias es **distinto** del Administrador de proyectos con mapa: no ve el visor ni los proyectos, y el de proyectos no administra licencias salvo un superusuario del sistema |
| Técnicos y legales | **No son usuarios**: se registran como texto (con lista de nombres ya usados para elegir rápido y no escribir variantes) |
| Número | **Dos números**: ID interno del sistema (fijo, nunca cambia) y «Número» de folder **editable** (se corrige y cambia periódicamente; puede repetirse; el historial guarda cada cambio) |
| Alcance | **No se generan licencias**: el sistema es un **registro de todos los trámites en circulación** (lo que hoy está en la planilla) |
| Categorías y plazos | **Lista libre**: el área escribe sus categorías y **cuántos días dura cada una** en la configuración (no nos dieron la lista; son varias). Ellos la llenan y corrigen |
| Diferencias | Un **revisor de datos** compara lo escrito en los trámites con la configuración y muestra las diferencias para corregirlas (§11.6) |
| Alertas | **Fuera de plazo / vencido**: fecha de inicio + días de la categoría ya pasó (p. ej. 10 días desde el ingreso). Solo para categorías con días configurados |
| Configuración | Todo lo configurable (categorías y sus días, tipos de documento, resultados, tipos de ingreso, feriados, días de aviso, columnas que ve el funcionario, equivalencias) lo edita el Administrador de licencias **desde sus propias pantallas**, sin pasar por la administración de Django |
| Columnas del funcionario | Arranca **con las mismas de la app actual** (oculta técnico, entrada, salida, legal, recepción, entrega, estado, elaboración, firma y observaciones); luego se cambian en Configuración |
| Proyectos | Un trámite se puede enlazar a un proyecto; **un proyecto puede tener muchos trámites** (en el panel del proyecto se ven al menos su nombre y estado) |
| Carga de datos | **Descarga en Excel** y una **grilla tipo Excel para pegar** (copiar de Excel y pegar), como la de la app actual, mejorada (§11.6) |

### 11.3 Modelo propuesto (3FN)

```
AOP(id, nombre, representante_fk → Persona, consultor_fk → Persona, eliminado)   actividad, obra o proyecto
AOPMunicipio(aop_fk, municipio_fk)                       una AOP puede abarcar varios municipios
TipoDocumentoAmbiental(nombre, sigla, periodicidad [ninguna | anual])   IMA, MA, FNCA, CNCA, PPM-PASA, LASP …
Categoria(nombre, dias, contar_desde [presentación | resultado], dias_habiles bool, es_final bool)
                                                         LISTA LIBRE del área (CAT 4, CAT III, DAA, OBS, IMA…);
                                                         "dias" vacío = sin alerta
TipoIngreso(nombre)                                      Inicio, Reingreso, Reinicio, Fuera de plazo, Renovación
Tramite(id interno, numero (folder, editable), numero_asignado, aop_fk, tipo_documento_fk NULL,
        gestion_documento ("2025-2026"), fecha_presentacion, tipo_ingreso_fk NULL,
        tecnico (texto), legal (texto), categoria_fk NULL, fecha_resultado (= "Elab. not./lic."),
        entregado bool, fecha_recepcion, nro_recepcion, observaciones,
        proyecto_fk NULL → Proyecto,                     un proyecto, muchos trámites
        texto_original {campo: valor como se escribió},  para el revisor de datos (§11.6)
        registrado_por, eliminado)  + historial
Equivalencia(campo, texto_normalizado, valor_id)         "cbba" → Cochabamba, "cat4" → CAT 4 …  las define el área
ConfiguracionLicencias(dias_aviso, columnas_funcionario[])   un solo registro
Feriado(fecha, nombre)                                   para las categorías que cuentan días hábiles
```

- **Vencimiento** = fecha de inicio (presentación o resultado, según la categoría) + días de la categoría (calendario o hábiles). Se calcula al consultar: si el área corrige los días de una categoría, cambian las alertas de todos sus trámites.
- IRAP y Consultas de categoría son la misma tabla (`Tramite`); en pantalla, dos pestañas.
- Persona (representante legal, consultor con teléfono y correo) ya existe en el núcleo.
- Cada campo de lista guarda también **el texto como se escribió** (al importar, pegar o migrar): si no coincide con la configuración ni con una equivalencia, el campo queda vacío y el trámite aparece en el revisor de datos; no se pierde nada ni se adivina.

### 11.4 Pantallas (rutas propias, sin mapa)

| Ruta | Qué hace | Quién |
|---|---|---|
| `/licencias/` | **Tabla principal**: pestañas *Trámites (IRAP)* · *Consultas de categoría* · *Alertas* · *Papelera*. Búsqueda, filtros (municipio, tipo, técnico, legal, tipo de ingreso, resultado, gestión, fechas, «fuera de plazo»), paginación del lado del servidor, columnas elegibles (se recuerdan por usuario) y limitadas por rol; filas fuera de plazo resaltadas. Botones Agregar, **Descargar Excel**, **Pegar desde Excel** | Ambos roles |
| `/licencias/nuevo/`, `/licencias/<id>/` | Formulario de trámite; la AOP se busca o se crea al vuelo con aviso de parecidos; técnico/legal con sugerencias de nombres ya usados; enlace opcional a un proyecto | Ambos (el funcionario no edita las columnas que no ve) |
| `/licencias/cargar/` | **Grilla tipo Excel** para pegar o escribir varios trámites (§11.7) | Ambos |
| `/licencias/aop/<id>/` | Ficha de la AOP: datos, representante, consultor, municipios y todos sus trámites | Ambos |
| `/licencias/alertas/` | Vencidos y por vencer (según los días de cada categoría), IMA anual no presentado; descarga en Excel | Ambos |
| `/licencias/revision/` | **Revisor de datos** (§11.6) | Administrador de licencias |
| `/licencias/resumen/` | Ingresos por mes y tipo, pendientes por técnico, observados, fuera de plazo | Administrador de licencias |
| `/licencias/configuracion/` | **Categorías y sus días** (desde cuándo se cuentan, hábiles o calendario), tipos de documento, tipos de ingreso, feriados, días de aviso, **columnas que ve el funcionario**, equivalencias | Administrador de licencias |
| `/licencias/usuarios/` | Alta y baja de funcionarios de licencias (la misma página `/usuarios/`, limitada a los roles de licencias) | Administrador de licencias |

Navegación: los usuarios de licencias entran directo a `/licencias/` (`pagina_inicio`) y su barra muestra solo lo de licencias (sin Visor, Reportes de proyectos ni Importaciones de proyectos).

### 11.5 Roles y alertas

| App anterior | Nuevo rol | Ve / hace |
|---|---|---|
| Admin | **Administrador de licencias** | Todas las columnas, papelera, configuración, resumen y usuarios de licencias. No ve el visor ni los proyectos |
| Funcionario | **Funcionario de licencias** (recepción) | Registra y pega trámites; ve las columnas que configure el administrador (hoy: sin técnico, legal, resultado, fechas de elaboración ni firma) |
| — | Administrador (proyectos) / superusuario | El superusuario del sistema ve todo; el Administrador de proyectos no entra a licencias |

Alertas (se calculan al consultar, sin tareas programadas; también salen en la tabla y en un contador de la barra):
- **Vencido**: `hoy > inicio + días de su categoría` (inicio = presentación o resultado, según la categoría). **Por vencer**: faltan ≤ N días (N configurable). Categorías sin días: sin alerta.
- **IMA no presentado**: AOP con documento periódico anual sin trámite en la gestión vigente.
- **Datos por revisar**: cantidad de trámites con valores que no coinciden con la configuración (enlace al revisor).

### 11.6 Revisor de datos (comparar lo escrito con la configuración)

Página `/licencias/revision/` y comando `python manage.py revisar_licencias` (mismo cálculo; el comando sirve para revisar después de una carga grande o desde el VPS):
- Por cada campo de lista (municipio, tipo de documento, categoría, tipo de ingreso, técnico, legal) muestra **los valores escritos que no coinciden** con la configuración, cuántos trámites tienen cada uno y **el valor configurado más parecido** («COCHABMABA» → Cochabamba, «cat4» → CAT 4).
- Acciones: **asignar** a un valor existente (crea una equivalencia y corrige todos los trámites con ese texto, también los que lleguen después), **agregar a la configuración** como valor nuevo, o dejarlo pendiente.
- Muestra también: categorías **sin días** configurados (no generan alertas), **números de folder repetidos**, **fechas dudosas** (posteriores a hoy, o que no coinciden con el mes de ingreso) y celdas con varios municipios.
- Todo cambio queda en el historial con el usuario que lo hizo.

### 11.7 Grilla «Pegar desde Excel» (reemplazo de la de la app)

Cómo funciona hoy (`scripts_importar.html`): tabla `contenteditable` con las columnas de la hoja destino; al pegar (Ctrl+V) parte el texto por tabuladores y saltos de línea y llena desde la celda elegida; une líneas cortadas por celdas con salto de línea; al confirmar agrega las filas a la hoja.
Problemas encontrados en el código: la grilla **crea una sola fila** y al pegar escribe solo en filas existentes, así que **de varias filas pegadas solo queda la primera**; no hay validación (fechas, municipios, catálogos); el ID se calcula con la última fila de la hoja; no se puede deshacer.

La nueva grilla (`/licencias/cargar/`, componente reutilizable también para las tablas de proyectos):
- Columnas = las de la plantilla del importador (una sola definición en `importador/esquemas.py`), en el orden de la planilla con que llegan los datos; se pueden reordenar si el Excel de origen viene en otro orden.
- **Pegar** en cualquier celda: agrega las filas que hagan falta, respeta el formato del portapapeles de Excel (celdas entre comillas con saltos de línea) y fechas en día/mes/año.
- Escribir a mano, Tab / Enter para moverse, borrar filas, valores por defecto (fecha de hoy, tipo de ingreso «Inicio»), listas desplegables para los campos configurados.
- **Validar** → el servidor corre exactamente la misma validación del importador (sin guardar) y marca **en rojo cada celda con error** y **en amarillo** los valores que no están en la configuración (se guardan como texto y van al revisor); se corrige en la grilla y se vuelve a validar.
- **Guardar** → queda como una importación más: registrada, con usuario y **reversible**.

### 11.8 Pendiente de confirmar
- Nada bloqueante: la lista de categorías, sus días, si cuentan hábiles o calendario y desde qué fecha los define el área en Configuración (se arranca con las categorías encontradas en la planilla, **sin días**, y ellos las completan).

- La ficha del proyecto muestra sus trámites (informativo, no obligatorio — D13).

---

## 12. Despliegue

### 12.0 Servidor actual: PC con Windows dentro de la Gobernación (D34) ✅ 2026-12-07

Instrucciones completas en `gestion-rh/deploy/windows/LEEME.md`; el porqué, en `informes/Informe_legal_alojamiento_y_app_sin_conexion.docx`.

| Pieza | Detalle |
|---|---|
| Equipo | Esta PC: `JESUS-UGA`, IP fija **172.16.34.58**. Dirección: `https://172.16.34.58/` (o `https://jesus-uga/` si la red resuelve el nombre) |
| Código | `C:\GestionRH\app`: `git clone` de la carpeta de desarrollo, **separado** de ella. Solo recibe lo que tiene commit, con `actualizar.ps1` |
| Configuración | `C:\GestionRH\app\deploy\.env` (no se versiona): DEBUG apagado, secretos propios, base `gestionrh_prod`, DLL de QGIS para GeoDjango |
| Base | PostgreSQL 17 local (puerto 5433, PostGIS 3.5), base y usuario `gestionrh_prod`, distintos de los de desarrollo (`gestionrh`). Datos copiados de desarrollo el 2026-12-07 (314 proyectos, historial de licencias, usuarios) |
| Servicios de Windows | `GestionRH-web` (waitress, solo `127.0.0.1:8000`) y `GestionRH-caddy` (HTTPS 443), con NSSM: arrancan al encender la PC sin iniciar sesión y se reinician solos; cada uno con su cuenta virtual `NT SERVICE\...`, sin privilegios de administrador |
| Red | Firewall de Windows: 443/TCP solo desde la red local (`LocalSubnet` = 172.16.34.0/24). Piso 4, planta baja y Wi-Fi: cuando Infraestructura dé sus redes, volver a correr `2-servicios.ps1 -Redes …` |
| Certificado | Propio de Caddy (`tls internal`): el navegador avisa «No es seguro» hasta instalar `C:\GestionRH\caddy\datos\caddy\pki\authorities\local\root.crt` como raíz de confianza en cada PC (o por GPO). Con el certificado de la CA interna se pasa `-Certificado/-Clave`. `DJANGO_HSTS_SEGUNDOS=0` hasta que el certificado sea de confianza |
| Respaldo | Tarea `GestionRH-respaldo` diaria 12:30 (`pg_dump` + `media` en `C:\GestionRH\respaldos`, 14 días) y antes de cada actualización. Falta la copia fuera de la PC (`-CarpetaRed`) y probar una restauración |
| Operador | `JESUS-UGA\PC04` actualiza y reinicia sin ser administrador (`actualizar.ps1`, `Restart-Service GestionRH-web`) |
| Registros | `C:\GestionRH\logs`: `web.log`, `caddy.log` (cada visita con su IP), `respaldos.log` |

Flujo de trabajo:
- **Desarrollo** sigue igual en `D:\Gestion SDMAyRH\gestion-rh` con `runserver`, pero en **otro puerto** (`runserver 8001`): el 8000 lo usa el servidor.
- **Llevar cambios**: commit en desarrollo → `deploy\windows\actualizar.ps1` (respalda, `git pull`, dependencias, migraciones, estáticos, reinicia).
- Tras cambiar el `.env` de producción: `Restart-Service GestionRH-web`.
- Hallazgos al montarlo (2026-12-07): waitress 3 descarta las cabeceras `X-Forwarded-*` si no se le indica el proxy de confianza (`servir.py` confía solo en 127.0.0.1; así el registro de accesos guarda la IP real); `collectstatic` fallaba por los `sourceMappingURL` de `static/vendor` sin su `.map` (rompía también el build de Docker) → `core/estaticos.py`.
- Riesgos de una PC como servidor (luz, Windows Update, disco, depender de QGIS para las DLL de GDAL): ver el informe y el LEEME. **Meta**: mudarlo a una máquina virtual de la Unidad de Sistemas (con el mismo Docker del VPS o con estos mismos scripts).

~~**Instalaciones por sede (D37, 2026-12-28)**: para Licencias habrá tres PCs, una por sede (Planta baja, Piso 4 y después Piso 3), cada una montada como se describe arriba con `instalar.ps1`, su propia base y su clave de intercambio. Los trámites pasan entre ellas en archivos cifrados `.sdlic` llevados en una memoria USB institucional (D38). Falta definir qué PC es cada sede y si `JESUS-UGA` es una de ellas.~~ **Reemplazado por D39 (2026-12-29)**: una PC nueva sirve Licencias a Piso 4 y Planta baja; JESUS-UGA queda en Piso 3, independiente.

### 12.1 VPS Contabo — diseño original, sin datos reales desde D34

#### Servidor

**Contabo Cloud VPS 4** (4 vCPU, 8 GB RAM, 100 GB disco) **compartido con otros proyectos** (D25, D26). El servidor ya está preparado por el grupo (Docker, proxy compartido en `/srv/proxy`, `fail2ban`, usuarios); el acceso SSH y la administración del sistema siguen las reglas acordadas por el grupo — este proyecto no las cambia.

Reglas del VPS compartido que el proyecto respeta:
- **No publicar puertos**: solo el proxy compartido usa 80/443.
- Conectarse a la red externa `proxy` y declarar el dominio con etiquetas `caddy`.
- Base de datos propia en red interna, invisible para los demás proyectos.
- **Límites de memoria y CPU** en cada contenedor.
- Vivir en `/srv/gestion-rh`.

### 12.2 Dominio — `gestion-rh.modaldevj.com` (D30; antes `gestion-rh.duckdns.org`)

- En el panel de DuckDNS, apuntar `gestion-rh` a la **IP fija** del VPS (no hace falta el script de actualización periódica).
- El proxy compartido obtiene y renueva el certificado HTTPS automáticamente al leer la etiqueta `caddy: gestion-rh.modaldevj.com`.
- Un solo dominio: las pruebas se hacen **en local** (D26).

### 12.3 Servicios (`deploy/docker-compose.yml`)

| Servicio | Imagen | Detalle |
|---|---|---|
| `db` | `postgis/postgis:17-3.5` | Volumen `db`; healthcheck; sin puertos; `shared_buffers=256MB` acorde a su límite de **1 GB / 1,5 CPU** |
| `web` | propia (`python:3.12-slim-bookworm` + GDAL) | gunicorn (3 workers); `collectstatic` en la imagen, `migrate` al arrancar; volumen `media`; healthcheck en `/salud/`; redes `interna` + `proxy`; etiquetas `caddy`; límite **768 MB / 1,5 CPU** |

Versiones exactas fijadas en los archivos (nunca `latest`).

### 12.4 Configuración y secretos

- `deploy/.env` (no se versiona): `DOMINIO`, `POSTGRES_DB/USER/PASSWORD`, `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`. `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS` se derivan de `DOMINIO` en el compose.
- `deploy/.env.example` documentado en el repositorio.

### 12.5 Flujo de despliegue

1. El usuario inicia el git en `gestion-rh/`, lo sube a GitHub y lo clona en el VPS (`/srv/gestion-rh`) por SSH.
2. En el VPS: `cd /srv/gestion-rh/deploy && cp .env.example .env` (completar) → `docker compose up -d --build`.
3. Migraciones al arrancar `web`; estáticos ya recolectados en la imagen.
4. Actualizar: `git pull && docker compose up -d --build`. (Deploy automático por GitHub Actions, como en el proyecto de ejemplo: opcional a futuro.)

### 12.6 Respaldos

- **Servidor de Windows: hecho (D35)**, ver §12.0. Restaurar: `gestion-rh/deploy/windows/LEEME.md`.
- VPS: sin respaldo automático (ya no guarda datos reales). Si volviera a usarse: servicio `backup` con `pg_dump` diario + `media`, copia fuera del VPS y restauración probada.

### 12.7 Ambientes

| Ambiente | Dónde | Uso |
|---|---|---|
| Desarrollo y pruebas | Esta PC, `D:\Gestion SDMAyRH\gestion-rh`, `runserver 8001`, base `gestionrh` (PostgreSQL 17, 5433) | Programar y probar; QGIS se conecta a `localhost:5433` |
| Producción | Esta PC, `C:\GestionRH`, servicios de Windows, base `gestionrh_prod` — `https://172.16.34.58/` (D34) | Uso real, solo red local por ahora |
| VPS | `gestion-rh.modaldevj.com` (Docker) | Sin datos reales (D34) |

---

## 13. Plan de trabajo por fases

Cada fase termina con un **criterio de aceptación** verificable. Las fases 0–8 completan la migración; luego la ficha técnica (D16) y Licencias.

### Fase 0 — Preparación ✅ (código) · ⬜ (usuario)
- ✅ Estructura del proyecto en `gestion-rh/` (§5.4), `.gitignore`, `.gitattributes`, `.dockerignore`, `.env.example`.
- ⬜ Usuario: iniciar git, subir a GitHub, apuntar DuckDNS a la IP del VPS.
- **Aceptación**: repositorio en GitHub; `gestion-rh.duckdns.org` resuelve a la IP del VPS.

### Fase 1 — Docker y proyecto base ✅ local · 🔶 Docker (falta el primer build)
- ✅ `Dockerfile` con GDAL; `deploy/docker-compose.yml` (VPS compartido) + `docker-compose.local.yml` (PC).
- ✅ Django 5.2.8 con PostGIS, admin, WhiteNoise, settings por variables de entorno, vista `/salud/` (verifica base + PostGIS) usada por el healthcheck.
- ✅ Verificado sin Docker (con GDAL/GEOS de QGIS): `manage.py check --deploy` sin errores, `collectstatic` OK, sin migraciones pendientes; los YAML de compose son válidos.
- ⬜ Falta: levantarlo con Docker Desktop en la PC y en el VPS.
- **Aceptación**: `docker compose up` levanta todo; `/salud/` responde `{"estado":"ok","postgis":...}`; `/admin` accesible; QGIS se conecta a `localhost:5433`; en el VPS, `https://gestion-rh.duckdns.org/salud/` responde y `web` figura `healthy`.

### Fase 2 — Territorio ✅ (verificado en la base local)
- ✅ `herramientas/preparar_municipios.py`: shp → `src/territorio/datos/municipios.geojson` (EPSG:4326, UTF-8, correcciones §4.2), 1,7 MB.
- ✅ App `territorio`: `Region`, `Provincia`, `Municipio`; geometría de provincia/región **derivada** (unión + eliminación de huecos < 5 km²); departamento calculado y cacheado.
- ✅ Comando `cargar_limites` (idempotente; el entrypoint lo corre con `--si-vacio` en Docker).
- ✅ API `/territorio/<municipios|provincias|regiones|departamento>.geojson?z=` simplificada por zoom (0,02–0,7 MB, < 1 s).
- ✅ Admin: municipios editables (recalcula agregados al guardar); provincias/regiones solo lectura.
- **Resultado verificado**: 48 municipios, 16 provincias, 5 regiones; Totora en Carrasco (Carrasco = 6 municipios); Raqaypampa TIOC sin código INE (pendiente del oficial); Villa Tunari `031003`; Chapare con municipios en Metropolitana y Trópico; provincias y departamento **sin huecos**; área (geodésica, PostGIS geography) **63.360 km²** sumando municipios y **63.383 km²** el departamento con los huecos cerrados.
- Pendiente: código INE oficial de Raqaypampa; tildes en algunos nombres del shp (Chimore, Entre Rios, Tapacari…) — se corrigen desde el admin.

### Fase 3 — Núcleo, usuarios y catálogos ✅ código y pruebas · ⬜ regenerar la base local
- ✅ **Usuario propio** (`core.Usuario`, con `unidades` y `municipios` asignados) — definido ahora porque Django no permite cambiarlo después sin rehacer la base.
- ✅ Catálogos con clave normalizada única (sin tildes/mayúsculas/signos) y detección de parecidos: `Unidad`, `TipoFuente`, `TipoDocumento`, `TipoEvento`, `Entidad` (+ municipio para GAM), y `Persona`. Datos iniciales: 7 unidades (hojas UD_* del sistema anterior) y 3 tipos de fuente.
- ✅ API para selectores con alta en línea: `GET/POST /catalogos/<catalogo>/` (201 creado · 200 ya existía · 409 hay parecidos → confirmar · 403 sin permiso).
- ✅ Admin: al crear un valor parecido pide confirmar; duplicado exacto rechazado.
- ✅ 5 roles como grupos con permisos declarados en `core/roles.py`, sincronizados solos tras cada `migrate`.
- ✅ Alcance (`core/alcance.py`): `filtrar(qs, usuario, campo_unidad, campo_municipio)` — toda vista/exportación futura pasa por ahí.
- ✅ Auditoría con `django-simple-history` (catálogos, personas, usuarios, municipios) registrando el usuario de cada cambio.
- ✅ Login propio (`/ingresar/`), salir. (Desde 2026-11-04 `/` redirige a la página principal según el rol; la antigua página de inicio con rol y alcance se quitó.)
- ✅ 19 pruebas automáticas (`core/tests.py`) pasando; la cadena de migraciones se aplicó completa sobre una base vacía.
- Movido a Fase 6: `Documento` y `Evento` (bitácora) cuelgan de `Proyecto`, que aún no existe.
- Limitación conocida: la detección de parecidos no reconoce abreviaturas ("Cbba" ≠ "Cochabamba").
- **Aceptación**: crear usuarios de cada rol; un encargado municipal solo ve su municipio; un catálogo nuevo se crea desde un formulario y detecta parecidos.

### Fase 4 — Primer despliegue en el VPS 🔶 → **superada por D34** (el VPS ya no guarda datos reales; producción en la PC, §12.0)
- 2026-10-21: `db` y `web` healthy; el proxy compartido ve la etiqueta y la red. El certificado falló porque DuckDNS tenía otra IP (200.119.209.130); ya corregida a 169.58.97.170 — Caddy reintenta solo cada 6 h.
- Corregido en el camino: el healthcheck devolvía 400 (faltaba `127.0.0.1` en `ALLOWED_HOSTS`).
- 2026-10-28: el certificado real se obtuvo (vence ~2027-01-19, emitido ~2026-10-21). **Hallazgo**: desde la red de la Gobernación el sitio no se puede abrir — el firewall FortiGuard bloquea la categoría **"Dynamic DNS"** (todo `*.duckdns.org`, también TiendaClick y Centralizador) y además intercepta el HTTPS con su propio certificado. No es un problema del VPS ni de la app. Ver Pendientes §15.
- Clonar en `/srv/gestion-rh`, `.env`, `docker compose up -d --build` (§12.5). Sin respaldo automático (D24).
- **Aceptación**: `https://gestion-rh.duckdns.org` accesible con login; la base no es accesible desde internet ni desde los otros proyectos; consumo dentro de los límites (`docker stats`).
- Las pruebas de cada fase se hacen en local; al VPS se sube lo ya probado (D26).

### Fase 5 — Visor tipo ArcGIS ✅ (2026-10-21) — `/visor/`, página de entrada tras el login
- ✅ App `visor`: pantalla completa con cinta (7 pestañas: Mapa, Selección, Edición, Datos, Análisis, Reportes, Administración), panel de filtros y capas, mapa, panel de ficha, tabla de atributos y barra de estado (coordenadas WGS84 + UTM 19S/20S automática, escala, mapa base, usuario). Cinta declarativa (`static/visor/js/app.js`); botones habilitados según permisos.
- ✅ Mapas base gratuitos y sin clave en `settings.MAPAS_BASE`: OpenStreetMap, OpenTopoMap, **Satélite 2025 (Sentinel-2 cloudless de EOX, 10 m, CC BY-NC-SA)** y Satélite detallado (Esri). 2026-11-25: se quitaron CARTO claro/oscuro (ahora piden clave de API).
- ✅ Navegación: acercar/alejar, extensión total, vista anterior/siguiente, marcadores espaciales (por usuario, en el navegador).
- ✅ Capas (TOC): proyectos por unidad con color, cantidad, opacidad y zoom; límites (departamento, regiones, provincias, municipios) simplificados según el zoom. 2026-11-25: límites más gruesos; **paleta de colores** y **relleno transparente** por capa; en regiones, provincias y municipios, **elegir cuáles se ven**; se recuerda en el navegador.
- ✅ Filtros por unidad, estado, municipio, gestión y texto — afectan a la vez mapa y tabla. 2026-11-25: **selección múltiple con buscador propio** en cada lista (también en Reportes); **gestión** como lista de los años con datos; casilla **«Relleno transparente en lo filtrado»** (rellena los municipios de los proyectos filtrados).
- ✅ 2026-12-02: pestaña Administración → grupo **Licencias ambientales** (Trámites, Configuración) para el superusuario y los roles de licencias que entren al visor.
- ✅ Tabla de atributos sincronizada con el mapa (selección en ambos sentidos, orden, búsqueda); totales por subconsulta (el dinero no se duplica, D10).
- ✅ Selección por clic (Ctrl suma), por rectángulo (arrastrando), por ubicación (municipio); zoom a selección.
- ✅ Identificar: ficha del proyecto (avance físico/financiero, financiamiento, último evento, indicadores, documentos descargables, enlace a editar) o del límite.
- ✅ Medir distancia y área (geodésico), ir a coordenada (WGS84 / UTM 19S / UTM 20S).
- ✅ **Edición (D23)**: dibujar a mano punto, varios puntos seguidos, línea o polígono (Leaflet-Geoman); punto por coordenadas; editar forma/tipo/nombre; eliminar. Valida tipo de elemento, unidad y que caiga en el departamento; completa los municipios del proyecto desde sus geometrías.
- ✅ API `/visor/api/…` con alcance por usuario; 10 pruebas automáticas (47 en total).
- ✅ Probado en Edge real (automatizado): recorrido completo sin errores de JavaScript, repetido 3 veces. Correcciones salidas de esa prueba: puntos dibujados encima de los polígonos (si no, quedaban tapados), selección por rectángulo arrastrando, recuadro de foco, desborde de la barra de estado.
- Pendiente (fases siguientes): Importar/Exportar (Fase 7), Resumen y alertas (Fase 8), Ficha técnica (Fase 10). "Cortar" geometrías no se incluyó.

### Fase 6 — Proyectos ✅ modelo, admin y pruebas (2026-10-21) — adelantada antes de la Fase 5 (el visor necesita datos)
- ✅ App `proyectos`: `Proyecto` (código legible `RIE-2026-0001`, municipios N:M, borrado lógico), `Financiamiento` + `Desembolso` (exceso pide confirmación), `Avance` (físico; el financiero se calcula), `ProyectoMaterial`, `Medicion` (línea base / meta / seguimiento, con desagregación), `Geometria` (varias, con `TipoElemento`; valida tipo, unidad y que caiga en el departamento), `Evento` (bitácora: fija el estado, también al borrarse), `Documento` (opcional, descarga protegida), `DetalleResiduos`, `DetalleForestacion`.
- ✅ Catálogos nuevos: globales (`EstadoProyecto`, `Indicador`, `Desagregacion`, `Material`, `Proposito`, `TipoPlanta`) y **por unidad** (`Programa`, `TipoProyecto`, `TipoElemento`: mismo nombre permitido en unidades distintas). Todos ampliables en línea por la API `/catalogos/` (los por unidad piden `unidad`).
- ✅ Interfaz provisoria en la Administración: proyecto con todo en una página, geometrías **dibujadas sobre OpenStreetMap**, valores calculados a la vista, municipios completados desde las geometrías si se dejan vacíos; páginas propias de Medición/Bitácora/Documento para el encargado municipal. Todo filtrado por alcance.
- ✅ `/media/…` ya no es público: cada descarga verifica permiso y alcance.
- ✅ Roles: técnico edita proyectos de sus unidades (sin borrar el proyecto); encargado municipal solo ve y carga mediciones, bitácora y documentos de sus municipios; consulta ve todo. Una entrada específica en `roles.py` reemplaza al comodín.
- ✅ 36 pruebas automáticas (core + proyectos) pasando; migración aplicada en la base local.
- Pendiente para la Fase 5 (visor): dibujo avanzado con Geoman (varios puntos seguidos, por coordenadas), tabla de atributos sincronizada con el mapa.
- **Aceptación**: crear un proyecto de riego en 2 municipios dibujando a mano una toma (punto), dos cámaras (varios puntos seguidos), el área de riego (polígono) y el canal (línea); registrar compromisos de 3 entidades y 2 desembolsos; ver el avance financiero calculado; subir y descargar un documento; el encargado municipal registra una medición de producción.

### Fase 7 — Importación y exportación ✅ (2026-10-28) — `/importar/`, y Datos → Importar / Plantillas / Exportar en el visor
- ✅ Una sola definición por tabla (`importador/esquemas.py`) de la que salen plantilla, importación y exportación: 22 tablas (proyectos, municipios de proyectos, financiamientos, desembolsos, avances, materiales, mediciones, bitácora, geometrías, entidades, personas y 11 catálogos).
- ✅ Plantillas Excel con hojas Instrucciones / Datos / Listas y listas desplegables (proyectos visibles, municipios, catálogos); claves naturales en vez de IDs.
- ✅ Importación Excel/CSV en dos pasos: **validar** (se ensaya todo y se deshace; errores por número de fila; Excel de errores descargable) y **confirmar** (todo o nada). Acepta "1.234,56", fechas dd/mm/aaaa, CSV con «;» y Windows-1252. Opción de crear al vuelo valores de catálogo simples (con sugerencia de parecidos si no).
- ✅ Importación espacial KML / KMZ / GeoJSON / SHP en .zip: vista previa en mapa, tipo de elemento por forma (filtrado por la unidad del proyecto), atributo para el nombre; multi-geometrías separadas; altura del KML descartada; sistema elegible si el archivo no lo trae (WGS84, UTM 19S/20S, Lambert de los planos). Destino alternativo: **actualizar límites municipales** (solo administración).
- ✅ Cada importación queda registrada y **se puede revertir**: lo creado se borra, lo modificado vuelve a su versión anterior (historial), y no se revierte si alguien lo modificó después.
- ✅ Exportación Excel (una hoja por tabla, nombres en vez de IDs, mismos filtros/selección del visor, reimportable "ida y vuelta" sin cambios), GeoJSON y KML.
- ✅ Alcance y permisos en todo: cada usuario solo carga/exporta lo de su alcance y las tablas que su rol permite.
- ✅ 20 pruebas automáticas nuevas (67 en total) y recorrido en Edge real sin errores de JavaScript. Corregido en el camino: importar varias geometrías completaba los municipios solo con la primera.
- Dependencia nueva: `openpyxl==3.1.5` (en el VPS hace falta `--build`).
- **Aceptación**: importar un KML con puntos y polígonos a un proyecto; descargar la plantilla de Desembolsos, rellenarla usando códigos de proyecto y nombres de entidad, e importarla; ver el reporte de errores de una plantilla mal llenada; exportar proyectos a Excel y comprobar que no aparece ningún ID de FK; revertir una importación completa; actualizar un límite municipal desde un GeoJSON.

### Fase 8 — Resumen, gráficas y alertas ✅ (2026-10-28) — **cierra la migración**
- ✅ App `reportes`, página `/reportes/` (y en el visor: Análisis → Tarjetas y gráficas / Alertas; Reportes → Por municipio / Por fuente), con los mismos filtros del visor guardados en la URL (compartible).
- ✅ Tarjetas: proyectos, comprometido, desembolsado, saldo, avance financiero, avance físico ponderado por monto, municipios abarcados, proyectos cerrados.
- ✅ Agrupado con gráfica y tabla por municipio, provincia, región, unidad, estado, programa, tipo, gestión, fuente o entidad. **Montos sin duplicar (D10)**: por geografía un proyecto mancomunado aparece en cada municipio, pero el total se calcula sobre proyectos distintos y la página lo advierte; por municipio se muestra además el **aporte municipal** (contraparte del GAM).
- ✅ Curva S mensual (físico ponderado vs financiero acumulado), indicadores antes/meta/después (último valor por proyecto) y **alertas**: plazo vencido, sin avance registrado / reciente (90 días), pagado por delante de lo ejecutado (brecha ≥ 25 puntos), desembolsado mayor a lo comprometido, cerrado sin medición de seguimiento. Umbrales ajustables en `settings.ALERTAS`.
- ✅ Estados con marca **"es final"** (Concluido, De baja) para que los cerrados no generen alertas de plazo/avance.
- ✅ Reporte descargable en Excel (agrupación + resumen + indicadores + alertas).
- ✅ Paridad: filtros **Región → Provincia → Municipio en cascada** en visor y reportes (el Motor SIG los tenía).
- ✅ 13 pruebas nuevas (80 en total) y recorrido en Edge sin errores; corregido en el camino: choque de estilos que separaba las tarjetas.

#### Paridad con el Motor SIG (`Version appscript/`)

| Motor SIG | Sistema nuevo | Estado |
|---|---|---|
| Tabla dinámica por unidad (DataTables) | Tabla de atributos del visor, sincronizada con el mapa | ✅ |
| Filtros en cascada (`SEL`) | Unidad, estado, región → provincia → municipio, gestión, texto (visor y reportes) | ✅ (programa/tipo: por agrupación en reportes, no como filtro) |
| Tarjetas SUM/AVG | Tarjetas de reportes | ✅ |
| Gráficas BAR/PIE de conteo | Gráfica agrupable por 10 dimensiones, con montos además de conteos (deuda que tenía el Motor SIG) | ✅ mejorado |
| Popup del registro en el mapa | Identificar → ficha completa | ✅ mejorado |
| Capas base municipios/provincias/regiones (Drive) | Límites desde PostGIS, simplificados por zoom | ✅ |
| Capas de datos por unidad (prender/apagar, filtros) | TOC por unidad con opacidad y zoom + filtros | ✅ |
| CRUD de registros (formulario dinámico) | Administración + importación por plantillas | ✅ (formulario dentro del visor: no) |
| CRUD de geometrías (dibujar, editar, eliminar, vincular) | Edición del visor (Geoman), por coordenadas, KML/GeoJSON | ✅ mejorado |
| Borrado lógico (`ELIMINADO`) | `Proyecto.eliminado` + historial de auditoría | ✅ |
| Indicador de carga / errores | Avisos del visor | ✅ |
| Confirmaciones SweetAlert | Diálogos del navegador | ⚠️ más simples |
| Reportes / PDF (pendiente en el Motor SIG) | Reporte Excel, imprimir mapa; ficha técnica en Fase 10 | 🔶 PDF en Fase 10 |
| Documentos adjuntos (nunca portado) | Documentos opcionales con descarga protegida | ✅ nuevo |
| Usuarios y roles (inexistente) | 5 roles + alcance por unidad/municipio + auditoría | ✅ nuevo |

### Carga de datos existentes (D27) ✅ base local (2026-10-28, revisada 2026-11-04)
- Script reproducible `Migracion/scripts/migracion.py` (+ `fuentes.py`): lee las fuentes reales de `Migracion/Datos reales`, escribe las planillas llenas en `Migracion/Plantillas/Migracion automatica/` (00–08 catálogos, 10 proyectos, 20–29 datos) y las importa con el mismo motor de `/importar/` (validar → aplicar, reversibles). Se puede volver a correr: no duplica. Informe con decisiones y casos dudosos: `Migracion/INFORME_MIGRACION.md`.
- **313 proyectos**: Riego Motor SIG 111 (Centralizador + coordenadas del V3, sin 3 duplicados), Programa Seguridad Alimentaria 117 (tanques 2024 cruzados con los «alcances» 2025, geomembranas, tuberías, UGR 2026), pozos 6, residuos sólidos 53, forestación 2025-2026 13 (uno por municipio, desglose por especie), Plan de forestación 2026-2031 13. Más 272 financiamientos (sin duplicar dinero), 150 desembolsos, 54 avances, 47 materiales, 469 mediciones, 201 eventos, ~500 geometrías y los detalles de residuos y forestación.
- **Importado a mano por el usuario** (`Plantillas/Para importar a mano`, con LEEME): bitácora de pozos, KML de Llauquenquiri, GeoJSON del plan en Pocona y Tolata. El 2026-11-04 se revirtieron y rehicieron las tres importaciones de mapa (habían quedado sin nombre y con los polígonos como «Área de riego»); el importador ahora sugiere solo el atributo `Name`/`nombre`.
- **Corregido el 2026-11-04**: Raqaypampa 2025-2026 recibe 7 puntos del cuadro de su informe (Scan_0023); 4 sitios de Vila Vila del Plan que el KML había unido en «polígonos» se cargan como 11 puntos (se borraron los 3 polígonos falsos).
- **Sin resolver (necesitan confirmación de la oficina)**: Albarrancho (aporte GAM de Bs 4.201 M en un proyecto de Bs 106 M; se omitió), tanque Sikimira (1,7 km fuera del límite departamental), tanque Juntutuyu (coordenada inválida), 67 proyectos de Seguridad Alimentaria sin estado, ningún documento PDF adjunto todavía.

### Ajustes de uso (2026-11-04)
- Reportes: tarjetas con montos en millones («1.142,2 M») y el monto exacto debajo y en el tooltip (antes se salían del recuadro).
- Visor: al abrir la ficha del proyecto (doble clic en la tabla) la página ya no se sale de la pantalla (columna central `minmax(0, 1fr)`, panel derecho a lo sumo 32 % del ancho).
- Filtro **Programa** en visor, reportes, exportación y ficha técnica.

### Edición del proyecto dentro del visor ✅ (2026-11-18, D33)
- «Editar proyecto» (panel del proyecto, desde el mapa o la tabla) y «Nuevo proyecto» **ya no van a /admin**: ocultan el mapa y muestran en su lugar la página del proyecto con pestañas — datos generales (con la situación calculada), financiamiento + desembolsos, avance físico, materiales, mediciones, bitácora (cambia el estado), documentos (subir y descargar), geometrías (nombre, tipo, eliminar; «Editar en el mapa» vuelve al mapa con esa geometría en edición), detalle de residuos o forestación según la unidad, e **historial de cambios** del proyecto y de todo lo que cuelga de él.
- Cada pestaña se guarda por separado con las mismas validaciones del modelo y los permisos del rol (el encargado municipal ve todo y edita solo mediciones, bitácora y documentos). «Volver al mapa» conserva filtros y selección y recarga los datos.
- 101 pruebas pasando; verificado en Edge con los datos reales.

### Editor de geometrías ✅ (2026-11-25)
Hecho: herramientas Mover puntos / Agregar puntos (inserta en el borde más cercano) / Quitar puntos (con clic, sin borrar la forma entera al llegar al mínimo) / Mover todo (arrastrar o por coordenada del centro, desplazando en metros); tabla de vértices numerados con edición, insertar, borrar y pegado desde Excel; números de vértice en el mapa; área y perímetro en vivo; deshacer / rehacer. Antes solo se podían arrastrar vértices: borrar era con clic derecho (sin indicarlo) y, al bajar del mínimo, la librería eliminaba el polígono entero. Verificado en Edge sin guardar. Etiquetas por vértice: **bastan los números** (decidido 2026-12-02; no se guardan nombres ni notas por vértice).

#### Plan original (2026-11-18)
Hoy «Editar / eliminar» solo arrastra vértices (agregar o quitar puntos existe en Leaflet-Geoman pero sin explicar: arrastrar los puntos intermedios, clic derecho en un vértice). Plan, todo en el visor:
- Acceso desde el panel del proyecto (lista de sus geometrías con «Editar» y «Zoom»).
- Herramientas: **mover puntos**; **agregar puntos** (cada clic se inserta en el borde más cercano y el polígono crece; en líneas, al inicio o al final); **quitar puntos** (clic en el vértice, sin bajar de 3 en polígonos ni de 2 en líneas); **mover todo** (arrastrar, o escribir la coordenada del nuevo centroide en WGS84 / UTM 19S / 20S); **tabla de vértices** numerados (V1, V2…) con coordenadas editables, insertar, borrar y pegar desde Excel; **etiquetas** (nombre de la geometría en el mapa y números de vértice al editar); **deshacer / rehacer**; área y perímetro en vivo.
- Guardar con las validaciones de hoy (sin cruces, dentro de Cochabamba, mínimo de puntos). Pendiente de confirmar: si «etiquetas» incluye nombre o nota por cada vértice (requiere guardar datos por vértice).

### Fase 9 — Producción 🔶 en curso (servidor en la red de la Gobernación desde 2026-12-07, D34)
- ✅ **Servidor**: esta PC con servicios de Windows (waitress + Caddy + PostgreSQL 17), HTTPS, firewall solo para la red local, arranque automático, respaldo diario (§12.0). Scripts en `gestion-rh/deploy/windows/`.
- ✅ **Endurecimiento ya hecho** (commit «Correcciones de seguridad»): cabeceras (HSTS, nosniff, X-Frame-Options, Permissions-Policy, CSP), bibliotecas JS servidas localmente (`static/vendor`), contraseñas de 12 caracteres, límite de intentos de ingreso, sesión de 12 h, validación del contenido de los archivos subidos, registro de accesos con IP real, verificación en dos pasos opcional (D36), `check --deploy` sin errores.
- ⬜ **CSP**: sigue en modo informe (`DJANGO_CSP_SOLO_INFORME=1`); revisar la consola del navegador y pasarla a bloquear.
- ⬜ Límites de tamaño de subida y **monitoreo básico** (aviso si el servicio cae o falla el respaldo).
- ⬜ **Certificado de confianza** en las PC (raíz de Caddy o CA interna) y luego `DJANGO_HSTS_SEGUNDOS=31536000`.
- ⬜ **Nombre en el DNS** de Infraestructura (en lugar de la IP) y **abrir a piso 4, planta baja y Wi-Fi** institucional (nota modelo en el anexo A del informe).
- ⬜ Visto bueno del Responsable de Seguridad de la Información (RSI) y consultas a Jurídica (anexo C del informe).
- ⬜ Capacitación.
- **Aceptación**: usuarios reales de las otras oficinas trabajando sin aviso de certificado.

### Respaldos automáticos (D35) ✅ 2026-12-07 en el servidor de Windows
- Diario y antes de cada actualización (§12.0). ⬜ Falta: copia fuera de la PC (`2-servicios.ps1 -CarpetaRed`) y **probar una restauración**.

### Fase 10 — Ficha técnica (D16) ✅ (2026-11-04) — `/reportes/ficha/`; en el visor: Reportes → Ficha técnica, y botón en el panel del proyecto
- **Hallazgo**: la plantilla no es de un proyecto sino de un **programa en una gestión** (Seguridad Alimentaria 2026: 49 reservorios = 29 tanques + 20 UGR, 11 geomembranas con 18.046 m², 32 municipios). Los datos migrados lo reproducen; faltan cemento/fierro 2026, familias de los UGR y el financiamiento (GADC 1.834.440 + municipios 1.834.440).
- **D28**: la ficha se genera sobre un **grupo** (filtros o selección del visor; un proyecto es un grupo de uno), **en conjunto o una por proyecto**. Título y objetivo se escriben al generarla (no se guardan). PDF desde el navegador (Imprimir → Guardar como PDF, una ficha por hoja carta); Excel con el formato de la plantilla (una hoja por ficha).
- Contenido: ubicación política (mapa + provincias y municipios), población (familias/personas: último seguimiento o, si no hay, la meta, marcado), acciones por tipo de proyecto (cantidad, materiales, indicadores, municipios), objetivo, costo por tipo de fuente con % y **montos en letras**, total.
- Nuevo filtro **Programa** (y `tipo`, `ids`) en `consultas.filtrar`: visor, reportes, exportación y ficha.
- Pendiente de datos (no de código): cargar financiamiento y materiales de los programas que se quieran imprimir.

### Fase 11 — Licencias ambientales (área de Fiscalización) 🔶 en curso — 11.1 y 11.2 ✅ (2026-11-23), 11.3 y 11.4 ✅ (2026-12-02), 11.5 ✅ y alertas de 11.6 ✅ (2026-12-14) (plan 2026-11-17, diseño en §11)

Se hace en etapas cortas; cada una se prueba en local y se sube al VPS ya probada (D26).

| Etapa | Contenido | Aceptación |
|---|---|---|
| **11.1 Modelo, roles y configuración** ✅ | App `licencias`: AOP (+ municipios), TipoDocumentoAmbiental, **Categoria** (lista libre con días), TipoIngreso, Tramite (+ texto original, historial, papelera), Equivalencia, ConfiguracionLicencias, Feriado; roles «Administrador de licencias» y «Funcionario de licencias» con alcance separado de proyectos; `/licencias/configuracion/` | El administrador de licencias crea una categoría con 10 días y cambia las columnas del funcionario sin entrar a la administración de Django; no ve el visor |
| **11.2 Tabla principal y Excel** ✅ | `/licencias/` con pestañas, filtros, búsqueda, paginación del servidor, columnas por rol (funcionario = las de la app actual) y por usuario, resaltado de vencidos, **descarga en Excel**; `pagina_inicio` y barra solo de licencias | Un funcionario entra directo a su tabla, filtra, oculta columnas y lo encuentra igual al volver; descarga lo filtrado |
| **11.3 Formularios, ficha de AOP y papelera** ✅ | Agregar / editar trámite (AOP al vuelo, sugerencias de técnico y legal, número de folder editable con aviso de repetidos, enlace a proyecto), papelera y restaurar, ficha de AOP | Registrar un reingreso de una AOP existente sin duplicarla; corregir un número de folder y ver el cambio en el historial |
| **11.4 Fila «Pegar desde Excel» + importar** ✅ | Fila de ingreso **sobre la tabla** (§11.7; IRAP o consulta) revisada en el servidor; importación de planillas y «Descargar todo» solo para el administrador, sobre `importador.Importacion`/`Cambio` (reversible) | Pegar 50 filas copiadas de Excel, ver en rojo las que tienen errores y en amarillo los valores no configurados, corregir y guardar; revertir la carga |
| **11.5 Carga de la planilla + revisor** ✅ | La carga ya se hace desde «Importar» (11.4: guarda **todo el texto original**, fechas resueltas con «Mes_Ingreso», «SI-REC…» → entregado + fecha + número, varios municipios por celda); falta la configuración inicial con los valores encontrados (sin días). `/licencias/revision/` y `revisar_licencias` (§11.6) para que el área asigne variantes y complete días | Las 1.016 + 251 filas cargadas y reversibles; el revisor muestra «Cbba» (45) sugerido como Cochabamba y al asignarlo se corrigen los 45 |
| **11.6 Alertas y resumen** 🔶 alertas ✅, falta el resumen | `/licencias/alertas/` y contador en la barra (vencidos, por vencer, IMA anual no presentado, datos por revisar); `/licencias/resumen/` (ingresos por mes, pendientes por técnico, observados) | Con «CAT 4 = 10 días» configurado, aparecen los trámites CAT 4 que pasaron los 10 días |
| **11.7 Vínculo con proyectos** | Trámites en el panel del proyecto del visor (nombre, tipo, categoría, estado) y en la ficha técnica | Un proyecto de Riego muestra sus 2 trámites con su estado |

**Hecho en 11.1–11.2 (2026-11-23)**: app `licencias` (AOP con varios municipios, tipo de documento, categoría con días, tipo de ingreso, trámite con texto original, equivalencia, feriado, configuración, columnas por usuario) con historial; roles «Administrador de licencias» y «Funcionario de licencias» — el «todo» del Administrador de proyectos ahora **excluye** la app de licencias (`core/roles.py`, `APPS_SEPARADAS`); `pagina_inicio` y el visor mandan al personal de licencias a `/licencias/`; la barra muestra solo lo que cada uno ve. `/licencias/configuracion/` y la tabla `/licencias/` con Excel. 115 pruebas pasando.

**Hecho en 11.3 (2026-12-02)** — `licencias/edicion.py`, plantillas `licencias/tramite.html`, `aop.html`, `_campos.html`, `static/licencias/tramite.js`:
- `/licencias/nuevo/` y `/licencias/<id>/`: formulario en tres bloques (AOP · Trámite · Vínculo con proyectos). La AOP se escribe con sugerencias (`/licencias/buscar/?que=aop`); al elegir una existente se llenan sus datos y el trámite queda en esa AOP (**reingreso sin duplicar**; también si se escribe igual con otras mayúsculas o tildes). Si es nueva y se parece a otra (≥ 0,82 con `core.texto.similitud`) se muestran las parecidas para elegirlas o se confirma «es una AOP distinta». Representante y consultor por nombre (persona existente o nueva); el teléfono va al consultor (o al representante), como en la tabla. Técnico y legal con sugerencias de los nombres ya usados. Listas solo con valores activos (más el que ya tenga el trámite).
- **Número** editable; al guardar avisa si otro trámite tiene el mismo y la página lo lista. **Historial** de cada trámite con «campo: antes → después».
- El funcionario solo ve —y por lo tanto solo cambia— las columnas que le habilitó el administrador; lo oculto queda igual al guardar.
- **Ficha de la AOP** `/licencias/aop/<id>/`: sus trámites (con las columnas del usuario), sus datos editables (valen para todos sus trámites; no permite el mismo nombre que otra AOP), aviso de AOP parecidas, «Nuevo trámite de esta AOP» e historial.
- **Papelera**: enviar y restaurar (`/licencias/<id>/eliminar|restaurar/`, POST) solo con permiso de borrar (Administrador de licencias); un trámite en la papelera no se edita y el funcionario no lo ve.
- Tabla: botón «+ Nuevo trámite» y clic en la fila para abrir el trámite.
- 12 pruebas nuevas (`licencias/tests_edicion.py`); **127 pasando**. Verificado en Edge con la base local sin guardar nada.

**Hecho en 11.4 (2026-12-02)** — `licencias/carga.py` (conversión y guardado comunes), `licencias/importacion.py`, `static/licencias/pegar.js`, plantillas `licencias/importar.html` e `importacion.html`:
- **Fila para pegar sobre la tabla** (pedido del área 2026-12-02: no en otra página): se elige Trámite (IRAP) o Consulta de categoría y se pega la fila de la planilla del CD tal como se copia (columnas A:L desde ID; el N.º de folder lo propone el sistema). Parte el portapapeles de Excel (celdas entre comillas con saltos de línea; varios representantes → «A / B»), agrega filas, revisa sola al pegar y marca cada celda en rojo o amarillo con sugerencias (también abreviaturas: «Cbba» → Cochabamba) y AOP parecidas («es esta» / «es nueva»). Guardar crea una importación `licencias:<destino>` con lo pegado como archivo → **reversible**. Corrige los defectos de la grilla de la app (§11.7).
- **Importar** (solo administrador; el botón no aparece al funcionario): Excel → hoja → columna por columna a qué campo va (por encabezado, editable) → revisión → importar; reconoce la planilla de la app anterior y la descarga «Descargar todo». En lote, una fecha de resultado o recepción imposible no descarta la fila (queda vacía, con su texto). Prueba en seco sobre `RECEPCIÓN UCyFA.xlsx` con la base local: **1.016 + 251 filas válidas**, unas 390 fechas con día y mes invertidos corregidas, avisos esperados (categorías aún sin configurar, «Cbba», «REIGRESO»…).
- Columna nueva **Correo del representante** (tabla, Excel y fila de pegado).
- **Usuarios con dos accesos**: rol en proyectos (visor) y/o rol en licencias; cada uno entra directo a lo suyo. El Administrador de licencias gestiona solo usuarios de licencias.
- 23 pruebas nuevas (`licencias/tests_carga.py`), **150 pasando**. Verificado en Edge con la base local: pegado y revisión, sin guardar nada.

**Hecho en 11.5 (2026-12-14)** — `licencias/revision.py`, vista `/licencias/revision/` (solo Administrador de licencias; botón «Revisión de datos» en la tabla), plantilla `licencias/revision.html`, comando `revisar_licencias`:
- Secciones: **Categoría / resultado**, **Tipo de documento**, **Tipo de ingreso**, **Municipio**, **Técnico**, **Legal** y **Controles**. Cada una agrupa los textos originales que no coinciden con la configuración (normalizados: «OBS.», «Obs» y «obs» son un solo grupo) con la cantidad de trámites y sugerencias (parecidos y abreviaturas: «Cbba» → Cochabamba).
- **Asignar** un texto a un valor existente o **Agregar como valor nuevo** guarda una `Equivalencia` (las cargas futuras lo reconocen solas) y corrige en bloque todos los trámites con ese texto, con historial (motivo «Revisor de datos»). «Ya coincide» asigna de una vez los textos que hoy ya tienen valor configurado. Municipio: agrega el municipio a las AOP. Técnico y legal: **Unificar** variantes del nombre.
- **Controles** (solo lectura): categorías sin días, N.º de folder repetido en la misma pestaña y año, fechas futuras, mes de ingreso distinto al de la fecha.
- **Decisión**: no se agregó un campo «Resultado» aparte; «OBS.», «IMA», «DAA» y «CAT 4» son valores de la lista «Categoría / resultado» (ya prevista así en 11.1), cada uno con sus días y «es final».
- Base local: 189 textos de categoría (29.454 trámites), 174 de tipo de documento (8.933), 41 de tipo de ingreso (167), 178 de municipio (1.726); 220 nombres de técnico y 94 de legal por revisar; 103 números de folder repetidos. Cada sección se arma en 0,1–2 s.
- Sin migraciones. 11 pruebas nuevas (`licencias/tests_revision.py`), **200 pasando**.

**Hecho en 11.6 — alertas (2026-12-14)** — `licencias/alertas.py`, vista `/licencias/alertas/` (ambos roles; botón «Alertas» en la tabla y en la barra con un contador), plantilla `licencias/alertas.html`:
- Pestañas **Vencidos** (días de atraso), **Por vencer** (faltan ≤ «días de aviso»), **Documento anual no presentado** (AOP con un tipo «Anual» —IMA, IAA— presentado el año pasado y todavía no este año) y **Datos por revisar** (solo administrador; enlace al revisor). Filtro por año de presentación y técnico; **Descargar Excel** con las tres listas. El funcionario ve solo sus columnas.
- **Decisión — trámite superado**: no alerta un trámite al que siguió otro de la **misma AOP y el mismo tipo de documento** (o sin tipo en alguno). En la planilla, 10.378 de los 13.717 «OBS.» tienen un trámite posterior (casi siempre el reingreso); sin esta regla las alertas se llenaban de casos resueltos. La tabla principal y la página del trámite aplican la misma regla al resaltar.
- Contador de la barra (vencidos + documentos anuales) en caché 5 min; se borra al guardar trámites, categorías, feriados, tipos de documento o la configuración, y después de una asignación en el revisor.
- Base local con «Observado = 30 días desde el resultado» y «CAT 4 = 10 hábiles» (prueba en una transacción deshecha): 5.786 vencidos (0,12 s), 440 AOP sin IMA de este año, 19.827 trámites por revisar; la página tarda 0,3 s y el Excel 1 s.
- Falta de 11.6: `/licencias/resumen/` (ingresos por mes, pendientes por técnico, observados).
- 12 pruebas nuevas (`licencias/tests_alertas.py`), **212 pasando**.

**Carga del historial y usuarios (2026-12-02)**:
- `python manage.py cargar_licencias` (misma conversión que Importar, sin el límite de 120 s de la página; cada hoja queda como carga reversible). Base local cargada con `Gestion licencias/Registros actuales/RECEPCIÓN UCyFA.xlsx`: **33.385 IRAP (2016–2026) + 970 consultas**, 14.261 AOP, 10.401 personas; 17 filas sin AOP fuera. Hallazgos: las columnas cambiaron de uso con los años (se reubica el valor si su campo está vacío), ~10.000 fechas con día y mes invertidos, años imposibles (2923, 2919…) quedan vacíos con su texto, el N.º de folder vuelve a 1 cada año. Quedan para el revisor (11.5): **categorías** (ninguna configurada: «OBS.», «IMA», «CD CAT 4», «DAA»…), **tipos de documento** sin configurar (FA, SCD, PASA, FSCD, MA+LASP, CEMA, RAI, EMAP…; 13.565 trámites) y municipios escritos como provincia o abreviados («CARRASCO», «Cbba»). Las hojas Usuarios y Sesiones de la app anterior no se cargan.
- **Usuarios**: contraseña provisoria que pone quien crea el usuario y **cambio obligatorio en el primer ingreso** (y después de un restablecimiento); **restablecer** solo quien lo creó o el superusuario; cada administrador gestiona solo los usuarios que creó; **Administrador de área** (Administrador con unidades: ve solo esas y crea usuarios solo de esas o de una parte). «Cambiar contraseña» y «Salir» en todas las páginas (antes, fuera del visor no había «Salir»).
- **Auditoría de accesos** con las sesiones de Django (`core.Acceso`, `/usuarios/accesos/`): ingresos, salidas, intentos fallidos, cambios/restablecimientos de contraseña, con IP y navegador; sesiones abiertas con «Cerrar sesión».
- **Mi cuenta** (cada usuario completa nombre, apellidos y correo); botón «← volver» visible arriba de cada página (vuelve a la tabla con los mismos filtros); áreas y municipios del formulario de usuario solo con el rol que los usa; aviso de número de folder repetido solo dentro del mismo año y pestaña; sugerencias de personas bajo demanda (la página del trámite pasó de 550 KB a 32 KB).
- 15 pruebas nuevas, **165 pasando**. Verificado en Edge con usuarios temporales (borrados después).

**Sin pendientes bloqueantes** para empezar 11.1 (§11.8): categorías y días los completa el área en Configuración.

- Ya hecho fuera de esta fase (2026-11-04): gestión de usuarios para el Administrador en `/usuarios/`, que reemplaza la vista de usuarios de «Gestión licencias».
- **Aceptación de la fase**: registrar un AOP vinculado a un proyecto, seguir su trámite hasta su categoría final, ver la alerta cuando pasa los días configurados y verlo en el panel del proyecto; un funcionario de licencias entra directo a su tabla sin mapa.

**Nueva línea acordada (2026-12-21): PWA de Licencias.** La web Django actual se conserva para oficina; se añadirá una PWA móvil y API solo para Licencias. El MVP intercambia trámites entre Planta baja y Piso 4 con paquetes cifrados y destinos configurados mediante QR; Piso 3 se incorpora después. Cada sede tiene su propia PC, instalación y base (D37), y los paquetes viajan en una memoria USB institucional (D38). **Descartada el 2026-12-29 (D39)**: Piso 4 y Planta baja comparten un solo servidor web; ver [`docs/plan_licencias_servidor_unico.md`](plan_licencias_servidor_unico.md). El plan y el avance del paso 1 están en `docs/plan_mvp_pwa_licencias.md` (borrado en la Fase 1 de D39; queda en el historial de git). La matriz exacta de campos autorizados por sede y operación queda por acordar antes de habilitar escrituras en la API.

### ⭐ Línea de trabajo especial — Salida cartográfica y reportes de mapa (iniciada 2026-12-03)
Pedido del área: que el mapa sirva **como reporte** (imagen para informes, con su leyenda y estadísticas), no solo para consultar. Es una línea propia que se sigue ampliando.

**Hecho (2026-12-03)** — detalle en `gestion-rh/README.md` → Visor:
- Íconos diferenciados por unidad en los puntos (visor y ficha técnica).
- Leyenda configurable: símbolos, cantidades, sumas de indicadores (Forestación: plantines y área plantada), proyectos por tipo, límites, filtros, «solo lo que se ve en pantalla». API `GET /visor/api/resumen/`.
- Exportar la vista del mapa a PNG con título, leyenda, norte, barra y número de escala, atribución y fecha (×1 / ×2 / ×3).
- Zoom fino: continuo, barra deslizante, nivel escribible y escala 1:N escribible.
- Leyenda con **sumas por municipio** (tabla por capa, medidas a elegir), **agrupada** por provincia, región o en grupos propios editables con subtotales, repartida en **1–4 columnas**; al exportar, leyenda a la derecha o **debajo** del mapa.
- Rellenos transparentes «con proyecto» (de las capas de proyectos encendidas) y «en lo filtrado» (incluido el Texto), pintados en las divisiones de las capas de Límites encendidas: regiones, provincias y/o municipios (en la leyenda y la imagen).
- **Etiquetas de nombres** de regiones, provincias y municipios: panel derecho con tamaño, color, negrita, mayúsculas, halo y «desde el zoom» por nivel; se pueden **arrastrar** («Mover etiquetas») y se recuerda dónde quedó cada una; salen en la imagen exportada. Cubre en parte la idea 2 (falta etiquetar proyectos).
- Imagen exportada **recortada al departamento** (o a las capas encendidas) y con **logotipos institucionales** que se suben, ordenan y cambian desde el propio visor (Reportes → Logotipos; Administrador y Técnico de unidad). Avanza la idea 1 (falta la lámina con marco, rótulo y PDF).
- **Mapas de ubicación** en la imagen exportada (2026-12-04): dos recuadros vectoriales (nítidos a cualquier resolución) bajo la leyenda (o a su derecha si va debajo), lado a lado o uno sobre otro. Cadena País → Departamento → Región/Provincia → Municipio según los filtros de territorio: sin filtro, Bolivia con Cochabamba + Cochabamba por la división elegida (regiones por defecto; provincias o municipios); con región/provincia, esa unidad resaltada; con municipio, su región/provincia resaltada + esa región con el municipio. Rellenas en naranja las unidades con proyectos y en rojo el rectángulo de lo que muestra el mapa. **Exportar imagen de un proyecto, área o punto** (botón en su ficha): encuadra el elemento, pone su nombre de título y los recuadros pasan a ser Cochabamba con su municipio resaltado + el municipio solo con un punto rojo en el sitio (sin el país; si el proyecto abarca varios municipios, Bolivia + Cochabamba). Silueta de Bolivia: `herramientas/preparar_bolivia.py` (desde `planos/Bolivia/Bolivia_Silueta.geojson`, simplificada a 15 KB en `static/visor/datos/bolivia.geojson`); sin departamentos de Bolivia (decisión del usuario: basta Bolivia y Cochabamba). Arreglo: ya no se dibujan las teselas del zoom anterior (salía una tesela gigante y borrosa). Avanza la idea 1.
- Ficha técnica: contorno de los municipios; si el proyecto no tiene ubicación dibujada se encuadra en su municipio (antes mostraba el departamento entero: era el caso del plan de forestación de Pojo, FOR-2026-0614, y de Villa Rivero, FOR-2026-0615, que no tienen geometrías en la base).

**Para seguir (ideas ordenadas por utilidad):**
1. **Plantillas de lámina**: hoja carta / oficio horizontal con marco, rótulo institucional (logo de la Gobernación, unidad, fecha, elaboró) y leyenda (los mapas de ubicación ya están); exportar también a **PDF**.
2. **Etiquetas en el mapa**: nombre o código del proyecto, o **numerar los puntos** y listar los números en la leyenda (estilo de mapa político con referencias numeradas).
3. **Íconos por tipo de elemento o de proyecto** dentro de una unidad (tanque, pozo, atajado, UGR…), con su fila en la leyenda; quizás un campo «ícono» en Unidad / TipoElemento para elegirlo desde Catálogos.
4. **Símbolos proporcionales o mapa de coropletas**: municipios coloreados por cantidad de proyectos, monto o plantines; círculos según la cantidad.
5. **Estadísticas en la leyenda** con montos (comprometido / desembolsado) y beneficiarios por unidad; gráfico pequeño opcional.
6. **Guardar «vistas de reporte»** (encuadre + capas + filtros + leyenda) para repetirlas cada gestión.
7. Exportar en **escala fija** para imprimir (ej. 1:250.000 en hoja carta), calculando el área que entra en la hoja.

### Siguientes fases (orden propuesto, actualizado 2026-12-09)
1. **Fase 11 — Licencias / Fiscalización**: el área usa el revisor (11.5 ✅) para la configuración inicial de categorías y días (sin eso las alertas de 11.6 ✅ quedan vacías); resumen de 11.6 y 11.7 (trámites en el panel del proyecto y en la ficha).
2. **Fase 9 — Producción**: CSP en modo bloqueo, límites de subida, monitoreo, certificado de confianza y nombre DNS, abrir a las redes de piso 4 / planta baja / Wi-Fi, visto bueno del RSI, capacitación.
3. **Salida cartográfica** (línea especial): lámina con PDF, numeración de proyectos, íconos por tipo, coropletas, montos en la leyenda, vistas guardadas, escala fija.
4. **Completar datos** — ahora **en producción** (`https://172.16.34.58/`), no en la base local: estados de los 67 proyectos de Seguridad Alimentaria; financiamiento y materiales del programa 2026 (GADC 1.834.440 + municipios 1.834.440; cemento 4.501 bolsas, fierro 6.678 barras; familias de los UGR); casos dudosos de la carga; correcciones pendientes de confirmar (Pojo, Tolata, Quillacollo).
5. **Adjuntar en lote los PDF de `D:\DB`** (54 carpetas, 395 PDF, 1,1 GB) — opcional.
6. **App sin conexión (Flutter) + API en Django** para trabajo de campo, con sincronización al volver a la red: **viable con condiciones** (informe legal §6: API dentro de Django con DRF, no directa a PostgreSQL; teselas propias para el mapa sin conexión porque OSM lo prohíbe; visto bueno del RSI; cifrado y revocación de dispositivos). No iniciada.
7. **Mudanza a una máquina virtual** de la Unidad de Sistemas (meta de D34).

---

## 14. Referencias

- **MapaInversiones (BID)** — seguimiento georreferenciado de inversión pública basado en trazabilidad del origen de fondos a la conclusión del proyecto: https://presidencia.gob.do/noticias/rd-y-el-bid-lanzan-mapainversiones-20-para-mejorar-la-transparencia-y-el-seguimiento-de-la · https://blogs.iadb.org/administracion-publica/es/?p=6225 · https://www.iadb.org/es/noticias/honduras-inversiones-promovera-mayor-transparencia-y-rendicion-de-cuentas-publicas
- **Seguimiento y evaluación (marco lógico)** — línea base / meta / seguimiento → `Medicion`.
- **Recolección en campo** (KoboToolbox / QField) — exportan GeoJSON que entra por el importador.
- **Código SISIN** — identificador del proyecto en el sistema nacional de inversión pública.
- **Normativa ambiental** (Licencias): RPCA y modificaciones (DS 3549/2018, DS 3856/2019); IRAP e IMA (DS 28592): https://www.lexivox.org/norms/BO-DS-28592.html · https://www.lexivox.org/norms/BO-DS-N3549.html
- **OpenStreetMap — política de uso de tiles**: https://operations.osmfoundation.org/policies/tiles/

---

## 15. Pendientes

0. ~~Acceso desde la red institucional por el VPS (FortiGuard bloqueaba `*.duckdns.org`; dominio `gestion-rh.modaldevj.com`, D30)~~ — **resuelto de otra forma por D34** (2026-12-07): el sistema se aloja dentro de la red de la Gobernación (§12.0). Pendiente ahora: **nombre en el DNS** de Infraestructura y abrir el 443 a las redes de piso 4, planta baja y Wi-Fi institucional (nota modelo: anexo A del informe legal).
1. **Certificado de confianza**: instalar la raíz de Caddy en las PC que usan el sistema (o por GPO), o usar un certificado de la CA interna; después subir `DJANGO_HSTS_SEGUNDOS`.
2. Confirmar condiciones de uso de los mapas base satelitales (§7.3): Sentinel-2 cloudless es CC BY-NC-SA (no comercial).
3. ~~Ficha técnica: análisis en la Fase 10~~ — hecho 2026-11-04 (D28).
4. Respaldos (D35): falta la **copia fuera de la PC** y **probar una restauración**.
5. Datos dudosos de la carga (Albarrancho, Sikimira, Juntutuyu), datos faltantes del Programa Seguridad Alimentaria 2026 y correcciones por confirmar (Pojo: base 1.029,5 ha / 74.066 plantines vs documento 129,5 ha / 129.500; Tolata: 45.000 vs 50.000 plantines; área de Quillacollo) — ver §13 «Carga de datos existentes» y `Migracion/INFORME_MIGRACION.md`. Desde D34 se corrigen **en producción**.
6. Commit de lo del 2026-12-07/09 (scripts `deploy/windows/`, `core/estaticos.py`, corrección de `licencias/importacion.py`, `DJANGO_EXIGIR_2FA=0` por defecto) y llevarlo al servidor con `actualizar.ps1`. Si el VPS sigue encendido: el código se puede actualizar ahí, pero **sin datos reales** (D34).
7. **Base de desarrollo**: aplicar las migraciones pendientes (`core 0006_verificacion_en_dos_pasos`, `0005_validar_documentos`) con `manage.py migrate`; sin ellas, ingresar en `runserver` da error 500.
8. Revisión legal (informe en `informes/`): fuentes no verificadas de nuevo; confirmar con Jurídica y el RSI (anexo C), y definir la titularidad del código según el rol del desarrollador.
9. Licencia de Docker Desktop: no se usa (servidor sin Docker); si la futura VM usa Docker, que sea Docker Engine.
