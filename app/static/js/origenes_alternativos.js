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
  const mapasEl = document.getElementById("modal-origenes-mapas");
  const resumenEl = document.getElementById("modal-origenes-resumen");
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

  function resumenOrigenHtml(origen, titulo, marcadorClase) {
    const resumen = (origen && origen.resumen_fases) || {};
    const porFase = resumen.por_fase || {};
    const p = porFase.P || {};
    const s = porFase.S || {};
    return (
      '<div class="border rounded p-2 small h-100">' +
      '<div class="fw-semibold d-flex align-items-center gap-2">' +
      '<span class="marcador-solucion ' +
      marcadorClase +
      '" aria-hidden="true"></span>' +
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
    tabla.className =
      "table table-sm align-middle mb-0 tabla-fases-estaciones";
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

  function renderMapasModal(origenId) {
    if (
      !mapasEl ||
      !detalleFases ||
      !window.RCSMapasOrigenes
    ) {
      return;
    }
    mapasEl.classList.remove("d-none");
    window.RCSMapasOrigenes.render(mapasEl, detalleFases, origenId || "");
  }

  function renderDetalleFases(origenId) {
    if (!fasesEl) {
      return;
    }
    fasesEl.innerHTML = "";
    if (!detalleFases) {
      return;
    }
    renderMapasModal(origenId);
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
    marcarAlternativaActiva(
      detalleFases.preferida ? seleccionada.origin_id : ""
    );
    const esAlternativaMejor = Boolean(
      detalleFases.tiene_alternativa_mejor &&
        detalleFases.mejor_alternativa &&
        seleccionada.origin_id === detalleFases.mejor_alternativa.origin_id
    );
    const seccion = document.createElement("div");
    seccion.className = "origenes-fases-seccion";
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
    seccion.appendChild(cabecera);
    const resumen = document.createElement("div");
    resumen.className = "row g-2 mb-2";
    resumen.innerHTML =
      '<div class="col-md-6">' +
      resumenOrigenHtml(
        detalleFases.preferida,
        "Solución preferida",
        "marcador-preferida"
      ) +
      '</div><div class="col-md-6">' +
      resumenOrigenHtml(
        seleccionada,
        "Solución alternativa",
        esAlternativaMejor
          ? "marcador-alternativa-mejor"
          : "marcador-alternativa"
      ) +
      "</div>";
    seccion.appendChild(resumen);
    const contenedor = document.createElement("div");
    contenedor.className = "table-responsive border rounded";
    contenedor.appendChild(
      construirTablaFases(detalleFases.preferida, seleccionada)
    );
    seccion.appendChild(contenedor);
    fasesEl.appendChild(seccion);
  }

  function cargarDetalleFases(enlace) {
    if (!fasesEl) {
      return;
    }
    detalleFases = null;
    cargaFasesId += 1;
    const cargaId = cargaFasesId;
    if (mapasEl) {
      if (window.RCSMapasOrigenes) {
        window.RCSMapasOrigenes.limpiar(mapasEl);
      }
      mapasEl.classList.add("d-none");
    }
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

  function crearBadge(textoBadge, clase) {
    const badge = document.createElement("span");
    badge.className = "badge " + clase;
    badge.textContent = textoBadge;
    return badge;
  }

  function crearTarjetaResumen(titulo, origen, clase, extra) {
    const caja = document.createElement("div");
    caja.className = "resumen-solucion " + clase;
    const clases = String(clase || "").split(/\s+/);
    const marcadorClase = clases.includes("preferida")
      ? "marcador-preferida"
      : clases.includes("alternativa-mejor")
        ? "marcador-alternativa-mejor"
        : "marcador-alternativa";
    const rotulo = document.createElement("div");
    rotulo.className = "resumen-solucion-titulo";
    const marcador = document.createElement("span");
    marcador.className = "marcador-solucion " + marcadorClase;
    marcador.setAttribute("aria-hidden", "true");
    rotulo.appendChild(marcador);
    rotulo.appendChild(document.createTextNode(titulo));
    caja.appendChild(rotulo);
    if (!origen) {
      const vacio = document.createElement("div");
      vacio.className = "small text-secondary";
      vacio.textContent = "Sin datos";
      caja.appendChild(vacio);
      return caja;
    }
    const identificador = document.createElement("div");
    identificador.className = "origen-id mt-1";
    identificador.textContent = texto(origen.origin_id);
    identificador.title = texto(origen.origin_id);
    caja.appendChild(identificador);
    const metricas = document.createElement("div");
    metricas.className = "small mt-1";
    metricas.textContent =
      (origen.used_phase_count !== undefined &&
      origen.used_phase_count !== null
        ? origen.used_phase_count + " fases"
        : "—") +
      " · " +
      (origen.used_station_count !== undefined &&
      origen.used_station_count !== null
        ? origen.used_station_count + " estaciones"
        : "—") +
      " · " +
      (normalizarModo(origen.evaluation_mode) === "manual"
        ? "manual"
        : normalizarModo(origen.evaluation_mode) === "automatic"
          ? "automático"
          : "modo sin dato");
    caja.appendChild(metricas);
    const fecha = document.createElement("div");
    fecha.className = "small text-secondary";
    fecha.textContent = texto(origen.event_time);
    caja.appendChild(fecha);
    if (extra) {
      const diferencia = document.createElement("div");
      diferencia.className = "small fw-semibold mt-1";
      diferencia.textContent = extra;
      caja.appendChild(diferencia);
    }
    return caja;
  }

  function renderResumenModal(datos) {
    if (!resumenEl) {
      return;
    }
    resumenEl.replaceChildren();
    const preferida = datos.preferida || null;
    const mejor = datos.mejor_alternativa || null;
    const esMejor = Boolean(datos.tiene_alternativa_mejor);
    const deltaFases = Number(datos.delta_fases || 0);
    const deltaEst = Number(datos.delta_estaciones || 0);
    const delta = esMejor
      ? "+" + deltaFases + " fases"
      : deltaFases
        ? deltaFases + " fases"
        : "";
    const deltaEstaciones = esMejor
      ? "+" + deltaEst + " estaciones"
      : deltaEst
        ? deltaEst + " estaciones"
        : "";
    const extra = [delta, deltaEstaciones].filter(Boolean).join(" · ");
    resumenEl.appendChild(
      crearTarjetaResumen("Solución preferida", preferida, "preferida", "")
    );
    resumenEl.appendChild(
      crearTarjetaResumen(
        esMejor ? "Mejor alternativa" : "Solución alternativa",
        mejor,
        esMejor ? "alternativa alternativa-mejor" : "alternativa",
        extra
      )
    );
  }

  function agregarFila(item, esMejor) {
    const tr = document.createElement("tr");
    tr.className =
      "tabla-origenes-fila" +
      (item.is_preferred
        ? " fila-preferida"
        : esMejor
          ? " fila-alternativa-mejor"
          : "");
    tr.dataset.origenId = String(item.origin_id || "");

    const tdSolucion = document.createElement("td");
    const filaOrigen = document.createElement("div");
    filaOrigen.className = "origen-identificador";
    const marcador = document.createElement("span");
    marcador.className =
      "marcador-solucion " +
      (item.is_preferred
        ? "marcador-preferida"
        : esMejor
          ? "marcador-alternativa-mejor"
          : "marcador-alternativa");
    marcador.setAttribute("aria-hidden", "true");
    const identificador = document.createElement("div");
    identificador.className = "origen-id";
    identificador.textContent = texto(item.origin_id);
    identificador.title = texto(item.origin_id);
    filaOrigen.appendChild(marcador);
    filaOrigen.appendChild(identificador);
    tdSolucion.appendChild(filaOrigen);
    const etiquetas = document.createElement("div");
    etiquetas.className = "d-flex flex-wrap gap-1 mt-1";
    etiquetas.appendChild(
      crearBadge(
        item.is_preferred ? "Preferida" : "Alternativa",
        item.is_preferred
          ? "text-bg-primary"
          : esMejor
            ? "text-bg-warning text-dark"
            : "badge-alternativa"
      )
    );
    const modo = normalizarModo(item.evaluation_mode);
    if (modo !== "sin_dato") {
      etiquetas.appendChild(
        crearBadge(
          modo === "manual" ? "Manual" : "Automático",
          modo === "manual" ? "text-bg-danger" : "text-bg-secondary"
        )
      );
    }
    tdSolucion.appendChild(etiquetas);
    tr.appendChild(tdSolucion);

    const tdLocalizacion = document.createElement("td");
    tdLocalizacion.className = "small text-nowrap";
    const fecha = document.createElement("div");
    fecha.textContent = texto(item.event_time);
    tdLocalizacion.appendChild(fecha);
    const coordenadas = document.createElement("div");
    coordenadas.className = "text-secondary";
    const geo = [];
    if (item.latitude !== null && item.latitude !== undefined) {
      geo.push(
        numero(item.latitude, 3) +
          (item.longitude !== null && item.longitude !== undefined
            ? ", " + numero(item.longitude, 3)
            : "")
      );
    } else if (item.longitude !== null && item.longitude !== undefined) {
      geo.push(numero(item.longitude, 3));
    }
    if (item.depth_km !== null && item.depth_km !== undefined) {
      geo.push("prof. " + numero(item.depth_km, 1) + " km");
    }
    coordenadas.textContent = geo.length ? geo.join(" · ") : "—";
    tdLocalizacion.appendChild(coordenadas);
    tr.appendChild(tdLocalizacion);

    const tdFases = document.createElement("td");
    tdFases.className = "text-end text-nowrap";
    const fases = document.createElement("div");
    fases.textContent = texto(item.used_phase_count);
    tdFases.appendChild(fases);
    const asociadas = document.createElement("div");
    asociadas.className = "small text-secondary";
    asociadas.textContent = "asoc. " + texto(item.associated_phase_count);
    tdFases.appendChild(asociadas);
    if (item.resumen_fases) {
      const modos = document.createElement("div");
      modos.className = "small text-secondary";
      modos.textContent =
        "M " +
        Number(item.resumen_fases.manuales || 0) +
        " / A " +
        Number(item.resumen_fases.automaticas || 0);
      tdFases.appendChild(modos);
    }
    tr.appendChild(tdFases);

    const tdEstaciones = document.createElement("td");
    tdEstaciones.className = "text-end text-nowrap";
    tdEstaciones.textContent = texto(item.used_station_count);
    tr.appendChild(tdEstaciones);

    const tdRms = document.createElement("td");
    tdRms.className = "text-end text-nowrap";
    tdRms.textContent = numero(item.rms, 2);
    tr.appendChild(tdRms);

    const tdAzgap = document.createElement("td");
    tdAzgap.className = "text-end text-nowrap";
    tdAzgap.textContent =
      item.azimuthal_gap === null || item.azimuthal_gap === undefined
        ? "—"
        : numero(item.azimuthal_gap, 1) + "°";
    tr.appendChild(tdAzgap);

    const tdMagnitud = document.createElement("td");
    tdMagnitud.className = "text-nowrap small";
    if (item.magnitudes) {
      tdMagnitud.title = item.magnitudes;
    }
    const magnitud = document.createElement("div");
    const valorMagnitud =
      item.magnitude === null || item.magnitude === undefined
        ? "—"
        : numero(item.magnitude, 1);
    magnitud.textContent =
      valorMagnitud +
      (item.magnitude_type ? " " + item.magnitude_type : "");
    tdMagnitud.appendChild(magnitud);
    const estacionesMag = document.createElement("div");
    estacionesMag.className = "text-secondary";
    estacionesMag.textContent =
      item.magnitude_station_count !== null &&
      item.magnitude_station_count !== undefined
        ? texto(item.magnitude_station_count) + " est."
        : "—";
    tdMagnitud.appendChild(estacionesMag);
    tr.appendChild(tdMagnitud);

    const tdProcedencia = document.createElement("td");
    tdProcedencia.className = "small";
    const estado = document.createElement("div");
    estado.textContent = texto(
      item.magnitude_status || item.evaluation_status
    );
    tdProcedencia.appendChild(estado);
    const agencia = document.createElement("div");
    agencia.className = "text-secondary";
    agencia.textContent =
      texto(item.agency) + (item.operator ? " · " + item.operator : "");
    tdProcedencia.appendChild(agencia);
    tr.appendChild(tdProcedencia);

    filas.appendChild(tr);
  }

  function marcarAlternativaActiva(originId) {
    if (!filas) {
      return;
    }
    const activaId = String(originId || "");
    filas.querySelectorAll("tr[data-origen-id]").forEach(function (tr) {
      if (tr.classList.contains("fila-preferida")) {
        return;
      }
      tr.classList.toggle(
        "fila-alternativa-referencia",
        Boolean(activaId) && tr.dataset.origenId === activaId
      );
    });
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
    renderResumenModal(datos);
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
    const conMejora = Boolean(datos.tiene_alternativa_mejor);
    const alternativaInicial =
      datos.mejor_alternativa ||
      (alternativas.length ? alternativas[0] : null);
    const alternativaInicialId =
      preferida && alternativaInicial
        ? String(alternativaInicial.origin_id || "")
        : "";
    if (preferida) {
      agregarFila(preferida, false);
    }
    alternativas.forEach(function (alternativa) {
      const esReferencia =
        Boolean(mejorId) && alternativa.origin_id === mejorId;
      agregarFila(alternativa, esReferencia && conMejora);
    });
    marcarAlternativaActiva(alternativaInicialId);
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
    if (resumenEl) {
      resumenEl.replaceChildren();
    }
    if (mapasEl) {
      if (window.RCSMapasOrigenes) {
        window.RCSMapasOrigenes.limpiar(mapasEl);
      }
      mapasEl.classList.add("d-none");
    }
    detalleFases = null;
    cargaFasesId += 1;
    mostrarError("");
    filaActual = "";
  });
})();
