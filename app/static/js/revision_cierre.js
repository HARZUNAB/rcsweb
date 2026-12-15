// Cierre de solicitudes: la URL solo se exige si el evento cambió y sigue publicado.
(function () {
  "use strict";

  document.querySelectorAll("[data-cambio-evento]").forEach(function (casilla) {
    const fila = casilla.closest("tr");
    const url = fila ? fila.querySelector('input[type="url"]') : null;
    const despublicado = fila
      ? fila.querySelector("[data-despublicado-evento]")
      : null;
    if (!url) {
      return;
    }

    function sincronizar() {
      const requiereUrl =
        casilla.checked && !(despublicado && despublicado.checked);
      url.required = requiereUrl;
    }

    casilla.addEventListener("change", sincronizar);
    url.addEventListener("input", function () {
      if (url.value.trim() && !casilla.checked) {
        casilla.checked = true;
        sincronizar();
      }
    });
    if (despublicado) {
      despublicado.addEventListener("change", sincronizar);
    }
    sincronizar();
  });
})();
