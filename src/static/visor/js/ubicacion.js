// Mapas de ubicación de la imagen exportada: dos recuadros vectoriales (nítidos a cualquier resolución) que ubican
// lo que muestra el mapa grande dentro de una cadena País → Departamento → Región/Provincia → Municipio.
//
// El «tema» (lo que muestra el mapa grande) sale de los filtros de territorio (municipio > provincia > región) o
// es el departamento. Los recuadros muestran los dos niveles de arriba del tema:
//   departamento → [Bolivia con Cochabamba] [Cochabamba por división, rellenas las que tienen proyectos, vista actual]
//   región/prov. → [Bolivia con Cochabamba] [Cochabamba por regiones/provincias, la elegida resaltada]
//   municipio    → [Cochabamba por división, resaltada la del municipio] [esa región/provincia por municipios,
//                   el municipio resaltado, vista actual]   (con división «municipios»: Bolivia y Cochabamba)
//   un proyecto  → [Cochabamba con su municipio resaltado] [el municipio solo, con el punto del proyecto]
//                   (si el proyecto está en varios municipios, como «municipio»)
// En todos, las unidades con proyectos (de lo filtrado y de las capas visibles) van rellenas en naranja claro.

import { estado } from "./estado.js";
import { municipiosConProyectos } from "./relleno-filtro.js";

export const DIVISIONES = [["regiones", "Regiones"], ["provincias", "Provincias"], ["municipios", "Municipios"]];
const CAMPO = { regiones: "region", provincias: "provincia" };
const MAYUSCULA = { regiones: "Región", provincias: "Provincia" };

const COLOR = {
  fondo: "#ffffff", tierra: "#f7f3e3", borde: "#8a8a8a", contorno: "#222222",
  conProyectos: "rgba(217,140,31,0.35)", bordeProyectos: "#b8741a",
  resaltado: "rgba(200,40,30,0.55)", bordeResaltado: "#8b1a10", vista: "#d0021b",
};

// ------------------------------------------------------------------ datos

const cache = {};
function geojson(url) {
  cache[url] ||= fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.statusText))));
  return cache[url];
}
const capa = (id, z = 7) => geojson(`${window.VISOR.territorio.replace("CAPA", id)}?z=${z}`);
const bolivia = () => geojson(window.VISOR.bolivia);

const ids = (valor) => new Set(String(valor || "").split(",").filter(Boolean).map(Number));

// Tema según los filtros: el nivel más fino que esté filtrado.
export function temaAutomatico() {
  const f = estado.filtros;
  for (const [nivel, clave] of [["municipios", "municipio"], ["provincias", "provincia"], ["regiones", "region"]]) {
    const elegidos = ids(f[clave]);
    if (elegidos.size) return { nivel, ids: elegidos };
  }
  return { nivel: "departamento", ids: new Set() };
}

// Región o provincia (según la división) de cada municipio.
function unidadesDe(division, municipios) {
  if (division === "municipios") return new Set(municipios);
  return new Set(estado.config.municipios.filter((m) => municipios.has(m.id)).map((m) => m[CAMPO[division]]));
}

const nombres = (lista, elegidos) => lista.filter((x) => elegidos.has(x.id)).map((x) => x.nombre);
function nombreDe(nivel, elegidos) {
  const lista = { regiones: estado.config.regiones, provincias: estado.config.provincias, municipios: estado.config.municipios }[nivel];
  const n = nombres(lista, elegidos);
  return n.length <= 2 ? n.join(" y ") : `${n.length} ${nivel}`;
}

// Arma la descripción de los dos recuadros (qué capas, qué resaltar y qué extensión).
// `vista`: [[sur, oeste], [norte, este]] del mapa grande, para marcarla con un rectángulo.
export async function armarRecuadros({ tema = temaAutomatico(), division = "regiones", vista = null, punto = null } = {}) {
  const recuadros = await armar({ tema, division, vista, unProyecto: Boolean(punto) && tema.ids?.size === 1 });
  if (punto) recuadros[recuadros.length - 1].punto = punto; // el proyecto, en el recuadro de detalle
  return recuadros;
}

async function armar({ tema, division, vista, unProyecto }) {
  const conProyectos = municipiosConProyectos();
  const [pais, depto] = await Promise.all([bolivia(), capa("departamento")]);
  const recuadroPais = {
    titulo: "Bolivia",
    capas: [{ features: pais.features, estilo: "tierra" }, { features: depto.features, estilo: "resaltado" }],
    extension: pais.features,
  };
  const deptoPor = async (div, resaltar) => {
    const datos = await capa(div);
    const llenas = unidadesDe(div, conProyectos);
    return {
      titulo: "Cochabamba",
      capas: [
        { features: datos.features, estilo: "tierra" },
        { features: datos.features.filter((f) => llenas.has(f.properties.id) && !resaltar.has(f.properties.id)), estilo: "conProyectos" },
        { features: datos.features.filter((f) => resaltar.has(f.properties.id)), estilo: "resaltado" },
        { features: depto.features, estilo: "contorno" },
      ],
      extension: depto.features,
    };
  };

  if (tema.nivel === "departamento") {
    const detalle = await deptoPor(division, new Set());
    return [recuadroPais, { ...detalle, vista }];
  }
  if (tema.nivel === "regiones" || tema.nivel === "provincias") {
    const detalle = await deptoPor(tema.nivel, tema.ids);
    return [recuadroPais, { ...detalle, titulo: `${MAYUSCULA[tema.nivel]} ${nombreDe(tema.nivel, tema.ids)}`, vista }];
  }
  // Un solo proyecto (o área o punto) en un municipio: Cochabamba con el municipio y el municipio solo, sin el país.
  if (unProyecto) {
    const departamento = await deptoPor("municipios", tema.ids);
    const municipios = await capa("municipios", 11);
    const propio = municipios.features.filter((f) => tema.ids.has(f.properties.id));
    return [departamento, {
      titulo: nombreDe("municipios", tema.ids),
      capas: [{ features: propio, estilo: "tierra" }, { features: propio, estilo: "contorno" }],
      extension: propio,
      vista,
    }];
  }
  // Municipio(s)
  if (division === "municipios") {
    const detalle = await deptoPor("municipios", tema.ids);
    return [recuadroPais, { ...detalle, titulo: nombreDe("municipios", tema.ids), vista }];
  }
  const unidades = unidadesDe(division, tema.ids);
  const primero = await deptoPor(division, unidades);
  primero.titulo = `${MAYUSCULA[division]} ${nombreDe(division, unidades)}`;
  const [municipios, contenedoras] = await Promise.all([capa("municipios", 9), capa(division)]);
  const enUnidad = new Set(estado.config.municipios.filter((m) => unidades.has(m[CAMPO[division]])).map((m) => m.id));
  const propios = municipios.features.filter((f) => enUnidad.has(f.properties.id));
  return [primero, {
    titulo: nombreDe("municipios", tema.ids),
    capas: [
      { features: propios, estilo: "tierra" },
      { features: propios.filter((f) => conProyectos.has(f.properties.id) && !tema.ids.has(f.properties.id)), estilo: "conProyectos" },
      { features: propios.filter((f) => tema.ids.has(f.properties.id)), estilo: "resaltado" },
      { features: contenedoras.features.filter((f) => unidades.has(f.properties.id)), estilo: "contorno" },
    ],
    extension: contenedoras.features.filter((f) => unidades.has(f.properties.id)),
    vista,
  }];
}

// ------------------------------------------------------------------ dibujo

// Recorre todos los anillos de una lista de features: fn(anillo) con anillo = [[lon, lat], …].
function anillos(features, fn) {
  features.forEach(({ geometry: g }) => {
    if (!g) return;
    const poligonos = g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : [];
    poligonos.forEach((p) => p.forEach(fn));
  });
}

function extensionDe(features) {
  let [o, s, e, n] = [Infinity, Infinity, -Infinity, -Infinity];
  anillos(features, (a) => a.forEach(([x, y]) => { o = Math.min(o, x); e = Math.max(e, x); s = Math.min(s, y); n = Math.max(n, y); }));
  return { o, s, e, n };
}

// Proporción alto/ancho del contenido (proyección equirectangular corregida por la latitud).
export function proporcion(recuadro) {
  const x = extensionDe(recuadro.extension);
  const k = Math.cos(((x.s + x.n) / 2) * Math.PI / 180);
  return (x.n - x.s) / Math.max(1e-9, (x.e - x.o) * k);
}

const ESTILOS = {
  tierra: { relleno: COLOR.tierra, borde: COLOR.borde, grosor: 0.6 },
  conProyectos: { relleno: COLOR.conProyectos, borde: COLOR.bordeProyectos, grosor: 0.8 },
  resaltado: { relleno: COLOR.resaltado, borde: COLOR.bordeResaltado, grosor: 1.4 },
  contorno: { relleno: null, borde: COLOR.contorno, grosor: 1.3 },
};

// Dibuja un recuadro en (x, y) de w × h: marco con sombra, capas, rectángulo de la vista y rótulo.
export function dibujarRecuadro(ctx, recuadro, x, y, w, h, { fuente = "sans-serif", rotulo = 11 } = {}) {
  ctx.save();
  ctx.shadowColor = "rgba(0,0,0,0.25)";
  ctx.shadowBlur = 6;
  ctx.shadowOffsetX = 2;
  ctx.shadowOffsetY = 2;
  ctx.fillStyle = COLOR.fondo;
  ctx.fillRect(x, y, w, h);
  ctx.restore();
  ctx.save();
  ctx.strokeStyle = "#9a9a9a";
  ctx.lineWidth = 1;
  ctx.strokeRect(x - 0.5, y - 0.5, w + 1, h + 1);
  ctx.beginPath();
  ctx.rect(x, y, w, h);
  ctx.clip();

  const margen = 8;
  const arriba = rotulo + 8; // espacio del rótulo
  const ext = extensionDe(recuadro.extension);
  const k = Math.cos(((ext.s + ext.n) / 2) * Math.PI / 180);
  const anchoGeo = Math.max(1e-9, (ext.e - ext.o) * k);
  const altoGeo = Math.max(1e-9, ext.n - ext.s);
  const disponibleW = w - 2 * margen;
  const disponibleH = h - 2 * margen - arriba;
  const escala = Math.min(disponibleW / anchoGeo, disponibleH / altoGeo);
  const ox = x + margen + (disponibleW - anchoGeo * escala) / 2;
  const oy = y + margen + arriba + (disponibleH - altoGeo * escala) / 2;
  const px = (lon, lat) => [ox + (lon - ext.o) * k * escala, oy + (ext.n - lat) * escala];

  for (const { features, estilo } of recuadro.capas) {
    const e = ESTILOS[estilo];
    if (!features.length) continue;
    ctx.beginPath();
    anillos(features, (a) => a.forEach(([lon, lat], i) => {
      const [cx, cy] = px(lon, lat);
      if (i === 0) ctx.moveTo(cx, cy); else ctx.lineTo(cx, cy);
    }));
    if (e.relleno) {
      ctx.fillStyle = e.relleno;
      ctx.fill("evenodd");
    }
    ctx.strokeStyle = e.borde;
    ctx.lineWidth = e.grosor;
    ctx.lineJoin = "round";
    ctx.stroke();
  }

  // Lo que abarca el mapa grande (si es bastante más chico que el recuadro; si no, no aporta).
  if (recuadro.vista) {
    const [[s, o], [n, e]] = recuadro.vista;
    const [x1, y1] = px(Math.max(o, ext.o - 1), Math.min(n, ext.n + 1));
    const [x2, y2] = px(Math.min(e, ext.e + 1), Math.max(s, ext.s - 1));
    const chico = (x2 - x1) < disponibleW * 0.8 || (y2 - y1) < disponibleH * 0.8;
    if (chico && x2 > x1 && y2 > y1) {
      ctx.strokeStyle = COLOR.vista;
      ctx.lineWidth = 1.6;
      ctx.strokeRect(x1, y1, Math.max(3, x2 - x1), Math.max(3, y2 - y1));
    }
  }

  if (recuadro.punto) {
    const [cx, cy] = px(recuadro.punto[1], recuadro.punto[0]);
    ctx.beginPath();
    ctx.arc(cx, cy, 4.5, 0, Math.PI * 2);
    ctx.fillStyle = COLOR.vista;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = "#fff";
    ctx.stroke();
  }

  ctx.font = `bold ${rotulo}px ${fuente}`;
  ctx.textBaseline = "top";
  ctx.lineWidth = 3;
  ctx.strokeStyle = "rgba(255,255,255,0.9)";
  ctx.fillStyle = "#222";
  let texto = recuadro.titulo;
  for (let n = texto.length; n > 4 && ctx.measureText(texto).width > w - 2 * margen; n--) texto = `${recuadro.titulo.slice(0, n - 1)}…`;
  ctx.strokeText(texto, x + margen, y + 5);
  ctx.fillText(texto, x + margen, y + 5);
  ctx.restore();
}
