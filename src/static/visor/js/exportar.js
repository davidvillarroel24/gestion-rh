// Exportar la vista actual del mapa como imagen PNG: lo que se ve (mapa base, límites, proyectos) con título,
// leyenda, norte, barra de escala y atribución. Se arma en un <canvas> a partir de lo que ya está en pantalla
// (teselas pedidas con CORS, capas SVG e íconos), sin bibliotecas extra.

import { extensionCapasVisibles } from "./capas.js";
import { estado } from "./estado.js";
import { getMapa, escalaActual } from "./mapa.js";
import { describirFiltros, modeloLeyenda, num } from "./leyenda.js";
import { abrirLogos } from "./logos.js";
import { limpiar as limpiarSeleccion } from "./seleccion.js";
import { svgPunto } from "./simbolos.js";
import { armarRecuadros, DIVISIONES, dibujarRecuadro, proporcion, temaAutomatico } from "./ubicacion.js";
import { aviso, esc, nodo, panel } from "./ui.js";

const FUENTE = '"Segoe UI", Roboto, Arial, sans-serif';
const M = 16;          // margen
const ANCHO_LEYENDA = 290;

const cargarImagen = (src) => new Promise((ok, mal) => {
  const img = new Image();
  img.onload = () => ok(img);
  img.onerror = mal;
  img.src = src;
});
const svgComoImagen = (texto) => cargarImagen(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(texto)}`);

function zDe(elemento) {
  let z = 0;
  for (let e = elemento; e && !e.classList?.contains("leaflet-container"); e = e.parentElement) {
    const v = parseInt(getComputedStyle(e).zIndex, 10);
    if (!Number.isNaN(v) && e.classList?.contains("leaflet-pane")) z = Math.max(z, v);
  }
  return z;
}

// Espera a que el mapa base termine de cargar las teselas de la vista (máx. 10 s).
async function esperarTeselas(mapa) {
  const capas = [];
  mapa.eachLayer((c) => { if (c instanceof L.TileLayer) capas.push(c); });
  const limite = Date.now() + 10000;
  while (capas.some((c) => c.isLoading?.()) && Date.now() < limite) await new Promise((r) => setTimeout(r, 150));
}

// ---------------------------------------------------------------- mapa

// Parte de la vista que sale en la imagen: la del departamento, la de las capas encendidas o toda la vista.
// Recorta a los costados (y arriba/abajo) lo que no interesa; nunca agranda más allá de lo que se ve.
function recorte(mapa, modo) {
  const t = mapa.getSize();
  const todo = { x: 0, y: 0, w: t.x, h: t.y };
  let caja = null;
  const e = estado.config.extension;
  if (modo === "departamento" && e) caja = L.latLngBounds([[e[1], e[0]], [e[3], e[2]]]);
  else if (modo === "capas") caja = extensionCapasVisibles();
  if (!caja) return todo;
  const a = mapa.latLngToContainerPoint(caja.getNorthWest());
  const b = mapa.latLngToContainerPoint(caja.getSouthEast());
  const borde = 24;
  const x0 = Math.max(0, Math.floor(Math.min(a.x, b.x) - borde));
  const x1 = Math.min(t.x, Math.ceil(Math.max(a.x, b.x) + borde));
  const y0 = Math.max(0, Math.floor(Math.min(a.y, b.y) - borde));
  const y1 = Math.min(t.y, Math.ceil(Math.max(a.y, b.y) + borde));
  if (x1 - x0 < 200 || y1 - y0 < 150) return todo; // lo encendido casi no se ve: sale la vista entera
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

async function dibujarMapa(ctx, mapa, x0, y0, rec) {
  const contenedor = mapa.getContainer();
  const base = contenedor.getBoundingClientRect();
  const elementos = [];
  // Solo las teselas del zoom actual: al cambiar de zoom Leaflet conserva un rato las del anterior, agrandadas
  // (salían como una tesela gigante y borrosa). El nivel actual es el contenedor de mayor z-index de cada capa.
  contenedor.querySelectorAll(".leaflet-tile-pane .leaflet-layer").forEach((capa) => {
    const niveles = [...capa.querySelectorAll(":scope > .leaflet-tile-container")];
    const actual = niveles.reduce((a, b) => ((parseInt(b.style.zIndex, 10) || 0) > (parseInt(a?.style.zIndex, 10) || 0) ? b : a), null);
    actual?.querySelectorAll("img.leaflet-tile").forEach((img) => {
      if (img.complete && img.naturalWidth) elementos.push({ tipo: "img", el: img, z: 200 });
    });
  });
  contenedor.querySelectorAll(".leaflet-pane > svg, .leaflet-pane > canvas").forEach((el) => {
    if (!el.closest(".leaflet-tooltip-pane, .leaflet-popup-pane")) elementos.push({ tipo: el.tagName.toLowerCase(), el, z: zDe(el) });
  });
  contenedor.querySelectorAll(".leaflet-marker-icon").forEach((el) => {
    const svg = el.querySelector("svg");
    if (svg) elementos.push({ tipo: "svg", el: svg, opacidad: Number(el.style.opacity || 1), z: zDe(el) + (parseInt(el.style.zIndex, 10) || 0) / 1e6 + 0.5 });
  });
  elementos.sort((a, b) => a.z - b.z);

  ctx.save();
  ctx.beginPath();
  ctx.rect(x0, y0, rec.w, rec.h);
  ctx.clip();
  ctx.fillStyle = "#f2efe9";
  ctx.fillRect(x0, y0, rec.w, rec.h);
  for (const { tipo, el, opacidad } of elementos) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || r.right < base.left || r.left > base.right || r.bottom < base.top || r.top > base.bottom) continue;
    const x = x0 + r.left - base.left - rec.x;
    const y = y0 + r.top - base.top - rec.y;
    ctx.globalAlpha = (opacidad ?? 1) * Number(getComputedStyle(el.parentElement).opacity || 1);
    if (tipo === "img" || tipo === "canvas") {
      ctx.drawImage(el, x, y, r.width, r.height);
    } else {
      const clon = el.cloneNode(true);
      clon.setAttribute("xmlns", "http://www.w3.org/2000/svg");
      clon.setAttribute("width", r.width);
      clon.setAttribute("height", r.height);
      clon.removeAttribute("style");
      try {
        ctx.drawImage(await svgComoImagen(new XMLSerializer().serializeToString(clon)), x, y, r.width, r.height);
      } catch {
        // una capa que no se pudo convertir no detiene la exportación
      }
    }
  }
  ctx.globalAlpha = 1;
  ctx.restore();
}

function norte(ctx, x, y) {
  ctx.save();
  ctx.fillStyle = "rgba(255,255,255,0.9)";
  ctx.strokeStyle = "#333";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.arc(x, y, 20, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(x, y - 14);
  ctx.lineTo(x + 7, y + 6);
  ctx.lineTo(x, y + 2);
  ctx.closePath();
  ctx.fillStyle = "#222";
  ctx.fill();
  ctx.beginPath();
  ctx.moveTo(x, y - 14);
  ctx.lineTo(x - 7, y + 6);
  ctx.lineTo(x, y + 2);
  ctx.closePath();
  ctx.fillStyle = "#fff";
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = "#222";
  ctx.font = `bold 10px ${FUENTE}`;
  ctx.textAlign = "center";
  ctx.fillText("N", x, y + 16);
  ctx.restore();
}

// Barra de escala de largo «redondo» (1, 2 o 5 × 10ⁿ) de hasta 150 px, medida en el centro del mapa.
function barraEscala(ctx, mapa, x, y) {
  const t = mapa.getSize();
  const a = mapa.containerPointToLatLng([t.x / 2 - 50, t.y / 2]);
  const b = mapa.containerPointToLatLng([t.x / 2 + 50, t.y / 2]);
  const metrosPorPixel = mapa.distance(a, b) / 100;
  const maximo = metrosPorPixel * 150;
  const potencia = 10 ** Math.floor(Math.log10(maximo));
  const largo = [5, 2, 1].map((f) => f * potencia).find((v) => v <= maximo) || potencia;
  const px = largo / metrosPorPixel;
  const texto = largo >= 1000 ? `${(largo / 1000).toLocaleString("es-BO")} km` : `${largo} m`;
  const escala = `Escala ≈ 1:${escalaActual().toLocaleString("es-BO")}`;
  ctx.save();
  ctx.font = `11px ${FUENTE}`;
  const ancho = Math.max(px, ctx.measureText(escala).width) + 16;
  ctx.fillStyle = "rgba(255,255,255,0.88)";
  ctx.fillRect(x, y - 38, ancho, 38);
  ctx.fillStyle = "#222";
  ctx.fillRect(x + 8, y - 24, px / 2, 5);
  ctx.strokeStyle = "#222";
  ctx.strokeRect(x + 8, y - 24, px, 5);
  ctx.textBaseline = "alphabetic";
  ctx.fillText("0", x + 6, y - 27);
  ctx.textAlign = "right";
  ctx.fillText(texto, x + 8 + px, y - 27);
  ctx.textAlign = "left";
  ctx.fillText(escala, x + 8, y - 6);
  ctx.restore();
}

// ---------------------------------------------------------------- leyenda (mismo modelo que el panel)

function partirTexto(ctx, texto, ancho) {
  const lineas = [];
  let actual = "";
  String(texto).split(/\s+/).forEach((palabra) => {
    const prueba = actual ? `${actual} ${palabra}` : palabra;
    if (ctx.measureText(prueba).width > ancho && actual) {
      lineas.push(actual);
      actual = palabra;
    } else actual = prueba;
  });
  if (actual) lineas.push(actual);
  return lineas;
}

async function imagenesDeSimbolos(modelo) {
  const imagenes = new Map();
  const simbolos = modelo.grupos.flatMap((g) => [g.simbolo, ...g.simbolos.map((s) => s.simbolo)]).filter((s) => s?.tipo === "punto");
  for (const s of simbolos) {
    const clave = `${s.color}|${s.unidad}`;
    if (!imagenes.has(clave)) imagenes.set(clave, await svgComoImagen(svgPunto(s.color, s.unidad, { tamano: 36 })));
  }
  return imagenes;
}

function simbolo(ctx, s, x, y, imagenes) {
  ctx.save();
  if (s.tipo === "punto") {
    ctx.drawImage(imagenes.get(`${s.color}|${s.unidad}`), x, y, 18, 18);
  } else if (s.tipo === "area") {
    if (s.relleno !== false) {
      ctx.fillStyle = `${s.color}55`;
      ctx.fillRect(x + 1, y + 3, 16, 12);
    }
    ctx.strokeStyle = s.color;
    ctx.lineWidth = 2;
    ctx.strokeRect(x + 1, y + 3, 16, 12);
  } else {
    ctx.strokeStyle = s.color;
    ctx.lineWidth = s.grosor || 2;
    if (s.guiones) ctx.setLineDash(s.guiones.split(/\s+/).map(Number));
    ctx.beginPath();
    ctx.moveTo(x, y + 9);
    ctx.lineTo(x + 18, y + 9);
    ctx.stroke();
  }
  ctx.restore();
}

// La leyenda como una lista de renglones { alto, dibujar(ctx, x, y), pegado, cabecera } que después se reparten en
// columnas: «pegado» = no quedar solo al final de una columna (títulos); «cabecera» = el encabezado de la tabla,
// que se repite arriba si la tabla sigue en otra columna.
function renglones(ctx, modelo, ancho, imagenes) {
  const lista = [];
  const L = modelo.letras;
  const texto = (t, px, negrita, color, { sangria = 0, pegado = false, simboloAntes = null } = {}) => {
    const fuente = `${negrita ? "bold " : ""}${px}px ${FUENTE}`;
    const alto = Math.round(px * 1.33);
    ctx.font = fuente;
    const lineas = partirTexto(ctx, t, ancho - sangria);
    lineas.forEach((linea, i) => lista.push({
      alto: i === lineas.length - 1 && simboloAntes ? Math.max(alto, 21) : alto,
      pegado: pegado || i < lineas.length - 1,
      dibujar: (c, x, y) => {
        if (simboloAntes && i === 0) simbolo(c, simboloAntes, x + 4 - (sangria - 26), y - 1, imagenes);
        c.font = fuente;
        c.fillStyle = color;
        c.fillText(linea, x + sangria, y + Math.min(px, 12) + Math.max(0, px - 12) * 0.95);
      },
    }));
  };
  modelo.grupos.forEach((g, n) => {
    if (n) lista.push({ alto: 8, dibujar: () => {} });
    const conSimbolo = g.simbolo && !g.simbolos.length;
    texto(g.titulo, L.capas, true, "#111", { sangria: conSimbolo ? 26 : 0, pegado: true,
                                             simboloAntes: conSimbolo ? g.simbolo : null });
    if (g.subtitulo) texto(g.subtitulo, L.textos, false, "#555", { pegado: true });
    g.simbolos.forEach((s) => texto(s.texto, L.textos, false, "#222", { sangria: 30, simboloAntes: s.simbolo }));
    g.datos.forEach((d) => texto(`• ${d}`, L.textos, false, "#222", { sangria: 6 }));
    if (g.tabla) renglonesTabla(ctx, g.tabla, ancho, lista, L.tabla);
  });
  return lista;
}

function renglonesTabla(ctx, t, ancho, lista, px = 11) {
  const fuente = `${px}px ${FUENTE}`;
  const negrita = `bold ${px}px ${FUENTE}`;
  const fila = Math.round(px * 1.36);     // alto de una fila
  const linea = Math.round(px * 1.18);    // alto de una línea del encabezado
  ctx.font = negrita;
  // Ancho de cada columna numérica: el valor más ancho (encabezado partido en palabras), mínimo 44 px.
  const anchos = t.columnas.map((c, i) => {
    const valores = t.bloques.flatMap((b) => [...b.filas.map((f) => f.valores[i]), ...(b.subtotal ? [b.subtotal[i]] : [])]);
    const palabras = c.titulo.split(/\s+/).map((p) => ctx.measureText(p).width);
    return Math.ceil(Math.max(px * 4, ...palabras, ...valores.map((v) => ctx.measureText(num(v)).width))) + 2;
  });
  const separacion = 8;
  const anchoNombre = Math.max(70, ancho - anchos.reduce((a, b) => a + b + separacion, 0));
  const titulos = t.columnas.map((c, i) => partirTexto(ctx, c.titulo, anchos[i]));
  const lineasCabecera = Math.max(1, ...titulos.map((x) => x.length));
  const celdas = (c, x, y, nombre, valores, { negritaNombre = false, fondo = null, color = "#222" } = {}) => {
    if (fondo) {
      c.fillStyle = fondo;
      c.fillRect(x, y, ancho, fila);
    }
    c.font = negritaNombre ? negrita : fuente;
    c.fillStyle = color;
    c.textAlign = "left";
    c.fillText(partirTexto(c, nombre, anchoNombre)[0], x + 2, y + px);
    let cx = x + anchoNombre;
    valores.forEach((v, i) => {
      cx += separacion + anchos[i];
      c.textAlign = "right";
      c.fillText(v, cx, y + px);
    });
    c.textAlign = "left";
  };
  const cabecera = {
    alto: lineasCabecera * linea + 5, pegado: true,
    dibujar: (c, x, y) => {
      c.font = negrita;
      c.fillStyle = "#555";
      c.fillText("Municipio", x + 2, y + px + (lineasCabecera - 1) * linea);
      let cx = x + anchoNombre;
      titulos.forEach((lineas, i) => {
        cx += separacion + anchos[i];
        lineas.forEach((l, j) => {
          c.textAlign = "right";
          c.fillText(l, cx, y + px + (lineasCabecera - lineas.length + j) * linea);
        });
      });
      c.textAlign = "left";
      c.strokeStyle = "#bbb";
      c.beginPath();
      c.moveTo(x, y + lineasCabecera * linea + 2.5);
      c.lineTo(x + ancho, y + lineasCabecera * linea + 2.5);
      c.stroke();
    },
  };
  lista.push({ alto: 4, dibujar: () => {}, pegado: true });
  lista.push(cabecera);
  t.bloques.forEach((b) => {
    if (b.titulo) {
      lista.push({ alto: fila + 2, pegado: true, cabecera, dibujar: (c, x, y) => celdas(c, x, y + 1, b.titulo,
        b.subtotal ? b.subtotal.map(num) : [], { negritaNombre: true, fondo: "#eef1f4", color: "#111" }) });
    }
    b.filas.forEach((f) => lista.push({ alto: fila, cabecera, dibujar: (c, x, y) => celdas(c, x, y, f.nombre, f.valores.map(num)) }));
  });
}

// Reparte los renglones en n columnas de alto parecido. Devuelve [[renglón, …], …].
function repartir(lista, n) {
  const total = lista.reduce((s, r) => s + r.alto, 0);
  const objetivo = total / n;
  const columnas = [[]];
  let alto = 0;
  lista.forEach((r) => {
    const actual = columnas[columnas.length - 1];
    if (alto > 0 && alto + r.alto > objetivo + 8 && columnas.length < n) {
      const siguiente = [];
      while (actual.length && actual[actual.length - 1].pegado) siguiente.unshift(actual.pop()); // títulos con lo suyo
      if (r.cabecera && !siguiente.includes(r.cabecera) && !siguiente.some((x) => x === r.cabecera)) {
        if (!siguiente.length || siguiente[0].cabecera === r.cabecera) siguiente.unshift(r.cabecera);
      }
      columnas.push(siguiente);
      alto = siguiente.reduce((s, x) => s + x.alto, 0);
    }
    columnas[columnas.length - 1].push(r);
    alto += r.alto;
  });
  return columnas.filter((c) => c.length);
}

// Mide (y, si se pasa x/y, dibuja) la leyenda: título y columnas. La nota de la leyenda en pantalla
// («* Incluye metas…») no va en la imagen.
function leyenda(ctx, modelo, imagenes, { columnas, anchoColumna, x = 0, y = 0, dibujarla = false }) {
  const separacion = 18;
  const anchoTotal = columnas * anchoColumna + (columnas - 1) * separacion;
  let cy = y;
  const L = modelo.letras;
  ctx.font = `bold ${L.titulo}px ${FUENTE}`;
  partirTexto(ctx, modelo.titulo, anchoTotal).forEach((l) => {
    if (dibujarla) { ctx.fillStyle = "#111"; ctx.fillText(l, x, cy + Math.round(L.titulo * 0.93)); }
    cy += Math.round(L.titulo * 1.33);
  });
  cy += 4;
  const repartidas = repartir(renglones(ctx, modelo, anchoColumna, imagenes), columnas);
  const altoColumnas = Math.max(0, ...repartidas.map((c) => c.reduce((s, r) => s + r.alto, 0)));
  if (dibujarla) {
    repartidas.forEach((col, i) => {
      let ry = cy;
      const rx = x + i * (anchoColumna + separacion);
      col.forEach((r) => { r.dibujar(ctx, rx, ry); ry += r.alto; });
    });
  }
  cy += altoColumnas;
  return { alto: cy - y, ancho: anchoTotal };
}

// ---------------------------------------------------------------- armar y descargar

// Logos en una fila de alto `alto`, achicados si no entran en `anchoMaximo`.
function filaLogos(imagenes, alto, anchoMaximo) {
  const separacion = 14;
  const anchos = imagenes.map((img) => (img.naturalWidth / img.naturalHeight) * alto);
  const total = anchos.reduce((s, a) => s + a, 0) + separacion * Math.max(0, imagenes.length - 1);
  const f = total > anchoMaximo ? anchoMaximo / total : 1;
  return { ancho: total * f, alto: imagenes.length ? alto * f : 0,
           dibujar(ctx, x, y) {
             imagenes.forEach((img, k) => {
               ctx.drawImage(img, x, y, anchos[k] * f, alto * f);
               x += (anchos[k] + separacion) * f;
             });
           } };
}

// Mapas de ubicación: cajas de ancho `w` (dos lado a lado o una sobre otra), con el alto según la forma de cada
// una (entre 0,6 y 1,3 veces el ancho). Devuelve su medida y cómo dibujarlas.
function bloqueUbicacion(recuadros, ancho, apilados) {
  const separacion = 12;
  const altoDe = (r, w) => Math.round(w * Math.min(1.3, Math.max(0.6, proporcion(r))) + 22);
  if (apilados) {
    const altos = recuadros.map((r) => altoDe(r, ancho));
    return { ancho, alto: altos.reduce((a, b) => a + b, 0) + separacion * (recuadros.length - 1),
             dibujar(ctx, x, y) { recuadros.forEach((r, i) => { dibujarRecuadro(ctx, r, x, y, ancho, altos[i], { fuente: FUENTE }); y += altos[i] + separacion; }); } };
  }
  const w = (ancho - separacion * (recuadros.length - 1)) / recuadros.length;
  const h = Math.max(...recuadros.map((r) => altoDe(r, w)));
  return { ancho, alto: h,
           dibujar(ctx, x, y) { recuadros.forEach((r, i) => dibujarRecuadro(ctx, r, x + i * (w + separacion), y, w, h, { fuente: FUENTE })); } };
}

export async function exportarImagen({ titulo = "", subtitulo = "", conLeyenda = true, conNorte = true, resolucion = 2,
                                       posicion = "derecha", encuadre = "departamento", logos = [], altoLogos = 70,
                                       ubicacion = "auto", division = "regiones", apilados = false, tema = null } = {}) {
  const mapa = getMapa();
  aviso("Preparando la imagen…");
  await esperarTeselas(mapa);
  const rec = recorte(mapa, encuadre);
  const t = { x: rec.w, y: rec.h };
  const modelo = modeloLeyenda();
  const imagenes = conLeyenda ? await imagenesDeSimbolos(modelo) : new Map();
  const imagenesLogos = (await Promise.all(logos.map((url) => cargarImagen(url).catch(() => null)))).filter(Boolean);
  // Lo que abarca el mapa grande, para marcarlo en el recuadro de detalle.
  const so = mapa.containerPointToLatLng([rec.x, rec.y + rec.h]);
  const ne = mapa.containerPointToLatLng([rec.x + rec.w, rec.y]);
  let recuadros = null;
  if (ubicacion !== "ninguno") {
    try {
      recuadros = await armarRecuadros({ ...(tema ? { tema, punto: tema.punto } : {}), division,
                                         vista: [[so.lat, so.lng], [ne.lat, ne.lng]] });
    } catch {
      aviso("No se pudieron armar los mapas de ubicación; la imagen sale sin ellos.", "error");
    }
  }

  const derecha = conLeyenda && posicion !== "debajo";
  const debajo = conLeyenda && posicion === "debajo";
  // Sin leyenda, los mapas de ubicación van solos en una columna a la derecha.
  const columnaDerecha = derecha || (!conLeyenda && recuadros);
  // Con la leyenda debajo, los mapas de ubicación van a su derecha y le quitan ese ancho.
  const anchoUbicDebajo = debajo && recuadros ? (apilados ? 260 : 412) : 0;

  // Leyenda: a la derecha, columnas de ancho fijo; debajo, las columnas ocupan el ancho del mapa.
  const medidor = document.createElement("canvas").getContext("2d");
  const columnas = modelo.columnas;
  const conTablas = modelo.grupos.some((g) => g.tabla);
  const anchoColumna = posicion === "debajo"
    ? Math.max(200, (t.x - 24 - (columnas - 1) * 18 - (anchoUbicDebajo ? anchoUbicDebajo + M : 0)) / columnas)
    : (conTablas ? 320 : ANCHO_LEYENDA - 24) * Math.max(1, modelo.letras.textos / 12, conTablas ? modelo.letras.tabla / 11 : 0);
  const medida = conLeyenda ? leyenda(medidor, modelo, imagenes, { columnas, anchoColumna }) : { alto: 0, ancho: 0 };
  const cajaLeyenda = { ancho: medida.ancho + 24, alto: medida.alto + 24 };
  const anchoDerecha = derecha ? cajaLeyenda.ancho : columnaDerecha ? 380 : 0;
  const ubic = recuadros
    ? bloqueUbicacion(recuadros, debajo ? anchoUbicDebajo : anchoDerecha, apilados)
    : null;

  // Logos: con la columna derecha, arriba de ella (de su ancho); si no, a la derecha del título.
  const logosArriba = imagenesLogos.length && columnaDerecha
    ? filaLogos(imagenesLogos, altoLogos, anchoDerecha)
    : null;
  const logosCabecera = imagenesLogos.length && !columnaDerecha
    ? filaLogos(imagenesLogos, altoLogos, Math.max(240, t.x * 0.5))
    : null;
  const altoTitulos = (titulo ? 30 : 0) + (subtitulo ? 20 : 0) + (titulo || subtitulo ? 8 : 0);
  const altoCabecera = Math.max(altoTitulos, logosCabecera ? logosCabecera.alto + 10 : 0);
  const altoDerecha = columnaDerecha
    ? (logosArriba ? logosArriba.alto + 12 : 0) + (derecha ? cajaLeyenda.alto : 0) + (ubic ? (derecha ? 14 : 0) + ubic.alto : 0)
    : 0;
  const anchoAbajo = debajo ? cajaLeyenda.ancho + (ubic ? M + ubic.ancho : 0) : 0;
  const altoAbajo = debajo ? Math.max(cajaLeyenda.alto, ubic ? ubic.alto : 0) : 0;
  const ancho = M + Math.max(t.x, anchoAbajo) + (columnaDerecha ? M + anchoDerecha : 0) + M;
  const altoCuerpo = columnaDerecha ? Math.max(t.y, altoDerecha) : t.y + (debajo ? M + altoAbajo : 0);
  const alto = M + altoCabecera + altoCuerpo + 22 + M;

  const lienzo = document.createElement("canvas");
  lienzo.width = Math.round(ancho * resolucion);
  lienzo.height = Math.round(alto * resolucion);
  const ctx = lienzo.getContext("2d");
  ctx.scale(resolucion, resolucion);
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, ancho, alto);

  let y = M;
  if (logosCabecera) logosCabecera.dibujar(ctx, ancho - M - logosCabecera.ancho, y);
  ctx.fillStyle = "#111";
  if (titulo) {
    ctx.font = `bold 22px ${FUENTE}`;
    ctx.fillText(titulo, M, y + 22);
    y += 30;
  }
  if (subtitulo) {
    ctx.font = `13px ${FUENTE}`;
    ctx.fillStyle = "#444";
    ctx.fillText(subtitulo, M, y + 14);
    y += 20;
  }
  y = M + altoCabecera;

  await dibujarMapa(ctx, mapa, M, y, rec);
  ctx.strokeStyle = "#333";
  ctx.lineWidth = 1;
  ctx.strokeRect(M - 0.5, y - 0.5, t.x + 1, t.y + 1);
  if (conNorte) {
    norte(ctx, M + t.x - 32, y + 32);
    barraEscala(ctx, mapa, M + 8, y + t.y - 8);
  }
  if (columnaDerecha) {
    const lx = M + t.x + M;
    let ly = y;
    if (logosArriba) {
      logosArriba.dibujar(ctx, lx + (anchoDerecha - logosArriba.ancho) / 2, ly);
      ly += logosArriba.alto + 12;
    }
    if (derecha) {
      ctx.strokeStyle = "#999";
      ctx.lineWidth = 1;
      ctx.strokeRect(lx - 0.5, ly - 0.5, cajaLeyenda.ancho + 1, cajaLeyenda.alto + 1);
      leyenda(ctx, modelo, imagenes, { columnas, anchoColumna, x: lx + 12, y: ly + 12, dibujarla: true });
      ly += cajaLeyenda.alto + 14;
    }
    if (ubic) ubic.dibujar(ctx, lx, ly);
  }
  if (debajo) {
    const ly = y + t.y + M;
    ctx.strokeStyle = "#999";
    ctx.lineWidth = 1;
    ctx.strokeRect(M - 0.5, ly - 0.5, cajaLeyenda.ancho + 1, cajaLeyenda.alto + 1);
    leyenda(ctx, modelo, imagenes, { columnas, anchoColumna, x: M + 12, y: ly + 12, dibujarla: true });
    if (ubic) ubic.dibujar(ctx, M + cajaLeyenda.ancho + M, ly);
  }
  const pie = y + altoCuerpo + 16;
  ctx.font = `10px ${FUENTE}`;
  ctx.fillStyle = "#555";
  const atribucion = mapa.getContainer().querySelector(".leaflet-control-attribution")?.textContent.replace(/\s+/g, " ").replace(/^.*Leaflet\s*\|\s*/, "").trim() || "";
  ctx.fillText(`Mapa base: ${atribucion}`, M, pie); // la licencia de los mapas base pide citarlos

  try {
    const blob = await new Promise((ok) => lienzo.toBlob(ok, "image/png"));
    const enlace = document.createElement("a");
    enlace.href = URL.createObjectURL(blob);
    enlace.download = `mapa-${new Date().toISOString().slice(0, 10)}.png`;
    enlace.click();
    setTimeout(() => URL.revokeObjectURL(enlace.href), 5000);
    aviso("Imagen descargada.", "ok");
  } catch (error) {
    // Solo si el navegador bloqueó alguna tesela sin permiso CORS.
    aviso(`No se pudo crear la imagen (${error.message}). Pruebe con otro mapa base.`, "error");
  }
}

// Lo elegido en la ventana se recuerda en este navegador (el subtítulo no: por defecto son los filtros).
const CLAVE = "visor.exportar";
const FABRICA = { titulo: "Proyectos de la SDMAyRH", leyenda: true, posicion: "derecha", norte: true, resolucion: 2,
                  encuadre: "departamento", sinLogos: [], altoLogos: 70,
                  ubicacion: "auto", division: "regiones", apilados: false };
function leerOpciones() {
  try {
    return { ...FABRICA, ...(JSON.parse(localStorage.getItem(CLAVE)) || {}) };
  } catch {
    return { ...FABRICA };
  }
}
function guardarOpciones(o) {
  try {
    localStorage.setItem(CLAVE, JSON.stringify(o));
  } catch {
    // almacenamiento bloqueado: vale solo para esta vez
  }
}

// Qué ubican los mapas de ubicación con los filtros actuales.
function describirTema() {
  if (temaFijo) return `Ahora: ${temaFijo.etiqueta}, ubicado en su municipio (marcado con un punto rojo).`;
  const { nivel, ids } = temaAutomatico();
  if (nivel === "departamento") return "Ahora: todo el departamento (filtre una región, provincia o municipio para ubicarlo).";
  const lista = { regiones: estado.config.regiones, provincias: estado.config.provincias, municipios: estado.config.municipios }[nivel];
  const nombres = lista.filter((x) => ids.has(x.id)).map((x) => x.nombre);
  return `Ahora: ${nombres.join(", ")} (según el filtro de ${{ regiones: "Región", provincias: "Provincia", municipios: "Municipio" }[nivel]}).`;
}

// Imagen de un proyecto, un área o un punto: encuadra el mapa en él y abre la ventana con su título; los mapas de
// ubicación lo ubican en su municipio. Lo que se elija de título y encuadre no se recuerda (es de esta imagen).
let temaFijo = null;

export async function exportarElemento({ capas, municipioIds = [], titulo, subtitulo = "", etiqueta }) {
  const mapa = getMapa();
  const grupo = L.featureGroup(capas);
  const limites = grupo.getBounds();
  if (!limites.isValid()) return aviso("No tiene ubicación en el mapa.", "error");
  limpiarSeleccion(); // si no, sale en el amarillo de «seleccionado», que no es el de la leyenda
  const movido = new Promise((ok) => { mapa.once("moveend", ok); setTimeout(ok, 1500); });
  const solo = capas.length === 1 && capas[0].getLatLng;
  if (solo || mapa.getBoundsZoom(limites) > 16) mapa.setView(limites.getCenter(), solo ? 15 : 16);
  else mapa.fitBounds(limites, { padding: [60, 60] });
  await movido;
  const centro = limites.getCenter();
  temaFijo = { nivel: municipioIds.length ? "municipios" : "departamento", ids: new Set(municipioIds),
               punto: [centro.lat, centro.lng], titulo, subtitulo, etiqueta };
  abrirVentana();
}

// Ventana para elegir título y qué lleva la imagen (de lo que se ve, con los filtros).
export function abrirExportar() {
  temaFijo = null;
  abrirVentana();
}

function abrirVentana() {
  const o = leerOpciones();
  if (temaFijo) Object.assign(o, { titulo: temaFijo.titulo, encuadre: "vista" });
  const filtros = temaFijo ? temaFijo.subtitulo : describirFiltros();
  const logos = estado.config.logos || [];
  const sinLogos = new Set(o.sinLogos);
  const elegir = (nombre, lista) => `<select name="${nombre}">${lista.map(([v, texto]) =>
    `<option value="${v}" ${String(o[nombre]) === String(v) ? "selected" : ""}>${texto}</option>`).join("")}</select>`;
  const casilla = (nombre, texto) => `<label class="casilla"><input type="checkbox" name="${nombre}" ${o[nombre] ? "checked" : ""}> ${texto}</label>`;
  const administrar = estado.config.permisos.logos
    ? `<button type="button" class="enlace" data-administrar-logos><i class="bi bi-images"></i> ${logos.length ? "Cambiar o subir logotipos" : "Subir logotipos"}</button>` : "";
  const formulario = nodo(`<form class="formulario exportar-imagen">
    <label>Título<input name="titulo" maxlength="120" value="${esc(o.titulo)}"></label>
    <label>Subtítulo<input name="subtitulo" maxlength="200" value="${esc(filtros)}" placeholder="Ej. gestión, municipio o programa"></label>
    <label>Encuadre del mapa ${elegir("encuadre", [["departamento", "Ajustado al departamento"], ["capas", "Ajustado a las capas encendidas"], ["vista", "Toda la vista (sin recortar)"]])}</label>
    <p class="tenue">Recorta los costados de la vista que quedan fuera; para ver más o menos, acerque o aleje antes de exportar.</p>
    ${casilla("leyenda", "Incluir la leyenda (la de la esquina del mapa)")}
    <label>Leyenda ${elegir("posicion", [["derecha", "A la derecha del mapa"], ["debajo", "Debajo del mapa (para leyendas largas en varias columnas)"]])}</label>
    <p class="tenue">Columnas de la leyenda: ${modeloLeyenda().columnas} — se cambian con el engranaje de la leyenda.</p>
    <fieldset><legend>Logotipos</legend>
      ${logos.length ? logos.map((l) => `<label class="casilla logo-opcion"><input type="checkbox" data-logo="${l.id}" ${sinLogos.has(l.id) ? "" : "checked"}>
        <img src="${esc(l.url)}" alt=""> ${esc(l.nombre)}</label>`).join("") : '<p class="tenue">No hay logotipos cargados.</p>'}
      ${logos.length ? `<label>Alto de los logos <input type="range" name="altoLogos" min="40" max="140" step="5" value="${o.altoLogos}"> <span data-alto>${o.altoLogos} px</span></label>` : ""}
      <p class="tenue">Sobre la leyenda si va a la derecha; si no, junto al título. ${administrar}</p>
    </fieldset>
    <fieldset><legend>Mapas de ubicación</legend>
      <label>Mostrar ${elegir("ubicacion", [["auto", "Sí, según los filtros de territorio"], ["ninguno", "No"]])}</label>
      <p class="tenue">${describirTema()}</p>
      <label>División del departamento ${elegir("division", DIVISIONES)}</label>
      <label>Disposición ${elegir("apilados", [["false", "Lado a lado"], ["true", "Uno sobre otro (más grandes)"]])}</label>
      <p class="tenue">Silueta de Bolivia, el departamento y la unidad elegida; rellenas en naranja las que tienen proyectos y en rojo lo que muestra el mapa.</p>
    </fieldset>
    ${casilla("norte", "Norte y barra de escala")}
    <label>Resolución ${elegir("resolucion", [[1, "Normal (como la pantalla)"], [2, "Alta (×2, para informes)"], [3, "Muy alta (×3, para imprimir grande)"]])}</label>
    <div class="acciones"><button class="boton"><i class="bi bi-download"></i> Descargar PNG</button></div>
  </form>`);
  const leerFormulario = () => ({
    titulo: formulario.titulo.value.trim(), leyenda: formulario.leyenda.checked, posicion: formulario.posicion.value,
    norte: formulario.norte.checked, resolucion: Number(formulario.resolucion.value), encuadre: formulario.encuadre.value,
    sinLogos: [...formulario.querySelectorAll("[data-logo]")].filter((c) => !c.checked).map((c) => Number(c.dataset.logo)),
    altoLogos: Number(formulario.altoLogos?.value || o.altoLogos),
    ubicacion: formulario.ubicacion.value, division: formulario.division.value, apilados: formulario.apilados.value === "true",
  });
  // Con un elemento, su título y encuadre no pisan los de las imágenes generales.
  const guardado = leerOpciones();
  const recordar = () => (temaFijo ? { ...leerFormulario(), titulo: guardado.titulo, encuadre: guardado.encuadre } : leerFormulario());
  formulario.addEventListener("input", () => {
    const span = formulario.querySelector("[data-alto]");
    if (span) span.textContent = `${formulario.altoLogos.value} px`;
    guardarOpciones(recordar());
  });
  formulario.querySelector("[data-administrar-logos]")?.addEventListener("click", () => {
    guardarOpciones(recordar());
    abrirLogos({ volver: abrirVentana });
  });
  formulario.addEventListener("submit", async (e) => {
    e.preventDefault();
    const elegido = leerFormulario();
    guardarOpciones(recordar());
    const boton = formulario.querySelector("button");
    boton.disabled = true;
    try {
      await exportarImagen({ titulo: elegido.titulo, subtitulo: formulario.subtitulo.value.trim(),
                             conLeyenda: elegido.leyenda, conNorte: elegido.norte, resolucion: elegido.resolucion,
                             posicion: elegido.posicion, encuadre: elegido.encuadre, altoLogos: elegido.altoLogos,
                             ubicacion: elegido.ubicacion, division: elegido.division, apilados: elegido.apilados,
                             tema: temaFijo,
                             logos: logos.filter((l) => !elegido.sinLogos.includes(l.id)).map((l) => l.url) });
    } finally {
      boton.disabled = false;
    }
  });
  panel.abrir("Exportar imagen", formulario);
}
