// Capas del mapa y su tabla de contenidos (TOC):
// - Proyectos: una capa por unidad, con las geometrías filtradas.
// - Licencias: las AOP con ubicación, dentro de la unidad dueña de los trámites (Fiscalización, D46), por tipo de licencia.
// - Límites: departamento, regiones, provincias y municipios (simplificados según el zoom).

import { emitir, estado, on, parametrosMapa } from "./estado.js";
import { get } from "./api.js";
import { ajustarA, getMapa } from "./mapa.js";
import { iconoPunto } from "./simbolos.js";
import { aviso, esc } from "./ui.js";

const COLORES = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b", "#e377c2", "#17becf"];
const COLOR_SELECCION = "#f5c400";

const LIMITES = [
  { id: "departamento", nombre: "Departamento", visible: true, color: "#111111", relleno: false, estilo: { weight: 4.5 } },
  { id: "regiones", nombre: "Regiones", visible: false, color: "#7b3294", relleno: false, estilo: { weight: 4 } },
  { id: "provincias", nombre: "Provincias", visible: false, color: "#9c6ad1", relleno: false, estilo: { weight: 3.5, dashArray: "6 4" } },
  { id: "municipios", nombre: "Municipios", visible: true, color: "#555555", relleno: false, estilo: { weight: 2.8 } },
];
// Paleta para elegir el color de cada capa (además de «Otro color…»).
const PALETA = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b", "#e377c2", "#17becf",
                "#bcbd22", "#7f7f7f", "#111111", "#0b6e4f", "#f5c400", "#00a6ed", "#c2185b", "#5d4037"];
const RELLENO = 0.2; // opacidad del relleno transparente (por la opacidad de la capa)

// Colores, relleno y opacidad elegidos: se recuerdan en este navegador (si no se puede, se usan los de fábrica).
const CLAVE_ESTILOS = "visor.estilosCapas";
function leerEstilos() {
  try {
    return JSON.parse(localStorage.getItem(CLAVE_ESTILOS)) || {};
  } catch {
    return {};
  }
}
function guardarEstilo(clave, estiloCapa) {
  try {
    const todos = leerEstilos();
    todos[clave] = estiloCapa;
    localStorage.setItem(CLAVE_ESTILOS, JSON.stringify(todos));
  } catch {
    // modo privado o almacenamiento bloqueado: el cambio vale solo para esta sesión
  }
}

const proyectos = {}; // unidadId -> { unidad, color, grupo, visible, opacidad, cantidad }
let licencias = null;  // { cfg, grupo, visible, opacidad, cantidad, tipos } si el usuario ve la capa
const limites = {};   // id -> { def, grupo, visible, opacidad, nivel }

export const colorUnidad = (unidadId) => proyectos[unidadId]?.color || "#555";

// ---------------------------------------------------------------- proyectos

function estilo(feature, opacidad) {
  const p = feature.properties;
  const seleccionado = estado.seleccion.has(p.proyecto_id);
  const color = seleccionado ? COLOR_SELECCION : colorUnidad(p.unidad_id);
  const relleno = proyectos[p.unidad_id]?.relleno ?? true;
  return { color: seleccionado ? "#7a5c00" : color, fillColor: color, weight: seleccionado ? 4 : 2.5,
           opacity: opacidad, fill: relleno || seleccionado, fillOpacity: (relleno ? 0.35 : 0.1) * opacidad };
}

// Puntos: el ícono de la unidad (simbolos.js); amarillo si su proyecto está seleccionado.
const iconoDe = (feature, info) => iconoPunto(info.color, info.unidad.nombre,
                                              { seleccionado: estado.seleccion.has(feature.properties.proyecto_id) });

// Vuelve a aplicar color, relleno, opacidad y selección a todo el grupo (líneas y polígonos con setStyle; puntos con su ícono).
function refrescarGrupo(info) {
  info.grupo.setStyle((f) => estilo(f, info.opacidad));
  info.grupo.eachLayer((capa) => {
    if (!capa.setIcon) return;
    capa.setIcon(iconoDe(capa.feature, info));
    capa.setOpacity(info.opacidad);
    capa.setZIndexOffset(estado.seleccion.has(capa.feature.properties.proyecto_id) ? 1000 : 0);
  });
  emitir("capas");
}

function crearGrupoProyectos(info) {
  return L.geoJSON(null, {
    pane: "proyectos",
    style: (f) => estilo(f, info.opacidad),
    pointToLayer: (f, latlng) => L.marker(latlng, { pane: "puntos", icon: iconoDe(f, info), opacity: info.opacidad }),
    onEachFeature: (feature, capa) => {
      capa.bindTooltip(`${esc(feature.properties.codigo)} – ${esc(feature.properties.tipo_elemento)}`, { sticky: true });
      capa.on("click", (e) => {
        L.DomEvent.stopPropagation(e);
        emitir("clic-geometria", { feature, capa, latlng: e.latlng, original: e.originalEvent });
      });
    },
  });
}

export async function recargarProyectos() {
  const mapa = getMapa();
  try {
    const datos = await get("geometrias/", parametrosMapa());
    Object.values(proyectos).forEach((info) => {
      info.grupo.clearLayers();
      info.cantidad = 0;
    });
    datos.features.forEach((f) => {
      const info = proyectos[f.properties.unidad_id];
      if (!info) return;
      info.grupo.addData(f);
      info.cantidad += 1;
    });
    Object.values(proyectos).forEach((info) => {
      if (info.visible) info.grupo.addTo(mapa);
    });
    emitir("proyectos-cargados");
  } catch (error) {
    aviso(`No se pudieron cargar los proyectos: ${error.message}`, "error");
  }
  dibujarToc();
}

export function actualizarEstilos() {
  Object.values(proyectos).forEach(refrescarGrupo);
}

// ---------------------------------------------------------------- licencias (D46)

const colorLicencia = (p) => (p.categoria && licencias.cfg.colores[p.categoria]) || licencias.cfg.sin_tipo;
const iconoLicencia = (p) => iconoPunto(colorLicencia(p), "Fiscalización");

function popupLicencia(p) {
  const filas = Object.entries(licencias.cfg.titulos).filter(([clave]) => p[clave])
    .map(([clave, titulo]) => `<dt>${esc(titulo)}</dt><dd>${esc(p[clave])}</dd>`).join("");
  const titulo = p.url ? `<a href="${esc(p.url)}">${esc(p.aop)}</a>` : esc(p.aop);
  return `<div class="popup-licencia"><strong>${titulo}</strong><dl>${filas}</dl></div>`;
}

function crearLicencias(cfg) {
  const guardado = leerEstilos().licencias || {};
  licencias = { cfg, visible: guardado.visible ?? true, opacidad: guardado.opacidad ?? 1, cantidad: 0, tipos: [] };
  licencias.grupo = L.geoJSON(null, {
    pointToLayer: (f, latlng) => L.marker(latlng, { pane: "puntos", icon: iconoLicencia(f.properties), opacity: licencias.opacidad }),
    onEachFeature: (f, capa) => {
      capa.bindTooltip(`${esc(f.properties.aop)}${f.properties.categoria ? ` – ${esc(f.properties.categoria)}` : ""}`, { sticky: true });
      capa.bindPopup(popupLicencia(f.properties));
      capa.on("click", (e) => L.DomEvent.stopPropagation(e));
    },
  });
}

export async function recargarLicencias() {
  if (!licencias) return;
  try {
    const datos = await fetch(`${licencias.cfg.datos}?${new URLSearchParams(estado.filtros)}`).then((r) => {
      if (!r.ok) throw new Error(r.statusText);
      return r.json();
    });
    licencias.grupo.clearLayers();
    licencias.grupo.addData(datos);
    licencias.cantidad = datos.features.length;
    const cuenta = {};
    datos.features.forEach((f) => { const c = f.properties.categoria || ""; cuenta[c] = (cuenta[c] || 0) + 1; });
    licencias.tipos = Object.keys(cuenta).sort().map((c) => ({ nombre: c || "Sin tipo", color: licencias.cfg.colores[c] || licencias.cfg.sin_tipo, cantidad: cuenta[c] }));
    if (licencias.visible) licencias.grupo.addTo(getMapa());
    emitir("capas");
  } catch (error) {
    aviso(`No se pudieron cargar las licencias: ${error.message}`, "error");
  }
  dibujarToc();
}

// Acerca a la AOP indicada (enlace «ver en el visor» desde la ficha de la AOP) y abre su ficha emergente.
export function irALicencia(aopId) {
  if (!licencias) return false;
  const capa = licencias.grupo.getLayers().find((c) => c.feature.properties.id === aopId);
  if (!capa) return false;
  if (!licencias.visible) alternarLicencias(true);
  getMapa().setView(capa.getLatLng(), 16);
  capa.openPopup();
  return true;
}

function alternarLicencias(visible) {
  licencias.visible = visible;
  visible ? licencias.grupo.addTo(getMapa()) : licencias.grupo.remove();
  guardarEstilo("licencias", { visible, opacidad: licencias.opacidad });
  emitir("capas");
}

export const urlExcelLicencias = () => licencias && `${licencias.cfg.datos}?${new URLSearchParams({ ...estado.filtros, excel: 1 })}`;

function filaLicencias() {
  const fila = document.createElement("div");
  fila.className = "capa capa-licencias";
  fila.innerHTML = `
    <input type="checkbox" ${licencias.visible ? "checked" : ""} title="Mostrar u ocultar">
    <span><span class="capa-simbolo-licencias">${licencias.tipos.slice(0, 4).map((t) => `<i style="background:${t.color}"></i>`).join("") || `<i style="background:${licencias.cfg.sin_tipo}"></i>`}</span><span class="capa-nombre">${esc(licencias.cfg.nombre)} (${licencias.cantidad})</span></span>
    <input type="range" min="0.1" max="1" step="0.1" value="${licencias.opacidad}" title="Opacidad">
    <button type="button" class="boton-icono" data-zoom title="Acercar a la capa"><i class="bi bi-zoom-in"></i></button>`;
  fila.querySelector("[type=checkbox]").addEventListener("change", (e) => alternarLicencias(e.target.checked));
  fila.querySelector("[type=range]").addEventListener("input", (e) => {
    licencias.opacidad = Number(e.target.value);
    licencias.grupo.eachLayer((c) => c.setOpacity(licencias.opacidad));
    guardarEstilo("licencias", { visible: licencias.visible, opacidad: licencias.opacidad });
  });
  fila.querySelector("[data-zoom]").addEventListener("click", () => ajustarA(licencias.grupo.getLayers()));
  const tipos = document.createElement("div");
  tipos.className = "capa-tipos-licencias";
  tipos.innerHTML = licencias.tipos.map((t) => `<div><i style="background:${t.color}"></i>${esc(t.nombre)} (${t.cantidad})</div>`).join("");
  return [fila, tipos];
}

// Para la leyenda y la imagen exportada: cómo se ve cada capa ahora.
export function infoCapas() {
  return {
    licencias: licencias && { nombre: licencias.cfg.nombre, visible: licencias.visible, cantidad: licencias.cantidad,
                              tipos: licencias.tipos },
    proyectos: Object.values(proyectos).map((i) => ({ id: i.unidad.id, nombre: i.unidad.nombre, color: i.color,
                                                      relleno: i.relleno, visible: i.visible, cantidad: i.cantidad })),
    limites: Object.values(limites).map((i) => ({ id: i.def.id, nombre: i.def.nombre, color: i.color, relleno: i.relleno,
                                                  visible: i.visible, grosor: i.def.estilo.weight, guiones: i.def.estilo.dashArray || "",
                                                  ocultos: [...i.ocultos] })),
  };
}

// Extensión de lo encendido (límites y proyectos visibles), para recortar la imagen exportada. null si no hay nada.
export function extensionCapasVisibles() {
  const caja = L.latLngBounds([]);
  [...Object.values(limites), ...Object.values(proyectos), ...(licencias ? [licencias] : [])].filter((i) => i.visible).forEach((i) => {
    if (i.grupo.getLayers().length) caja.extend(i.grupo.getBounds());
  });
  return caja.isValid() ? caja : null;
}

// Proyectos con alguna geometría (de una capa visible) dentro de lo que se ve en pantalla.
export function proyectosEnPantalla() {
  const caja = getMapa().getBounds();
  const ids = new Set();
  Object.values(proyectos).filter((i) => i.visible).forEach((info) => info.grupo.eachLayer((capa) => {
    const dentro = capa.getLatLng ? caja.contains(capa.getLatLng()) : caja.intersects(capa.getBounds());
    if (dentro) ids.add(capa.feature.properties.proyecto_id);
  }));
  return ids;
}

// Todas las capas (geometrías) de los proyectos indicados.
export function capasDeProyectos(ids) {
  const resultado = [];
  Object.values(proyectos).forEach((info) =>
    info.grupo.eachLayer((capa) => {
      if (ids.has(capa.feature.properties.proyecto_id)) resultado.push(capa);
    }));
  return resultado;
}

export function capaDeGeometria(id) {
  for (const info of Object.values(proyectos)) {
    const capa = info.grupo.getLayers().find((c) => c.feature.properties.id === id);
    if (capa) return capa;
  }
  return null;
}

// Geometrías visibles en el mapa (para seleccionar por rectángulo).
export function geometriasVisibles() {
  return Object.values(proyectos).filter((i) => i.visible).flatMap((i) => i.grupo.getLayers());
}

// ---------------------------------------------------------------- límites

const nivelDeZoom = (z) => (z <= 7 ? 7 : z <= 9 ? 9 : z <= 11 ? 11 : z <= 13 ? 13 : 15);

async function cargarLimite(info) {
  const nivel = nivelDeZoom(getMapa().getZoom());
  if (info.nivel === nivel) return;
  info.nivel = nivel;
  try {
    const url = `${window.VISOR.territorio.replace("CAPA", info.def.id)}?z=${nivel}`;
    info.datos = await fetch(url).then((r) => r.json());
    dibujarLimite(info);
  } catch {
    info.nivel = null;
    aviso(`No se pudo cargar la capa ${info.def.nombre}.`, "error");
  }
}

// Dibuja el límite sin las partes que el usuario ocultó (ej. solo algunos municipios).
function dibujarLimite(info) {
  if (!info.datos) return;
  info.grupo.clearLayers();
  info.grupo.addData(info.ocultos.size
    ? { ...info.datos, features: info.datos.features.filter((f) => !info.ocultos.has(f.properties.id)) }
    : info.datos);
}

// Lista de partes de cada límite (para elegir cuáles se ven). El departamento es uno solo.
function partesDe(id) {
  const c = estado.config;
  return { regiones: c.regiones, provincias: c.provincias, municipios: c.municipios }[id] || null;
}

function crearLimites() {
  const mapa = getMapa();
  LIMITES.forEach((def) => {
    const guardado = leerEstilos()[`limites:${def.id}`] || {};
    const info = { def, visible: def.visible, nivel: null, color: guardado.color || def.color,
                   relleno: guardado.relleno ?? def.relleno, opacidad: guardado.opacidad ?? 1,
                   ocultos: new Set(guardado.ocultos || []) };
    info.estilo = () => ({ ...def.estilo, color: info.color, opacity: info.opacidad, fill: info.relleno,
                           fillColor: info.color, fillOpacity: info.relleno ? RELLENO * info.opacidad : 0 });
    info.grupo = L.geoJSON(null, {
      pane: "limites",
      style: () => info.estilo(),
      interactive: def.id !== "departamento",
      onEachFeature: (feature, capa) => {
        const p = feature.properties;
        capa.on("click", (e) => emitir("clic-limite", { capa: def.id, propiedades: p, latlng: e.latlng }));
        if (def.id !== "departamento") capa.bindTooltip(esc(p.nombre), { sticky: true });
      },
    });
    limites[def.id] = info;
    if (info.visible) {
      info.grupo.addTo(mapa);
      cargarLimite(info);
    }
  });
  mapa.on("zoomend", () => Object.values(limites).filter((i) => i.visible).forEach(cargarLimite));
}

// ---------------------------------------------------------------- tabla de contenidos

function simbolo(color, relleno) {
  return `background:${relleno ? `${color}55` : "transparent"};border-color:${color}`;
}

// Ventana con la paleta de colores y la opción de relleno de una capa.
let paletaAbierta = null;
const sinTildes = (t) => String(t).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

function abrirPaleta(ancla, { color, relleno, partes = null, ocultos = new Set(), alCambiar }) {
  paletaAbierta?.remove();
  ocultos = new Set(ocultos);
  const caja = document.createElement("div");
  caja.className = "paleta-capa" + (partes ? " con-partes" : "");
  caja.innerHTML = `
    <div class="paleta-colores">${PALETA.map((c) => `<button type="button" data-color="${c}" title="${c}"
      style="background:${c}" class="${c.toLowerCase() === color.toLowerCase() ? "elegido" : ""}"></button>`).join("")}</div>
    <label class="paleta-otro">Otro color… <input type="color" value="${color}"></label>
    <label class="paleta-relleno"><input type="checkbox" ${relleno ? "checked" : ""}> Relleno transparente</label>
    ${partes ? `<div class="paleta-partes">
      <div class="pp-titulo">Mostrar <span data-cuenta></span></div>
      <input type="search" placeholder="Buscar…" aria-label="Buscar">
      <div class="pp-acciones"><button type="button" data-todos>Todos</button><button type="button" data-ninguno>Ninguno</button>
        <button type="button" data-buscados title="Muestra solo los que coinciden con la búsqueda">Solo buscados</button></div>
      <div class="pp-lista"></div>
    </div>` : ""}`;
  const avisar = () => alCambiar({ color, relleno, ocultos: [...ocultos] });
  const elegir = (nuevo) => {
    color = nuevo;
    caja.querySelectorAll("[data-color]").forEach((b) => b.classList.toggle("elegido", b.dataset.color === nuevo));
    caja.querySelector("[type=color]").value = nuevo;
    avisar();
  };
  caja.querySelectorAll("[data-color]").forEach((b) => b.addEventListener("click", () => elegir(b.dataset.color)));
  caja.querySelector("[type=color]").addEventListener("input", (e) => elegir(e.target.value));
  caja.querySelector(".paleta-relleno input").addEventListener("change", (e) => {
    relleno = e.target.checked;
    avisar();
  });
  if (partes) {
    const buscar = caja.querySelector(".paleta-partes input[type=search]");
    const lista = caja.querySelector(".pp-lista");
    const coinciden = () => partes.filter((x) => sinTildes(x.nombre).includes(sinTildes(buscar.value.trim())));
    const dibujar = () => {
      lista.innerHTML = coinciden().map((x) => `<label><input type="checkbox" value="${x.id}" ${ocultos.has(x.id) ? "" : "checked"}> ${esc(x.nombre)}</label>`).join("")
        || '<p class="tenue">Sin coincidencias</p>';
      caja.querySelector("[data-cuenta]").textContent = ocultos.size ? `(${partes.length - ocultos.size} de ${partes.length})` : "(todos)";
    };
    lista.addEventListener("change", (e) => {
      const id = Number(e.target.value);
      e.target.checked ? ocultos.delete(id) : ocultos.add(id);
      dibujar();
      avisar();
    });
    buscar.addEventListener("input", dibujar);
    caja.querySelector("[data-todos]").addEventListener("click", () => { ocultos.clear(); dibujar(); avisar(); });
    caja.querySelector("[data-ninguno]").addEventListener("click", () => { ocultos = new Set(partes.map((x) => x.id)); dibujar(); avisar(); });
    caja.querySelector("[data-buscados]").addEventListener("click", () => {
      const ver = new Set(coinciden().map((x) => x.id));
      ocultos = new Set(partes.filter((x) => !ver.has(x.id)).map((x) => x.id));
      dibujar();
      avisar();
    });
    dibujar();
  }
  document.body.append(caja);
  const r = ancla.getBoundingClientRect();
  caja.style.left = `${Math.min(r.left, window.innerWidth - caja.offsetWidth - 8)}px`;
  caja.style.top = `${Math.min(r.bottom + 4, window.innerHeight - caja.offsetHeight - 8)}px`;
  paletaAbierta = caja;
  setTimeout(() => document.addEventListener("click", function cerrar(e) {
    if (caja.contains(e.target) || e.target === ancla) return;
    caja.remove();
    if (paletaAbierta === caja) paletaAbierta = null;
    document.removeEventListener("click", cerrar);
  }), 0);
}

function filaCapa({ color, relleno, nombre, visible, opacidad, alternar, cambiarOpacidad, cambiarEstilo, zoom,
                   partes = null, ocultos = new Set(), nombreCon = null }) {
  const fila = document.createElement("div");
  fila.className = "capa";
  fila.innerHTML = `
    <input type="checkbox" ${visible ? "checked" : ""} title="Mostrar u ocultar">
    <span><button type="button" class="capa-simbolo" title="${partes ? "Color, relleno y qué se muestra" : "Color y relleno"}" style="${simbolo(color, relleno)}"></button><span class="capa-nombre">${esc(nombre)}</span></span>
    <input type="range" min="0.1" max="1" step="0.1" value="${opacidad}" title="Opacidad">
    <button type="button" class="boton-icono" data-zoom title="Acercar a la capa"><i class="bi bi-zoom-in"></i></button>`;
  fila.querySelector("[type=checkbox]").addEventListener("change", (e) => alternar(e.target.checked));
  fila.querySelector("[type=range]").addEventListener("input", (e) => cambiarOpacidad(Number(e.target.value)));
  fila.querySelector("[data-zoom]").addEventListener("click", zoom);
  const boton = fila.querySelector(".capa-simbolo");
  boton.addEventListener("click", () => abrirPaleta(boton, {
    color, relleno, partes, ocultos,
    alCambiar: (nuevo) => {
      ({ color, relleno } = nuevo);
      ocultos = new Set(nuevo.ocultos);
      boton.setAttribute("style", simbolo(color, relleno));
      cambiarEstilo(nuevo);
      if (nombreCon) fila.querySelector(".capa-nombre").textContent = nombreCon(ocultos);
    },
  }));
  return fila;
}

export function dibujarToc() {
  const mapa = getMapa();
  const toc = document.getElementById("capas");
  toc.replaceChildren();

  const tituloProyectos = document.createElement("div");
  tituloProyectos.className = "capa-grupo";
  tituloProyectos.textContent = Object.keys(proyectos).length ? "Proyectos" : "Licencias";
  toc.append(tituloProyectos);
  const ponerLicencias = () => { if (licencias) toc.append(...filaLicencias()); };
  if (licencias && !proyectos[licencias.cfg.unidad]) ponerLicencias();
  Object.values(proyectos).forEach((info) => {
    const guardar = () => guardarEstilo(`proyectos:${info.unidad.id}`, { color: info.color, relleno: info.relleno, opacidad: info.opacidad });
    toc.append(filaCapa({
      color: info.color,
      relleno: info.relleno,
      nombre: `${info.unidad.nombre} (${info.cantidad})`,
      visible: info.visible,
      opacidad: info.opacidad,
      alternar: (v) => {
        info.visible = v;
        v ? info.grupo.addTo(mapa) : info.grupo.remove();
        emitir("capas");
      },
      cambiarOpacidad: (o) => {
        info.opacidad = o;
        refrescarGrupo(info);
        guardar();
      },
      cambiarEstilo: ({ color, relleno }) => {
        Object.assign(info, { color, relleno });
        refrescarGrupo(info);
        guardar();
      },
      zoom: () => ajustarA(info.grupo.getLayers()),
    }));
    if (licencias && info.unidad.id === licencias.cfg.unidad) ponerLicencias();
  });

  const tituloLimites = document.createElement("div");
  tituloLimites.className = "capa-grupo";
  tituloLimites.textContent = "Límites";
  toc.append(tituloLimites);
  Object.values(limites).forEach((info) => {
    const guardar = () => guardarEstilo(`limites:${info.def.id}`, { color: info.color, relleno: info.relleno,
                                                                     opacidad: info.opacidad, ocultos: [...info.ocultos] });
    const partes = partesDe(info.def.id);
    const nombreCon = (ocultos) => (partes && ocultos.size ? `${info.def.nombre} (${partes.length - ocultos.size} de ${partes.length})` : info.def.nombre);
    toc.append(filaCapa({
      color: info.color,
      relleno: info.relleno,
      partes,
      ocultos: info.ocultos,
      nombreCon,
      nombre: nombreCon(info.ocultos),
      visible: info.visible,
      opacidad: info.opacidad,
      alternar: (v) => {
        info.visible = v;
        if (v) {
          info.grupo.addTo(mapa);
          cargarLimite(info);
        } else {
          info.grupo.remove();
        }
        emitir("capas");
      },
      cambiarOpacidad: (o) => {
        info.opacidad = o;
        info.grupo.setStyle(info.estilo());
        guardar();
      },
      cambiarEstilo: ({ color, relleno, ocultos }) => {
        Object.assign(info, { color, relleno, ocultos: new Set(ocultos) });
        dibujarLimite(info);
        guardar();
        emitir("capas");
      },
      zoom: () => info.grupo.getLayers().length && mapa.fitBounds(info.grupo.getBounds()),
    }));
  });
}

export function iniciarCapas() {
  estado.config.unidades.forEach((unidad, i) => {
    const guardado = leerEstilos()[`proyectos:${unidad.id}`] || {};
    const info = { unidad, color: guardado.color || COLORES[i % COLORES.length], relleno: guardado.relleno ?? true,
                   visible: true, opacidad: guardado.opacidad ?? 1, cantidad: 0 };
    info.grupo = crearGrupoProyectos(info);
    proyectos[unidad.id] = info;
  });
  if (estado.config.licencias) crearLicencias(estado.config.licencias);
  crearLimites();
  dibujarToc();
  on("seleccion", actualizarEstilos);
  on("filtros", recargarProyectos);
  on("filtros", recargarLicencias);
  recargarProyectos();
  return recargarLicencias();
}
