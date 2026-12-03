// Control de zoom fino: + / barra deslizante / − y el nivel actual, que se puede escribir (ej. 12,5).
// La escala 1:N se escribe en la barra de estado (mapa.js).

const PASO = 0.25;
const formato = (z) => (Math.round(z * 100) / 100).toLocaleString("es-BO", { maximumFractionDigits: 2 });

export function crearControlZoom(mapa) {
  const Control = L.Control.extend({
    options: { position: "topleft" },
    onAdd() {
      const caja = L.DomUtil.create("div", "leaflet-bar control-zoom");
      caja.innerHTML = `
        <button type="button" data-mas title="Acercar (+½ nivel)" aria-label="Acercar">+</button>
        <input type="range" step="${PASO}" aria-label="Nivel de zoom" title="Deslice para acercar o alejar">
        <button type="button" data-menos title="Alejar (−½ nivel)" aria-label="Alejar">−</button>
        <input type="text" class="zoom-nivel" inputmode="decimal" aria-label="Nivel de zoom"
               title="Nivel de zoom: escriba un valor (ej. 12,5) y Enter">`;
      L.DomEvent.disableClickPropagation(caja);
      L.DomEvent.disableScrollPropagation(caja);
      const barra = caja.querySelector("[type=range]");
      const nivel = caja.querySelector(".zoom-nivel");
      const actualizar = () => {
        barra.min = mapa.getMinZoom();
        barra.max = mapa.getMaxZoom();
        barra.value = mapa.getZoom();
        if (document.activeElement !== nivel) nivel.value = formato(mapa.getZoom());
      };
      caja.querySelector("[data-mas]").addEventListener("click", () => mapa.zoomIn());
      caja.querySelector("[data-menos]").addEventListener("click", () => mapa.zoomOut());
      // Mientras se arrastra solo se mueve la barra; el mapa se acerca al soltar (si no, pide teselas de cada nivel).
      barra.addEventListener("input", () => { nivel.value = formato(Number(barra.value)); });
      barra.addEventListener("change", () => mapa.setZoom(Number(barra.value)));
      nivel.addEventListener("focus", () => nivel.select());
      nivel.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          const z = Number(nivel.value.replace(",", "."));
          if (Number.isFinite(z)) mapa.setZoom(Math.min(Math.max(z, mapa.getMinZoom()), mapa.getMaxZoom()));
          nivel.blur();
        } else if (e.key === "Escape") nivel.blur();
      });
      nivel.addEventListener("blur", actualizar);
      mapa.on("zoomend zoomlevelschange baselayerchange", actualizar);
      setTimeout(actualizar, 0);
      return caja;
    },
  });
  new Control().addTo(mapa);
}
