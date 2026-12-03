// Progreso flotante del análisis de señal, visible en todo el listado.
(function () {
  "use strict";

  var CLAVE_AVISO = "rcs:senal-aviso";
  var CLAVE_SCROLL = "rcs:senal-scroll";
  var caja = null;
  var barra = null;
  var texto = null;
  var spinner = null;
  var botonCerrar = null;
  var transcurrido = null;
  var inicio = null;
  var intervaloTiempo = null;
  var temporizadorRecarga = null;
  var intervaloCarga = null;
  var avisoTemporal = null;
  var scrollGuardado = null;

  function crear() {
    if (caja) {
      return;
    }
    caja = document.createElement("div");
    caja.id = "senal-progreso-flotante";
    caja.setAttribute("role", "status");
    caja.setAttribute("aria-live", "polite");
    caja.className =
      "card shadow border-0 position-fixed bottom-0 end-0 m-3";
    caja.style.zIndex = "1080";
    caja.style.width = "min(28rem, calc(100vw - 2rem))";
    caja.innerHTML =
      '<div class="card-body py-2 px-3">' +
      '<div class="d-flex align-items-start gap-2">' +
      '<span class="spinner-border spinner-border-sm mt-1" ' +
      'aria-hidden="true"></span>' +
      '<div class="flex-grow-1">' +
      '<div class="fw-semibold" data-senal-texto>Analizando señal…</div>' +
      '<div class="small text-secondary" data-senal-transcurrido></div>' +
      '<div class="progress mt-2" style="height: 6px">' +
      '<div class="progress-bar" data-senal-barra style="width: 0%"></div>' +
      "</div>" +
      "</div>" +
      '<button type="button" class="btn-close d-none" ' +
      'aria-label="Cerrar"></button>' +
      "</div></div>";
    document.body.appendChild(caja);
    barra = caja.querySelector("[data-senal-barra]");
    texto = caja.querySelector("[data-senal-texto]");
    transcurrido = caja.querySelector("[data-senal-transcurrido]");
    spinner = caja.querySelector(".spinner-border");
    botonCerrar = caja.querySelector(".btn-close");
    botonCerrar.addEventListener("click", ocultar);
  }

  function formatearTiempo(segundos) {
    var total = Math.max(0, Math.floor(Number(segundos) || 0));
    var minutos = Math.floor(total / 60);
    var resto = total % 60;
    if (minutos >= 60) {
      var horas = Math.floor(minutos / 60);
      minutos = minutos % 60;
      return horas + "h " + (minutos < 10 ? "0" : "") + minutos + "m";
    }
    if (minutos > 0) {
      return minutos + "m " + (resto < 10 ? "0" : "") + resto + "s";
    }
    return resto + "s";
  }

  function actualizarTiempo() {
    if (!transcurrido || inicio === null) {
      return;
    }
    var segundos = (Date.now() - inicio) / 1000;
    transcurrido.textContent = "Trabajando hace " + formatearTiempo(segundos);
  }

  function iniciarTiempo() {
    if (intervaloTiempo) {
      window.clearInterval(intervaloTiempo);
    }
    inicio = Date.now();
    actualizarTiempo();
    intervaloTiempo = window.setInterval(actualizarTiempo, 1000);
  }

  function detenerTiempo(mostrarDuracion) {
    if (intervaloTiempo) {
      window.clearInterval(intervaloTiempo);
      intervaloTiempo = null;
    }
    if (mostrarDuracion && transcurrido && inicio !== null) {
      var segundos = (Date.now() - inicio) / 1000;
      transcurrido.textContent = "Duración: " + formatearTiempo(segundos);
    }
    inicio = null;
  }

  function ocultar() {
    if (caja) {
      caja.remove();
      caja = null;
      barra = null;
      texto = null;
      spinner = null;
      botonCerrar = null;
      transcurrido = null;
    }
    detenerTiempo(false);
    // La recarga programada sigue en curso aunque se cierre la tarjeta.
    if (intervaloCarga) {
      window.clearInterval(intervaloCarga);
      intervaloCarga = null;
    }
  }

  function iniciar(mensaje) {
    crear();
    caja.classList.remove(
      "border-danger",
      "border-success",
      "border-info",
      "border-warning"
    );
    caja.classList.add("border-start", "border-4", "border-primary");
    spinner.classList.remove("d-none");
    botonCerrar.classList.add("d-none");
    barra.className = "progress-bar progress-bar-striped progress-bar-animated";
    barra.style.width = "0%";
    texto.textContent = mensaje || "Analizando señal…";
    iniciarTiempo();
  }

  function actualizar(porcentaje, mensaje) {
    crear();
    if (inicio === null) {
      iniciarTiempo();
    }
    var valor = Math.max(0, Math.min(100, Number(porcentaje) || 0));
    barra.style.width = valor + "%";
    if (mensaje) {
      texto.textContent = mensaje;
    }
  }

  function completar(mensaje) {
    crear();
    caja.classList.remove(
      "border-primary",
      "border-danger",
      "border-info",
      "border-warning"
    );
    caja.classList.add("border-success");
    spinner.classList.add("d-none");
    botonCerrar.classList.remove("d-none");
    barra.className = "progress-bar bg-success";
    barra.style.width = "100%";
    texto.textContent = mensaje || "Análisis de señal completado.";
    detenerTiempo(true);
  }

  function error(mensaje) {
    crear();
    caja.classList.remove(
      "border-primary",
      "border-success",
      "border-info",
      "border-warning"
    );
    caja.classList.add("border-danger");
    spinner.classList.add("d-none");
    botonCerrar.classList.remove("d-none");
    barra.className = "progress-bar bg-danger";
    barra.style.width = "100%";
    texto.textContent = mensaje || "No se pudo analizar la señal.";
    detenerTiempo(true);
  }

  function mensaje(textoMensaje, clase) {
    crear();
    var peligro = clase === "alert-danger" || clase === "text-danger";
    var exito = clase === "alert-success" || clase === "text-success";
    var aviso = clase === "alert-warning" || clase === "text-warning";
    caja.classList.remove(
      "border-primary",
      "border-danger",
      "border-success",
      "border-info",
      "border-warning"
    );
    caja.classList.add(
      peligro
        ? "border-danger"
        : exito
          ? "border-success"
          : aviso
            ? "border-warning"
            : "border-info"
    );
    spinner.classList.add("d-none");
    botonCerrar.classList.remove("d-none");
    barra.className =
      "progress-bar " +
      (peligro
        ? "bg-danger"
        : exito
          ? "bg-success"
          : aviso
            ? "bg-warning"
            : "bg-info");
    barra.style.width = "100%";
    texto.textContent = textoMensaje || "";
    detenerTiempo(true);
  }

  function guardarAviso(mensajeTexto) {
    try {
      window.sessionStorage.setItem(CLAVE_AVISO, String(mensajeTexto || ""));
    } catch (error) {
      // Sin almacenamiento: el aviso se pierde tras la recarga.
    }
  }

  function leerScroll() {
    try {
      var guardado = window.sessionStorage.getItem(CLAVE_SCROLL);
      if (guardado !== null) {
        var posicion = parseInt(guardado, 10);
        scrollGuardado = isNaN(posicion) ? null : posicion;
      }
    } catch (error) {
      scrollGuardado = null;
    }
  }

  function hayScrollPendiente() {
    return scrollGuardado !== null;
  }

  function aplicarScroll() {
    if (scrollGuardado === null) {
      return;
    }
    var posicion = scrollGuardado;
    try {
      window.scrollTo({ top: posicion, left: 0, behavior: "instant" });
    } catch (error) {
      window.scrollTo(0, posicion);
    }
  }

  function restaurarScroll() {
    if (scrollGuardado === null) {
      return;
    }
    aplicarScroll();
    window.setTimeout(aplicarScroll, 0);
    window.addEventListener("load", aplicarScroll, { once: true });
    window.setTimeout(function () {
      scrollGuardado = null;
      try {
        window.sessionStorage.removeItem(CLAVE_SCROLL);
      } catch (error) {
        // La clave se ignora si no se puede borrar.
      }
    }, 1500);
  }

  function recargar(mensajeTexto, opciones) {
    opciones = opciones || {};
    guardarAviso(mensajeTexto);
    try {
      window.sessionStorage.setItem(
        CLAVE_SCROLL,
        String(window.scrollY || 0)
      );
      if ("scrollRestoration" in window.history) {
        // Evita que la restauración nativa pise la posición guardada.
        window.history.scrollRestoration = "manual";
      }
    } catch (error) {
      // Sin almacenamiento: se recarga sin conservar la posición.
    }
    var segundos = Number(opciones.segundos || 3);
    completar(mensajeTexto + " Actualizando el listado en " + segundos + " s…");
    // Durante la cuenta atrás no se oculta: la recarga va a ocurrir igual.
    if (botonCerrar) {
      botonCerrar.classList.add("d-none");
    }
    intervaloCarga = window.setInterval(function () {
      segundos -= 1;
      if (segundos > 0 && texto) {
        texto.textContent =
          mensajeTexto + " Actualizando el listado en " + segundos + " s…";
      }
    }, 1000);
    temporizadorRecarga = window.setTimeout(function () {
      window.location.reload();
    }, Number(opciones.segundos || 3) * 1000);
  }

  function mostrarAvisoPendiente() {
    if (avisoTemporal) {
      return;
    }
    var mensajeGuardado = "";
    try {
      mensajeGuardado = window.sessionStorage.getItem(CLAVE_AVISO) || "";
      if (mensajeGuardado) {
        window.sessionStorage.removeItem(CLAVE_AVISO);
      }
    } catch (error) {
      return;
    }
    if (!mensajeGuardado) {
      return;
    }
    avisoTemporal = document.createElement("div");
    avisoTemporal.className =
      "alert alert-success shadow position-fixed bottom-0 end-0 m-3 py-2 px-3";
    avisoTemporal.setAttribute("role", "status");
    avisoTemporal.style.zIndex = "1070";
    avisoTemporal.style.maxWidth = "min(32rem, calc(100vw - 2rem))";
    avisoTemporal.textContent = mensajeGuardado;
    document.body.appendChild(avisoTemporal);
    window.setTimeout(function () {
      avisoTemporal.remove();
      avisoTemporal = null;
    }, 7000);
  }

  window.RCSSenalProgreso = {
    iniciar: iniciar,
    actualizar: actualizar,
    completar: completar,
    error: error,
    mensaje: mensaje,
    recargar: recargar,
    guardarAviso: guardarAviso,
    ocultar: ocultar,
    hayScrollPendiente: hayScrollPendiente,
  };

  leerScroll();

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      restaurarScroll();
      mostrarAvisoPendiente();
    });
  } else {
    restaurarScroll();
    mostrarAvisoPendiente();
  }
})();
