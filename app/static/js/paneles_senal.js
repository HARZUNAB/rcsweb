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
  var progresoTareas = {};

  function progresoUI() {
    return window.RCSSenalProgreso || null;
  }

  function iniciarProgreso(mensaje) {
    var componente = progresoUI();
    if (componente) {
      componente.iniciar(mensaje);
    }
  }

  function actualizarProgreso(porcentaje, mensaje) {
    var componente = progresoUI();
    if (componente) {
      componente.actualizar(porcentaje, mensaje);
    }
  }

  function errorProgreso(mensaje) {
    var componente = progresoUI();
    if (componente) {
      componente.error(mensaje);
    }
  }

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
      if (!deshabilitado && boton.dataset.textoOriginal) {
        boton.textContent = boton.dataset.textoOriginal;
        delete boton.dataset.textoOriginal;
      }
    });
    if (botonTodo) {
      if (deshabilitado) {
        botonTodo.disabled = true;
        if (!botonTodo.dataset.textoOriginal) {
          botonTodo.dataset.textoOriginal = botonTodo.textContent;
        }
        botonTodo.textContent = "Analizando…";
      } else if (botonTodo.dataset.textoOriginal) {
        botonTodo.textContent = botonTodo.dataset.textoOriginal;
        delete botonTodo.dataset.textoOriginal;
      }
    }
  }

  function marcarBoton(boton, activo) {
    if (!boton) {
      return;
    }
    if (activo) {
      if (!boton.dataset.textoOriginal) {
        boton.dataset.textoOriginal = boton.textContent;
      }
      boton.textContent = "Analizando…";
    } else if (boton.dataset.textoOriginal) {
      boton.textContent = boton.dataset.textoOriginal;
      delete boton.dataset.textoOriginal;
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
    if (enCurso) {
      botonTodo.disabled = true;
      return;
    }
    var pendientes = seleccionadosPendientes().length;
    botonTodo.disabled = pendientes === 0;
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

  function progresoAgrupado(tarea, datos) {
    progresoTareas[tarea] = {
      procesados: Number(datos.procesados || 0),
      total: Number(datos.total || 0),
      paso: Number(datos.paso || 0),
      paso_total: Number(datos.paso_total || 0),
      fase: datos.fase || "",
    };
    var procesados = 0;
    var total = 0;
    var paso = 0;
    var totalPasos = 0;
    var fase = "";
    Object.keys(progresoTareas).forEach(function (clave) {
      var item = progresoTareas[clave];
      procesados += item.procesados;
      total += item.total;
      paso += item.paso;
      totalPasos += item.paso_total;
      if (item.fase) {
        fase = item.fase;
      }
    });
    if (totalPasos > 0) {
      actualizarProgreso(
        Math.round((paso / totalPasos) * 100),
        fase || "Analizando señal…"
      );
      return;
    }
    if (total <= 0) {
      actualizarProgreso(0, fase || "Analizando señal…");
      return;
    }
    var porcentaje = Math.round((procesados / total) * 100);
    var detalle = datos.evento ? " · " + datos.evento : "";
    actualizarProgreso(
      porcentaje,
      fase || "Procesando " + procesados + " de " + total + detalle
    );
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
            if (datos.estado === "PROGRESS") {
              if (datos.fase) {
                estado(datos.fase, "text-secondary");
              } else if (datos.total) {
                estado(
                  "Analizando señal: " +
                    (datos.procesados || 0) +
                    " de " +
                    datos.total,
                  "text-secondary"
                );
              }
              progresoAgrupado(tarea, datos);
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

  function resumenResultados(resultados) {
    var eventos = 0;
    var conSenal = 0;
    var soloP = 0;
    var debiles = 0;
    var errores = 0;
    resultados.forEach(function (datos) {
      var resultado = (datos && datos.resultado) || {};
      eventos += Number(resultado.eventos || 0);
      conSenal += Number(resultado.con_senal || 0);
      soloP += Number(resultado.solo_p || 0);
      debiles += Number(resultado.debiles || 0);
      errores += Number(resultado.errores || 0);
    });
    var partes = [
      eventos + " evento" + (eventos === 1 ? "" : "s") + " procesado" +
        (eventos === 1 ? "" : "s"),
      conSenal + " con señal",
    ];
    if (soloP) {
      partes.push(soloP + " solo P");
    }
    if (debiles) {
      partes.push(debiles + " débiles");
    }
    if (errores) {
      partes.push(errores + " con error");
    }
    return partes.join(" · ");
  }

  function analizar(items, forzar, origen) {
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
    marcarBoton(origen, true);
    estado("Encolando el análisis de señal…", "text-secondary");
    iniciarProgreso("Encolando el análisis de señal…");
    progresoTareas = {};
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
        actualizarProgreso(0, "Analizando señal…");
        return Promise.all(tareas.map(esperar));
      })
      .then(function (resultados) {
        var resumen = resumenResultados(resultados || []);
        var seleccion = window.PanelesSeleccion
          ? window.PanelesSeleccion.contar()
          : 0;
        var mensaje = "Análisis de señal completado: " + resumen + ".";
        if (seleccion > 0) {
          mensaje +=
            " Se conservaron " +
            seleccion +
            " evento" +
            (seleccion === 1 ? "" : "s") +
            " seleccionado" +
            (seleccion === 1 ? "" : "s") +
            ".";
        }
        estado(
          "Análisis completado. Actualizando el listado…",
          "text-success"
        );
        var componente = progresoUI();
        if (componente) {
          componente.recargar(mensaje, { segundos: 3 });
        } else {
          window.setTimeout(function () {
            window.location.reload();
          }, 800);
        }
      })
      .catch(function (error) {
        var mensaje = error.message || "No se pudo analizar la señal.";
        estado(mensaje, "text-danger");
        errorProgreso(mensaje);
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
    marcarBoton(boton, true);
    analizar(
      [
        {
          evento: boton.dataset.senalEvento,
          fuente: boton.dataset.senalFuente,
        },
      ],
      boton.dataset.senalForzar === "1",
      boton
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
