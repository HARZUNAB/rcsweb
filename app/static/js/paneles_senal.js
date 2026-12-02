/* Análisis de señal desde el listado de Paneles. */
(function () {
  "use strict";

  var raiz = document.getElementById("panel-listado");
  if (!raiz || raiz.dataset.puedeAnalizarSenal !== "1") {
    return;
  }

  var url = raiz.dataset.senalUrl || "";
  var urlEstado = raiz.dataset.senalEstadoUrl || "";
  var estadoEl = document.getElementById("panel-senal-estado");
  var botonTodo = document.getElementById("panel-analizar-senal");
  var enCurso = false;

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function estado(texto, clase) {
    if (!estadoEl) {
      return;
    }
    estadoEl.className = "small " + (clase || "text-secondary");
    estadoEl.textContent = texto;
  }

  function botonesSenal() {
    return Array.from(document.querySelectorAll("[data-senal-evento]"));
  }

  function bloquear(deshabilitado) {
    botonesSenal().forEach(function (boton) {
      boton.disabled = deshabilitado;
    });
    if (botonTodo && deshabilitado) {
      botonTodo.disabled = true;
    }
  }

  function itemsCasilla(casilla) {
    if (casilla.dataset.senalItems) {
      try {
        var items = JSON.parse(casilla.dataset.senalItems);
        if (Array.isArray(items)) {
          return items.filter(function (item) {
            return item && item.evento && item.fuente;
          });
        }
      } catch (error) {
        // Se usa el respaldo de evento/fuente individual.
      }
    }
    if (
      casilla.dataset.senalPendiente === "1" &&
      casilla.dataset.evento &&
      casilla.dataset.fuente
    ) {
      return [
        {
          evento: casilla.dataset.evento,
          fuente: casilla.dataset.fuente,
        },
      ];
    }
    return [];
  }

  function seleccionadosPendientes() {
    return Array.from(
      document.querySelectorAll(".seleccion-evento-panel:checked")
    ).flatMap(itemsCasilla);
  }

  function actualizarBoton() {
    if (!botonTodo) {
      return;
    }
    var pendientes = seleccionadosPendientes().length;
    botonTodo.disabled = enCurso || pendientes === 0;
    botonTodo.textContent = pendientes
      ? "Analizar señal (" + pendientes + ")"
      : "Analizar señal";
  }

  function agruparPorFuente(items) {
    var grupos = {};
    items.forEach(function (item) {
      if (!item.evento || !item.fuente) {
        return;
      }
      if (!grupos[item.fuente]) {
        grupos[item.fuente] = [];
      }
      grupos[item.fuente].push(item.evento);
    });
    return grupos;
  }

  function enviar(fuente, eventos, forzar) {
    var datos = new FormData();
    datos.append("csrf_token", csrfToken());
    datos.append("fuente", fuente);
    eventos.forEach(function (evento) {
      datos.append("eventos", evento);
    });
    if (forzar) {
      datos.append("forzar", "1");
    }
    return fetch(url, {
      method: "POST",
      body: datos,
      headers: { Accept: "application/json" },
    })
      .then(function (respuesta) {
        return respuesta.json().then(function (contenido) {
          return { ok: respuesta.ok, datos: contenido };
        });
      })
      .then(function (resultado) {
        var contenido = resultado.datos || {};
        if (!resultado.ok || contenido.estado === "error") {
          throw new Error(
            contenido.mensaje || "No se pudo encolar el análisis de señal."
          );
        }
        if (!contenido.task_id) {
          throw new Error("El análisis no devolvió una tarea.");
        }
        return contenido.task_id;
      });
  }

  function esperar(tarea) {
    var destino = urlEstado.replace("__TASK__", encodeURIComponent(tarea));
    return new Promise(function (resolver, rechazar) {
      var intentos = 0;
      function consultar() {
        fetch(destino, { headers: { Accept: "application/json" } })
          .then(function (respuesta) {
            return respuesta.json();
          })
          .then(function (datos) {
            if (datos.estado === "ok") {
              resolver(datos);
              return;
            }
            if (datos.estado === "error" || datos.estado === "FAILURE") {
              rechazar(
                new Error(
                  datos.mensaje ||
                    "El análisis de señal falló en el worker."
                )
              );
              return;
            }
            if (datos.estado === "PROGRESS" && datos.total) {
              estado(
                "Analizando señal: " +
                  (datos.procesados || 0) +
                  " de " +
                  datos.total,
                "text-secondary"
              );
            }
            intentos += 1;
            if (intentos > 600) {
              rechazar(new Error("El análisis de señal tardó demasiado."));
              return;
            }
            window.setTimeout(consultar, 1500);
          })
          .catch(rechazar);
      }
      consultar();
    });
  }

  function analizar(items, forzar) {
    if (enCurso) {
      return;
    }
    var grupos = agruparPorFuente(items);
    var fuentes = Object.keys(grupos);
    if (!fuentes.length) {
      estado("Seleccione eventos con señal pendiente.", "text-warning");
      return;
    }
    enCurso = true;
    bloquear(true);
    estado("Encolando el análisis de señal…", "text-secondary");
    var tareas = [];
    Promise.all(
      fuentes.map(function (fuente) {
        return enviar(fuente, grupos[fuente], forzar).then(function (tarea) {
          tareas.push(tarea);
        });
      })
    )
      .then(function () {
        if (!tareas.length) {
          throw new Error("No se encoló ningún análisis.");
        }
        estado("Analizando señal…", "text-secondary");
        return Promise.all(tareas.map(esperar));
      })
      .then(function () {
        estado("Análisis completado. Actualizando el listado…", "text-success");
        window.setTimeout(function () {
          window.location.reload();
        }, 800);
      })
      .catch(function (error) {
        estado(error.message || "No se pudo analizar la señal.", "text-danger");
        enCurso = false;
        bloquear(false);
        actualizarBoton();
      });
  }

  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest("[data-senal-evento]");
    if (!boton) {
      return;
    }
    evento.preventDefault();
    analizar(
      [
        {
          evento: boton.dataset.senalEvento,
          fuente: boton.dataset.senalFuente,
        },
      ],
      boton.dataset.senalForzar === "1"
    );
  });

  if (botonTodo) {
    botonTodo.addEventListener("click", function () {
      analizar(seleccionadosPendientes(), false);
    });
  }

  document.addEventListener("change", function (evento) {
    if (
      evento.target &&
      evento.target.classList &&
      evento.target.classList.contains("seleccion-evento-panel")
    ) {
      actualizarBoton();
    }
  });

  window.PanelesSenal = { actualizarBoton: actualizarBoton };
  actualizarBoton();
})();
