/* Comparación con agencias: formulario, progreso y estado. */
(function () {
  "use strict";

  function mostrarError(mensaje) {
    const caja = document.getElementById("agencias-error");
    if (!caja) {
      return;
    }
    caja.textContent = mensaje || "No se pudo completar la comparación.";
    caja.classList.remove("d-none");
  }

  function ocultarError() {
    const caja = document.getElementById("agencias-error");
    if (caja) {
      caja.classList.add("d-none");
      caja.textContent = "";
    }
  }

  function progreso(fracion, fase) {
    const caja = document.getElementById("agencias-progreso");
    const barra = document.getElementById("agencias-barra");
    const texto = document.getElementById("agencias-fase");
    const porcentaje = document.getElementById("agencias-porcentaje");
    const contenedor = document.getElementById("agencias-barra-contenedor");
    if (!caja || !barra || !texto || !porcentaje) {
      return;
    }
    caja.classList.remove("d-none");
    const valor = Math.max(0, Math.min(1, Number(fracion) || 0));
    const pct = Math.round(valor * 100);
    barra.style.width = pct + "%";
    porcentaje.textContent = pct + " %";
    texto.textContent = fase || "Procesando…";
    if (contenedor) {
      contenedor.setAttribute("aria-valuenow", String(pct));
    }
  }

  function consultarEstado(urlBase, taskId, intentos) {
    const url = urlBase.replace("__TASK__", encodeURIComponent(taskId));
    fetch(url, { headers: { Accept: "application/json" } })
      .then(function (respuesta) {
        return respuesta.json().then(function (datos) {
          return { ok: respuesta.ok, datos: datos };
        });
      })
      .then(function (resultado) {
        const datos = resultado.datos || {};
        const estado = datos.estado;
        if (estado === "PROGRESS" || estado === "PENDING" || estado === "RETRY") {
          progreso(datos.fraccion || 0, datos.fase || "Procesando…");
          if (intentos > 0) {
            window.setTimeout(function () {
              consultarEstado(urlBase, taskId, intentos - 1);
            }, 2000);
          } else {
            mostrarError(
              "La comparación sigue pendiente. Revise el worker y actualice la página."
            );
          }
          return;
        }
        if (estado === "ok" || estado === "SUCCESS") {
          progreso(1, "Comparación terminada. Actualizando…");
          window.setTimeout(function () {
            window.location.reload();
          }, 600);
          return;
        }
        if (estado === "error" || estado === "FAILURE") {
          mostrarError(datos.mensaje || "La comparación falló en el worker.");
          return;
        }
        if (intentos > 0) {
          window.setTimeout(function () {
            consultarEstado(urlBase, taskId, intentos - 1);
          }, 2000);
        } else {
          mostrarError("No se pudo confirmar el estado de la comparación.");
        }
      })
      .catch(function () {
        if (intentos > 0) {
          window.setTimeout(function () {
            consultarEstado(urlBase, taskId, intentos - 1);
          }, 3000);
        } else {
          mostrarError("No se pudo consultar el estado de la comparación.");
        }
      });
  }

  const form = document.getElementById("form-agencias");
  if (form) {
    form.addEventListener("submit", function (evento) {
      evento.preventDefault();
      ocultarError();
      const boton = document.getElementById("btn-comparar");
      if (boton) {
        boton.disabled = true;
      }
      progreso(0.02, "Enviando la comparación…");
      fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        headers: { Accept: "application/json" },
      })
        .then(function (respuesta) {
          return respuesta.json().then(function (datos) {
            return { ok: respuesta.ok, datos: datos };
          });
        })
        .then(function (resultado) {
          const datos = resultado.datos || {};
          if (!resultado.ok || datos.estado === "error") {
            mostrarError(datos.mensaje);
            if (boton) {
              boton.disabled = false;
            }
            return;
          }
          const urlBase = form.dataset.estadoUrl;
          if (!urlBase || !datos.task_id) {
            mostrarError("El servidor no devolvió el identificador de la tarea.");
            if (boton) {
              boton.disabled = false;
            }
            return;
          }
          consultarEstado(urlBase, datos.task_id, 300);
        })
        .catch(function () {
          mostrarError("No se pudo iniciar la comparación.");
          if (boton) {
            boton.disabled = false;
          }
        });
    });
  }

  const enCurso = document.getElementById("agencias-en-curso");
  if (enCurso) {
    window.setTimeout(function () {
      window.location.reload();
    }, 8000);
  }

  function iniciarMapasAgencias() {
    const modalEl = document.getElementById("modal-mapa-agencias");
    if (!modalEl || !window.bootstrap) {
      return;
    }
    const modal = new window.bootstrap.Modal(modalEl);
    const titulo = document.getElementById("modal-mapa-agencias-titulo");
    const cargando = document.getElementById("mapa-agencias-cargando");
    const error = document.getElementById("mapa-agencias-error");
    const imagen = document.getElementById("mapa-agencias-imagen");
    const descarga = document.getElementById("mapa-agencias-descargar");
    const btnRegional = document.getElementById("mapa-agencias-regional");
    const btnDetalle = document.getElementById("mapa-agencias-detalle");
    const alcanceTexto = document.getElementById("mapa-agencias-alcance-texto");
    if (!cargando || !error || !imagen || !descarga) {
      return;
    }

    let urlBase = "";
    let nombreBase = "mapa_agencias.png";
    let alcanceActual = "regional";

    function urlConAlcance(alcance) {
      if (!urlBase) {
        return "";
      }
      const url = new URL(urlBase, window.location.origin);
      url.searchParams.set("alcance", alcance);
      return url.pathname + url.search;
    }

    function actualizarBotones(alcance) {
      alcanceActual = alcance;
      if (btnRegional) {
        btnRegional.classList.toggle("active", alcance === "regional");
        btnRegional.setAttribute(
          "aria-pressed",
          alcance === "regional" ? "true" : "false"
        );
      }
      if (btnDetalle) {
        btnDetalle.classList.toggle("active", alcance === "detalle");
        btnDetalle.setAttribute(
          "aria-pressed",
          alcance === "detalle" ? "true" : "false"
        );
      }
      if (alcanceTexto) {
        alcanceTexto.textContent =
          alcance === "detalle"
            ? "Vista de detalle, ajustada a las soluciones"
            : "Vista regional con contexto";
      }
    }

    function nombreDescarga(alcance) {
      const sufijo = alcance === "detalle" ? "_detalle" : "";
      return nombreBase.replace(/\.png$/i, sufijo + ".png");
    }

    function limpiar() {
      imagen.onload = null;
      imagen.onerror = null;
      imagen.classList.add("d-none");
      imagen.removeAttribute("src");
      error.classList.add("d-none");
      error.textContent = "";
      cargando.classList.remove("d-none");
      descarga.classList.add("disabled");
      descarga.setAttribute("aria-disabled", "true");
      descarga.href = "#";
      urlBase = "";
      actualizarBotones("regional");
    }

    function cargarMapa(alcance) {
      const url = urlConAlcance(alcance);
      if (!url) {
        return;
      }
      actualizarBotones(alcance);
      cargando.classList.remove("d-none");
      error.classList.add("d-none");
      error.textContent = "";
      imagen.classList.add("d-none");
      imagen.removeAttribute("src");
      descarga.classList.add("disabled");
      descarga.setAttribute("aria-disabled", "true");
      descarga.href = "#";
      descarga.download = nombreDescarga(alcance);
      imagen.onload = function () {
        cargando.classList.add("d-none");
        imagen.classList.remove("d-none");
        descarga.href = url;
        descarga.download = nombreDescarga(alcance);
        descarga.classList.remove("disabled");
        descarga.setAttribute("aria-disabled", "false");
      };
      imagen.onerror = function () {
        cargando.classList.add("d-none");
        error.textContent =
          "No se pudo generar el mapa. Revise el log del servicio web.";
        error.classList.remove("d-none");
      };
      imagen.src = url;
    }

    modalEl.addEventListener("hidden.bs.modal", limpiar);
    if (btnRegional) {
      btnRegional.addEventListener("click", function () {
        cargarMapa("regional");
      });
    }
    if (btnDetalle) {
      btnDetalle.addEventListener("click", function () {
        cargarMapa("detalle");
      });
    }

    document.querySelectorAll("a.btn-mapa-agencias").forEach(function (enlace) {
      enlace.addEventListener("click", function (evento) {
        evento.preventDefault();
        const url = enlace.getAttribute("href");
        if (!url) {
          return;
        }
        urlBase = url;
        nombreBase = enlace.dataset.mapaNombre || "mapa_agencias.png";
        if (titulo) {
          titulo.textContent = enlace.dataset.mapaTitulo || "Mapa del evento";
        }
        cargarMapa("regional");
        modal.show();
      });
    });

    actualizarBotones(alcanceActual);
  }

  function iniciarResaltadoAgencias() {
    document.querySelectorAll("tr.collapse").forEach(function (detalle) {
      const fila = detalle.previousElementSibling;
      if (!fila || !fila.classList.contains("fila-evento-agencias")) {
        return;
      }
      function actualizar(abierto) {
        fila.classList.toggle("table-active", abierto);
      }
      detalle.addEventListener("show.bs.collapse", function () {
        actualizar(true);
      });
      detalle.addEventListener("hide.bs.collapse", function () {
        actualizar(false);
      });
      actualizar(detalle.classList.contains("show"));
    });
  }

  iniciarMapasAgencias();
  iniciarResaltadoAgencias();
})();
