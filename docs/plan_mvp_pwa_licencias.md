# Plan de trabajo: MVP de PWA para Licencias

**Elaborado por Codex** · 2026-12-21  
**Estado:** Paso 1 en implementación: se está añadiendo una matriz configurable por rol, sede, operación y campo; no hay perfiles habilitados por defecto.

Este documento describe el MVP de una PWA para el módulo de Licencias. La web actual de Django sigue siendo la interfaz de oficina; no se migrará el resto del sistema a Vue. La PWA y la API se limitan a Licencias.

## Alcance acordado

- El MVP cubre el intercambio entre **PLANTA-BAJA** y **PISO-4**. **PISO-3** se incorpora después de validar el flujo.
- Cada piso ejecutará la misma versión de la aplicación, con instalación, configuración y base PostgreSQL propias.
- El teléfono puede conectarse a la API de la instalación disponible en su red. Fuera de esa red, puede conservar cambios y transportar paquetes cifrados.
- Los destinos se registran por nombre y dirección. Cada instalación muestra un QR con su identidad, dirección HTTPS e información de clave pública. El QR se puede escanear o cargar desde imagen.
- Planta baja crea trámites. Piso 4 importa los trámites nuevos y añade seguimiento. Piso 4 también puede exportar sus actualizaciones de vuelta a planta baja.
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

| Origen | Operación | Destino | Regla de importación |
|---|---|---|---|
| Planta baja | Trámite nuevo | Piso 4 | Crear si el ID de paquete/trámite no fue recibido antes; aceptar solo los campos autorizados para recepción. |
| Piso 4 | Seguimiento de trámite existente | Planta baja | Actualizar únicamente los campos autorizados para seguimiento; conservar los demás valores de Planta baja. |
| Piso 3 | Fuera del MVP | Por definir | Se añade después de validar los intercambios entre Planta baja y Piso 4. |

### Reglas que se aplicarán

1. La API autentica al usuario y aplica permisos en el servidor; ocultar campos en la PWA no concede autorización.
2. La instalación de destino se identifica por un ID estable (`PLANTA-BAJA`, `PISO-4` o `PISO-3`), no solo por su dirección IP.
3. Todo paquete lleva ID único, origen, destino, fecha, tipo de operación y datos del trámite con el esquema completo.
4. La importación es idempotente: un paquete recibido antes no duplica trámites ni reaplica cambios.
5. Los cambios que entren en conflicto se informan para revisión; no se resuelven sobrescribiendo silenciosamente una fila.
6. Cada importación registra usuario, sede de origen, sede de destino, fecha, resultado e identificador del paquete.
7. La lista exacta de campos de creación de Planta baja y de seguimiento de Piso 4 queda como configuración por cerrar antes de implementar los endpoints de escritura. Se debe derivar de las columnas actualmente habilitadas y de lo que el área autorice para cada sede; este documento no presupone nombres de campos no acordados.

### Cierre del paso 1

El flujo general está documentado y la implementación inicial del modelo de perfiles de intercambio y su pantalla de configuración está en curso. Cada perfil define lectura y escritura por rol, sede y operación; sin perfil activo, no se entregan ni aceptan campos. Falta cerrar con el área la matriz inicial y resolver cómo se registran las modificaciones manuales offline antes de habilitar escrituras en la API.

## Plan de implementación del MVP

### Paso 2 — Definir el contrato del paquete

- Enumerar columnas del trámite, AOP y relaciones necesarias para el intercambio.
- Definir IDs estables de origen/destino, versión del formato, operación y deduplicación.
- Definir cómo expresar campos nulos, referencias a catálogos y conflictos.

**Avance inicial:** `src/licencias/paquetes.py` fija `sdmayrh.licencias` versión 1 con UUID de paquete e instalaciones, origen/destino, operación, esquema de columnas, referencia de trámite por instalación + PK local y lista de campos por registro. El exportador filtra campos por la política de lectura; la validación de entrada rechaza destinos equivocados, referencias ajenas al trámite, duplicados dentro del paquete y valores en columnas no autorizadas por el rol receptor. `src/licencias/tests_paquetes.py` cubre filtrado, ida y vuelta, permisos, formato y versión, esquema, destinatario, metadatos y referencias; **9 pruebas pasan** con `manage.py test licencias.tests_paquetes` (sin base de datos). Se corrigió que el constructor aceptara paquetes duplicados que luego su propia validación rechazaba, y que origen y destino compartieran el mismo ID de instalación. `ReferenciaTramiteIntercambio` permitirá devolver seguimiento al ID local de origen y `PaqueteIntercambioRecibido` registrará IDs ya procesados. Falta conectar modelos y contrato a las vistas API y ejecutar la migración en el entorno Django de desarrollo.

### Paso 3 — Crear la API de Licencias

- Consultar y descargar trámites autorizados.
- Crear trámites nuevos de Planta baja.
- Recibir actualizaciones de seguimiento de Piso 4.
- Exportar/importar paquetes y presentar un resumen antes de confirmar.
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

- Inicio de sesión, selector de servidor y registro de destinos.
- Consulta y búsqueda de trámites permitidos.
- Alta en Planta baja y consulta de seguimiento de Piso 4.
- Almacenamiento offline, cola visible de cambios pendientes, importar/exportar paquetes.
- Bloqueo por inactividad, reautenticación al volver y caducidad local con aviso previo a borrar cambios pendientes.
- Acción visible «Sincronizar»; no depender exclusivamente de sincronización automática en segundo plano.

### Paso 7 — Verificación del ciclo entre dos pisos

- Alta en Planta baja → paquete cifrado → importación en Piso 4 → seguimiento → paquete de retorno → actualización en Planta baja.
- Cubrir duplicados, archivo alterado, destino incorrecto, permisos insuficientes, desconexión y conflictos.
- Comprobar auditoría y expiración local antes de abrir el piloto.

### Paso 8 — Despliegue piloto

- Instalar la misma versión en Planta baja y Piso 4, cada una con su propia base y claves.
- Configurar PostgreSQL/PostGIS, Waitress, Caddy, HTTPS, firewall, respaldos y procedimiento de actualización.
- Incorporar Piso 3 después de validar el piloto.

## Criterio de aceptación

El MVP queda aceptado cuando un trámite creado en Planta baja llega cifrado a Piso 4, recibe seguimiento, vuelve actualizado a Planta baja y queda auditado, sin duplicación ni pérdida silenciosa de cambios.
