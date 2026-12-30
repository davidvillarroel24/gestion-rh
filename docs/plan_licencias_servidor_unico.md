# Plan: Licencias en un solo servidor web, roles, mapa, plazos y seguimiento de carpetas

**Fecha:** 2026-12-29 (revisado con las respuestas del área) · **Decisiones:** D39–D45 en [diseno.md](diseno.md) · **Reemplaza a:** `plan_mvp_pwa_licencias.md` (descartado)

## Por qué cambia

Piso 4 y Planta baja **ya están conectados por la red**: no hace falta llevar datos entre sedes ni en dispositivos. Licencias queda como **página web en un solo servidor** al que entran ambos pisos con el navegador. Se suman cuatro pedidos:

- los roles definitivos;
- las licencias aprobadas en el **mapa**;
- una sección para configurar los **plazos de las alertas** según la normativa;
- el **informe de seguimiento** de carpetas.

## Decisiones (2026-12-29)

| | Decisión |
|---|---|
| **D39 Servidor** | Una PC **nueva** sirve Licencias a Piso 4 y Planta baja con **waitress + Caddy** (HTTPS). **JESUS-UGA queda en Piso 3, independiente.** Se descarta la PWA. Reemplaza a D37 y D38. |
| **D40 Roles** | **Administrador**: ve y edita todo. **Director**: ve todo y saca informes, no edita. **Funcionario**: recibe solicitudes y archivadores, así que **crea trámites** y edita las columnas permitidas. Ve todos los trámites, solo con esas columnas, y marca si el documento **fue entregado al cliente o sigue en curso**. |
| **D41 Cuentas** | **Dos administradores**: el del desarrollador, para mantenimiento, restablecer contraseñas y desactivar cuentas, y el del responsable del área. Las cuentas **no se borran: se desactivan**. **Todo borrado pide un motivo.** |
| **D42 Seguimiento de carpetas** | El informe «Hoja de registro de biblioteca» (`informes/Scan SEGUIMIENTO.pdf`) se genera **con los datos que ya existen**. Se registran el **préstamo y la devolución** de cada carpeta. Los campos de la cabecera que hoy no existen se agregan **más adelante**. |
| **D43 Mapa de licencias** | **Corrige D31** («Licencias sin mapa»). Los tres roles ven un **mapa de licencias**: un punto por AOP, con su licencia. La ubicación se guarda en la AOP. |
| **D44 Plazos y alertas** | Nueva sección **«Plazos y alertas»**. El administrador fija ahí los días de cada tipo de licencia y documento, con su **base legal**. El Director la consulta. |
| **D45 Licencias aprobadas** | Se importa `informes/LICENCIAS APROBADAS GESTION 2026 - UCyFA.xlsx` (181 licencias) desde la interfaz, con revisión previa y reversión. Sirve también para las planillas de años siguientes. |

## Análisis del Excel «LICENCIAS APROBADAS GESTION 2026»

Hoja `Expedientes`: **181 licencias** (las otras ~900 filas están vacías pero con formato).

| Columna | Contenido | Dónde va |
|---|---|---|
| Tipo de Licencia | 10 textos, que quedan en 7 tipos (CD, DAA, DIA, LASP, exención de MA, plan de abandono, operador de residuos), algunos marcados «(ACTUALIZADA)» | `Tramite.categoria` (resultado final). Se crean las categorías que falten. «Actualizada» va como tipo de ingreso. |
| AOP | Nombre de la actividad | Busca la AOP existente (ver cruce) |
| Representante legal | Texto | `AOP.representante`, solo si está vacío |
| Municipio | 30 textos, en realidad 22 municipios (con comas y tildes distintas) | `AOP.municipios`, solo si está vacío. Sirve para controlar la coordenada. |
| Sector | 13 sectores (lista en la columna Q) | **Nuevo:** catálogo `Sector` y `AOP.sector` |
| Longitud / Latitud | UTM este/norte en ~15 formatos (`801422.28 m E`, `797.964,20 m E`, `Este 799164.00`…) | **Nuevo:** `AOP.ubicacion` (punto) |
| Tipo de instrumento | IRAP / Actualización del IRAP | Tipo de ingreso |
| Código de Licencia | `N° 030101-11/SDMAyRH-PPM-PASA FNCA-3105 CD-001/2026` | **Nuevo:** `Tramite.codigo_licencia`. El número FNCA/MA sirve para encontrar el trámite. |
| Fecha de emisión | Texto («28 de enero de 2026») o fecha | `Tramite.fecha_resultado` |
| Estado / Fuente | Siempre «CONCLUIDO» / «CARPETA DEL IRAP» | No se guardan: lo indica la categoría final |
| Próximo paso | «Presentación de IMA» (174) o «-» | No se guarda: lo calculan las alertas de IMA |

**Cruce con la base actual** (copia de JESUS-UGA, 14.261 AOP y 34.355 trámites):

| Resultado | Licencias | Qué se hace |
|---|---|---|
| Nombre de AOP idéntico | 145 (57 confirmadas además por el número FNCA) | Se vinculan solas |
| Mismo número FNCA, nombre parecido («Lincoln Park» / «Linconl Park») | 16 | Se vinculan, en una lista para revisar |
| Mismo FNCA, nombre distinto (CATALEYA / OTALORA) | 1 | Revisar a mano |
| Sin coincidencia (códigos MA, CEMA, CROA, EMAP, o nombre distinto) | 19 | Revisar: se elige la AOP o se crea una nueva |

**Coordenadas:**

| Resultado | Licencias | Qué se hace |
|---|---|---|
| Caen dentro de su municipio | 152 | Se cargan. La zona UTM se detecta sola: 141 en zona 19 y 11 en zona 20 (Chapare). |
| Caen en un municipio vecino | 9 | Revisar: casos de límite o error de tipeo |
| Dañadas (el este repetido como norte, o sin punto decimal) | 3 | Revisar y corregir |
| Sin coordenadas («-», «S/L») | 17 | Se cargan sin punto. Se ubican después en la ficha de la AOP. |

## Fase 1 — Quitar la PWA y el intercambio

**Se borra** (queda en el historial de git):

- `licencias/api_intercambio.py`, `cifrado.py`, `paquetes.py`, `recepcion.py`, `eventos.py`, `permisos_intercambio.py` y el comando `generar_clave_intercambio`.
- La página móvil: `movil.html`, `movil.js`, `movil.css`, `sw.js`, `manifest.webmanifest`, `offline.html` e `icon.svg`.
- Las pruebas `tests_api_intercambio.py`, `tests_paquetes.py` y `tests_sedes.py`, que son todas del intercambio.
- `Caddyfile.dev` y `docs/plan_mvp_pwa_licencias.md`.

**Se modifica:**

- `licencias/urls.py`: se quitan 10 rutas.
- `licencias/models.py`: se quitan 5 modelos, el campo `Tramite.intercambio_id` y los ganchos de `Tramite.save()`.
- `licencias/edicion.py` y `revision.py`: dejan de llamar a `eventos`.
- `licencias/views.py`, `admin.py` y `configuracion.html`: sin vistas móviles ni perfiles de intercambio.
- `tabla.html`: sin el botón «Vista móvil instalable».
- `config/settings.py`: sin las variables `LICENCIAS_*`.
- `requirements.txt`: sin `cryptography`.
- Instalador (`deploy/windows/*.ps1`, `LEEME.md`, `.env.example`): ya no pide sede ni crea UUID ni clave.
- `README.md`.

**Migración `licencias/0010`:** borra las tablas del intercambio, que solo tienen eventos de prueba.

**Listo cuando:** `manage.py check` y todas las pruebas pasan, y no queda ninguna mención a `intercambio`, `movil` ni `LICENCIAS_SEDE` fuera de las migraciones antiguas.

## Fase 2 — Roles y cuentas

| Acción | Administrador | Director | Funcionario |
|---|---|---|---|
| Ver trámites | Todos, todas las columnas | Todos, todas las columnas | Todos, columnas permitidas |
| Crear trámites y AOP | ✅ | ❌ | ✅ |
| Editar trámites | ✅ todo | ❌ | ✅ columnas permitidas |
| «Entregado al cliente / En curso» | ✅ | ❌ (lo ve) | ✅ |
| Préstamo y devolución de carpetas | ✅ | ❌ (lo ve) | ✅ |
| Mapa de licencias | ✅ y ubica AOP | ✅ ver | ✅ ver y ubica AOP |
| Informes y Excel | ✅ | ✅ | Con sus columnas |
| Plazos y alertas | ✅ edita | ✅ ver | ❌ |
| Papelera, configuración, importar, usuarios | ✅ | ❌ | ❌ |

- Nuevo rol **«Director de licencias»**, de solo lectura. El servidor rechaza cualquier guardado del Director, no solo se ocultan los botones.
- **Entrega**: el campo `entregado` se muestra como «Entregado al cliente / En curso», con un filtro en la tabla. La fecha del cambio queda en el historial.
- **Desactivar una cuenta pide un motivo**, que queda en la auditoría de accesos; reactivarla también queda registrado. No se pueden borrar cuentas.
- **Borrar pide motivo**: papelera de trámites, borrar una AOP y revertir una importación. Se guarda en `history_change_reason`.
- Pruebas por rol: lo que cada uno ve, edita y descarga, y los intentos prohibidos (403).

## Fase 3 — Licencias aprobadas en el mapa

> **Hecha (2026-12-29).** `licencias/aprobadas.py`, `licencias/mapa.py`, migración `0012`, pruebas en `tests_aprobadas.py`.
> Con la planilla real: 181 filas (1 repetida), 172 AOP existentes y 8 nuevas, 146 trámites completados y 34 nuevos,
> 161 ubicadas; por revisar 8 Alta, 16 Media, 40 Baja. Ajustes respecto del plan, vistos con los datos:
> - la fecha del resultado del sistema y la de emisión suelen diferir unos días: solo se marca (Media) si difieren más de 60;
> - un trámite del sistema con el mismo número FNCA/MA pero más de un año anterior a la emisión es otro trámite (el número es
>   de la AOP): se crea uno nuevo y se marca Baja;
> - «CATEGORÍA III (CD–C3)» se trata como «CATEGORIA III (CD)»; el tipo de ingreso «Actualización» se crea si no existe;
> - el municipio de la AOP se agrega antes de guardar sus otros datos, para que la reversión funcione (el historial m2m crea
>   una versión).

**Datos nuevos:**

- Catálogo `Sector`, con los 13 sectores del Excel.
- En la AOP: `sector` y `ubicacion` (punto, EPSG:4326).
- En el trámite: `codigo_licencia`.

**Importador «Licencias aprobadas»** en Licencias → Importar (solo administrador):

1. Se sube el Excel. El sistema reconoce las columnas y **no guarda nada todavía**.
2. Muestra un informe de revisión, descargable en Excel, con cada licencia: la AOP encontrada, el trámite, la acción a realizar y el estado de la coordenada.
3. Las filas dudosas (las 1 + 19 sin AOP segura, las 9 en otro municipio y las 3 coordenadas dañadas) se resuelven ahí: elegir la AOP, crear una nueva, corregir la coordenada u omitir la fila.
4. Al confirmar, se completan o crean los trámites, se ubican las AOP y se crean las categorías que falten. La importación entera se puede **revertir**.

Detalles:

- Las coordenadas aceptan todos los formatos del Excel. La zona UTM 19S/20S se elige según dónde cae el punto, y se controla que esté dentro del municipio declarado.
- Los textos con variantes (municipios, tipos de licencia) usan las **equivalencias** que ya tiene el revisor de datos: una vez resuelto un texto, el sistema lo recuerda.

> **Cambiado por D46 (2026-12-29):** no hay página propia; las licencias son una capa del visor dentro de la unidad de
> Fiscalización (`licencias/mapa.py` sirve sus datos en `/licencias/mapa/datos/`). Lo de abajo era el plan original.

**Página «Mapa de licencias»** (`/licencias/mapa/`), para los tres roles:

- Mapas base, límites municipales y un **punto por AOP**, coloreado por tipo de licencia.
- Filtros por tipo, sector, municipio, año de emisión y texto, con un contador de resultados.
- Al hacer clic en un punto: AOP, licencia, código, fecha, municipio y sector (el funcionario, solo sus columnas), con un enlace a la ficha de la AOP.
- Exportar a Excel lo filtrado.

**Ubicar a mano** en la ficha de la AOP (administrador y funcionario): escribir el este y el norte UTM (la zona se detecta sola) o hacer clic en el mapa. Sirve para las 17 licencias sin coordenadas y para las nuevas.

## Fase 4 — Sección «Plazos y alertas»

> **Hecha (2026-12-29).** Vista `plazos` en `licencias/views.py`, migración `0013`, pruebas en `tests_carpetas.py`.
> Configuración conserva solo las listas (nombre, final, activo, sigla, consulta) y las columnas del funcionario; los días,
> el aviso, la periodicidad, la base legal, los feriados y el plazo de préstamo se editan solo aquí (una sola fuente).
> Cada categoría puede tener su propio aviso previo (vacío = el general). El Funcionario no ve esta página.

Página **`/licencias/plazos/`**: el administrador la edita y el Director la consulta.

- **Por tipo de licencia o categoría**: días de plazo, si son hábiles o calendario, desde cuándo se cuentan, días de aviso previo y **base legal** (norma y artículo).
- **Por tipo de documento**: periodicidad (por ejemplo, el IMA anual) y su base legal.
- **Préstamo de carpetas**: cuántos días puede estar fuera una carpeta antes de avisar.
- **Feriados**: se mueven aquí desde Configuración.
- Cada cambio queda en el historial (quién, cuándo, valor anterior).
- Las alertas actuales (`licencias/alertas.py`, `plazos.py`) pasan a leer de aquí. Una categoría sin días se marca «sin plazo configurado», para que el administrador lo complete.

## Fase 5 — Seguimiento de carpetas («Hoja de registro de biblioteca»)

> **Hecha (2026-12-29).** `licencias/carpetas.py`, modelo `PrestamoCarpeta` (una sola carpeta prestada a la vez por AOP,
> restricción en la base), plantillas `carpetas.html` y `hoja_biblioteca.html`. En la hoja, «IMAs renovación» son los IMA
> presentados desde la primera renovación (regla provisional: no está definida en las reglas del negocio). «IMAs APR»
> (aprobado) e «IMAs OBS» (observado) llevan solo las fechas en que ocurrió (fecha del resultado; si falta, la de
> presentación); APR = categoría final, OBS = categoría que empieza con «OBS»; los IMA en trámite no se anotan.

**Préstamo y devolución.** Nuevo registro `PrestamoCarpeta`, con historial:

| Campo | De la hoja |
|---|---|
| `aop` | AOP |
| `fecha_prestamo` | FECHA |
| `solicitante` (de la lista de técnicos y legales) y `tipo` (técnico / legal) | TÉCNICO/LEGAL |
| `motivo` | MOTIVO |
| `ci_ce_informe` | CI/CE (INFORME) |
| `fecha_devolucion` (vacía mientras la carpeta está fuera) | — |
| `registrado_por`, `recibido_por` | Reemplaza el «sello y firma» |

- En la **ficha de la AOP**: «Prestar carpeta» y «Registrar devolución». No se puede prestar una carpeta que ya está fuera.
- Página **«Carpetas fuera de biblioteca»**: quién tiene cada una y desde hace cuántos días. Si pasa el plazo de la Fase 4, aparece en Alertas.

**Informe «Hoja de registro de biblioteca»** por AOP: PDF desde el navegador (como la ficha técnica) y Excel, **con lo que ya existe**:

| Cabecera de la hoja | Se llena con |
|---|---|
| AOP | Nombre de la AOP |
| Licencia | Último trámite con categoría final: tipo, código y fecha de emisión |
| Observaciones | Observaciones de los trámites de la AOP |
| IMAs APR / OBS | Trámites de IMA por gestión, según su resultado |
| Renovación / IMAs renovación | Trámites de renovación y sus IMA |
| Inicio de actividades, C.R.L., Copia legalizada, Actualización | **En blanco** por ahora (se agregarán como datos más adelante) |
| Registro del personal que solicitó | Los préstamos de la carpeta, con espacio para firmar al imprimir |

También habrá un **informe de movimientos** por fechas, persona o AOP, en Excel.

## Fase 6 — Servidor nuevo y copia de los datos de JESUS-UGA

1. Instalar en la PC nueva con `instalar.ps1`, ya simplificado en la Fase 1.
2. **Copiar los datos**: respaldo completo de `gestionrh_prod` en JESUS-UGA (`pg_dump`) y restauración en el servidor nuevo, **como el usuario de la base**, para no repetir el error de permisos.
3. **Importar** el Excel de licencias aprobadas en el servidor nuevo, después de probarlo en desarrollo.
4. **Red**: abrir el 443 a las redes de Piso 4 y Planta baja (las da Infraestructura). Pedir un nombre en el DNS.
5. **Certificado**: instalar la raíz de Caddy en las PCs de ambos pisos, o usar el de la CA interna.
6. **Respaldos**: el diario automático, una copia fuera de la PC y **probar una restauración**.
7. **JESUS-UGA (Piso 3)**: se actualiza con la Fase 1 y se quitan las variables `LICENCIAS_*` de su `.env`.

## Fase 7 — Verificación y entrega

- Las pruebas automáticas pasan.
- Prueba con una cuenta de cada rol desde Piso 4 y desde Planta baja.
- El mapa muestra las licencias importadas, y los filtros cuadran con el Excel.
- Una alerta aparece con los días configurados.
- Ciclo de una carpeta: préstamo → aparece en «fuera de biblioteca» → devolución → hoja impresa.
- Capacitación corta por rol y visto bueno del responsable.

## Orden

Fase 1 → 2 → 3 → 4 → 5, en ese orden: cada una se apoya en la anterior. La Fase 6 se prepara en paralelo (PC, red, DNS, certificado) y se instala con el código ya terminado.

## Respuestas (2026-12-29)

1. **JESUS-UGA no tendrá Licencias**: se borran de allí más adelante. Por ahora sigue sirviendo para pruebas.
2. **Todo lo dudoso de la importación queda «por revisar» con prioridad Alta, Media o Baja**, en la misma revisión de datos que ya existe. Se importa igual y se corrige después:
   - **Alta**: AOP sin coincidencia segura o nombre distinto.
   - **Media**: coordenada en otro municipio o dañada.
   - **Baja**: vínculo por número FNCA con nombre parecido, o licencia sin coordenadas.
