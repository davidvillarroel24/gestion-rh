// Etiquetas con los nombres de regiones, provincias y municipios. Cada nivel se configura en el panel derecho
// (ver, tamaño, color, negrita, mayúsculas, halo blanco, desde qué zoom) y, con «Mover etiquetas», cada nombre se
// arrastra a donde se lea mejor; la posición queda guardada. Todo se recuerda en este navegador.
// Las etiquetas son SVG en línea (como los íconos), así salen también en la imagen exportada.

import { emitir, estado, on } from "./estado.js";
import { getMapa } from "./mapa.js";
import { aviso, esc, nodo, panel } from "./ui.js";

const CLAVE = "visor.etiquetas";
const FUENTE = '"Segoe UI", Roboto, Arial, sans-serif';
const NIVELES = [
  { id: "regiones", nombre: "Regiones", fabrica: { ver: false, tam: 16, color: "#5b2a86", negrita: true, mayus: true, halo: true, desde: 0 } },
  { id: "provincias", nombre: "Provincias", fabrica: { ver: false, tam: 13, color: "#7b3fa0", negrita: true, mayus: true, halo: true, desde: 0 } },
  { id: "municipios", nombre: "Municipios", fabrica: { ver: true, tam: 11, color: "#333333", negrita: false, mayus: false, halo: true, desde: 8 } },
];

const EJEMPLO = { regiones: "Valles", provincias: "Carrasco", municipios: "Villa Gualberto Villarroel" };
let opciones = leer();
let version = 0; // dibujar() es asíncrono: si empieza otro, el anterior se descarta
let grupo = null;
let casilla = null;
const anclas = {}; // nivel -> [{ id, nombre, latlng }] (punto dentro del polígono, calculado una vez)
const medidor = document.createElement("canvas").getContext("2d");

function leer() {
  let guardadas = {};
  try {
    guardadas = JSON.parse(localStorage.getItem(CLAVE)) || {};
  } catch {
    // sin almacenamiento: valores de fábrica
  }
  const niveles = Object.fromEntries(NIVELES.map((n) => [n.id, { ...n.fabrica, ...(guardadas.niveles?.[n.id] || {}) }]));
  return { activo: Boolean(guardadas.activo), mover: false, niveles, posiciones: guardadas.posiciones || {} };
}
function guardar() {
  try {
    const { mover, ...resto } = opciones; // «mover» no se recuerda: al volver, las etiquetas no estorban los clics
    localStorage.setItem(CLAVE, JSON.stringify(resto));
  } catch {
    // vale para esta sesión
  }
}

// Punto donde va el nombre: el centro de masa si cae dentro del polígono; si no (formas en «C»), un punto interior.
function anclaDe(feature) {
  try {
    const centro = turf.centerOfMass(feature);
    const punto = turf.booleanPointInPolygon(centro, feature) ? centro : turf.pointOnFeature(feature);
    const [lng, lat] = punto.geometry.coordinates;
    return L.latLng(lat, lng);
  } catch {
    return L.geoJSON(feature).getBounds().getCenter();
  }
}

async function cargar(nivel) {
  if (anclas[nivel]) return anclas[nivel];
  const url = `${window.VISOR.territorio.replace("CAPA", nivel)}?z=9`;
  const datos = await fetch(url).then((r) => r.json());
  anclas[nivel] = datos.features.map((f) => ({ id: f.properties.id, nombre: f.properties.nombre, latlng: anclaDe(f) }));
  return anclas[nivel];
}

// SVG del nombre, con el ancho medido para que la imagen exportada no lo recorte.
function svgEtiqueta(texto, c) {
  const t = c.mayus ? texto.toLocaleUpperCase("es") : texto;
  const peso = c.negrita ? "bold" : "normal";
  medidor.font = `${peso} ${c.tam}px ${FUENTE}`;
  const halo = c.halo ? Math.max(2, c.tam / 5) : 0;
  const ancho = Math.ceil(medidor.measureText(t).width + halo * 2 + 4);
  const alto = Math.ceil(c.tam * 1.35 + halo * 2);
  return {
    ancho, alto,
    html: `<svg xmlns="http://www.w3.org/2000/svg" width="${ancho}" height="${alto}" viewBox="0 0 ${ancho} ${alto}">`
      + `<text x="${ancho / 2}" y="${alto / 2}" text-anchor="middle" dominant-baseline="central" font-family='${FUENTE}' `
      + `font-size="${c.tam}" font-weight="${peso}" fill="${c.color}"`
      + (c.halo ? ` stroke="#ffffff" stroke-width="${halo}" stroke-linejoin="round" paint-order="stroke"` : "")
      + `>${esc(t)}</text></svg>`,
  };
}

async function dibujar() {
  if (!grupo) return;
  const esta = ++version;
  grupo.clearLayers();
  if (!opciones.activo) return;
  const mapa = getMapa();
  const zoom = mapa.getZoom();
  for (const nivel of NIVELES) {
    const c = opciones.niveles[nivel.id];
    if (!c.ver || zoom < c.desde) continue;
    let lista;
    try {
      lista = await cargar(nivel.id);
    } catch {
      aviso(`No se pudieron cargar los nombres de ${nivel.nombre.toLowerCase()}.`, "error");
      continue;
    }
    if (esta !== version) return;
    lista.forEach((a) => {
      const clave = `${nivel.id}:${a.id}`;
      const { ancho, alto, html } = svgEtiqueta(a.nombre, c);
      const posicion = opciones.posiciones[clave] ? L.latLng(opciones.posiciones[clave]) : a.latlng;
      const marca = L.marker(posicion, {
        pane: "nombres", interactive: opciones.mover, draggable: opciones.mover, keyboard: false,
        title: opciones.mover ? "Arrastre para mover el nombre" : "",
        icon: L.divIcon({ className: `etiqueta-nombre${opciones.mover ? " movible" : ""}`, html,
                          iconSize: [ancho, alto], iconAnchor: [ancho / 2, alto / 2] }),
      });
      marca.on("dragend", () => {
        const ll = marca.getLatLng();
        opciones.posiciones[clave] = [ll.lat, ll.lng];
        guardar();
      });
      grupo.addLayer(marca);
    });
  }
}

export const etiquetasActivas = () => opciones.activo;

function activar(valor) {
  opciones.activo = valor;
  if (casilla) casilla.checked = valor;
  guardar();
  dibujar();
  emitir("vista"); // la cinta vuelve a pintar el botón «Etiquetas» activo o no
}

// ---------------------------------------------------------------- panel de configuración

export function configurarEtiquetas() {
  const nivelHtml = (n) => {
    const c = opciones.niveles[n.id];
    const movidas = Object.keys(opciones.posiciones).filter((k) => k.startsWith(`${n.id}:`)).length;
    return `<fieldset data-nivel="${n.id}"><legend><label class="casilla"><input type="checkbox" data-campo="ver" ${c.ver ? "checked" : ""}> ${n.nombre}</label></legend>
      <div class="etq-fila">
        <label>Tamaño <span data-valor-tam>${c.tam}</span> px<input type="range" min="8" max="32" step="1" data-campo="tam" value="${c.tam}"></label>
        <label>Color<input type="color" data-campo="color" value="${c.color}"></label>
      </div>
      <div class="etq-fila">
        <label class="casilla"><input type="checkbox" data-campo="negrita" ${c.negrita ? "checked" : ""}> Negrita</label>
        <label class="casilla"><input type="checkbox" data-campo="mayus" ${c.mayus ? "checked" : ""}> MAYÚSCULAS</label>
        <label class="casilla" title="Contorno blanco para leer sobre cualquier fondo"><input type="checkbox" data-campo="halo" ${c.halo ? "checked" : ""}> Halo</label>
      </div>
      <label>Mostrar desde el zoom <input type="number" min="0" max="19" step="0.5" data-campo="desde" value="${c.desde}"></label>
      <div class="etq-vista" data-vista></div>
      ${movidas ? `<button type="button" class="boton secundario" data-restablecer="${n.id}">Volver a su lugar los ${movidas} nombre${movidas === 1 ? "" : "s"} movido${movidas === 1 ? "" : "s"}</button>` : ""}
    </fieldset>`;
  };
  const formulario = nodo(`<form class="formulario configurar-etiquetas">
    <label class="casilla"><input type="checkbox" name="activo" ${opciones.activo ? "checked" : ""}> Mostrar etiquetas de nombres</label>
    <label class="casilla" title="Mientras está marcado, los nombres se pueden arrastrar (y no dejan hacer clic en lo que tapan)">
      <input type="checkbox" name="mover" ${opciones.mover ? "checked" : ""}> <strong>Mover etiquetas</strong> (arrastrarlas en el mapa)</label>
    <p class="tenue">Zoom actual: <span data-zoom>${getMapa().getZoom().toLocaleString("es-BO", { maximumFractionDigits: 2 })}</span>. Los municipios, por defecto, desde el zoom 8 (más lejos se amontonan).</p>
    ${NIVELES.map(nivelHtml).join("")}
    <div class="acciones"><button type="button" class="boton secundario" data-fabrica>Valores iniciales</button></div>
  </form>`);
  const vistaPrevia = () => formulario.querySelectorAll("[data-nivel]").forEach((f) => {
    const c = opciones.niveles[f.dataset.nivel];
    f.querySelector("[data-vista]").innerHTML = svgEtiqueta(EJEMPLO[f.dataset.nivel], c).html;
  });
  formulario.addEventListener("input", (e) => {
    const campo = e.target;
    if (campo.name === "activo") activar(campo.checked);
    else if (campo.name === "mover") {
      opciones.mover = campo.checked;
      dibujar();
    } else if (campo.dataset.campo) {
      const nivel = campo.closest("[data-nivel]").dataset.nivel;
      const c = opciones.niveles[nivel];
      const k = campo.dataset.campo;
      c[k] = campo.type === "checkbox" ? campo.checked : ["tam", "desde"].includes(k) ? Number(campo.value) : campo.value;
      if (k === "tam") campo.closest("label").querySelector("[data-valor-tam]").textContent = c.tam;
      if (c.ver && !opciones.activo) activar(true);
      guardar();
      vistaPrevia();
      clearTimeout(formulario.espera);
      formulario.espera = setTimeout(dibujar, 120); // al deslizar el tamaño no se redibuja en cada píxel
    }
  });
  formulario.addEventListener("submit", (e) => e.preventDefault());
  formulario.addEventListener("click", (e) => {
    const nivel = e.target.closest("[data-restablecer]")?.dataset.restablecer;
    if (nivel) {
      Object.keys(opciones.posiciones).filter((k) => k.startsWith(`${nivel}:`)).forEach((k) => delete opciones.posiciones[k]);
      guardar();
      dibujar();
      e.target.remove();
    }
    if (e.target.closest("[data-fabrica]")) {
      if (Object.keys(opciones.posiciones).length && !confirm("¿Volver a los valores iniciales? Los nombres movidos vuelven a su lugar.")) return;
      opciones = { ...leer(), niveles: Object.fromEntries(NIVELES.map((n) => [n.id, { ...n.fabrica }])), posiciones: {}, activo: true };
      guardar();
      dibujar();
      configurarEtiquetas();
    }
  });
  const mostrarZoom = () => { const z = formulario.querySelector("[data-zoom]"); if (z) z.textContent = getMapa().getZoom().toLocaleString("es-BO", { maximumFractionDigits: 2 }); };
  getMapa().on("zoomend", mostrarZoom);
  vistaPrevia();
  panel.abrir("Etiquetas de nombres", formulario, {
    alCerrar: () => {
      getMapa().off("zoomend", mostrarZoom);
      if (opciones.mover) { // al cerrar el panel se deja de mover: los nombres ya no tapan los clics
        opciones.mover = false;
        dibujar();
      }
    },
  });
}

// ---------------------------------------------------------------- inicio

export function iniciarEtiquetas(elemento, botonConfigurar) {
  const mapa = getMapa();
  if (!mapa.getPane("nombres")) mapa.createPane("nombres").style.zIndex = 455; // sobre áreas y límites, bajo los puntos
  grupo = L.layerGroup().addTo(mapa);
  casilla = elemento;
  casilla.checked = opciones.activo;
  casilla.addEventListener("change", () => activar(casilla.checked));
  botonConfigurar.addEventListener("click", configurarEtiquetas);
  mapa.on("zoomend", () => opciones.activo && dibujar());
  on("modo", () => { if (estado.modo && opciones.mover) { opciones.mover = false; dibujar(); } });
  dibujar();
}
