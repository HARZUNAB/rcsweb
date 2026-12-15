// Selección de eventos para solicitudes de revisión.
// La selección se guarda por trabajo + fuente + analista para conservarla
// cuando se entra al detalle de un evento y se vuelve al listado.
(function () {
  "use strict";

  const panel = document.getElementById("revision-seleccion");
  if (!panel) {
    return;
  }

  const url = panel.dataset.url || "";
  const urlBandeja = panel.dataset.urlBandeja || "";
  const urlBandejaFragmento = panel.dataset.urlBandejaFragmento || "";
  const fuente = panel.dataset.fuente || "";
  const analista = panel.dataset.analista || "";
  const analistaNombre = panel.dataset.analistaNombre || "";
  const maximo = Number(panel.dataset.max || 50);
  const clave = "rcs-revision-seleccion:" + (panel.dataset.clave || "");
  const claveDetalles = clave + ":detalles";

  const casillas = function () {
    return Array.from(document.querySelectorAll(".seleccion-revision"));
  };
  const seleccionarTodos = document.getElementById(
    "seleccionar-todos-revision"
  );
  const contador = document.getElementById("revision-seleccionados");
  const boton = document.getElementById("btn-solicitar-revision");
  const aviso = document.getElementById("revision-aviso");

  const modalEl = document.getElementById("modalRevision");
  const modal = modalEl && window.bootstrap
    ? new window.bootstrap.Modal(modalEl)
    : null;
  const modalAnalista = document.getElementById("revision-analista");
  const modalCantidad = document.getElementById("revision-cantidad");
  const modalNota = document.getElementById("revision-nota");
  const modalAvisoCerrada = document.getElementById("revision-cerrada-aviso");
  const modalProgreso = document.getElementById("revision-progreso");
  const modalBarra = document.getElementById("revision-barra");
  const modalPaso = document.getElementById("revision-paso");
  const modalResultado = document.getElementById("revision-resultado");
  const modalError = document.getElementById("revision-error");
  const btnGenerar = document.getElementById("btn-generar-revision");

  let seleccion = new Set();
  let detalles = {};
  let sondeo = null;
  let recargarAlCerrar = false;

  try {
    const guardadas = JSON.parse(window.localStorage.getItem(clave) || "[]");
    if (Array.isArray(guardadas)) {
      seleccion = new Set(guardadas.map(String));
    }
  } catch (error) {
    seleccion = new Set();
  }
  try {
    const guardadosDetalles = JSON.parse(
      window.localStorage.getItem(claveDetalles) || "{}"
    );
    if (
      guardadosDetalles &&
      typeof guardadosDetalles === "object" &&
      !Array.isArray(guardadosDetalles)
    ) {
      detalles = guardadosDetalles;
    }
  } catch (error) {
    detalles = {};
  }

  function guardar() {
    try {
      window.localStorage.setItem(
        clave,
        JSON.stringify(Array.from(seleccion))
      );
      window.localStorage.setItem(
        claveDetalles,
        JSON.stringify(detalles)
      );
    } catch (error) {
      // Sin almacenamiento: la selección sigue en memoria.
    }
  }

  function datosCaja(caja) {
    return {
      analista: String(caja.dataset.analista || ""),
      cerrada: String(caja.dataset.cerrada || "0"),
    };
  }

  function actualizar() {
    const total = seleccion.size;
    if (contador) {
      contador.textContent =
        total + " seleccionado" + (total === 1 ? "" : "s");
    }
    if (boton) {
      boton.disabled = total === 0 || !analista;
    }
    if (seleccionarTodos) {
      const disponibles = casillas().filter(function (caja) {
        return !caja.disabled;
      });
      const marcadas = disponibles.filter(function (caja) {
        return caja.checked;
      }).length;
      seleccionarTodos.checked =
        disponibles.length > 0 && marcadas === disponibles.length;
      seleccionarTodos.indeterminate =
        marcadas > 0 && marcadas < disponibles.length;
    }
  }

  function mostrarAviso(texto) {
    if (aviso) {
      aviso.textContent = texto || "";
    }
  }

  function sincronizar() {
    // Conserva los IDs guardados aunque estén en otra página o el filtro
    // actual los oculte: la selección debe seguir viva al paginar.
    casillas().forEach(function (caja) {
      const valor = String(caja.value);
      if (caja.disabled) {
        seleccion.delete(valor);
        delete detalles[valor];
        caja.checked = false;
        return;
      }
      if (seleccion.has(valor)) {
        detalles[valor] = datosCaja(caja);
      }
      caja.checked = seleccion.has(valor);
    });
    guardar();
    actualizar();
    const visibles = new Set(
      casillas().map(function (caja) {
        return String(caja.value);
      })
    );
    const ocultos = Array.from(seleccion).filter(function (valor) {
      return !visibles.has(String(valor));
    }).length;
    if (ocultos > 0 && aviso && !aviso.textContent) {
      aviso.textContent =
        ocultos +
        " evento" +
        (ocultos === 1 ? "" : "s") +
        " seleccionado" +
        (ocultos === 1 ? "" : "s") +
        " está en otra página o fuera del filtro actual.";
    }
  }

  if (!analista) {
    casillas().forEach(function (caja) {
      caja.disabled = true;
    });
    if (seleccionarTodos) {
      seleccionarTodos.disabled = true;
    }
    actualizar();
    mostrarAviso("Filtre por un usuario analista para seleccionar eventos.");
  } else {
    sincronizar();
  }

  casillas().forEach(function (caja) {
    caja.addEventListener("change", function () {
      const valor = String(caja.value);
      if (caja.checked) {
        const otro = Array.from(seleccion).find(function (id) {
          const info = detalles[id] || {};
          return (
            String(id) !== valor &&
            info.analista &&
            caja.dataset.analista &&
            info.analista !== caja.dataset.analista
          );
        });
        if (otro) {
          caja.checked = false;
          mostrarAviso("Seleccione solo eventos del mismo analista.");
          return;
        }
        if (!seleccion.has(valor) && seleccion.size >= maximo) {
          caja.checked = false;
          mostrarAviso(
            "Máximo " + maximo + " eventos por solicitud. Quite uno antes de agregar otro."
          );
          return;
        }
        seleccion.add(valor);
        detalles[valor] = datosCaja(caja);
      } else {
        seleccion.delete(valor);
        delete detalles[valor];
      }
      mostrarAviso("");
      guardar();
      actualizar();
    });
  });

  if (seleccionarTodos) {
    seleccionarTodos.addEventListener("change", function () {
      const disponibles = casillas().filter(function (caja) {
        return !caja.disabled;
      });
      if (seleccionarTodos.checked) {
        disponibles.forEach(function (caja) {
          const valor = String(caja.value);
          if (seleccion.has(valor)) {
            caja.checked = true;
            return;
          }
          if (seleccion.size >= maximo) {
            caja.checked = false;
            return;
          }
          caja.checked = true;
          seleccion.add(valor);
          detalles[valor] = datosCaja(caja);
        });
        if (disponibles.filter(function (caja) {
          return !caja.checked;
        }).length > 0) {
          mostrarAviso(
            "Máximo " + maximo + " eventos por solicitud. Quite uno antes de agregar otro."
          );
        }
      } else {
        disponibles.forEach(function (caja) {
          const valor = String(caja.value);
          caja.checked = false;
          seleccion.delete(valor);
          delete detalles[valor];
        });
      }
      guardar();
      actualizar();
    });
  }

  function mostrarProgreso(datos) {
    if (!modalProgreso) {
      return;
    }
    modalProgreso.classList.remove("d-none");
    const progreso = Math.max(0, Math.min(100, Number(datos.progreso || 0)));
    if (modalBarra) {
      modalBarra.style.width = progreso + "%";
      modalBarra.textContent = progreso + "%";
    }
    if (modalPaso) {
      modalPaso.textContent = datos.paso || "Generando informe…";
    }
  }

  function detenerSondeo() {
    if (sondeo !== null) {
      window.clearTimeout(sondeo);
      sondeo = null;
    }
  }

  function consultarEstado(reportId) {
    fetch(url.replace(/\/$/, "") + "/" + reportId + "/estado", {
      headers: { Accept: "application/json" },
    })
      .then(function (respuesta) {
        return respuesta.json().then(function (datos) {
          return { ok: respuesta.ok, datos: datos };
        });
      })
      .then(function (resultado) {
        const datos = resultado.datos || {};
        if (!resultado.ok) {
          throw new Error(datos.error || "No se pudo consultar el estado.");
        }
        mostrarProgreso(datos);
        if (datos.estado === "listo") {
          detenerSondeo();
          if (btnGenerar) {
            btnGenerar.disabled = true;
          }
          recargarAlCerrar = true;
          if (modalResultado) {
            modalResultado.classList.remove("d-none");
            modalResultado.innerHTML =
              (datos.aviso ? "<div class=\"mb-1\">" + datos.aviso + "</div>" : "") +
              '<a class="btn btn-sm btn-primary" href="' +
              datos.url_solicitud +
              '">Ver solicitud</a>';
          }
          // La solicitud ya existe: limpiar la selección de este analista.
          seleccion.clear();
          detalles = {};
          guardar();
          casillas().forEach(function (caja) {
            caja.checked = false;
          });
          actualizar();
          return;
        }
        if (datos.estado === "error") {
          detenerSondeo();
          if (btnGenerar) {
            btnGenerar.disabled = false;
          }
          if (modalProgreso) {
            modalProgreso.classList.add("d-none");
          }
          if (modalError) {
            modalError.classList.remove("d-none");
            modalError.textContent =
              datos.error || "No se pudo generar la solicitud.";
          }
          return;
        }
        sondeo = window.setTimeout(function () {
          consultarEstado(reportId);
        }, 1500);
      })
      .catch(function (error) {
        detenerSondeo();
        if (btnGenerar) {
          btnGenerar.disabled = false;
        }
        if (modalError) {
          modalError.classList.remove("d-none");
          modalError.textContent = error.message;
        }
      });
  }

  if (boton) {
    boton.addEventListener("click", function () {
      const total = seleccion.size;
      if (!total || !analista || !modal) {
        return;
      }
      if (modalAnalista) {
        modalAnalista.textContent = analistaNombre || "—";
      }
      if (modalCantidad) {
        modalCantidad.textContent = String(total);
      }
      if (modalAvisoCerrada) {
        const cerrada = Array.from(seleccion).some(function (id) {
          return (detalles[id] || {}).cerrada === "1";
        });
        modalAvisoCerrada.classList.toggle("d-none", !cerrada);
        modalAvisoCerrada.textContent = cerrada
          ? "Algún evento ya tuvo una revisión cerrada. Se creará una nueva solicitud."
          : "";
      }
      if (modalProgreso) {
        modalProgreso.classList.add("d-none");
      }
      if (modalResultado) {
        modalResultado.classList.add("d-none");
        modalResultado.innerHTML = "";
      }
      if (modalError) {
        modalError.classList.add("d-none");
        modalError.textContent = "";
      }
      if (btnGenerar) {
        btnGenerar.disabled = false;
      }
      modal.show();
    });
  }

  if (btnGenerar) {
    btnGenerar.addEventListener("click", function () {
      const total = seleccion.size;
      if (!total || !analista) {
        return;
      }
      const meta = document.querySelector('meta[name="csrf-token"]');
      const formato =
        (document.querySelector(
          'input[name="revision-formato"]:checked'
        ) || {}).value || "pdf";
      const datos = new FormData();
      datos.append("csrf_token", meta ? meta.getAttribute("content") || "" : "");
      datos.append("fuente", fuente);
      datos.append("formato", formato);
      datos.append("nota", modalNota ? modalNota.value.trim() : "");
      datos.append("accion", "bandeja");
      Array.from(seleccion).forEach(function (id) {
        datos.append("eventos", String(id));
      });

      btnGenerar.disabled = true;
      if (modalError) {
        modalError.classList.add("d-none");
      }
      if (modalResultado) {
        modalResultado.classList.add("d-none");
        modalResultado.innerHTML = "";
      }
      mostrarProgreso({ progreso: 0, paso: "Agregando a la bandeja…" });

      fetch(url, {
        method: "POST",
        body: datos,
        headers: {
          Accept: "application/json",
          "X-Requested-With": "XMLHttpRequest",
        },
      })
        .then(function (respuesta) {
          return respuesta.json().then(function (cuerpo) {
            return { ok: respuesta.ok, datos: cuerpo };
          });
        })
        .then(function (resultado) {
          if (!resultado.ok) {
            throw new Error(
              (resultado.datos && resultado.datos.error) ||
                "No se pudo agregar a la bandeja."
            );
          }
          if (resultado.datos && resultado.datos.estado === "bandeja") {
            seleccion.clear();
            detalles = {};
            guardar();
            if (window.RCSBandeja && urlBandejaFragmento) {
              window.RCSBandeja.abrir(urlBandejaFragmento, {
                alCerrar: function () {
                  window.location.reload();
                },
              });
            } else if (urlBandeja) {
              window.location.href = urlBandeja;
            } else {
              window.location.reload();
            }
            return;
          }
          consultarEstado(resultado.datos.report_id);
        })
        .catch(function (error) {
          if (btnGenerar) {
            btnGenerar.disabled = false;
          }
          if (modalError) {
            modalError.classList.remove("d-none");
            modalError.textContent = error.message;
          }
        });
    });
  }

  if (modalEl) {
    modalEl.addEventListener("hidden.bs.modal", function () {
      detenerSondeo();
      if (recargarAlCerrar) {
        window.location.reload();
      }
    });
  }
})();
