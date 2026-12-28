# Gestión RH — SDMAyRH

Sistema de gestión y seguimiento de proyectos de la Secretaría Departamental de Medio Ambiente y Recursos Hídricos (Gobernación de Cochabamba).

**Stack**: Django 5.2 + GeoDjango · PostgreSQL 17 + PostGIS 3.5 · producción en un servidor Windows dentro de la red de la Gobernación (waitress + Caddy, ver [deploy/windows/LEEME.md](deploy/windows/LEEME.md)); Docker para el VPS (sin datos reales)

> El diseño completo (modelo de datos, decisiones, plan por fases) vive en el **README de diseño**: [docs/diseno.md](docs/diseno.md).

## Estructura

```
gestion-rh/
├─ Dockerfile                    imagen de la app (Python 3.12 + GDAL/GEOS/PROJ)
├─ requirements.txt              dependencias con versión exacta
├─ deploy/
│  ├─ docker-compose.yml         VPS (detrás del proxy compartido)
│  ├─ docker-compose.local.yml   ajustes para desarrollo en la PC
│  ├─ .env.example               variables (copiar a .env)
│  └─ entrypoint.sh              migra y carga los límites la primera vez
├─ herramientas/
│  └─ preparar_municipios.py     shp originales → src/territorio/datos/municipios.geojson (uso único)
└─ src/                          proyecto Django
   ├─ config/                    settings, urls, wsgi
   ├─ core/                      núcleo (inicio, /salud/)
   ├─ territorio/                regiones, provincias, municipios (+ datos/municipios.geojson)
   ├─ templates/  static/
   └─ manage.py
```

## Límites territoriales

- Fuente única: **48 municipios** (47 + TIOC Raqaypampa) en `src/territorio/datos/municipios.geojson`, EPSG:4326, ya corregidos (ver docstring de `herramientas/preparar_municipios.py`).
- Provincias (16) y regiones (5) guardan una geometría **derivada** de sus municipios; el departamento se calcula al vuelo. No se editan a mano.
- Carga: `python manage.py cargar_limites` (en Docker lo hace el entrypoint la primera vez, con `--si-vacio`). Volver a correrlo actualiza sin duplicar.
- API GeoJSON, simplificada según el zoom del mapa:
  `/territorio/municipios.geojson?z=10` · `/territorio/provincias.geojson` · `/territorio/regiones.geojson` · `/territorio/departamento.geojson`

## Desarrollo en la PC sin Docker (PostgreSQL local)

Requiere PostgreSQL 17 con **PostGIS** y QGIS instalado (Django usa su GDAL). `deploy/.env` ya trae `DB_HOST=localhost`, `DB_PORT=5433` y las rutas a las DLL de QGIS.

Base de datos (una vez, como `postgres`):

```sql
CREATE ROLE gestionrh LOGIN PASSWORD '<POSTGRES_PASSWORD del .env>';
CREATE DATABASE gestionrh OWNER gestionrh;
\c gestionrh
CREATE EXTENSION postgis;
```

Desde `gestion-rh/` (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd src
..\.venv\Scripts\python manage.py migrate
..\.venv\Scripts\python manage.py cargar_limites
..\.venv\Scripts\python manage.py createsuperuser
..\.venv\Scripts\python manage.py runserver
```

## Desarrollo en la PC con Docker

Requiere **Docker Desktop**.

```bash
cd deploy
cp .env.example .env          # completar contraseñas y DJANGO_SECRET_KEY
docker compose -f docker-compose.yml -f docker-compose.local.yml up --build
```

- App: http://localhost:8000 (recarga sola al guardar cambios en `src/`).
- Estado: http://localhost:8000/salud/ → `{"estado": "ok", "postgis": "..."}`
- Base de datos desde QGIS: host `localhost`, puerto **5434**, base/usuario/contraseña de `.env`.

Primer administrador (en otra terminal, dentro de `deploy/`):

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml exec web python manage.py createsuperuser
```

Crear migraciones después de cambiar modelos:

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml exec web python manage.py makemigrations
```

Empezar la base de cero (**borra todos los datos**):

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml down -v
```

## Visor

`/visor/` (es la página a la que se entra después del login): mapa tipo ArcGIS con cinta de herramientas, capas, filtros, tabla de atributos, identificar, medir, ir a coordenada y edición de geometrías (dibujar a mano o por coordenadas). Usa Leaflet, Leaflet-Geoman, proj4 y turf desde la CDN jsDelivr (versiones fijas en `templates/visor/visor.html`). Los mapas base se configuran en `MAPAS_BASE` (`config/settings.py`): OpenStreetMap, Relieve (OpenTopoMap), **Satélite 2025 (Sentinel-2)** — mosaico anual sin nubes, reciente pero de 10 m por píxel (cambiar el año en la URL cuando salga uno nuevo) — y Satélite detallado (Esri), más nítido pero con fechas de captura variables. Ninguno pide clave de API.

**Capas** (panel izquierdo): el cuadrito de color de cada capa (proyectos por unidad y límites) abre una **paleta de colores** (16 colores + «Otro color…») y la opción **«Relleno transparente»**; en regiones, provincias y municipios también **«Mostrar»**: buscador y casillas para elegir cuáles se dibujan (Todos / Ninguno / Solo buscados; el nombre de la capa muestra «5 de 48»). La opacidad sigue en la barra. Los límites tienen línea más gruesa (departamento 4,5 px, regiones 4, provincias 3,5, municipios 2,8). Todo lo elegido (color, relleno, opacidad y partes visibles) se recuerda en cada navegador (`localStorage`, clave `visor.estilosCapas`).

**Filtros** (panel izquierdo y página de Reportes): cada lista (unidad, programa, estado, región, provincia, municipio y **gestión** — solo las gestiones que tienen proyectos visibles para el usuario, la más reciente primero) tiene **su propio buscador** y permite **elegir varios** valores (casillas, «Marcar visibles», «Limpiar»); se envían como `unidad=1,3` y el servidor los toma como «cualquiera de» (`proyectos/consultas.py`). Región → Provincia → Municipio siguen en cascada. Componente propio sin jQuery ni Bootstrap: `static/js/selector-multiple.js`. Casilla **«En el mapa, solo proyectos con ubicación y datos»** (encendida por defecto; `visor.soloCompletos`): el mapa, la leyenda y los rellenos muestran y suman solo los proyectos con geometría **y** con meta o seguimiento de algún indicador (`consultas.completos`, parámetro `completos=1` de `geometrias/` y `resumen/`); así no hay hectáreas sin nada en el mapa ni puntos que suman 0. En unidades sin indicadores (Residuos Sólidos) basta la ubicación. Los demás siguen en la tabla de atributos (campo `completo`) y la leyenda los cuenta aparte: «(N sin ubicación o sin datos)». Casillas de relleno transparente (cada una se recuerda en el navegador; `static/visor/js/relleno-filtro.js`). Siguen a las **capas de Límites encendidas**: con Regiones se pintan regiones, con Provincias provincias, con Municipios municipios (varias a la vez se superponen) y solo las partes que esa capa muestra; sin ninguna división encendida la casilla lo avisa y no pinta. Un proyecto cuenta en la provincia y la región de cada uno de sus municipios. **«en límites con proyecto»** (naranja) pinta donde hay proyectos de las **capas de proyectos encendidas** (solo Forestación = solo donde hay forestación; en la leyenda: «Provincias con proyectos de Forestación»), dentro de lo filtrado; **«en lo filtrado»** (verde) pinta solo donde están los proyectos filtrados, incluido el filtro de **Texto** (sin filtros no pinta nada). Los rellenos encendidos aparecen en la leyenda, bajo Límites, y en la imagen exportada.

**Clic en un punto, línea o polígono** (sin herramienta activa, o con Identificar): el panel derecho muestra **ese elemento** — tipo, nombre, coordenadas WGS84 y UTM (en líneas y polígonos: longitud o área, perímetro, vértices y centro) y su proyecto —, con botones Ficha del proyecto, Editar geometría y Zoom. Ctrl+clic solo suma a la selección. Los filtros de lista se aplican al elegir; Gestión y Texto, al dejar de escribir.

**Editar una geometría** (botón «Editar geometría» del panel del elemento, Edición → Editar / eliminar, o «Editar en el mapa» desde la página del proyecto): herramientas **Mover puntos** (arrastrar; los puntos intermedios agregan vértices), **Agregar puntos** (cada clic se inserta en el borde más cercano y la forma crece), **Quitar puntos** (clic en el vértice; no deja bajar de 3 en polígonos ni de 2 en líneas) y **Mover todo** (arrastrar, o escribir la coordenada del nuevo centro en WGS84 / UTM 19S / 20S: se desplaza en metros y conserva la forma). Tabla de **vértices** numerados (los números se ven en el mapa) con coordenadas editables, + / × por fila y «Pegar coordenadas desde Excel»; área y perímetro en vivo; **Deshacer / Rehacer** (Ctrl+Z / Ctrl+Y). Nada se guarda hasta «Guardar»; «Cancelar» descarta. Código: `static/visor/js/editor-geometria.js`.

**Símbolos, leyenda, zoom fino e imagen** (2026-12-03; línea de trabajo «Salida cartográfica», ver §13 del README de diseño):
- **Puntos con ícono por unidad** (`static/visor/js/simbolos.js`): círculo del color de la capa con el ícono blanco de su unidad (gota = Riego, papelera = Residuos Sólidos, árbol = Forestación, olas = Cuencas, fuego = Gestión de Riesgos, portapapeles = Fiscalización, flor = Biodiversidad; una unidad nueva usa el marcador genérico). Amarillo si su proyecto está seleccionado. Son SVG en línea (Bootstrap Icons), para que también salgan en la imagen. La ficha técnica usa los mismos íconos.
- **Leyenda** (esquina inferior derecha; Mapa → Salida → Leyenda): por cada capa visible, su símbolo, **cantidad de proyectos** (y cuántos no tienen ubicación dibujada), símbolos de puntos / áreas / líneas con su cantidad y las **sumas de indicadores** — p. ej. Forestación: plantines y área plantada; Riego: familias y área de riego — con la misma regla que la ficha técnica (último seguimiento o, si no hay, la meta, marcado «(meta)»). El engranaje elige qué se muestra: título, cantidades, formas (y su cantidad «Puntos (244)», aparte), indicadores (cada suma por separado: ej. ver el Área (ha) y no los Plantines; en la leyenda la unidad va entre paréntesis y no se repite: «Plantines: 2.156.185», «Área (ha), **tamaño de letra por zona** (título, nombres de capas, símbolos y sumas, tabla por municipio y notas: 8–28 px, con «Tamaños iniciales»; vale en pantalla y en la imagen exportada, y la leyenda se ensancha si hace falta): 2.951,74»), **avisos de datos por completar** («(meta)» / `*` y «(N sin ubicación)», una sola casilla), **proyectos por tipo**, límites, filtros aplicados, **«contar solo lo que se ve en pantalla»** y qué capas entran. Se recuerda en el navegador (`visor.leyenda`). Datos: `GET /visor/api/resumen/` (mismos filtros que las geometrías; `ids=` para lo que está en pantalla; `detalle=1` agrega cada proyecto con sus municipios y valores). Código: `static/visor/js/leyenda.js`.
  - **Sumas por municipio**: tabla en cada capa (Municipio · Proyectos · Plantines · Área plantada…; se elige qué sumar), **agrupada** sin grupos, por provincia, por región o en **grupos propios** (nombre editable, municipios elegidos con buscador, orden con ↑; los que no están en ningún grupo van a «Otros municipios»), con **subtotal por grupo** y orden por nombre o de mayor a menor. Un proyecto de varios municipios suma en cada uno, pero los subtotales no lo repiten. `*` = incluye metas.
  - **Columnas** (1 a 4): la leyenda se reparte en columnas de alto parecido, en el panel y en la imagen; los títulos no quedan solos al pie de una columna y el encabezado de la tabla se repite arriba de la columna siguiente. Al exportar, la leyenda va **a la derecha o debajo del mapa** (debajo, las columnas ocupan el ancho del mapa: lo mejor para 30+ municipios).
- **Etiquetas de nombres** (casilla «Etiquetas de nombres» bajo los filtros, con su engranaje, o Mapa → Salida → Etiquetas): nombres de regiones, provincias y municipios en el mapa. El panel derecho configura por nivel: mostrar, tamaño (8–32 px), color, negrita, MAYÚSCULAS, halo blanco y «mostrar desde el zoom» (municipios desde el 8 por defecto, para que no se amontonen). Con **«Mover etiquetas»** se arrastran en el mapa; cada posición se recuerda («Volver a su lugar» las devuelve al centro del polígono). Todo se guarda en el navegador (`visor.etiquetas`) y las etiquetas salen en la imagen exportada. Código: `static/visor/js/etiquetas.js`.
- **Exportar imagen** (Mapa → Salida, o Reportes → Imprimir): PNG de la vista actual —mapa base, límites y proyectos tal como se ven— con título, subtítulo (por defecto los filtros), **leyenda**, norte, barra de escala, escala 1:N y atribución del mapa base (sin fecha ni la nota «* Incluye metas…» de la leyenda en pantalla); resolución ×1, ×2 o ×3. **Encuadre**: ajustado al departamento (por defecto), a las capas encendidas o toda la vista: recorta los costados que no interesan (nunca agranda más allá de lo que se ve). **Logotipos** (modelo `core.Logo`, se administran en el propio visor, **Reportes → Logotipos** o el enlace de la ventana de exportar: subir, renombrar, ordenar, activar y borrar, sin entrar a la administración de Django; API `/visor/api/logos/` con los permisos `core.*_logo`, que tienen el Administrador y el Técnico de unidad. PNG/JPG/WEBP hasta 2 MB; se sirven solo con sesión en `/logos/<id>/`, código `static/visor/js/logos.js`): en la ventana se eligen cuáles van y su alto; salen sobre la leyenda si va a la derecha o junto al título si va debajo. **Mapas de ubicación** (`static/visor/js/ubicacion.js`): dos recuadros vectoriales bajo la leyenda con la cadena Bolivia → Cochabamba → región/provincia → municipio según los filtros de territorio; la división del departamento se elige (regiones por defecto, provincias o municipios); rellenas las unidades con proyectos y marcado lo que abarca el mapa; lado a lado o uno sobre otro. Usa `/territorio/<capa>.geojson` y la silueta `static/visor/datos/bolivia.geojson` (se regenera con `herramientas/preparar_bolivia.py`). **Por proyecto, área o punto**: botón «Exportar imagen» en la ficha del proyecto y en la del elemento (encuadra, título con su nombre; recuadros: Cochabamba con su municipio + el municipio solo con un punto rojo, o Bolivia + Cochabamba si abarca varios municipios; ese título y encuadre no se recuerdan). Lo elegido (título, encuadre, logos, posición, mapas de ubicación…) se recuerda en el navegador (`visor.exportar`). Se arma en un `<canvas>` con lo que ya está en pantalla (las teselas se piden con CORS: los cuatro mapas base lo permiten), sin bibliotecas extra. Código: `static/visor/js/exportar.js`.
- **Zoom fino**: zoom continuo (la rueda acerca de a poco; + / − de a medio nivel), **barra deslizante** con el nivel escrito debajo (se puede escribir, ej. 12,5) y **escala editable** en la barra de estado: escribir `50000` + Enter deja el mapa en 1:50.000 exacto. Código: `static/visor/js/zoom.js`, `mapa.js`.

**Editar / nuevo proyecto sin pasar por /admin**: el botón «Editar proyecto» del panel del proyecto (clic en el mapa o doble clic en la tabla) y «Datos → Nuevo proyecto» ocultan el mapa y muestran, en el mismo lugar, la página `/proyectos/<id>/editar/` (también se abre sola en otra pestaña). Pestañas: datos generales, financiamiento y desembolsos, avance físico, materiales, mediciones, bitácora, documentos, geometrías («Editar en el mapa» vuelve al mapa con esa geometría en edición), detalle de la unidad e historial de cambios. Cada pestaña se guarda por separado y respeta los permisos del rol. «Volver al mapa» conserva filtros y selección y recarga los datos. Código: `proyectos/edicion.py`, `templates/proyectos/editar.html`, `static/visor/js/editor-proyecto.js`. Estas dos páginas permiten mostrarse dentro del visor (`X-Frame-Options: SAMEORIGIN`); el resto del sistema sigue con `DENY`.

## Reportes

`/reportes/` (en el visor: Análisis → Tarjetas y gráficas / Alertas). Con los mismos filtros del visor, guardados en la URL: tarjetas, gráfica y tabla agrupadas por municipio, provincia, región, unidad, estado, programa, tipo, gestión, fuente o entidad, curva S, indicadores antes/después y alertas. Descarga en Excel.

- **Los montos no se duplican**: un proyecto en varios municipios cuenta en cada uno, pero el total se calcula sobre proyectos distintos (la página lo indica). Por municipio se ve también el aporte municipal.
- Umbrales de alertas: `ALERTAS = {"dias_sin_avance": 90, "brecha_financiero_fisico": 25}` en `config/settings.py` (opcional).
- Los estados marcados **«es final»** (Concluido, De baja) no generan alertas de plazo ni de avance.

## Ficha técnica

`/reportes/ficha/` (en el visor: Reportes → Ficha técnica, o el botón «Ficha técnica» del panel de un proyecto). Usa los filtros del visor —incluido **Programa**— o la selección. Se elige **una ficha del conjunto** o **una por proyecto** (máximo 60 por página), se escriben título y objetivo (no se guardan), y se imprime / guarda como PDF desde el navegador o se descarga en Excel con el formato de `1FICHA TECNICA.xlsx`. Los montos van en letras (`reportes/letras.py`). El mapa dibuja los proyectos con el ícono de su unidad y el **contorno de sus municipios**; si un proyecto aún no tiene ubicación dibujada (p. ej. el plan de forestación de Pojo), el mapa se encuadra en su municipio y la pantalla lo avisa (el aviso no se imprime).

## Licencias ambientales (área de Fiscalización)

`/licencias/` — sin mapa (D31). Roles propios, separados de proyectos (D32): **Administrador de licencias** (todas las columnas, papelera y configuración) y **Funcionario de licencias** (recepción). El Administrador de proyectos no entra; el superusuario ve todo. Quien solo tiene roles de licencias entra directo a su tabla y no ve el visor.

**Cómo entrar**: el superusuario entra al visor; desde ahí, pestaña **Administración → Licencias ambientales → Trámites / Configuración**, o desde la barra superior de cualquier otra página (Reportes, Importaciones, Usuarios) → «Licencias». Un usuario con rol de licencias entra directo a `/licencias/`.

- **Tabla** (etapa 11.2): pestañas Trámites (IRAP) · Consultas de categoría · Papelera; búsqueda y filtros (municipio, tipo de documento, categoría, tipo de ingreso, técnico, legal, año, fechas); orden por columna; 50 filas por página; **Columnas** elegibles (se recuerdan por usuario, solo entre las que permite su rol); vencidos en rojo y por vencer en amarillo; **Descargar Excel** con lo filtrado.
- **Configuración** (`/licencias/configuracion/`, solo Administrador de licencias): categorías con sus **días** (desde la presentación o el resultado, calendario o hábiles), tipos de documento (anual = IMA; «consulta de categoría» = CNCA), tipos de ingreso, feriados, días de aviso y **columnas que ve el funcionario** (al inicio, las de la app anterior). Lo que ya usan trámites no se borra: se desactiva.
- Valores iniciales (migración `licencias/0002`): tipos de ingreso y los tipos de documento más usados de la planilla. Las categorías las escribe el área.
- **Ingresar pegando desde Excel** (etapa 11.4, `licencias/carga.py`, `static/licencias/pegar.js`): sobre la tabla, elegir **Trámite (IRAP)** o **Consulta de categoría**, copiar la fila de la planilla del CD (desde la columna ID; mismo orden A:L) y pegarla con Ctrl+V en la primera celda. Se pueden pegar varias filas; también se escribe a mano (Enter baja una fila). Al pegar se **revisa sola** (sin guardar): rojo = error (falta la AOP, fecha imposible), amarillo = valor que no está en la configuración (se guarda con su texto original para el revisor) con sugerencias («Cbba» → Cochabamba) y AOP parecidas para elegir «es esta» o «es nueva». «CERCADO» se reconoce como Cochabamba (provincia de un solo municipio); varios representantes en una celda quedan «A / B»; el N.º de folder lo propone el sistema (el siguiente de la pestaña). En consultas el tipo es siempre CNCA. Cada «Guardar» queda como una **carga reversible** (lista en Importar). Hay un borrador en el navegador por si se recarga la página.
- **Importar / Descargar todo** (solo Administrador de licencias o superusuario; botón «Importar» en la tabla; `licencias/importacion.py`): subir un Excel (.xlsx; desde Access, exportarlo a Excel), elegir la hoja, revisar **a qué campo va cada columna** (asignado por el nombre del encabezado, editable), destino IRAP o consultas y «omitir filas que ya existen» (ver abajo); se ve el resultado (válidas, con avisos, duplicadas, errores por fila) antes de importar. Reconoce la planilla de la app anterior (hojas IRAP y Consulta_Categoria, cuyos encabezados no dicen lo que contienen: «Entrega» = tipo de ingreso, «Estado_Doc» = resultado…), fechas con día y mes invertidos (por el mes de ingreso o porque quedarían después del resultado) y «SI-REC.dd/mm/aaaa-n.º» → entregado + fecha + número. En lote: una fecha imposible (o con un año imposible, como 2923) queda vacía con su texto; un valor en la columna equivocada se reubica si su campo está vacío (en Consulta_Categoria 2025 el resultado está en «Estado_Doc» y en 2026 en «Entrega»). **Descargar todo** = las dos pestañas con todas las columnas y los mismos encabezados que reconoce la importación. «Revertir» quita lo que creó una carga (trámites, AOP, personas y municipios agregados) si nadie lo modificó después.
- **Cargar el historial completo** (lo hace el Administrador de licencias desde la web, también en el servidor): Licencias → Importar → subir `RECEPCIÓN UCyFA.xlsx` → hoja IRAP → «Importar»; al terminar, «Importar otra hoja de este archivo» → Consulta_Categoria (no hay que volver a subirlo). Con más de `LICENCIAS_SEGUNDO_PLANO_DESDE` filas (1500) la carga —y su reversión— sigue **en segundo plano** en el servidor (un hilo; la página se corta a los 120 s de gunicorn): la página muestra «Importando…» y se actualiza sola; se puede cerrar. Las cargas van **de a una** (mientras una trabaja, otra se rechaza); si el servidor se reinicia a mitad, no queda nada a medias (la carga es atómica) y tras 1 h deja de figurar como «en proceso». El historial (33.385 filas) tarda unos 4 minutos.
- **Importar varias veces no duplica** (con «omitir filas que ya existen», marcado por defecto): una fila ya existe si hay un trámite de la misma AOP con (a) la misma fecha de presentación y tipo de documento, o (b) el mismo N.º de folder en el mismo año y pestaña (el ID de la planilla, «2158 - 2026»), o (c) si la fila no trae fecha ni año, el mismo N.º en la misma pestaña. Las claves se cargan una vez por revisión (`Existentes`), no una consulta por fila. Volver a importar el historial completo: 0 filas nuevas (33.385 + 970 ya existían, ~25 s de revisión). Se agregan solo las nuevas; las filas que ya existen **no se actualizan** (los cambios posteriores se hacen en la app). Dentro del mismo archivo no se deduplica: la planilla tiene 9 pares escritos dos veces (misma AOP, N.º y fecha; uno con resultado) y entran los dos, como en la planilla.
- Alternativa por consola (misma conversión y misma deduplicación; cada hoja queda como carga reversible en Importar): `python manage.py cargar_licencias "RECEPCIÓN UCyFA.xlsx" --seco` (solo revisa) y sin `--seco` para cargar (hojas IRAP y Consulta_Categoria; `--hoja NOMBRE=tramites|consultas` para otras). En el VPS: `docker compose cp archivo.xlsx web:/tmp/` y `docker compose exec web python manage.py cargar_licencias /tmp/archivo.xlsx`. Base local (2026-12-02, `Registros actuales/RECEPCIÓN UCyFA.xlsx`): **33.385 IRAP (2016–2026) + 970 consultas**, 14.261 AOP, 10.401 personas; 17 filas sin nombre de AOP quedaron fuera. Las hojas «Usuarios» y «Sesiones» de la app anterior no se cargan (usuarios nuevos y sesiones de Django).
- **N.º de folder**: vuelve a 1 cada año («2158 - 2026») y cada pestaña lleva el suyo; el que propone la fila de pegado es el mayor del año (según el «Año de ingreso» cuando lo hay) + 1, y el aviso de «número repetido» compara solo dentro del mismo año y pestaña.
- En el formulario, representante y consultor sugieren personas mientras se escribe (`/licencias/buscar/?que=persona`; con el historial son más de 10.000).
- **Agregar / editar trámite** (etapa 11.3, `licencias/edicion.py`): botón «Formulario» en la tabla (para editar o para un caso suelto); clic en una fila abre el trámite. La **AOP se escribe**: la lista sugiere las existentes (al elegir una se llenan sus municipios, representante, consultor y teléfono → un reingreso no la duplica); si es nueva y se parece a otra, se avisa y hay que confirmar. Representante y consultor se escriben por nombre (se usa la persona existente o se crea). Técnico y legal sugieren los nombres ya usados. **Número** editable con aviso si otro trámite lo tiene. Vínculo opcional a un **proyecto** (búsqueda por código o nombre). El funcionario solo ve y cambia las columnas que le habilitó el administrador. Historial de cambios por trámite. «Registrar y agregar otro de la misma AOP».
- **Ficha de la AOP** (`/licencias/aop/<id>/`): sus trámites, sus datos (valen para todos sus trámites), aviso de AOP con nombres parecidos, «Nuevo trámite de esta AOP» e historial.
- **Papelera**: «Enviar a la papelera» y «Restaurar» solo para el Administrador de licencias (borrado lógico).
- **Revisión de datos** (`/licencias/revision/`, solo Administrador de licencias; botón en la tabla): textos de la planilla que no coinciden con la configuración, agrupados con su cantidad de trámites y sugerencias. «Asignar» o «Agregar como valor nuevo» corrige todos los trámites con ese texto (con historial) y lo recuerda para las cargas futuras. Incluye municipio, unificar nombres de técnico y legal, y controles (categorías sin días, N.º de folder repetido, fechas futuras). Por consola: `python manage.py revisar_licencias [--todos]`.
- **Alertas** (`/licencias/alertas/`, ambos roles; en la barra con un contador): vencidos, por vencer (según los días de cada categoría y los «días de aviso»), documento anual (IMA) presentado el año pasado y no este año, y datos por revisar (administrador). No alerta un trámite al que siguió otro de la misma AOP y tipo de documento (p. ej. un observado que ya reingresó). Descarga en Excel. Sin días configurados en las categorías no hay vencidos.
- Vencimiento: `licencias/plazos.py`; alertas: `licencias/alertas.py`. Próximas etapas: resumen (11.6), trámites en el panel del proyecto (11.7).

## Pendientes del proyecto

Revisión del **2026-12-28**, comparando [docs/diseno.md](docs/diseno.md) y el plan de la PWA con el código (sin ejecutar pruebas en esa revisión).

Los reportes de **proyectos** están hechos (tarjetas, gráficas, curva S, indicadores, alertas, Excel, ficha técnica e imagen del mapa). Licencias tiene alertas y descarga en Excel, pero le falta el resumen.

### Desarrollo

- [ ] **Resumen de Licencias** (`/licencias/resumen/`, etapa 11.6): ingresos por mes, pendientes por técnico y observados. **Siguiente recomendado.**
- [ ] **Trámites dentro del proyecto** (etapa 11.7): en el panel del visor y en la ficha técnica.
- [ ] **PWA**: ver «PWA de Licencias» más abajo (alta y edición sin conexión, QR, varios destinos, bloqueo por inactividad, conflictos, papelera e iconos PNG).

### Verificación

- [ ] Ejecutar `instalar.ps1` completo en una PC.
- [ ] Probar el intercambio entre dos PCs y en un celular.
- [ ] Probar la restauración de un respaldo.

### Puesta en producción

- [ ] Certificado de confianza en las PCs y celulares.
- [ ] Copia de los respaldos fuera de la PC.
- [ ] Aviso si el servicio o el respaldo fallan.
- [ ] CSP: pasar de informe a bloqueo (`DJANGO_CSP_SOLO_INFORME=0`) con la consola del navegador limpia.
- [ ] Capacitación y visto bueno del responsable de seguridad.

### Datos (a cargo del área)

- [ ] Categorías con sus días: sin ellos no salen las alertas de vencidos.
- [ ] Columnas de cada perfil de intercambio.
- [ ] Datos incompletos o dudosos de proyectos (sección 15 del diseño).

### Por resolver

- [ ] El diseño (D34) dice que los datos no públicos deben quedar en infraestructura del Estado. La PWA plantea mover archivos cifrados por WhatsApp: **consultar con Jurídica antes de usarlos con datos reales**.
- [ ] `docs/diseno.md` sigue describiendo un solo servidor; falta registrar la decisión de usar tres PCs.

### Opcional

- [ ] Láminas en PDF para el mapa, numeración de proyectos y mapas por colores (línea «Salida cartográfica» del diseño).

## PWA de Licencias: estado y próximos pasos

Revisión del **2026-12-26** sobre el commit `4095ca2`; correcciones del **2026-12-27**. Alcance y decisiones: [docs/plan_mvp_pwa_licencias.md](docs/plan_mvp_pwa_licencias.md).

**Qué es**: cada sede (`PLANTA-BAJA`, `PISO-4`, luego `PISO-3`) tiene su instalación y su base. `/licencias/movil/` consulta trámites con conexión y exporta e importa archivos cifrados `.sdlic` que se llevan de una sede a otra (p. ej. por WhatsApp). Los permisos de cada perfil se configuran en Licencias → Configuración → intercambio.

> **Todavía no usar con datos reales**: falta probar el ciclo completo entre dos instalaciones.

### Corregido el 2026-12-27 (pruebas en `licencias/tests_sedes.py`)

- Un paquete admite varios eventos del mismo tipo.
- Un alta remota ya no borra ni reemplaza los datos de una AOP existente: completa lo vacío y anota lo distinto en el evento recibido (visible en la administración).
- Un cambio de nombre de AOP conserva sus datos en el destino.
- La ficha de la AOP y «Revisión de datos» generan eventos.
- Los eventos pendientes se reintentan en cada importación, también al reimportar el mismo archivo.
- Texto con codificación dañada.

### Pendiente

- [ ] **Papelera**: enviar o restaurar no se intercambia. Falta decidir si un borrado debe pasar a las otras sedes.
- [ ] **Conflictos**: no hay pantalla para resolverlos ni para ver los datos que se conservaron.
- [ ] Ediciones desde `/admin` (AOP, personas) y los datos de AOP que actualiza una carga de Excel sobre otros trámites no generan evento.

### Orden recomendado

1. Ciclo completo entre dos instalaciones reales: alta, exportar, importar, editar y devolver.
2. Perfiles iniciales acordados con el área.
3. Pantalla de conflictos y decisión sobre la papelera.
4. QR, registro de destinos en la web y varios destinos por celular (hoy guarda uno).
5. Alta y edición en el celular sin conexión: datos locales, cola de cambios, bloqueo por inactividad y caducidad.
6. Piloto en Planta baja y Piso 4.

### Antes de instalar en las sedes

- **Las bases de las sedes deben salir de una misma copia.** La migración `licencias/0005` da a cada trámite un UUID aleatorio: si el historial se carga por separado, las ediciones no encuentran el trámite en la otra sede.
- Cada instalación tiene su UUID, sede y clave: los crea el instalador ([deploy/windows/LEEME.md](deploy/windows/LEEME.md)). La clave no se copia entre PCs.
- El celular debe confiar en el certificado de Caddy (`tls internal`) para instalar la PWA.
- Los respaldos no incluyen la clave de intercambio. El instalador nuevo todavía no se ejecutó completo en una PC.
- Falta agregar iconos PNG de 192 y 512 px (hoy solo SVG).
- En el `.env`, `DJANGO_CSRF_TRUSTED_ORIGINS` debe llevar la dirección con la que se entra (`https://<IP>:8443`), no `0.0.0.0`; `Caddyfile.dev` trae la IP de la PC donde se probó.

### Retomar el desarrollo en otra PC

Para instalar una sede basta `deploy\windows\instalar.ps1`. Para **desarrollar**: `deploy/.env` y la clave privada no están en git. Después de clonar:

1. Instalar PostgreSQL 17, **PostGIS** y QGIS; crear rol y base (sección «Desarrollo en la PC sin Docker»).
2. Crear el entorno: `python -m venv .venv` y `.venv\Scripts\pip install -r requirements.txt`.
3. Copiar `deploy/.env.example` a `deploy/.env` y completar contraseñas, `DB_HOST`, `DB_PORT`, rutas de QGIS y:

   ```env
   LICENCIAS_INSTANCIA_ID=<UUID propio de esta PC>
   LICENCIAS_SEDE=PISO-4
   LICENCIAS_CLAVE_PRIVADA=C:\GestionRH\config\licencias-clave-privada.pem
   ```

   El UUID se genera con `python -c "import uuid; print(uuid.uuid4())"`.
4. Crear la carpeta de la clave y, desde `src/`: `..\.venv\Scripts\python manage.py migrate` y `..\.venv\Scripts\python manage.py generar_clave_intercambio`.
5. Comprobar `/licencias/api/intercambio/identidad/`: debe responder 200 con la clave pública.

## Importar y exportar

`/importar/` (en el visor: Datos → Importar / Plantillas Excel / Exportar).

- **Plantillas Excel** por tabla, con listas desplegables. Se escriben códigos de proyecto (`RIE-2026-0001`), nombres de municipio y de catálogo, nunca IDs. Las tablas y sus columnas están definidas en `src/importador/esquemas.py`.
- **Importar** Excel/CSV o mapas (KML, KMZ, GeoJSON, shapefile en .zip): primero se valida (no se guarda nada y se listan los errores por fila), después se confirma. Toda importación aplicada se puede **revertir**.
- **Exportar** a Excel (una hoja por tabla, con los filtros o la selección del visor; se puede corregir y volver a importar), GeoJSON y KML.
- Los archivos subidos quedan en `media/importaciones/` (volumen `media` en Docker) y no son públicos.

## Usuarios, roles y alcance

- Login en `/ingresar/`; después de ingresar cada uno va a su página principal según el rol (`core.alcance.pagina_inicio`): con rol en proyectos, al visor; solo con rol de licencias, directo a `/licencias/` (sin mapa). Arriba a la derecha: el **nombre** abre **Mi cuenta** (`/mi-cuenta/`: cada uno completa su nombre, apellidos y correo, ve su rol y áreas y cambia su contraseña; rol, áreas y estado los cambia quien lo creó) y «Salir». En el visor, en la barra de estado. La barra de arriba muestra solo lo que el rol permite (Visor/Reportes/Importaciones con rol de proyectos; Licencias con rol de licencias; «Configuración» de licencias y Usuarios a los administradores).
- **Contraseña**: la pone quien crea el usuario (provisoria); en el **primer ingreso** el sistema obliga a cambiarla (`debe_cambiar_clave`, middleware `core.accesos.CambioDeClaveObligatorio`) antes de abrir cualquier página. **Restablecer** (por si la olvidó): en la lista de usuarios, «Restablecer contraseña»; solo lo puede hacer **quien creó al usuario o el superusuario**; se pone una provisoria, se cierran sus sesiones y al ingresar tiene que cambiarla otra vez.
- **Usuarios** (`/usuarios/`; en el visor: Administración → Usuarios): crear, elegir **Rol en proyectos (visor)** y/o **Rol en licencias ambientales** (al menos uno), área (unidades) o municipios, activar/desactivar y restablecer la contraseña. No se borran: se desactivan. El **superusuario** ve y gestiona a todos. Cualquier otro administrador ve y gestiona **solo los usuarios que él creó** (`Usuario.creado_por`), y solo dentro de lo suyo:
  - **Administrador sin áreas** (lo crea el superusuario): todos los roles de proyectos.
  - **Administrador de área** (Administrador con áreas marcadas): solo ve los proyectos de esas áreas y solo crea Técnicos de unidad o Administradores **de esas áreas o de una parte** (no Encargado municipal ni Consulta, que ven todas las áreas).
  - **Administrador de licencias**: usuarios de licencias. «Staff» se marca solo según el rol (todos menos Consulta, para poder editar en la administración).
- **Rol = grupo**: Administrador, Técnico de unidad, Encargado municipal, Funcionario de licencias, Consulta. Sus permisos están en `src/core/roles.py` y se aplican solos después de cada `migrate`.
- **Alcance**: al técnico se le asignan *unidades*; al encargado municipal, *municipios*. `core/alcance.py` filtra todo lo que cada uno ve.
- **Accesos y sesiones** (`/usuarios/accesos/`, botón en Usuarios): registro de ingresos, salidas, **intentos fallidos**, cambios y restablecimientos de contraseña y sesiones cerradas, con fecha, **IP** (detrás de Caddy, la que agrega el proxy en X-Forwarded-For) y navegador (`core.Acceso`); filtros por usuario, evento, fechas e IP. Arriba, las **sesiones abiertas** con «Cerrar sesión» (p. ej. una computadora compartida). El superusuario ve todo; cada administrador, los usuarios que creó. Los cambios en los datos siguen en el historial de cada registro (simple_history).
- La pestaña **Administración** del visor y el enlace **Usuarios** solo los ve el Administrador (o un superusuario). «Salir» está en la barra de estado, junto al nombre.
- Catálogos: se crean al usarlos y el sistema avisa si el nombre se parece a uno existente. Valores iniciales tomados del sistema anterior (estados, programas, tipos de proyecto y de elemento, entidades con un gobierno municipal por municipio, indicadores…): `python manage.py cargar_catalogos` — **una vez por base** (PC y VPS); no duplica si se repite. Los valores están en `src/proyectos/datos_iniciales.py`.

## Pruebas

```powershell
cd src
..\.venv\Scripts\python manage.py collectstatic --noinput
..\.venv\Scripts\python manage.py test --keepdb
```

(Necesitan permiso para crear una base de prueba con PostGIS; en Docker funcionan directo.) Sin `collectstatic` fallan las pruebas que muestran páginas. Fuera de Docker, el rol necesita `CREATEDB`; si la migración de prueba se detiene en PostGIS, ejecutar como `postgres` `CREATE EXTENSION postgis;` dentro de `test_gestionrh`.

Resultado del 2026-12-26 (suite completa, 242 pruebas): con estáticos con hash falla solo `test_la_fila_esta_sobre_la_tabla` (busca `licencias/pegar.js` sin hash; pasa con el almacenamiento simple).

## Servidor en una PC con Windows (sin Docker)

Para alojar el sistema dentro de la red de la Gobernación en una PC con Windows: servicios de
Windows con waitress (Django) + Caddy (HTTPS) + el PostgreSQL local, firewall limitado a las redes
autorizadas y respaldo diario. Scripts y pasos en [deploy/windows/LEEME.md](deploy/windows/LEEME.md).

## Despliegue en el VPS compartido (Contabo)

El VPS lo comparten varios proyectos. **Solo el proxy compartido** (Caddy en `/srv/proxy`) usa los puertos 80/443: este stack no publica puertos, se conecta a la red `proxy` y declara su dominio con las etiquetas `caddy` del servicio `web`. La base de datos queda en la red interna `interna`, sin acceso desde afuera ni desde otros proyectos. Cada contenedor tiene límite de memoria y CPU.

Pasos probados en este VPS (mismo flujo que funcionó con los otros proyectos), como `root` por PuTTY. **Pegar cada comando en una sola línea**: PuTTY puede romper los `\` de continuación.

1. **DNS (Cloudflare, dominio `modaldevj.com`)**: registro `A` `gestion-rh` → IP del VPS, con el proxy en **«DNS only»** (nube gris) para que el proxy compartido saque el certificado de Let's Encrypt directo. Comprobar: `nslookup gestion-rh.modaldevj.com` debe devolver la IP del VPS. (Antes se usó `gestion-rh.duckdns.org`; la red de la Gobernación bloquea todo `*.duckdns.org`.)
2. **Deploy key** (solo lectura, una por proyecto):

   ```bash
   ssh-keygen -t ed25519 -f /root/.ssh/github_gestionrh -N ""
   cat /root/.ssh/github_gestionrh.pub
   ```

   GitHub → repositorio → **Settings → Deploy keys → Add deploy key**, pegar la línea, **sin** "Allow write access".
3. **Clonar** y dejar la llave guardada en la config **local** del repositorio (así `git pull` funciona siempre sin prefijo; no usar `/root/.ssh/config`, que es global y choca con las llaves de los otros proyectos):

   ```bash
   GIT_SSH_COMMAND="ssh -i /root/.ssh/github_gestionrh -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new" git clone git@github.com:<usuario>/<repositorio>.git /srv/gestion-rh
   cd /srv/gestion-rh
   git config --local core.sshCommand "ssh -i /root/.ssh/github_gestionrh -o IdentitiesOnly=yes"
   git config --local --get core.sshCommand
   ```

4. **Configurar** (`openssl rand -hex 32` dos veces: contraseña de la base y clave de Django):

   ```bash
   cd /srv/gestion-rh/deploy
   cp .env.example .env
   nano .env
   ```

   `DOMINIO=gestion-rh.modaldevj.com`, `DJANGO_DEBUG=0`. **No** copiar las líneas de Windows (`DB_HOST`, `GDAL_LIBRARY_PATH`…) del `.env` de la PC.
5. **Levantar** (la primera vez tarda unos minutos: instala GDAL; migra y carga los 48 municipios sola):

   ```bash
   docker compose up -d --build
   docker compose ps
   docker compose logs -f web
   ```

   `web` debe quedar `healthy`, sin reinicios en loop (`Ctrl+C` para salir de los logs).
6. **Primer administrador**:

   ```bash
   docker compose exec web python manage.py createsuperuser
   ```

7. **Verificar**: `curl https://gestion-rh.modaldevj.com/salud/` → `{"estado": "ok", ...}`; y `docker ps --format "table {{.Names}}\t{{.Ports}}"` no debe mostrar **ninguna** fila nueva con `0.0.0.0:` (solo `proxy-caddy-1` la tiene).

### Actualizar (redeploy)

```bash
cd /srv/gestion-rh
git pull --ff-only
cd deploy
docker compose up -d --build
```

Si `git pull` da `Permission denied (publickey)`, falta el paso 3 (`git config --local core.sshCommand …`).

### Operación

```bash
cd /srv/gestion-rh/deploy
docker compose ps                  # estado (web debe figurar "healthy")
docker compose logs -f web         # logs de la app
docker stats                       # consumo (el VPS es compartido)
```

### Respaldos

El respaldo automático diario es un **avance futuro**. Mientras tanto, antes de cualquier cambio delicado (importaciones grandes, actualización de límites, cambios de modelo):

```bash
docker compose exec -T db pg_dump -U gestionrh -d gestionrh | gzip > respaldo-$(date +%F).sql.gz
```

Restaurar:

```bash
gunzip -c respaldo-AAAA-MM-DD.sql.gz | docker compose exec -T db psql -U gestionrh -d gestionrh
```

Los documentos subidos viven en el volumen `gestion-rh_media`.
