// Rellenos transparentes (casillas bajo los filtros; cada una se recuerda en el navegador). Siguen a las capas de
// **Límites** encendidas: con Regiones encendida se pintan las regiones, con Provincias las provincias, con Municipios
// los municipios (varias a la vez se superponen), y solo las partes que la capa muestra («Mostrar»). Sin ninguna
// división encendida no pintan nada.
// - «con proyecto»: donde hay proyectos de las capas de proyectos **visibles** (ej. solo Forestación encendida = solo
//   donde hay forestación), dentro de lo filtrado (incluido el filtro de Texto); sin filtros, de todos los proyectos.
// - «en lo filtrado»: solo donde están los proyectos filtrados. Sin filtros no rellena nada (todo tiene proyectos y
//   el mapa quedaría tapado).
// Un proyecto cuenta en la provincia y la región de cada uno de sus municipios. Se actualizan con los filtros, las
// capas y el zoom, y los activos aparecen en la leyenda (y en la imagen exportada).

import { emitir, estado, on } from "./estado.js";
import { infoCapas } from "./capas.js";
import { getMapa } from "./mapa.js";

const nivelDeZoom = (z) => (z <= 7 ? 7 : z <= 9 ? 9 : z <= 11 ? 11 : z <= 13 ? 13 : 15);
const hayFiltros = () => Object.keys(estado.filtros).length > 0;

// Divisiones que se pueden rellenar (de la mayor a la menor) y cómo se llaman en la leyenda.
const DIVISIONES = [
  { id: "regiones", nombre: "Regiones", campo: "region" },
  { id: "provincias", nombre: "Provincias", campo: "provincia" },
  { id: "municipios", nombre: "Municipios", campo: "id" },
];

const RELLENOS = {
  proyectos: { clave: "visor.rellenoProyectos", color: "#d98c1f", sufijo: "con proyectos", z: 338 },
  filtro: { clave: "visor.rellenoFiltro", color: "#0b6e4f", sufijo: "con lo filtrado", z: 340 },
};

const geojson = {}; // id de división → promesa del GeoJSON del nivel de zoom actual (compartido por los dos rellenos)
let nivel = null;
let clave = ""; // capas de proyectos y límites visibles (para redibujar solo si cambian)

const unidadesVisibles = () => infoCapas().proyectos.filter((p) => p.visible);
const divisionesVisibles = () => {
  const visibles = new Map(infoCapas().limites.filter((l) => l.visible).map((l) => [l.id, l]));
  return DIVISIONES.filter((d) => visibles.has(d.id));
};

function leer(c) {
  try {
    return localStorage.getItem(c) === "1";
  } catch {
    return false;
  }
}
function guardar(c, valor) {
  try {
    localStorage.setItem(c, valor ? "1" : "0");
  } catch {
    // almacenamiento bloqueado: vale solo para esta sesión
  }
}

function geometrias(id) {
  const nuevo = nivelDeZoom(getMapa().getZoom());
  if (nuevo !== nivel) {
    nivel = nuevo;
    Object.keys(geojson).forEach((k) => delete geojson[k]);
  }
  geojson[id] ||= fetch(`${window.VISOR.territorio.replace("CAPA", id)}?z=${nivel}`).then((r) => r.json());
  return geojson[id];
}

// Municipios donde está lo que pinta cada relleno.
function municipiosDe(id) {
  // Con «solo completos» no se pinta donde solo hay proyectos sin ubicación o sin datos (no están en el mapa).
  const filas = estado.filas.filter((f) => !estado.soloCompletos || f.completo);
  if (id === "filtro") return hayFiltros() ? new Set(filas.flatMap((f) => f.municipio_ids || [])) : new Set();
  const visibles = new Set(unidadesVisibles().map((p) => p.id));
  return new Set(filas.filter((f) => visibles.has(f.unidad_id)).flatMap((f) => f.municipio_ids || []));
}

// Para los mapas de ubicación de la imagen exportada: municipios con proyectos de las capas visibles (en lo filtrado).
export const municipiosConProyectos = () => municipiosDe("proyectos");

// De municipios a la división (su provincia o su región).
function idsEn(division, municipios) {
  if (division.id === "municipios") return municipios;
  return new Set(estado.config.municipios.filter((m) => municipios.has(m.id)).map((m) => m[division.campo]));
}

// Partes que el usuario ocultó en cada capa de límites («Mostrar» en el panel de capas).
const ocultosDe = (id) => new Set(infoCapas().limites.find((l) => l.id === id)?.ocultos || []);

async function actualizar(r) {
  const version = ++r.version;
  const divisiones = divisionesVisibles();
  const sinEfecto = r.activo && (!divisiones.length || (r.id === "filtro" && !hayFiltros()));
  const etiqueta = r.casilla.closest("label");
  etiqueta.classList.toggle("sin-efecto", sinEfecto);
  const aviso = etiqueta.querySelector("small");
  if (aviso) aviso.textContent = !divisiones.length ? "(enciende Regiones, Provincias o Municipios en Límites)" : "(se ve al filtrar)";
  if (!r.activo || !divisiones.length) {
    r.capa.clearLayers();
    r.cantidades = [];
    emitir("capas");
    return;
  }
  const municipios = municipiosDe(r.id);
  const datos = await Promise.all(divisiones.map((d) => geometrias(d.id)));
  if (version !== r.version) return; // llegó otra actualización mientras se cargaban las geometrías
  r.capa.clearLayers();
  r.cantidades = divisiones.map((d, i) => {
    const ids = idsEn(d, municipios);
    const ocultos = ocultosDe(d.id);
    const rasgos = datos[i].features.filter((f) => ids.has(f.properties.id) && !ocultos.has(f.properties.id));
    r.capa.addData({ ...datos[i], features: rasgos });
    return { division: d, cantidad: rasgos.length };
  });
  emitir("capas");
}

// Para la leyenda: una fila por relleno encendido y división pintada.
export function rellenosActivos() {
  // Unidades con proyectos en lo filtrado (por las filas: hay proyectos sin geometría que igual tienen municipio).
  const conFilas = new Set(estado.filas.map((f) => f.unidad_id));
  const conProyectos = infoCapas().proyectos.filter((p) => conFilas.has(p.id));
  const visibles = conProyectos.filter((p) => p.visible);
  const algunas = visibles.length < conProyectos.length;
  return Object.values(RELLENOS).filter((r) => r.activo).flatMap((r) =>
    r.cantidades.filter((c) => c.cantidad).map(({ division }) => {
      let nombre = `${division.nombre} ${r.sufijo}`;
      if (r.id === "proyectos" && algunas) nombre += ` de ${visibles.map((p) => p.nombre).join(", ")}`;
      return { nombre, color: r.color };
    }));
}

export function iniciarRellenoFiltro(casillas) {
  const mapa = getMapa();
  Object.entries(RELLENOS).forEach(([id, r]) => {
    const pane = `relleno-${id}`;
    if (!mapa.getPane(pane)) mapa.createPane(pane).style.zIndex = r.z; // bajo los límites y los proyectos
    Object.assign(r, { id, version: 0, cantidades: [], casilla: casillas[id], activo: leer(r.clave) });
    r.capa = L.geoJSON(null, {
      pane, interactive: false,
      style: { color: r.color, weight: 1.5, opacity: 0.7, fillColor: r.color, fillOpacity: 0.22 },
    }).addTo(mapa);
    r.casilla.checked = r.activo;
    r.casilla.addEventListener("change", () => {
      r.activo = r.casilla.checked;
      guardar(r.clave, r.activo);
      actualizar(r);
    });
  });
  clave = claveCapas();
  Object.values(RELLENOS).forEach(actualizar);
  // La tabla terminó de cargar los proyectos filtrados (filtros o Texto): cambian los dos.
  on("filas", () => Object.values(RELLENOS).forEach(actualizar));
  on("proyectos-cargados", () => Object.values(RELLENOS).forEach(actualizar)); // cambió «solo completos»
  // Se encendió o apagó una capa de proyectos o de límites, o cambiaron las partes que muestra un límite
  // («capas» también avisa de colores y selección: se compara la lista).
  on("capas", () => {
    const ahora = claveCapas();
    if (ahora === clave) return;
    clave = ahora;
    Object.values(RELLENOS).forEach(actualizar);
  });
  mapa.on("zoomend", () => {
    if (nivelDeZoom(mapa.getZoom()) === nivel) return;
    Object.values(RELLENOS).filter((r) => r.activo).forEach(actualizar);
  });
}

function claveCapas() {
  const { proyectos, limites } = infoCapas();
  const ocultos = DIVISIONES.map((d) => [...ocultosDe(d.id)].sort().join("."));
  return [proyectos.filter((p) => p.visible).map((p) => p.id).join(","),
          limites.filter((l) => l.visible).map((l) => l.id).join(","), ...ocultos].join("|");
}
