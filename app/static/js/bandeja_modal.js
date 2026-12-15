// Bandeja de revisión en una ventana modal cerrable.
(function () {
  "use strict";

  var elemento = document.getElementById("bandeja-modal");
  if (!elemento || !window.bootstrap || !window.bootstrap.Modal) {
    return;
  }
  var cuerpo = document.getElementById("bandeja-modal-body");
  var modal = window.bootstrap.Modal.getOrCreateInstance(elemento);
  var cargando = false;
  var alCerrar = null;

  function mostrarError(mensaje) {
    if (!cuerpo) {
      return;
    }
    cuerpo.innerHTML =
      '<div class="alert alert-danger mb-0" role="alert">' +
      String(mensaje || "No se pudo cargar la bandeja.") +
      "</div>";
  }

  function abrir(url, opciones) {
    if (!url || !cuerpo || cargando) {
      return;
    }
    alCerrar =
      opciones && typeof opciones.alCerrar === "function"
        ? opciones.alCerrar
        : null;
    cargando = true;
    cuerpo.innerHTML =
      '<div class="text-center text-secondary py-4">' +
      '<span class="spinner-border spinner-border-sm me-2"' +
      ' aria-hidden="true"></span>Cargando bandeja…</div>';
    modal.show();
    fetch(url, {
      headers: { Accept: "text/html", "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    })
      .then(function (respuesta) {
        if (!respuesta.ok) {
          throw new Error("No se pudo cargar la bandeja.");
        }
        return respuesta.text();
      })
      .then(function (html) {
        cuerpo.innerHTML = html;
      })
      .catch(function (error) {
        mostrarError(error.message);
      })
      .finally(function () {
        cargando = false;
      });
  }

  document.addEventListener("click", function (evento) {
    var enlace = evento.target.closest("[data-bandeja-modal]");
    if (!enlace) {
      return;
    }
    evento.preventDefault();
    var url = enlace.getAttribute("data-url") || enlace.getAttribute("href");
    abrir(url);
  });

  elemento.addEventListener("hidden.bs.modal", function () {
    var callback = alCerrar;
    alCerrar = null;
    if (typeof callback === "function") {
      callback();
    }
  });

  window.RCSBandeja = { abrir: abrir, cerrar: function () { modal.hide(); } };
})();
