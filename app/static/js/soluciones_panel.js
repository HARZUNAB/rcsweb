/* Detalle compacto de soluciones locales múltiples en listados de Paneles. */
(function () {
  "use strict";

  function escapar(texto) {
    return String(texto)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function puedeAnalizar() {
    var raiz = document.getElementById("panel-listado");
    return Boolean(raiz && raiz.dataset.puedeAnalizarSenal === "1");
  }

  function textoEstadoSenal(solucion) {
    var estado = solucion.picks_senal_estado || "pendiente";
    if (estado === "pendiente") {
      return "señal pendiente";
    }
    if (estado === "analizado") {
      var partes = [];
      var senalN = Number(solucion.picks_senal_n || 0);
      var soloP = Number(solucion.picks_senal_solo_p_n || 0);
      var soloS = Number(solucion.picks_senal_solo_s_n || 0);
      var debiles = Number(solucion.picks_senal_debiles_n || 0);
      if (senalN > 0) {
        partes.push(senalN + " P+S");
      }
      if (soloP > 0) {
        partes.push("+" + soloP + " solo P");
      }
      if (soloS > 0) {
        partes.push("+" + soloS + " solo S");
      }
      if (debiles > 0) {
        partes.push("+" + debiles + (debiles === 1 ? " débil" : " débiles"));
      }
      return partes.length ? partes.join(" ") : "sin señal clara";
    }
    if (estado === "sin_datos") {
      return "sin datos";
    }
    if (estado === "sin_candidatas") {
      return "sin candidatas";
    }
    return "";
  }

  function filaSolucion(solucion) {
    var eventoId = solucion.senal_evento_id || solucion.evento_id || "";
    var fuente = solucion.senal_fuente || solucion.fuente || "";
    var estado = solucion.picks_senal_estado || "pendiente";
    var izquierda = document.createElement("div");
    izquierda.className = "me-auto";
    var titulo = document.createElement("div");
    titulo.className = "fw-semibold";
    titulo.textContent =
      (solucion.fuente_etiqueta || solucion.fuente || "Solución") +
      " · " +
      (solucion.evento_local || "—") +
      (solucion.fecha_local ? " · " + solucion.fecha_local : "") +
      (solucion.es_preferente ? " · Preferente" : "");
    var subtitulo = document.createElement("div");
    subtitulo.className = "small text-secondary";
    subtitulo.textContent = "Solución local cruzada";
    izquierda.appendChild(titulo);
    izquierda.appendChild(subtitulo);

    var fila = document.createElement("div");
    fila.className =
      "d-flex flex-wrap align-items-center gap-2 py-2 border-bottom";
    fila.appendChild(izquierda);

    var badge = document.createElement("span");
    var prioridad = solucion.picks_prioridad;
    badge.className =
      "badge " +
      (prioridad === "Alta"
        ? "text-bg-danger"
        : prioridad === "Media"
          ? "text-bg-warning text-dark"
          : "text-bg-secondary");
    badge.title =
      (solucion.picks_estaciones || "") +
      " · " +
      (solucion.picks_sin_picar || 0) +
      " sin picar + " +
      (solucion.picks_no_usadas || 0) +
      " no usadas";
    badge.textContent =
      (solucion.picks_sin_picar || 0) +
      " + " +
      (solucion.picks_no_usadas || 0);
    fila.appendChild(badge);

    if (solucion.picks_min_distancia) {
      var distancia = document.createElement("span");
      distancia.className = "small text-secondary";
      distancia.textContent = solucion.picks_min_distancia + " km";
      fila.appendChild(distancia);
    }

    var estadoEl = document.createElement("span");
    estadoEl.className = "small text-secondary";
    estadoEl.textContent = textoEstadoSenal(solucion);
    fila.appendChild(estadoEl);

    if (puedeAnalizar() && eventoId) {
      if (estado === "pendiente") {
        var analizar = document.createElement("button");
        analizar.type = "button";
        analizar.className = "btn btn-link btn-sm p-0 align-baseline";
        analizar.textContent = "Analizar";
        analizar.dataset.senalEvento = eventoId;
        analizar.dataset.senalFuente = fuente;
        fila.appendChild(analizar);
      } else if (estado === "analizado" || estado === "sin_datos") {
        var reanalizar = document.createElement("button");
        reanalizar.type = "button";
        reanalizar.className = "btn btn-link btn-sm p-0 align-baseline";
        reanalizar.textContent = "Reanalizar";
        reanalizar.dataset.senalEvento = eventoId;
        reanalizar.dataset.senalFuente = fuente;
        reanalizar.dataset.senalForzar = "1";
        fila.appendChild(reanalizar);
      }
    }
    return fila;
  }

  function obtenerModal() {
    var modalEl = document.getElementById("modal-soluciones-locales");
    if (modalEl) {
      return modalEl;
    }
    modalEl = document.createElement("div");
    modalEl.className = "modal fade";
    modalEl.id = "modal-soluciones-locales";
    modalEl.tabIndex = -1;
    modalEl.setAttribute("aria-hidden", "true");
    modalEl.innerHTML =
      '<div class="modal-dialog modal-lg modal-dialog-scrollable">' +
      '<div class="modal-content">' +
      '<div class="modal-header">' +
      '<h2 class="modal-title h5">Soluciones locales</h2>' +
      '<button type="button" class="btn-close" data-bs-dismiss="modal"' +
      ' aria-label="Cerrar"></button>' +
      "</div>" +
      '<div class="modal-body" data-soluciones-lista></div>' +
      "</div></div>";
    document.body.appendChild(modalEl);
    return modalEl;
  }

  function mostrarSoluciones(boton) {
    var texto = boton.getAttribute("data-soluciones") || "[]";
    var soluciones;
    try {
      soluciones = JSON.parse(texto);
    } catch (error) {
      return;
    }
    if (!Array.isArray(soluciones) || !soluciones.length) {
      return;
    }
    var modalEl = obtenerModal();
    var lista = modalEl.querySelector("[data-soluciones-lista]");
    if (!lista) {
      return;
    }
    lista.replaceChildren();
    soluciones.forEach(function (solucion) {
      lista.appendChild(filaSolucion(solucion));
    });
    if (window.bootstrap && window.bootstrap.Modal) {
      window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
  }

  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest(".js-soluciones-detalle");
    if (!boton) {
      return;
    }
    evento.preventDefault();
    mostrarSoluciones(boton);
  });
})();
