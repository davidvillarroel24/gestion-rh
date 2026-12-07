// Ficha técnica: un mapa estático por ficha (proyectos sobre OpenStreetMap, con el contorno de sus municipios)
// y el botón de imprimir. Los puntos llevan el mismo ícono que en el visor.
import { iconoPunto } from "../visor/js/simbolos.js";

const COLOR = "#0b6e4f";
const colecciones = JSON.parse(document.getElementById("geojson-fichas").textContent);
const EXTENSION_DEPARTAMENTO = [[-18.6, -67.2], [-16.2, -64.2]];

document.querySelectorAll(".mapa-ficha").forEach((div) => {
  const { proyectos, limites } = colecciones[Number(div.dataset.indice)];
  const mapa = L.map(div, { zoomControl: false, attributionControl: true, dragging: false, scrollWheelZoom: false,
                            doubleClickZoom: false, boxZoom: false, keyboard: false, touchZoom: false, zoomSnap: 0.25 });
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",
              { maxZoom: 18, attribution: "© OpenStreetMap contributors · Límites referenciales, sin validez de delimitación territorial" }).addTo(mapa);
  const municipios = L.geoJSON(limites, {
    style: { color: "#444", weight: 2, dashArray: "6 4", fill: true, fillColor: "#444", fillOpacity: 0.05 },
    interactive: false,
  }).addTo(mapa);
  const capa = L.geoJSON(proyectos, {
    style: { color: COLOR, weight: 2.5, fillOpacity: 0.3 },
    pointToLayer: (f, latlng) => L.marker(latlng, { icon: iconoPunto(COLOR, f.properties.unidad, { tamano: 20 }), interactive: false }),
  }).addTo(mapa);
  // Encuadre: los proyectos; si no tienen ubicación dibujada, sus municipios; si tampoco, el departamento.
  if (capa.getLayers().length) mapa.fitBounds(capa.getBounds(), { padding: [25, 25], maxZoom: 14 });
  else if (municipios.getLayers().length) mapa.fitBounds(municipios.getBounds(), { padding: [10, 10] });
  else mapa.fitBounds(EXTENSION_DEPARTAMENTO);
});

document.getElementById("imprimir")?.addEventListener("click", () => window.print());
