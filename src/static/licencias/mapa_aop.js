// Mapa pequeño de la ficha de la AOP: muestra su punto y, si se puede editar, un clic lo cambia (D43).
(function () {
  const div = document.getElementById("mapa-aop");
  if (!div || !window.L) return;
  const bases = JSON.parse(document.getElementById("mapas-base").textContent);
  const lat = parseFloat(div.dataset.lat), lon = parseFloat(div.dataset.lon);
  const tiene = !isNaN(lat) && !isNaN(lon);
  const mapa = L.map(div).setView(tiene ? [lat, lon] : [-17.4, -65.8], tiene ? 15 : 8);
  const capas = {};
  bases.forEach((b, i) => {
    capas[b.nombre] = L.tileLayer(b.url, { attribution: b.atribucion, maxZoom: b.max_zoom || 19 });
    if (i === 0) capas[b.nombre].addTo(mapa);
  });
  L.control.layers(capas).addTo(mapa);
  let marca = tiene ? L.marker([lat, lon]).addTo(mapa) : null;
  if (!div.dataset.editar) return;
  const form = document.querySelector(".form-ubicacion");
  mapa.on("click", (e) => {
    const p = e.latlng;
    if (marca) marca.setLatLng(p); else marca = L.marker(p).addTo(mapa);
    form.querySelector("[name=latitud]").value = p.lat.toFixed(7);
    form.querySelector("[name=longitud]").value = p.lng.toFixed(7);
    form.querySelector("[name=este]").value = "";
    form.querySelector("[name=norte]").value = "";
  });
})();
