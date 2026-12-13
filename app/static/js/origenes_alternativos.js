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
  let filaActual = "";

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
    td.className = "text-end";
    td.textContent =
      decimales === undefined ? texto(valor) : numero(valor, decimales);
    return td;
  }

  function mostrarError(mensaje) {
    if (!cajaError) {
      return;
    }
    cajaError.textContent = mensaje || "";
    cajaError.classList.toggle("d-none", !mensaje);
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
    mostrarError("");
    filaActual = "";
  });
})();
