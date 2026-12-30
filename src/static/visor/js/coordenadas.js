// Sistemas de coordenadas usados en Cochabamba y "Ir a coordenada" (D47).
// Se aceptan los tres formatos que llegan: UTM 19S/20S (o zona automática), grados decimales y grados-minutos-segundos.
// El departamento cruza las zonas UTM 19S y 20S (límite en el meridiano -66).
// Mismo criterio que el servidor (core/coordenadas.py): en grados sin signo ni hemisferio se entiende Sur y Oeste.

import { getMapa } from "./mapa.js";
import { aviso, esc, nodo, panel } from "./ui.js";

proj4.defs("EPSG:32719", "+proj=utm +zone=19 +south +datum=WGS84 +units=m +no_defs");
proj4.defs("EPSG:32720", "+proj=utm +zone=20 +south +datum=WGS84 +units=m +no_defs");

export const SISTEMAS = [
  { id: "WGS84", nombre: "Grados decimales (lat, lon)" },
  { id: "GMS", nombre: "Grados, minutos y segundos (lat, lon)" },
  { id: "UTM", nombre: "UTM zona automática (este, norte)" },
  { id: "EPSG:32719", nombre: "UTM 19S (este, norte)" },
  { id: "EPSG:32720", nombre: "UTM 20S (este, norte)" },
];
export const esUtm = (sistema) => sistema === "UTM" || sistema.startsWith("EPSG:");

export function zonaUtm(lon) {
  return lon < -66 ? "EPSG:32719" : "EPSG:32720";
}

export function aUtm(lat, lon) {
  const zona = zonaUtm(lon);
  const [este, norte] = proj4("EPSG:4326", zona, [lon, lat]);
  return { zona: zona === "EPSG:32719" ? "19S" : "20S", este, norte };
}

// -17.405864, "lat" → 17°24'21.1" S
export function aGms(valor, eje) {
  const hemisferio = eje === "lat" ? (valor < 0 ? "S" : "N") : (valor < 0 ? "O" : "E");
  let resto = Math.abs(valor);
  let g = Math.floor(resto);
  let m = Math.floor((resto - g) * 60);
  let s = Math.round(((resto - g) * 60 - m) * 600) / 10;
  if (s >= 60) { s = 0; m += 1; }
  if (m >= 60) { m = 0; g += 1; }
  return `${g}°${String(m).padStart(2, "0")}'${s.toFixed(1).padStart(4, "0")}" ${hemisferio}`;
}

const numero = (texto) => Number(String(texto).trim().replace(/\s/g, "").replace(",", "."));

function rango(valor, eje) {
  const limite = eje === "lat" ? 90 : 180;
  if (!Number.isFinite(valor) || Math.abs(valor) > limite) throw new Error(`${eje === "lat" ? "Latitud" : "Longitud"} fuera de rango.`);
  return valor;
}

function decimal(texto, eje) {
  const t = String(texto).toUpperCase();
  let valor = numero(t.replace(/[NSEWO°º]/g, ""));
  if (!Number.isFinite(valor)) throw new Error("Las coordenadas deben ser números.");
  if (!t.includes("-") && !/[NE]\s*$/.test(t)) valor = -Math.abs(valor); // sin signo: Sur / Oeste
  return rango(valor, eje);
}

// 17°24'21.1"S, 17 24 21,1 S, -17°24'21", 66º10'45" O (o W). Sin letra ni signo: Sur / Oeste.
export function gms(texto, eje) {
  const t = String(texto).toUpperCase().replace(/[’´]/g, "'").replace(/”|''/g, '"');
  const letra = t.match(/[NSEWO]/)?.[0];
  const partes = t.match(/\d+(?:[.,]\d+)?/g) || [];
  if (!partes.length || partes.length > 3) throw new Error(`Escriba la ${eje === "lat" ? "latitud" : "longitud"} como 17°24'21.1".`);
  const [g, m = 0, s = 0] = partes.map((p) => Number(p.replace(",", ".")));
  if (m >= 60 || s >= 60) throw new Error("Los minutos y los segundos deben ser menores que 60.");
  if (letra && ((eje === "lat" && !"NS".includes(letra)) || (eje === "lon" && !"EWO".includes(letra)))) {
    throw new Error(`Hemisferio «${letra}» no corresponde a la ${eje === "lat" ? "latitud" : "longitud"}.`);
  }
  const negativo = letra ? "SWO".includes(letra) : true;
  const valor = g + m / 60 + s / 3600;
  return rango(negativo ? -valor : valor, eje);
}

// Convierte lo que escribió el usuario a [lat, lon]. Lanza Error si no es válido.
export function aLatLng(sistema, x, y) {
  if (sistema === "WGS84") return [decimal(x, "lat"), decimal(y, "lon")];
  if (sistema === "GMS") return [gms(x, "lat"), gms(y, "lon")];
  const a = numero(x);
  const b = numero(y);
  if (!Number.isFinite(a) || !Number.isFinite(b)) throw new Error("Las coordenadas deben ser números.");
  if (a < 100000 || a > 900000 || b < 7000000 || b > 10000000) throw new Error("Este o norte fuera de rango para UTM sur (en metros).");
  if (sistema === "UTM") {
    // Zona automática: la zona cuya conversión cae de su lado del meridiano -66.
    for (const zona of ["EPSG:32719", "EPSG:32720"]) {
      const [lon, lat] = proj4(zona, "EPSG:4326", [a, b]);
      if (zonaUtm(lon) === zona && lat > -23 && lat < -9) return [lat, lon];
    }
    throw new Error("La coordenada no cae en Bolivia con ninguna zona (19S o 20S). Revise el este y el norte.");
  }
  const [lon, lat] = proj4(sistema, "EPSG:4326", [a, b]);
  return [lat, lon];
}

// [texto1, texto2] de un punto en el sistema elegido (para mostrar o editar).
export function formatear(sistema, lat, lon) {
  if (sistema === "WGS84") return [lat.toFixed(7), lon.toFixed(7)];
  if (sistema === "GMS") return [aGms(lat, "lat"), aGms(lon, "lon")];
  const zona = sistema === "UTM" ? zonaUtm(lon) : sistema;
  return proj4("EPSG:4326", zona, [lon, lat]).map((v) => v.toFixed(2));
}

// Los tres formatos de un punto, en filas <dt>/<dd>.
export function filasTresFormatos(lat, lon, prefijo = "") {
  const u = aUtm(lat, lon);
  const n = (v, d) => Number(v).toLocaleString("es-BO", { minimumFractionDigits: d, maximumFractionDigits: d });
  return `<dt>${prefijo}Lat, lon</dt><dd>${n(lat, 6)}, ${n(lon, 6)}</dd>
          <dt>${prefijo}GMS</dt><dd>${esc(aGms(lat, "lat"))}, ${esc(aGms(lon, "lon"))}</dd>
          <dt>${prefijo}UTM ${u.zona}</dt><dd>E ${n(u.este, 1)} · N ${n(u.norte, 1)}</dd>`;
}

export function camposCoordenadas() {
  return `
    <label>Sistema de coordenadas
      <select name="sistema">${SISTEMAS.map((s) => `<option value="${s.id}">${s.nombre}</option>`).join("")}</select>
    </label>
    <label><span data-eje="x">Latitud</span><input name="x" required></label>
    <label><span data-eje="y">Longitud</span><input name="y" required></label>`;
}

// Cambia etiquetas y ejemplos (Latitud/Longitud ↔ Este/Norte) según el sistema elegido.
const EJEMPLOS = { WGS84: ["-17.405864", "-66.179261"], GMS: ["17°24'21.1\" S", "66°10'45.3\" O"], UTM: ["797964,20", "8075302,54"] };
export function enlazarEtiquetas(formulario) {
  const actualizar = () => {
    const utm = esUtm(formulario.sistema.value);
    formulario.querySelector('[data-eje="x"]').textContent = utm ? "Este (m)" : "Latitud";
    formulario.querySelector('[data-eje="y"]').textContent = utm ? "Norte (m)" : "Longitud";
    const [ex, ey] = EJEMPLOS[utm ? "UTM" : formulario.sistema.value];
    formulario.x.placeholder = ex;
    formulario.y.placeholder = ey;
    formulario.x.inputMode = formulario.sistema.value === "GMS" ? "text" : "decimal";
    formulario.y.inputMode = formulario.x.inputMode;
  };
  formulario.sistema.addEventListener("change", actualizar);
  actualizar();
}

let marcador = null;

export function irACoordenada() {
  const formulario = nodo(`<form class="formulario">${camposCoordenadas()}
    <div class="acciones"><button class="boton">Ir</button></div>
    <dl class="medidas" data-resultado></dl></form>`);
  enlazarEtiquetas(formulario);
  formulario.addEventListener("submit", (e) => {
    e.preventDefault();
    try {
      const latlng = aLatLng(formulario.sistema.value, formulario.x.value, formulario.y.value);
      const mapa = getMapa();
      const filas = filasTresFormatos(latlng[0], latlng[1]);
      formulario.querySelector("[data-resultado]").innerHTML = filas;   // la misma coordenada en los otros formatos
      marcador?.remove();
      marcador = L.marker(latlng).addTo(mapa).bindPopup(`<dl class="medidas">${filas}</dl>`).openPopup();
      mapa.setView(latlng, Math.max(mapa.getZoom(), 14));
    } catch (error) {
      aviso(error.message, "error");
    }
  });
  panel.abrir("Ir a coordenada", formulario, { alCerrar: () => { marcador?.remove(); marcador = null; } });
}
