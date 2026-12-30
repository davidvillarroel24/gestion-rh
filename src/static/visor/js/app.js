// Punto de entrada del visor: carga la configuración, arma el mapa, los
// paneles y la cinta de herramientas.

import { emitir, estado, on, setModo } from "./estado.js";
import { get } from "./api.js";
import { capaDeGeometria, capasDeProyectos, iniciarCapas, irALicencia, recargarLicencias, recargarProyectos, urlExcelLicencias } from "./capas.js";
import { iniciarCinta } from "./cinta.js";
import { irACoordenada } from "./coordenadas.js";
import { dibujar, editar, editarGeometria, iniciarEdicion, porCoordenadas } from "./edicion.js";
import { abrirEditor, iniciarEditorProyecto } from "./editor-proyecto.js";
import { configurarEtiquetas, etiquetasActivas } from "./etiquetas.js";
import { abrirExportar } from "./exportar.js";
import { enfocarFiltros, iniciarFiltros } from "./filtros.js";
import { abrirLogos } from "./logos.js";
import { iniciarIdentificar, mostrarFicha } from "./identificar.js";
import {
  agregarMarcador, ajustarA, borrarMarcador, crearMapa, getMapa, haySiguiente, hayAnterior, irAMarcador,
  irExtensionTotal, marcadores, setMapaBase, vistaAnterior, vistaSiguiente,
} from "./mapa.js";
import { alternarLeyenda, iniciarLeyenda, leyendaVisible } from "./leyenda.js";
import { iniciarMedir, limpiarMediciones } from "./medir.js";
import { iniciarSeleccion, limpiar, porRectangulo, porUbicacion, zoomSeleccion } from "./seleccion.js";
import { estaVisible, iniciarTabla, mostrar as mostrarTabla, recargar as recargarTabla } from "./tabla.js";
import { aviso, menu, mensaje, panel } from "./ui.js";

const V = window.VISOR;
const modo = (m) => () => setModo(m);
const enModo = (m) => () => estado.modo === m;
const permiso = (p) => () => Boolean(estado.config.permisos[p]);
const hayLicencias = () => Boolean(estado.config.licencias);

function cinta() {
  return [
    { pestana: "Mapa", grupos: [
      { titulo: "Navegar", botones: [
        { etiqueta: "Acercar", icono: "zoom-in", accion: () => getMapa().zoomIn() },
        { etiqueta: "Alejar", icono: "zoom-out", accion: () => getMapa().zoomOut() },
        { etiqueta: "Extensión total", icono: "arrows-fullscreen", accion: irExtensionTotal },
        { etiqueta: "Vista anterior", icono: "arrow-left-circle", accion: vistaAnterior, habilitado: hayAnterior },
        { etiqueta: "Vista siguiente", icono: "arrow-right-circle", accion: vistaSiguiente, habilitado: haySiguiente },
        { etiqueta: "Marcadores", icono: "bookmark-star", accion: (b) => menu(b, [
          { etiqueta: "Guardar vista actual…", icono: "plus-lg", accion: agregarMarcador },
          ...(marcadores().length ? ["-"] : []),
          ...marcadores().map((m) => ({ etiqueta: m.nombre, icono: "geo-alt", accion: () => irAMarcador(m) })),
          ...(marcadores().length ? ["-", { etiqueta: "Borrar un marcador…", icono: "trash", accion: () => {
            const nombre = prompt(`Nombre del marcador a borrar:\n${marcadores().map((m) => m.nombre).join(", ")}`);
            const i = marcadores().findIndex((m) => m.nombre === nombre);
            if (i >= 0) borrarMarcador(i);
          } }] : []),
        ]) },
      ] },
      { titulo: "Mapa base", botones: [
        { etiqueta: "Mapa base", icono: "map", accion: (b) => menu(b, estado.config.mapas_base.map((m) => ({
          etiqueta: m.nombre, icono: estado.mapaBase === m.id ? "check2" : "", accion: () => setMapaBase(m.id) }))) },
      ] },
      { titulo: "Paneles", botones: [
        { etiqueta: "Capas y filtros", icono: "layers", activo: () => !document.getElementById("visor").classList.contains("sin-capas"),
          accion: () => { document.getElementById("visor").classList.toggle("sin-capas"); emitir("distribucion"); } },
        { visible: permiso("proyectos"), etiqueta: "Tabla de atributos", icono: "table", activo: estaVisible, accion: () => mostrarTabla() },
        { etiqueta: "Actualizar datos", icono: "arrow-clockwise", accion: () => { recargarProyectos(); recargarLicencias(); recargarTabla(); } },
      ] },
      { titulo: "Salida", botones: [
        { etiqueta: "Leyenda", icono: "list-columns-reverse", activo: leyendaVisible, accion: alternarLeyenda,
          ayuda: "Mostrar u ocultar la leyenda (con el engranaje se elige qué muestra)" },
        { etiqueta: "Etiquetas", icono: "fonts", activo: etiquetasActivas, accion: configurarEtiquetas,
          ayuda: "Nombres de regiones, provincias y municipios: tamaño, color y moverlos" },
        { etiqueta: "Exportar imagen", icono: "image", accion: abrirExportar, ayuda: "Descargar la vista actual del mapa con su leyenda (PNG)" },
      ] },
    ] },
    { pestana: "Selección", grupos: [
      { titulo: "Seleccionar", botones: [
        { visible: permiso("proyectos"), etiqueta: "Por rectángulo", icono: "bounding-box", accion: porRectangulo, activo: enModo("seleccion-rectangulo") },
        { visible: permiso("proyectos"), etiqueta: "Por atributos", icono: "funnel", accion: enfocarFiltros, ayuda: "Filtrar por unidad, estado, municipio, gestión o texto" },
        { visible: permiso("proyectos"), etiqueta: "Por ubicación", icono: "pin-map", accion: porUbicacion, ayuda: "Proyectos dentro de un municipio" },
      ] },
      { titulo: "Selección actual", botones: [
        { visible: permiso("proyectos"), etiqueta: "Zoom a selección", icono: "zoom-in", accion: zoomSeleccion, habilitado: () => estado.seleccion.size > 0 },
        { visible: permiso("proyectos"), etiqueta: "Limpiar selección", icono: "x-square", accion: limpiar, habilitado: () => estado.seleccion.size > 0 },
      ] },
    ] },
    { pestana: "Edición", grupos: [
      { titulo: "Dibujar a mano", botones: [
        { visible: permiso("proyectos"), etiqueta: "Punto", icono: "geo-alt", accion: () => dibujar("Point"), habilitado: permiso("crear_geometria") },
        { visible: permiso("proyectos"), etiqueta: "Varios puntos", icono: "geo", accion: () => dibujar("Point", { continuo: true }), habilitado: permiso("crear_geometria") },
        { visible: permiso("proyectos"), etiqueta: "Línea", icono: "bezier2", accion: () => dibujar("LineString"), habilitado: permiso("crear_geometria") },
        { visible: permiso("proyectos"), etiqueta: "Polígono", icono: "pentagon", accion: () => dibujar("Polygon"), habilitado: permiso("crear_geometria") },
      ] },
      { titulo: "Otras formas", botones: [
        { visible: permiso("proyectos"), etiqueta: "Por coordenadas", icono: "123", accion: porCoordenadas, habilitado: permiso("crear_geometria") },
      ] },
      { titulo: "Modificar", botones: [
        { visible: permiso("proyectos"), etiqueta: "Editar / eliminar", icono: "pencil-square", accion: editar, activo: enModo("editar"), habilitado: permiso("editar_geometria") },
      ] },
    ] },
    { pestana: "Datos", grupos: [
      { titulo: "Proyectos", botones: [
        { visible: permiso("proyectos"), etiqueta: "Tabla de atributos", icono: "table", activo: estaVisible, accion: () => mostrarTabla() },
        { visible: permiso("proyectos"), etiqueta: "Nuevo proyecto", icono: "plus-square", habilitado: permiso("crear_proyecto"),
          accion: () => abrirEditor({ titulo: "Nuevo proyecto" }) },
      ] },
      { titulo: "Licencias", botones: [
        { etiqueta: "Excel – licencias", icono: "file-earmark-excel", visible: hayLicencias,
          accion: () => { window.location.href = urlExcelLicencias(); }, ayuda: "Las licencias de la capa, con los filtros del visor" },
        { etiqueta: "Trámites", icono: "file-earmark-check", visible: permiso("licencias"), accion: () => location.assign(V.licencias) },
      ] },
      { titulo: "Intercambio", botones: [
        { visible: permiso("proyectos"), etiqueta: "Importar", icono: "box-arrow-in-down", accion: () => location.assign(V.importar) },
        { visible: permiso("proyectos"), etiqueta: "Plantillas Excel", icono: "file-earmark-spreadsheet", accion: () => location.assign(`${V.importar}#plantillas`) },
        { visible: permiso("proyectos"), etiqueta: "Exportar", icono: "box-arrow-up", accion: (b) => menu(b, [
          { etiqueta: "Excel – proyectos filtrados", icono: "file-earmark-excel", accion: () => exportar("excel/") },
          { etiqueta: "Excel – solo la selección", icono: "check2-square", accion: () => exportar("excel/", true) },
          "-",
          { etiqueta: "GeoJSON – geometrías filtradas", icono: "filetype-json", accion: () => exportar("geojson/") },
          { etiqueta: "KML (Google Earth) – geometrías filtradas", icono: "globe-americas", accion: () => exportar("kml/") },
        ]) },
      ] },
    ] },
    { pestana: "Análisis", grupos: [
      { titulo: "Consultar", botones: [
        { etiqueta: "Identificar", icono: "info-circle", accion: modo("identificar"), activo: enModo("identificar") },
        { etiqueta: "Ir a coordenada", icono: "crosshair", accion: irACoordenada },
      ] },
      { titulo: "Medir", botones: [
        { etiqueta: "Distancia", icono: "rulers", accion: modo("medir-distancia"), activo: enModo("medir-distancia") },
        { etiqueta: "Área", icono: "bounding-box-circles", accion: modo("medir-area"), activo: enModo("medir-area") },
        { etiqueta: "Borrar medidas", icono: "eraser", accion: limpiarMediciones },
      ] },
      { titulo: "Resumen", botones: [
        { visible: permiso("proyectos"), etiqueta: "Tarjetas y gráficas", icono: "bar-chart", accion: () => abrirReportes() },
        { visible: permiso("proyectos"), etiqueta: "Alertas", icono: "exclamation-triangle", accion: () => abrirReportes({}, "#alertas") },
      ] },
    ] },
    { pestana: "Reportes", grupos: [
      { titulo: "Imprimir", botones: [
        { etiqueta: "Imprimir mapa", icono: "printer", accion: () => window.print() },
        { etiqueta: "Exportar imagen", icono: "image", accion: abrirExportar, ayuda: "Descargar la vista actual del mapa con su leyenda (PNG)" },
        { etiqueta: "Leyenda", icono: "list-columns-reverse", activo: leyendaVisible, accion: alternarLeyenda },
        { etiqueta: "Logotipos", icono: "images", visible: permiso("logos"), accion: () => abrirLogos(),
          ayuda: "Logos institucionales para la imagen exportada del mapa: subir, cambiar el orden, activar y borrar" },
      ] },
      { titulo: "Reportes", botones: [
        { visible: permiso("proyectos"), etiqueta: "Ficha técnica", icono: "file-earmark-text", accion: abrirFicha },
        { visible: permiso("proyectos"), etiqueta: "Por municipio", icono: "file-earmark-bar-graph", accion: () => abrirReportes({ por: "municipio" }) },
        { visible: permiso("proyectos"), etiqueta: "Por fuente", icono: "cash-coin", accion: () => abrirReportes({ por: "fuente" }) },
      ] },
    ] },
    { pestana: "Administración", grupos: [
      { titulo: "Sistema", botones: [
        { etiqueta: "Administración", icono: "gear", visible: permiso("administracion"), accion: () => location.assign(V.admin) },
        { etiqueta: "Catálogos", icono: "list-ul", visible: permiso("administracion"), accion: () => location.assign(`${V.admin}proyectos/`) },
        { etiqueta: "Usuarios", icono: "people", visible: permiso("administracion"), accion: () => location.assign(V.usuarios) },
      ] },
      { titulo: "Licencias ambientales", botones: [
        { etiqueta: "Trámites", icono: "file-earmark-check", visible: permiso("licencias"), accion: () => location.assign(V.licencias) },
        { etiqueta: "Configuración", icono: "sliders", visible: permiso("administra_licencias"), accion: () => location.assign(`${V.licencias}configuracion/`) },
        { etiqueta: "Plazos y alertas", icono: "calendar-check", visible: permiso("ve_plazos_licencias"), accion: () => location.assign(`${V.licencias}plazos/`) },
      ] },
    ] },
  ];
}

// Reportes con los mismos filtros del visor (en la misma pestaña: varias pestañas abiertas causan errores al guardar).
function abrirReportes(extra = {}, ancla = "") {
  location.assign(`${V.reportes}?${new URLSearchParams({ ...estado.filtros, ...extra })}${ancla}`);
}

// Ficha técnica de lo filtrado o, si hay selección, de los proyectos seleccionados.
function abrirFicha() {
  const parametros = new URLSearchParams(estado.filtros);
  if (estado.seleccion.size) parametros.set("ids", [...estado.seleccion].join(","));
  location.assign(`${V.reportes}ficha/?${parametros}`);
}

// Descarga con los mismos filtros del visor (y solo la selección si se pide).
function exportar(ruta, soloSeleccion = false) {
  if (soloSeleccion && !estado.seleccion.size) {
    aviso("No hay proyectos seleccionados.");
    return;
  }
  const parametros = new URLSearchParams(estado.filtros);
  if (soloSeleccion) parametros.set("ids", [...estado.seleccion].join(","));
  window.location.href = `${V.importar}exportar/${ruta}?${parametros}`;
}

function salir() {
  const formulario = document.createElement("form");
  formulario.method = "post";
  formulario.action = V.salir;
  formulario.append(document.querySelector("[name=csrfmiddlewaretoken]").cloneNode());
  document.body.append(formulario);
  formulario.submit();
}

// Herramientas de dibujo (medir, rectángulo, dibujar) se apagan al cambiar de modo o con Esc.
function iniciarModos() {
  const mapa = getMapa();
  mapa.on("pm:create", (e) => emitir("dibujo-creado", { layer: e.layer, forma: e.shape, modo: estado.modo }));
  on("modo", (m) => {
    if (m !== "dibujar") mapa.pm.disableDraw();
    if (m === null) mensaje("");
    document.getElementById("mapa").style.cursor = m ? "crosshair" : "";
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    mapa.pm.disableDraw();
    if (estado.modo === "dibujar") panel.cerrar();
    else setModo(null, { alternar: false });
  });
}

async function iniciar() {
  try {
    estado.config = await get("config/");
  } catch (error) {
    aviso(`No se pudo iniciar el visor: ${error.message}`, "error");
    return;
  }
  // Usuario y rol en la barra de estado, con «Salir» (visible para todos los roles).
  const { nombre, roles } = estado.config.usuario;
  const usuario = document.getElementById("estado-usuario");
  usuario.textContent = `${nombre}${roles.length ? ` · ${roles.join(", ")}` : ""} · `;
  const botonSalir = document.createElement("button");
  botonSalir.type = "button";
  botonSalir.className = "enlace-salir";
  botonSalir.innerHTML = '<i class="bi bi-box-arrow-right"></i> Salir';
  botonSalir.addEventListener("click", salir);
  const enlaceClave = document.createElement("a");
  enlaceClave.href = V.miCuenta;
  enlaceClave.className = "enlace-salir";
  enlaceClave.innerHTML = '<i class="bi bi-person"></i> Mi cuenta';
  usuario.append(enlaceClave, " · ", botonSalir);
  crearMapa();
  iniciarModos();
  iniciarFiltros();
  const licenciasCargadas = iniciarCapas();
  iniciarLeyenda();
  iniciarTabla();
  iniciarSeleccion();
  iniciarIdentificar();
  iniciarMedir();
  iniciarEdicion();
  iniciarEditorProyecto();
  iniciarCinta(cinta());
  abrirProyectoDeLaUrl();
  editarGeometriaDeLaUrl();
  licenciasCargadas.then(abrirLicenciaDeLaUrl);
}

// /visor/?aop=<id> («ver en el visor» desde la ficha de la AOP en Licencias): acerca a su punto.
function abrirLicenciaDeLaUrl() {
  const id = Number(new URLSearchParams(location.search).get("aop"));
  if (id && !irALicencia(id)) aviso("Esa AOP no tiene ubicación en el mapa (o no está en lo filtrado).", "info");
}

// /visor/?proyecto=<id> (enlaces de las alertas): abre su ficha y acerca a sus geometrías.
function abrirProyectoDeLaUrl() {
  const id = Number(new URLSearchParams(location.search).get("proyecto"));
  if (!id) return;
  mostrarFicha(id);
  let pendiente = true; // solo la primera carga: después el usuario navega libre
  on("proyectos-cargados", () => {
    if (!pendiente) return;
    pendiente = false;
    const capas = capasDeProyectos(new Set([id]));
    if (capas.length) ajustarA(capas);
  });
}

// /visor/?geometria=<id> («Editar en el mapa» desde la página del proyecto abierta sola).
function editarGeometriaDeLaUrl() {
  const id = Number(new URLSearchParams(location.search).get("geometria"));
  if (!id) return;
  const quitar = on("proyectos-cargados", () => {
    quitar();
    const capa = capaDeGeometria(id);
    if (!capa) {
      aviso("Esa geometría no está visible con los filtros actuales.", "error");
      return;
    }
    ajustarA([capa]);
    editarGeometria(id);
  });
}

iniciar();
