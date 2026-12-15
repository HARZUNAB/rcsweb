/* Comparación de soluciones alternativas de SeisComp en Revisión. */
(function () {
  "use strict";

  const modalEl = document.getElementById("modal-origenes-alternativos");
  if (!modalEl || !window.bootstrap) {
    return;
  }

  const modal = new window.bootstrap.Modal(modalEl);
  const filas = document.getElementById("modal-origenes-filas");
  const tituloEvento = document.getElementById("modal-origenes-evento");
  const ficha = document.getElementById("modal-origenes-ficha");
  const botonMarcar = document.getElementById("btn-marcar-origenes");
  const cajaError = document.getElementById("modal-origenes-error");
  const fasesEl = document.getElementById("modal-origenes-fases");
  let filaActual = "";
  let detalleFases = null;
  let cargaFasesId = 0;

  function numero(valor, decimales) {
    if (valor === null || valor === undefined || valor === "") {
      return "—";
    }
    const numeroValor = Number(valor);
    if (!Number.isFinite(numeroValor)) {
      return "—";
    }
    return numeroValor.toFixed(decimales);
  }

  function texto(valor) {
    return valor === null || valor === undefined || valor === ""
      ? "—"
      : String(valor);
  }

  function celda(valor, clase) {
    const td = document.createElement("td");
    if (clase) {
      td.className = clase;
    }
    td.textContent = texto(valor);
    return td;
  }

  function celdaNumero(valor, decimales) {
    const td = document.createElement("td");
    td.className = "text-end text-nowrap";
    td.textContent =
      decimales === undefined ? texto(valor) : numero(valor, decimales);
    return td;
  }

  function celdaFecha(valor) {
    const td = document.createElement("td");
    td.className = "small text-nowrap col-fecha";
    td.textContent = texto(valor);
    return td;
  }

  function mostrarError(mensaje) {
    if (!cajaError) {
      return;
    }
    cajaError.textContent = mensaje || "";
    cajaError.classList.toggle("d-none", !mensaje);
  }

  function normalizarModo(valor) {
    const modo = String(valor || "").trim().toLowerCase();
    if (modo === "manual") {
      return "manual";
    }
    if (
      modo === "automatic" ||
      modo === "automatica" ||
      modo === "automática" ||
      modo === "auto"
    ) {
      return "automatic";
    }
    return "sin_dato";
  }

  function etiquetaEstacion(fase) {
    const network = String(fase.network || "").trim();
    const station = String(fase.station || "").trim();
    const base = network && station
      ? network + "." + station
      : station || network || "—";
    const location = String(fase.location || "").trim();
    return location ? base + "." + location : base;
  }

  function celdaModos(modos, destacar) {
    const td = document.createElement("td");
    td.className = destacar ? "table-warning fw-semibold" : "";
    const lista = Array.from(new Set((modos || []).map(normalizarModo)));
    if (!lista.length) {
      td.textContent = "—";
      td.classList.add("text-secondary");
      return td;
    }
    lista.forEach(function (modo) {
      const badge = document.createElement("span");
      if (modo === "manual") {
        badge.className = "badge text-bg-danger me-1";
        badge.textContent = "Manual";
      } else if (modo === "automatic") {
        badge.className = "badge text-bg-secondary me-1";
        badge.textContent = "Automático";
      } else {
        badge.className = "badge text-bg-light text-dark me-1";
        badge.textContent = "Sin dato";
      }
      td.appendChild(badge);
    });
    return td;
  }

  function resumenOrigenHtml(origen, titulo) {
    const resumen = (origen && origen.resumen_fases) || {};
    const porFase = resumen.por_fase || {};
    const p = porFase.P || {};
    const s = porFase.S || {};
    return (
      '<div class="border rounded p-2 small h-100">' +
      "<div class=\"fw-semibold\">" +
      titulo +
      "</div>" +
      '<div class="text-secondary mb-1">' +
      "Origen " +
      (origen && origen.origin_id ? origen.origin_id : "—") +
      "</div>" +
      "<div>Total: <strong>" +
      Number(resumen.total || 0) +
      "</strong> · manuales <strong>" +
      Number(resumen.manuales || 0) +
      "</strong> · automáticas <strong>" +
      Number(resumen.automaticas || 0) +
      "</strong></div>" +
      "<div>P: " +
      Number(p.total || 0) +
      " (" +
      Number(p.manuales || 0) +
      " manuales / " +
      Number(p.automaticas || 0) +
      " automáticas) · S: " +
      Number(s.total || 0) +
      " (" +
      Number(s.manuales || 0) +
      " manuales / " +
      Number(s.automaticas || 0) +
      " automáticas)</div>" +
      "</div>"
    );
  }

  function construirTablaFases(preferida, alternativa) {
    const filas = {};
    function agregar(origen, rol) {
      ((origen && origen.fases) || []).forEach(function (fase) {
        const codigo = String(fase.fase || "").trim().toUpperCase();
        if (codigo !== "P" && codigo !== "S") {
          return;
        }
        const estacion = etiquetaEstacion(fase);
        if (!filas[estacion]) {
          filas[estacion] = {
            estacion: estacion,
            preferida: { P: [], S: [] },
            alternativa: { P: [], S: [] },
          };
        }
        filas[estacion][rol][codigo].push(normalizarModo(fase.modo));
      });
    }
    agregar(preferida, "preferida");
    agregar(alternativa, "alternativa");
    const nombres = Object.keys(filas).sort(function (a, b) {
      return a.localeCompare(b, "es", { numeric: true });
    });
    const tabla = document.createElement("table");
    tabla.className = "table table-sm align-middle mb-0";
    tabla.innerHTML =
      '<thead><tr><th>Estación</th>' +
      '<th class="text-center">Preferida P</th>' +
      '<th class="text-center">Preferida S</th>' +
      '<th class="text-center">Alternativa P</th>' +
      '<th class="text-center">Alternativa S</th></tr></thead>';
    const cuerpo = document.createElement("tbody");
    nombres.forEach(function (nombre) {
      const fila = filas[nombre];
      const tr = document.createElement("tr");
      const tdEstacion = document.createElement("td");
      tdEstacion.className = "small fw-semibold";
      tdEstacion.textContent = nombre;
      tr.appendChild(tdEstacion);
      const altPManual = fila.alternativa.P.includes("manual");
      const altSManual = fila.alternativa.S.includes("manual");
      tr.appendChild(celdaModos(fila.preferida.P, false));
      tr.appendChild(celdaModos(fila.preferida.S, false));
      tr.appendChild(
        celdaModos(
          fila.alternativa.P,
          altPManual && !fila.preferida.P.includes("manual")
        )
      );
      tr.appendChild(
        celdaModos(
          fila.alternativa.S,
          altSManual && !fila.preferida.S.includes("manual")
        )
      );
      cuerpo.appendChild(tr);
    });
    if (!nombres.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 5;
      td.className = "text-center text-secondary py-2";
      td.textContent = "Sin fases P/S registradas para este evento.";
      tr.appendChild(td);
      cuerpo.appendChild(tr);
    }
    tabla.appendChild(cuerpo);
    return tabla;
  }

  function renderDetalleFases(origenId) {
    if (!fasesEl) {
      return;
    }
    fasesEl.innerHTML = "";
    if (!detalleFases) {
      return;
    }
    if (!detalleFases.disponible) {
      const alerta = document.createElement("div");
      alerta.className = "alert alert-secondary small mb-0";
      alerta.textContent =
        "El detalle de fases P/S por estación no está disponible para este trabajo.";
      fasesEl.appendChild(alerta);
      return;
    }
    const alternativas = detalleFases.alternativas || [];
    if (!alternativas.length) {
      const alerta = document.createElement("div");
      alerta.className = "alert alert-secondary small mb-0";
      alerta.textContent = "No hay soluciones alternativas para comparar.";
      fasesEl.appendChild(alerta);
      return;
    }
    const mejorId =
      (detalleFases.mejor_alternativa || {}).origin_id || "";
    const seleccionada =
      alternativas.find(function (item) {
        return item.origin_id === origenId;
      }) ||
      alternativas.find(function (item) {
        return item.origin_id === mejorId;
      }) ||
      alternativas[0];
    const cabecera = document.createElement("div");
    cabecera.className =
      "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2";
    const titulo = document.createElement("h3");
    titulo.className = "h6 text-uppercase text-secondary mb-0";
    titulo.textContent = "Comparación de fases usadas P/S por estación";
    cabecera.appendChild(titulo);
    if (alternativas.length > 1) {
      const selector = document.createElement("select");
      selector.className = "form-select form-select-sm";
      selector.style.maxWidth = "24rem";
      selector.setAttribute(
        "aria-label",
        "Solución alternativa a comparar"
      );
      alternativas.forEach(function (item) {
        const opcion = document.createElement("option");
        opcion.value = item.origin_id || "";
        opcion.textContent = item.origin_id || "—";
        if (item.origin_id === seleccionada.origin_id) {
          opcion.selected = true;
        }
        selector.appendChild(opcion);
      });
      selector.addEventListener("change", function () {
        renderDetalleFases(selector.value);
      });
      cabecera.appendChild(selector);
    }
    fasesEl.appendChild(cabecera);
    const resumen = document.createElement("div");
    resumen.className = "row g-2 mb-2";
    resumen.innerHTML =
      '<div class="col-md-6">' +
      resumenOrigenHtml(detalleFases.preferida, "Solución preferida") +
      '</div><div class="col-md-6">' +
      resumenOrigenHtml(seleccionada, "Solución alternativa") +
      "</div>";
    fasesEl.appendChild(resumen);
    const contenedor = document.createElement("div");
    contenedor.className = "table-responsive border rounded";
    contenedor.appendChild(
      construirTablaFases(detalleFases.preferida, seleccionada)
    );
    fasesEl.appendChild(contenedor);
  }

  function cargarDetalleFases(enlace) {
    if (!fasesEl) {
      return;
    }
    detalleFases = null;
    cargaFasesId += 1;
    const cargaId = cargaFasesId;
    fasesEl.classList.remove("d-none");
    fasesEl.innerHTML =
      '<div class="small text-secondary">Cargando fases usadas por estación…</div>';
    const url = enlace.dataset.urlFases || "";
    if (!url) {
      renderDetalleFases("");
      return;
    }
    fetch(url, {
      headers: { Accept: "application/json" },
    })
      .then(function (respuesta) {
        if (!respuesta.ok) {
          throw new Error("No se pudo cargar el detalle de fases.");
        }
        return respuesta.json();
      })
      .then(function (datos) {
        if (cargaId !== cargaFasesId) {
          return;
        }
        detalleFases = datos;
        renderDetalleFases("");
      })
      .catch(function () {
        if (cargaId !== cargaFasesId) {
          return;
        }
        fasesEl.innerHTML =
          '<div class="alert alert-danger small mb-0">No se pudo cargar el detalle de fases por estación.</div>';
      });
  }

  function agregarFila(item, esMejor) {
    const tr = document.createElement("tr");
    if (item.is_preferred) {
      tr.classList.add("table-primary");
    } else if (esMejor) {
      tr.classList.add("table-warning");
    }
    tr.appendChild(celda(item.origin_id, "small"));
    tr.appendChild(celda(item.is_preferred ? "Sí" : "No"));
    tr.appendChild(celdaFecha(item.event_time));
    tr.appendChild(celdaNumero(item.latitude, 3));
    tr.appendChild(celdaNumero(item.longitude, 3));
    tr.appendChild(celdaNumero(item.depth_km, 1));
    tr.appendChild(celdaNumero(item.used_phase_count));
    tr.appendChild(celdaNumero(item.used_station_count));
    tr.appendChild(celdaNumero(item.associated_phase_count));
    tr.appendChild(celdaNumero(item.rms, 2));
    tr.appendChild(celdaNumero(item.azimuthal_gap, 1));
    tr.appendChild(celdaNumero(item.magnitude, 1));
    tr.appendChild(celda(item.magnitude_type));
    tr.appendChild(celdaNumero(item.magnitude_station_count));

    const estado = document.createElement("td");
    estado.textContent = texto(
      item.magnitude_status || item.evaluation_status
    );
    if (item.magnitudes) {
      const detalle = document.createElement("div");
      detalle.className = "small text-secondary";
      detalle.textContent = item.magnitudes;
      estado.appendChild(detalle);
    }
    tr.appendChild(estado);

    tr.appendChild(celda(item.evaluation_mode));
    const agencia = document.createElement("td");
    agencia.className = "small";
    agencia.textContent = texto(item.agency);
    if (item.operator) {
      const operador = document.createElement("span");
      operador.className = "text-secondary";
      operador.textContent = " · " + item.operator;
      agencia.appendChild(operador);
    }
    tr.appendChild(agencia);
    filas.appendChild(tr);
  }

  function abrir(enlace) {
    let datos;
    try {
      datos = JSON.parse(enlace.dataset.origenes || "{}");
    } catch (error) {
      if (enlace.href) {
        window.location.href = enlace.href;
      }
      return;
    }
    filas.replaceChildren();
    mostrarError("");
    filaActual = String(enlace.dataset.fila || "");

    const evento = enlace.dataset.evento || "";
    if (tituloEvento) {
      tituloEvento.textContent = evento;
    }
    if (ficha) {
      const url = enlace.dataset.url || "";
      ficha.href = url || "#";
      ficha.classList.toggle("disabled", !url);
      ficha.setAttribute("aria-disabled", url ? "false" : "true");
    }

    const preferida = datos.preferida || null;
    const alternativas = Array.isArray(datos.alternativas)
      ? datos.alternativas
      : [];
    const mejorId = (datos.mejor_alternativa || {}).origin_id || "";
    if (preferida) {
      agregarFila(preferida, false);
    }
    alternativas.forEach(function (alternativa) {
      agregarFila(
        alternativa,
        Boolean(mejorId) && alternativa.origin_id === mejorId
      );
    });
    modal.show();
    cargarDetalleFases(enlace);
  }

  document.querySelectorAll("a.js-origenes-alternativos").forEach(function (enlace) {
    enlace.addEventListener("click", function (evento) {
      evento.preventDefault();
      abrir(enlace);
    });
  });

  if (botonMarcar) {
    botonMarcar.addEventListener("click", function () {
      mostrarError("");
      const casilla = Array.from(
        document.querySelectorAll(".seleccion-revision")
      ).find(function (item) {
        return String(item.value) === filaActual;
      });
      if (!casilla) {
        mostrarError(
          "No se encontró la casilla de este evento en el listado actual."
        );
        return;
      }
      if (casilla.disabled) {
        mostrarError(
          casilla.dataset.motivo ||
            "El evento no se puede seleccionar en este momento."
        );
        return;
      }
      if (casilla.checked) {
        modal.hide();
        return;
      }
      casilla.checked = true;
      casilla.dispatchEvent(new Event("change", { bubbles: true }));
      if (!casilla.checked) {
        const aviso = document.getElementById("revision-aviso");
        mostrarError(
          (aviso && aviso.textContent) ||
            "No se pudo seleccionar el evento. Revise el aviso de selección."
        );
        return;
      }
      modal.hide();
    });
  }

  modalEl.addEventListener("hidden.bs.modal", function () {
    filas.replaceChildren();
    if (fasesEl) {
      fasesEl.replaceChildren();
      fasesEl.classList.add("d-none");
    }
    detalleFases = null;
    cargaFasesId += 1;
    mostrarError("");
    filaActual = "";
  });
})();
