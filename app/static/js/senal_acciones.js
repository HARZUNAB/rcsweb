/* Acciones de análisis de señal desde el detalle de un evento. */
(function () {
  "use strict";

  var enCurso = false;
  var eventoActivo = "";
  var CLAVE_TAREA = "rcs:senal-tarea:";

  function claveTarea(evento) {
    return CLAVE_TAREA + window.location.pathname + ":" + evento;
  }

  function leerTarea(evento) {
    try {
      return window.sessionStorage.getItem(claveTarea(evento)) || "";
    } catch (error) {
      return "";
    }
  }

  function guardarTarea(evento, taskId) {
    try {
      window.sessionStorage.setItem(claveTarea(evento), String(taskId || ""));
    } catch (error) {
      // Sin almacenamiento la tarea sigue, pero no se puede retomar al recargar.
    }
  }

  function borrarTarea(evento) {
    try {
      window.sessionStorage.removeItem(claveTarea(evento));
    } catch (error) {
      // Sin almacenamiento no hay nada que borrar.
    }
  }

  function olvidarTareaActiva() {
    if (eventoActivo) {
      borrarTarea(eventoActivo);
    }
    eventoActivo = "";
  }

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function progreso() {
    return window.RCSSenalProgreso || null;
  }

  function botones() {
    return Array.from(document.querySelectorAll("[data-analizar-senal]"));
  }

  function restaurarBotones() {
    botones().forEach(function (boton) {
      boton.disabled = false;
      if (boton.dataset.textoOriginal) {
        boton.textContent = boton.dataset.textoOriginal;
        delete boton.dataset.textoOriginal;
      }
    });
    enCurso = false;
  }

  function marcarAnalizando(boton) {
    botones().forEach(function (item) {
      item.disabled = true;
    });
    if (boton) {
      if (!boton.dataset.textoOriginal) {
        boton.dataset.textoOriginal = boton.textContent;
      }
      boton.textContent = "Analizando…";
    }
    enCurso = true;
  }

  function mostrarError(mensaje) {
    olvidarTareaActiva();
    var componente = progreso();
    if (componente) {
      componente.error(mensaje || "No se pudo analizar la señal.");
    }
    restaurarBotones();
  }

  function resumen(resultado) {
    var partes = ["Análisis de señal completado"];
    var eventos = Number(resultado.eventos || 0);
    var conSenal = Number(resultado.con_senal || 0);
    var soloP = Number(resultado.solo_p || 0);
    var debiles = Number(resultado.debiles || 0);
    var sinDatos = Number(resultado.sin_datos || 0);
    var errores = Number(resultado.errores || 0);
    if (eventos) {
      partes.push(eventos + " evento" + (eventos === 1 ? "" : "s"));
    }
    if (conSenal) {
      partes.push(conSenal + " con señal P+S");
    }
    if (soloP) {
      partes.push(soloP + " solo P");
    }
    if (debiles) {
      partes.push(debiles + " débil" + (debiles === 1 ? "" : "es"));
    }
    if (sinDatos) {
      partes.push(sinDatos + " sin datos");
    }
    if (errores) {
      partes.push(errores + " con error");
    }
    return partes.join(" · ") + ".";
  }

  function finalizar(datos) {
    var resultado = (datos && datos.resultado) || {};
    var mensaje = resumen(resultado);
    var componente = progreso();
    olvidarTareaActiva();
    if (Number(resultado.eventos || 0) > 0) {
      if (componente) {
        componente.recargar(mensaje, { segundos: 3 });
      } else {
        window.location.reload();
      }
      return;
    }
    if (componente) {
      componente.completar(mensaje);
    }
    restaurarBotones();
  }

  function consultar(url, taskId, intentos) {
    fetch(url.replace("__TASK__", encodeURIComponent(taskId)), {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    })
      .then(function (respuesta) {
        return respuesta.json();
      })
      .then(function (datos) {
        var componente = progreso();
        if (datos.estado === "ok") {
          finalizar(datos);
          return;
        }
        if (datos.estado === "error" || datos.estado === "FAILURE") {
          mostrarError(datos.mensaje);
          return;
        }
        if (datos.estado === "PROGRESS") {
          var paso = Number(datos.paso || 0);
          var pasoTotal = Number(datos.paso_total || 0);
          var porcentaje;
          if (pasoTotal > 0) {
            porcentaje = (paso / pasoTotal) * 100;
          } else {
            var procesados = Number(datos.procesados || 0);
            var total = Number(datos.total || 0);
            porcentaje = total > 0 ? (procesados / total) * 100 : 0;
          }
          if (componente) {
            componente.actualizar(
              porcentaje,
              datos.fase || "Analizando señal…"
            );
          }
        }
        var siguiente = intentos + 1;
        var espera =
          siguiente < 120 ? 1500 : siguiente < 300 ? 3000 : 5000;
        window.setTimeout(function () {
          consultar(url, taskId, siguiente);
        }, espera);
      })
      .catch(function () {
        var componente = progreso();
        if (componente) {
          componente.actualizar(
            0,
            "Sin conexión con el servidor; reintentando el estado…"
          );
        }
        window.setTimeout(function () {
          consultar(url, taskId, intentos + 1);
        }, 3000);
      });
  }

  function analizar(boton) {
    if (enCurso) {
      return;
    }
    var contenedor = boton.closest("[data-senal-url]");
    var url = contenedor
      ? contenedor.getAttribute("data-senal-url") || ""
      : "";
    var urlEstado = contenedor
      ? contenedor.getAttribute("data-senal-estado-url") || ""
      : "";
    var fuente = boton.dataset.senalFuente || "";
    var evento = boton.dataset.senalEvento || "";
    if (!url || !urlEstado || !fuente || !evento) {
      mostrarError("No se pudo iniciar el análisis de señal.");
      return;
    }
    marcarAnalizando(boton);
    var componente = progreso();
    if (componente) {
      componente.iniciar("Encolando el análisis de señal…");
    }
    var datos = new FormData();
    datos.append("csrf_token", csrfToken());
    datos.append("fuente", fuente);
    datos.append("eventos", evento);
    if (boton.dataset.forzar === "1") {
      datos.append("forzar", "1");
    }
    fetch(url, {
      method: "POST",
      body: datos,
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    })
      .then(function (respuesta) {
        return respuesta.json().then(function (contenido) {
          return { ok: respuesta.ok, datos: contenido };
        });
      })
      .then(function (resultado) {
        var contenido = resultado.datos || {};
        if (!resultado.ok || contenido.estado === "error") {
          mostrarError(
            contenido.mensaje || "No se pudo encolar el análisis de señal."
          );
          return;
        }
        if (!contenido.task_id) {
          mostrarError("El análisis no devolvió una tarea.");
          return;
        }
        eventoActivo = evento;
        guardarTarea(evento, contenido.task_id);
        consultar(urlEstado, contenido.task_id, 0);
      })
      .catch(function () {
        mostrarError("No se pudo encolar el análisis de señal.");
      });
  }

  function restaurarTareaActiva() {
    if (enCurso) {
      return;
    }
    var botonesAnalisis = document.querySelectorAll(
      "[data-analizar-senal]"
    );
    for (var i = 0; i < botonesAnalisis.length; i += 1) {
      var boton = botonesAnalisis[i];
      var evento = boton.dataset.senalEvento || "";
      if (!evento) {
        continue;
      }
      var taskId = leerTarea(evento);
      if (!taskId) {
        continue;
      }
      var contenedor = boton.closest("[data-senal-url]");
      var urlEstado = contenedor
        ? contenedor.getAttribute("data-senal-estado-url") || ""
        : "";
      if (!urlEstado) {
        continue;
      }
      eventoActivo = evento;
      marcarAnalizando(boton);
      var componente = progreso();
      if (componente) {
        componente.iniciar(
          "Recuperando análisis de señal en curso…"
        );
      }
      consultar(urlEstado, taskId, 0);
      return;
    }
  }

  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest("[data-analizar-senal]");
    if (!boton) {
      return;
    }
    evento.preventDefault();
    analizar(boton);
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", restaurarTareaActiva);
  } else {
    restaurarTareaActiva();
  }
})();
