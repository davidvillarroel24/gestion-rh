# Plan de trabajo: MVP de PWA para Licencias

**Elaborado por Codex** · 2026-12-21  
**Estado:** Paso 1 en implementación: se está añadiendo una matriz configurable por rol, sede, operación y campo; no hay perfiles habilitados por defecto.

Este documento describe el MVP de una PWA para el módulo de Licencias. La web actual de Django sigue siendo la interfaz de oficina; no se migrará el resto del sistema a Vue. La PWA y la API se limitan a Licencias.

## Alcance acordado

- El MVP cubre el intercambio entre **PLANTA-BAJA** y **PISO-4**. **PISO-3** se incorpora después de validar el flujo.
- Cada piso ejecutará la misma versión de la aplicación, con instalación, configuración y base PostgreSQL propias.
- El teléfono puede conectarse a la API de la instalación disponible en su red. Fuera de esa red, puede conservar cambios y transportar paquetes cifrados.
- Los destinos se registran por nombre y dirección. Cada instalación muestra un QR con su identidad, dirección HTTPS e información de clave pública. El QR se puede escanear o cargar desde imagen.
- Ambas sedes pueden crear y editar trámites. Cada cambio se puede enviar en cualquier dirección y no se exige una sincronización inicial en un sentido fijo.
- Cada trámite tendrá un UUID global inmutable, conservado al copiarlo entre bases. El PK de Django seguirá siendo local y no se usará como identidad compartida.
- Cada evento identifica el trámite y si lo creó o editó, con sus valores `antes` y `después`. El receptor aplica el cambio solo si su estado coincide con `antes`; si no, conserva el evento como pendiente/conflicto, sin pisar cambios.
- Las fechas de creación y edición se guardan con zona horaria y precisión disponible para auditoría, pero no se usan como identificadores: los relojes y las precisiones de dos bases no garantizan unicidad.
- El paquete respeta la estructura completa del trámite. La operación y los permisos determinan qué campos se aceptan; importar no reemplaza ciegamente la fila completa.
- Los paquetes se cifran para el servidor de destino. El funcionario no introduce una contraseña adicional de cifrado. El backend destinatario descifra con su clave privada tras la autenticación del usuario.
- La PWA guarda datos de trabajo offline con caducidad, bloqueo por inactividad y aviso antes de eliminar cambios locales pendientes.

## Paso 1 — Acordar flujo y permisos

### Revisión del código actual

- `core/roles.py` define los roles **Funcionario de licencias** y **Administrador de licencias**.
- El Funcionario puede ver, agregar y cambiar trámites y AOP; no tiene permiso de borrado.
- `licencias/tabla.py` determina las columnas permitidas al Funcionario desde `ConfiguracionLicencias.columnas_funcionario`. Cada usuario puede elegir cuáles de esas columnas mostrar.
- `licencias/edicion.py` oculta los campos no permitidos y conserva sus valores al guardar. Esta regla es parte del comportamiento actual que debe respetar la API.
- El sistema actual no diferencia permisos por piso ni define una lista de campos exclusiva para Planta baja frente a Piso 4. La configuración vigente de columnas del Funcionario es común, no una matriz por instalación.

### Flujo operativo acordado

**Matriz de permisos PWA:** la lista `ConfiguracionLicencias.columnas_funcionario`, que el Administrador de Licencias mantiene en Configuración, limita lectura y escritura del Funcionario en la PWA. Los perfiles por sede y operación pueden restringir más esa lista. El Administrador de Licencias dispone de todas las columnas y todos los campos técnicamente editables, sin perfil separado. La API ya aplica esta regla en consulta de perfiles, consulta de trámites y validación de paquetes.

| Evento | Dirección | Regla de recepción |
|---|---|---|
| Trámite creado | Cualquiera de las dos sedes | Identificar por UUID global; crear una vez y registrar el evento para deduplicarlo. |
| Trámite editado | Cualquiera de las dos sedes | Comparar `antes` con el estado local; aplicar `después` si coincide, o dejarlo para resolución si diverge. |
| Piso 3 | Fuera del MVP | Se incorpora después de validar ambas direcciones entre Planta baja y Piso 4. |

### Reglas que se aplicarán

1. La API autentica al usuario y aplica permisos en el servidor; ocultar campos en la PWA no concede autorización.
2. La instalación de destino se identifica por un ID estable (`PLANTA-BAJA` o `PISO-4`), no solo por su dirección IP.
3. El trámite lleva UUID global estable. Cada cambio lleva UUID de evento, sede/instalación de origen, fecha, tipo `CREADO`/`EDITADO`, y valores antes/después.
4. La recepción es idempotente por UUID de evento. Repetir un paquete no duplica trámites ni reaplica cambios.
5. No hay dirección obligatoria. Si llega una edición antes de la creación que la precede, se conserva pendiente hasta que su estado base esté disponible; si el estado ya diverge por edición concurrente, se informa conflicto sin sobrescritura.
6. Cada importación registra usuario, sedes, fecha, resultado e identificador del paquete/evento.
7. Los perfiles de intercambio autorizan campos por rol, sede y acción. Falta acordar la matriz para habilitar escritura.

### Cierre del paso 1

El flujo general está documentado y la implementación inicial del modelo de perfiles de intercambio y su pantalla de configuración está en curso. Cada perfil define lectura y escritura por rol, sede y operación; sin perfil activo, no se entregan ni aceptan campos. Falta cerrar con el área la matriz inicial y resolver cómo se registran las modificaciones manuales offline antes de habilitar escrituras en la API.

## Plan de implementación del MVP

### Paso 2 — Definir el contrato del paquete

- Enumerar columnas del trámite, AOP y relaciones necesarias para el intercambio.
- Definir IDs estables de origen/destino, versión del formato, operación y deduplicación.
- Definir cómo expresar campos nulos, referencias a catálogos y conflictos.

**Avance del contrato (v2):** `src/licencias/paquetes.py` transporta eventos `CREADO`/`EDITADO` con UUID de evento, UUID global de tr?mite, fecha con zona horaria y valores `antes`/`despues`. Filtra campos por acci?n y rechaza esquemas, destino, fechas, eventos duplicados y campos no autorizados. Permite eventos de ambas acciones en cualquier orden; la recepci?n se implementa en `POST /licencias/api/intercambio/aplicar/` y conserva pendientes/conflictos por UUID.

**Identidad estable del trámite (2026-12-22):** `Tramite.intercambio_id` es UUID global e inmutable; el ID entero de Django permanece local. La migración `0005_identidad_intercambio_tramite` asignó UUID a los **34.355** trámites locales, sin nulos ni duplicados, y los conserva en las filas históricas. La migración está aplicada en desarrollo y el contrato v2 incluye el UUID. Las fechas quedan para auditoría. `0006_accion_editar_intercambio` sustituye la acción direccional `SEGUIMIENTO` por `EDITAR`.

**Eventos de salida (punto 2):** cada alta de `Tramite` genera un evento `CREADO` con UUID de evento, UUID global de trámite y estado posterior completo. Cada guardado que cambia datos genera `EDITADO` con pares `antes`/`despues` solo para los campos modificados; guardar sin cambios no crea evento. Las referencias se serializan mediante nombres/códigos y no PK locales. El evento y el trámite se guardan atómicamente. La migración `0007_eventos_intercambio_licencias` crea el registro de eventos. La API todavía no empaqueta estos eventos ni aplica los recibidos.

**Recepción (punto 3):** `POST /licencias/api/intercambio/aplicar/` valida identidad, destino y permisos, deduplica por UUID de evento y aplica altas/ediciones dentro de transacciones. Si ya existe el UUID global, una creación igual se considera aplicada y una distinta queda en conflicto. Para editar se comparan los campos `antes`; ante divergencia no se escribe nada. Una edición que llega antes de su creación queda pendiente y se reintenta cuando llega la creación. Catálogos, municipios y proyectos faltantes quedan pendientes; el admin conserva el detalle por evento. La migración `0008_recepcion_eventos_intercambio` registra paquetes y estado individual (`APLICADO`, `PENDIENTE`, `CONFLICTO`). La ruta `/validar/` sigue siendo de solo validación.

### Paso 3 — Crear la API de Licencias

**Base de pruebas inicial (2026-12-22):** existen `GET /licencias/api/intercambio/identidad/`, `GET /licencias/api/intercambio/perfil/?operacion=...`, `GET /licencias/api/intercambio/tramites/` y `POST /licencias/api/intercambio/validar/` / `aplicar/`. La consulta usa solo columnas autorizadas por un perfil `CONSULTAR` activo, acepta paginación (`desde`, `limite`, máximo 100), limita búsqueda a campos autorizados y devuelve el UUID global del trámite. Perfil, consulta y validación requieren sesión y rol de Licencias. Validar no escribe trámites; el paquete todavía no se cifra. Ya existe el shell instalable `/licencias/movil/`; faltan las escrituras y sincronización. Las pruebas de API y contrato ya pasan: **30 en total** con `manage.py test licencias.tests_api_intercambio licencias.tests_paquetes --keepdb`. Para preparar el test DB, `postgres` tuvo que instalar PostGIS en `test_gestionrh`. La suite descubrió y corrigió tres problemas de la API/plantilla. Se generó además `proyectos.0006_document_history_validator` para reflejar en migraciones la validación que ya tenía el histórico de documentos.

**Arranque local:** desde `gestion-rh/src`, ejecutar `..\.venv\Scripts\python.exe manage.py migrate`, luego `..\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8001`. Comprobar `http://127.0.0.1:8001/licencias/api/intercambio/identidad/`; para la suite, el rol PostgreSQL necesita poder crear la base temporal de pruebas (o debe configurarse una base de test aislada con los permisos adecuados): `..\.venv\Scripts\python.exe manage.py test licencias.tests_api_intercambio licencias.tests_paquetes`.

- Consultar y descargar trámites autorizados.
- Crear y editar trámites desde cualquiera de las dos sedes, según el perfil de la persona.
- Exportar/importar cambios con antes/después y presentar el resumen de eventos y conflictos antes de confirmar.
- Reutilizar validaciones de modelos, roles y reglas de Licencias.

### Paso 4 — Identidad, QR y destinos

- Crear identidad estable por instalación y endpoint de identidad de API.
- Generar claves por instalación; mantener la clave privada fuera del repositorio y restringida al servicio.
- Generar QR con nombre, dirección HTTPS, ID y clave pública.
- Permitir registrar destinos en la configuración web de cada instalación y en cada celular, escaneando el QR o cargando una imagen.
- Verificar la identidad/huella al registrar por primera vez y avisar ante cambios posteriores de clave.

### Paso 5 — Cifrado e importación segura

- Cifrar cada paquete para la clave pública del destino; el backend receptor descifra con su clave privada.
- Validar integridad, versión, origen, destino, autorización y repetición antes de modificar datos.
- Registrar el resultado de la importación y permitir revisar errores y conflictos.

### Paso 6 — PWA móvil

**Primer shell móvil (2026-12-22):** `/licencias/movil/` incluye manifest, icono SVG, service worker servido desde `/licencias/sw.js` y una pantalla adaptable que consulta la lista autorizada. El manifest se sirve en `/licencias/manifest.webmanifest` con `application/manifest+json`. El worker guarda solo CSS/JS/manifest/icono y una página offline; nunca guarda la respuesta API ni páginas autenticadas. La consulta necesita conexión y un perfil activo. Para instalar en un teléfono se debe publicar bajo HTTPS accesible desde ese teléfono; `runserver 127.0.0.1:8001` solo sirve a esta PC. La prueba HTTP confirmó el manifest con estado 200 y MIME correcto. Las pruebas de página/worker se ejecutaron junto con la suite de API y contrato: **23 pruebas aprobadas** usando PostgreSQL con PostGIS en `test_gestionrh`.

- Inicio de sesión, selector de servidor y registro de destinos.
- Consulta y búsqueda de trámites permitidos.
- Alta/edición autorizada y consulta en cualquiera de las sedes.
- Almacenamiento offline, cola visible de cambios pendientes, importar/exportar paquetes.
- Bloqueo por inactividad, reautenticación al volver y caducidad local con aviso previo a borrar cambios pendientes.
- Acción visible «Sincronizar»; no depender exclusivamente de sincronización automática en segundo plano.

### Paso 7 — Verificación del ciclo entre dos pisos

- Crear/editar en ambas sedes y enviar eventos en orden distinto, incluyendo una edición que llegue antes que su creación.
- Cubrir repetición de eventos, archivo alterado, destino incorrecto, permisos insuficientes, desconexión, cambios concurrentes y resolución de conflictos.
- Comprobar auditoría y expiración local antes de abrir el piloto.

### Paso 8 — Despliegue piloto

- Instalar la misma versión en Planta baja y Piso 4, cada una con su propia base y claves.
- Configurar PostgreSQL/PostGIS, Waitress, Caddy, HTTPS, firewall, respaldos y procedimiento de actualización.
- Incorporar Piso 3 después de validar el piloto.

## Criterio de aceptación

El MVP queda aceptado cuando un trámite con UUID global puede crearse/editarse en ambas sedes, sus eventos `antes/después` se pueden entregar en cualquier orden, se deduplican y aplican solo contra el estado esperado, quedan auditados y los conflictos no pisan datos silenciosamente.

### Avance de cifrado e importación (2026-12-25)

Se incorporó `cryptography==51.0.1`. `src/licencias/cifrado.py` cifra el paquete con AES-256-GCM y envuelve la clave con RSA-OAEP; el destino queda autenticado y las alteraciones se detectan. `GET /licencias/api/intercambio/identidad/` expone la clave pública y su huella SHA-256 cuando hay clave privada configurada. El comando `generar_clave_intercambio` crea la clave de instalación fuera del repositorio. `POST /licencias/api/intercambio/aplicar-cifrado/` requiere sesión y rol de Licencias, descifra solo para la sede destinataria y reutiliza la validación de campos, permisos, deduplicación y conflictos. La PWA ya permite seleccionar un archivo `.sdlic`/JSON cifrado y enviarlo con CSRF y confirmación del funcionario. Django admite cuerpos de hasta 4 MB; el contenido en claro del paquete está limitado a 2 MB.

El exportador y el registro manual de destinos ya están disponibles para pruebas. Continúan pendientes los QR y el almacenamiento de datos o cambios para trabajo offline.

### Avance para prueba de intercambio desde la PWA (2026-12-25)

Se agregó `POST /licencias/api/intercambio/exportar-cifrado/`. La instalación de origen toma eventos locales de salida, vuelve a filtrar sus columnas según la operación autorizada del usuario, verifica que la huella SHA-256 corresponda a la clave pública pegada y genera un `.sdlic` cifrado. El lote admite hasta 100 eventos y usa un cursor de ID que el funcionario avanza después de guardar o enviar el archivo. La PWA permite configurar manualmente sede, UUID, PEM y huella del destino en el almacenamiento local del dispositivo; también permite descargar e importar el archivo. La importación valida sesión, rol, destino y matriz de columnas en el backend.

**Prueba manual:** en cada instalación configura un UUID distinto, sede correcta y una ruta de clave privada fuera del repositorio en `deploy/.env`; ejecuta `manage.py generar_clave_intercambio`. Abre `/licencias/api/intercambio/identidad/` para copiar UUID, sede, PEM y huella de la instalación receptora. Después de configurar la identidad de origen, crea o edita un trámite de prueba para que se registre un evento con esa identidad. En la PWA de origen guarda ese destino y exporta; en la PWA de destino importa el `.sdlic` con un usuario autorizado para las acciones del paquete. Para instalarla en el teléfono, sirve el sitio con HTTPS confiable desde ese teléfono. La API de identidad funciona sin iniciar sesión; exportación, importación y consulta requieren sesión con acceso a Licencias.

Quedan fuera de esta prueba el QR, las altas/ediciones offline en el teléfono, el bloqueo y caducidad del almacenamiento local, y el flujo de sincronización automática. Los paquetes de eventos del servidor sí pueden probarse; la PWA todavía no genera cambios offline propios.