// Mapa de licencias (D43): puntos de las AOP coloreados por el tipo de su última licencia, con filtros en el servidor.
(function () {
  const cfg = JSON.parse(document.getElementById("configuracion-mapa").textContent);
  const form = document.getElementById("filtros-mapa");
  const conteo = document.getElementById("conteo-mapa");
  const descargar = document.getElementById("descargar-mapa");
  const mapa = L.map("mapa-licencias", { preferCanvas: true }).setView([-17.4, -65.8], 8);

  const bases = {};
  cfg.mapas_base.forEach((b, i) => {
    bases[b.nombre] = L.tileLayer(b.url, { attribution: b.atribucion, maxZoom: b.max_zoom || 19 });
    if (i === 0) bases[b.nombre].addTo(mapa);
  });
  const limites = L.geoJSON(null, {
    style: { color: "#555", weight: 1, fill: false, dashArray: "3 3" },
    onEachFeature: (f, capa) => f.properties && f.properties.nombre && capa.bindTooltip(f.properties.nombre, { sticky: true }),
  }).addTo(mapa);
  fetch(cfg.limites + "?z=9").then((r) => r.json()).then((g) => { limites.addData(g); limites.bringToBack(); }).catch(() => {});
  const puntos = L.layerGroup().addTo(mapa);
  L.control.layers(bases, { "Límites municipales": limites, "Licencias": puntos }).addTo(mapa);
  L.control.scale({ imperial: false }).addTo(mapa);

  const escapar = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const color = (p) => (p.categoria && cfg.colores[p.categoria]) || cfg.sin_tipo;

  function popup(p) {
    const filas = Object.entries(cfg.titulos)
      .filter(([clave]) => p[clave])
      .map(([clave, titulo]) => `<dt>${escapar(titulo)}</dt><dd>${escapar(p[clave])}</dd>`).join("");
    return `<strong><a href="${escapar(p.url)}">${escapar(p.aop)}</a></strong><dl class="popup-licencia">${filas}</dl>`;
  }

  function leyenda(features) {
    const ul = document.getElementById("leyenda-mapa");
    if (!ul) return;
    const cuenta = {};
    features.forEach((f) => { const c = f.properties.categoria || "Sin tipo"; cuenta[c] = (cuenta[c] || 0) + 1; });
    ul.innerHTML = Object.keys(cuenta).sort().map((c) =>
      `<li><i style="background:${cfg.colores[c] || cfg.sin_tipo}"></i>${escapar(c)} (${cuenta[c]})</li>`).join("");
  }

  let primera = true;
  function cargar() {
    const params = new URLSearchParams(new FormData(form));
    for (const [k, v] of [...params]) if (!v) params.delete(k);
    history.replaceState(null, "", "?" + params.toString());
    descargar.href = cfg.datos + "?excel=1&" + params.toString();
    conteo.textContent = "Cargando…";
    fetch(cfg.datos + "?" + params.toString()).then((r) => r.json()).then((g) => {
      puntos.clearLayers();
      const capa = L.geoJSON(g, {
        pointToLayer: (f, ll) => L.circleMarker(ll, { radius: 7, weight: 1, color: "#222", fillColor: color(f.properties), fillOpacity: 0.85 }),
        onEachFeature: (f, c) => { c.bindPopup(popup(f.properties)); c.bindTooltip(f.properties.aop); },
      });
      puntos.addLayer(capa);
      conteo.textContent = `${g.features.length} AOP en el mapa`;
      leyenda(g.features);
      if (g.features.length && (primera || params.toString())) {
        mapa.fitBounds(capa.getBounds(), { maxZoom: 15, padding: [20, 20] });
        if (g.features.length === 1) capa.eachLayer((c) => c.openPopup());
      }
      primera = false;
    }).catch(() => { conteo.textContent = "No se pudieron cargar los puntos."; });
  }

  let espera;
  form.addEventListener("input", () => { clearTimeout(espera); espera = setTimeout(cargar, 350); });
  form.addEventListener("submit", (e) => { e.preventDefault(); cargar(); });
  cargar();
})();
