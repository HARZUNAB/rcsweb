"""Notificaciones por correo de las solicitudes de revisión."""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, getaddresses, make_msgid
from pathlib import Path

from flask import current_app

from ..extensions import db
from ..models import (
    ReviewRequest,
    ReviewRequestNotification,
    ReviewRequestNotificationRecipient,
    User,
    utcnow,
)
from .workspace import ruta_workspace

log = logging.getLogger(__name__)

NOTIFICACION_ENVIADA = "enviado"
NOTIFICACION_OMITIDA = "omitido"
NOTIFICACION_ERROR = "error"
NOTA_PUBLICACION = (
    "Si como resultado de la revisión cambian los parámetros de un evento "
    "publicado, actualícelo también en Publica."
)


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _firma(config) -> list[str]:
    return [
        linea.strip()
        for linea in _texto(config.get("MAIL_SIGNATURE")).split("|")
        if linea.strip()
    ]


def _base_url(base_url: str = "") -> str:
    base = _texto(base_url) or _texto(current_app.config.get("RCS_PUBLIC_URL"))
    return base.rstrip("/")


def _modo(config) -> str:
    modo = _texto(config.get("RCS_NOTIFICACION_MODO")).lower()
    return modo if modo in {"correo", "plataforma"} else "correo"


def _nota(solicitud: ReviewRequest) -> str:
    return _texto(solicitud.note) or "Sin comentarios adicionales."


def _ruta_informe(solicitud: ReviewRequest):
    if not solicitud.report_path:
        return None
    ruta = Path(str(solicitud.report_path))
    if not ruta.is_absolute():
        ruta = ruta_workspace(solicitud.job_id) / ruta
    return ruta


def _correos_unicos(valor, excluir=()) -> list[str]:
    vistos = {
        _texto(correo).casefold()
        for correo in excluir or ()
        if _texto(correo)
    }
    if not valor:
        return []
    if isinstance(valor, (list, tuple, set)):
        partes = list(valor)
    else:
        partes = _texto(valor).replace(";", ",").split(",")
    correos = []
    for parte in partes:
        correo = _texto(parte)
        clave = correo.casefold()
        if not correo or clave in vistos:
            continue
        vistos.add(clave)
        correos.append(correo)
    return correos


def _correos_copia(solicitud: ReviewRequest, destinatario: str) -> list[str]:
    return _correos_unicos(solicitud.email_cc, [destinatario])


def _correos_ocultos(valor, excluir=()) -> list[str]:
    return _correos_unicos(valor, excluir)


def _destinatarios_mensaje(mensaje: EmailMessage | None) -> list[tuple[str, str]]:
    if mensaje is None:
        return []
    salida = []
    for kind, cabecera in (("to", "To"), ("cc", "Cc"), ("bcc", "Bcc")):
        for _, correo in getaddresses([str(mensaje.get(cabecera) or "")]):
            limpio = _texto(correo)
            if limpio:
                salida.append((limpio, kind))
    return salida


def _destinatarios_previstos(
    solicitud: ReviewRequest, bcc: str = "", destinatario: str = ""
) -> list[tuple[str, str]]:
    to = (
        _texto(destinatario)
        or _texto(solicitud.email_to)
        or _texto(getattr(solicitud.assigned_to, "email", ""))
    )
    copias = _correos_copia(solicitud, to)
    ocultos = _correos_ocultos(bcc, [to, *copias])
    salida = []
    if to:
        salida.append((to, "to"))
    salida.extend((correo, "cc") for correo in copias)
    salida.extend((correo, "bcc") for correo in ocultos)
    return salida


def registrar_notificacion(
    solicitud: ReviewRequest,
    *,
    sender_id: int | None = None,
    status: str = NOTIFICACION_ERROR,
    channel: str | None = None,
    attach_report: bool | None = None,
    message_id: str = "",
    sent_at=None,
    error: str = "",
    destinatarios=None,
) -> ReviewRequestNotification:
    """Registra un intento de notificación y sus destinatarios."""
    notificacion = ReviewRequestNotification(
        request_id=solicitud.id,
        sender_id=(
            sender_id if sender_id is not None else solicitud.created_by_id
        ),
        channel=_texto(channel) or _modo(current_app.config),
        status=_texto(status) or NOTIFICACION_ERROR,
        attach_report=bool(
            solicitud.email_attach_report
            if attach_report is None
            else attach_report
        ),
        message_id=_texto(message_id) or None,
        sent_at=sent_at,
        error=_texto(error) or None,
        created_at=utcnow(),
    )
    db.session.add(notificacion)
    db.session.flush()
    listado = list(destinatarios or [])
    por_correo: dict[str, int] = {}
    if listado:
        for uid, email in db.session.execute(
            db.select(User.id, User.email)
        ).all():
            clave = _texto(email).casefold()
            if clave:
                por_correo[clave] = uid
    vistos: set[tuple[str, str]] = set()
    for correo, kind in listado:
        limpio = _texto(correo)
        tipo = _texto(kind).lower() or "to"
        clave = (tipo, limpio.casefold())
        if not limpio or clave in vistos:
            continue
        vistos.add(clave)
        user_id = por_correo.get(limpio.casefold())
        if user_id is None and tipo == "to" and solicitud.assigned_to_id:
            user_id = solicitud.assigned_to_id
        db.session.add(
            ReviewRequestNotificationRecipient(
                notification_id=notificacion.id,
                user_id=user_id,
                email=limpio,
                kind=tipo,
                created_at=notificacion.created_at,
            )
        )
    return notificacion


def enlace_solicitud(solicitud: ReviewRequest, base_url: str = "") -> str:
    ruta = f"/revisiones/{solicitud.id}"
    base = _base_url(base_url)
    return f"{base}{ruta}" if base else ruta


def construir_mensaje(
    solicitud: ReviewRequest, base_url: str = "", bcc: str = ""
) -> EmailMessage:
    config = current_app.config
    analista = solicitud.assigned_to
    usuario = _texto(getattr(analista, "username", ""))
    saludo = f"Estimado(a) {usuario}:" if usuario else "Estimado(a):"
    saludo_html = (
        f"Estimado(a) {html.escape(usuario)}:" if usuario else "Estimado(a):"
    )
    destinatario = _texto(getattr(analista, "email", ""))
    remitente = (
        _texto(config.get("MAIL_DEFAULT_SENDER")) or "rcsweb@localhost"
    )
    nombre = _texto(config.get("MAIL_FROM_NAME"))
    enlace = enlace_solicitud(solicitud, base_url)
    cantidad = len(solicitud.events or [])
    firma = _firma(config)
    modo = _modo(config)
    nota = _nota(solicitud)
    formato_adjunto = (
        "DOCX" if (solicitud.report_format or "").lower() == "docx" else "PDF"
    )
    primer_parrafo = (
        f"Le adjunto el informe de la solicitud #{solicitud.id} para que "
        f"revise el archivo {formato_adjunto} adjunto. Incluye {cantidad} "
        f"evento{'' if cantidad == 1 else 's'}."
        if solicitud.email_attach_report
        else (
            f"Le informo de la solicitud #{solicitud.id}. Incluye {cantidad} "
            f"evento{'' if cantidad == 1 else 's'}."
        )
    )
    aviso_tardio = (
        "Esta solicitud ya fue aceptada y se encuentra en proceso."
        if solicitud.status == "en_proceso"
        else ""
    )

    asunto = f"[RCS] Solicitud de revisión #{solicitud.id}"
    if modo == "plataforma":
        cuerpo = "\n".join(
            [
                saludo,
                "",
                (
                    f"Se le asignó la solicitud de revisión #{solicitud.id} "
                    f"con {cantidad} evento"
                    f"{'' if cantidad == 1 else 's'}."
                ),
                "",
                *([aviso_tardio, ""] if aviso_tardio else []),
                (
                    "Ingrese a la plataforma para informarse de la solicitud "
                    "y aceptarla:"
                ),
                enlace,
                "",
                (
                    "Al aceptarla, la solicitud quedará En proceso. Cuando "
                    "termine, use «Cerrar solicitud», describa lo realizado y, "
                    "si corresponde, adjunte la evidencia y la URL actualizada "
                    "de cada evento que haya cambiado sus parámetros."
                ),
                "",
                NOTA_PUBLICACION,
                "",
                *firma,
            ]
        )
        firma_html = "<br>".join(html.escape(linea) for linea in firma)
        cuerpo_html = (
            f"<p>{saludo_html}</p>"
            f"<p>Se le asignó la solicitud de revisión "
            f"<strong>#{solicitud.id}</strong> con "
            f"<strong>{cantidad}</strong> evento"
            f"{'' if cantidad == 1 else 's'}.</p>"
            f"{f'<p>{html.escape(aviso_tardio)}</p>' if aviso_tardio else ''}"
            f"<p>Ingrese a la plataforma para informarse de la solicitud y "
            f"aceptarla:</p>"
            f"<p><a href=\"{html.escape(enlace)}\">{html.escape(enlace)}</a></p>"
            f"<p>Al aceptarla, la solicitud quedará <strong>En proceso</strong>. "
            f"Cuando termine, use «Cerrar solicitud», describa lo realizado y, "
            f"si corresponde, adjunte la evidencia y la URL actualizada de cada "
            f"evento que haya cambiado sus parámetros.</p>"
            f"<p>{html.escape(NOTA_PUBLICACION)}</p>"
            f"<p>{firma_html}</p>"
        )
    else:
        cuerpo = "\n".join(
            [
                saludo,
                "",
                primer_parrafo,
                "",
                *([aviso_tardio, ""] if aviso_tardio else []),
                "Comentarios de la solicitud:",
                nota,
                "",
                NOTA_PUBLICACION,
                "",
                "Quedo atento a sus comentarios. Muchas gracias.",
                "",
                *firma,
            ]
        )
        firma_html = "<br>".join(html.escape(linea) for linea in firma)
        nota_html = html.escape(nota).replace("\n", "<br>")
        cuerpo_html = (
            f"<p>{saludo_html}</p>"
            f"<p>{html.escape(primer_parrafo)}</p>"
            f"{f'<p>{html.escape(aviso_tardio)}</p>' if aviso_tardio else ''}"
            f"<p>Comentarios de la solicitud:<br>{nota_html}</p>"
            f"<p>{html.escape(NOTA_PUBLICACION)}</p>"
            f"<p>Quedo atento a sus comentarios. Muchas gracias.</p>"
            f"<p>{firma_html}</p>"
        )

    mensaje = EmailMessage()
    mensaje["Subject"] = asunto
    mensaje["From"] = (
        formataddr((nombre, remitente)) if nombre else remitente
    )
    mensaje["To"] = destinatario
    copias = _correos_copia(solicitud, destinatario)
    if copias:
        mensaje["Cc"] = ", ".join(copias)
    ocultas = _correos_ocultos(bcc, [destinatario, *copias])
    if ocultas:
        mensaje["Bcc"] = ", ".join(ocultas)
    mensaje["Date"] = formatdate(localtime=True)
    dominio = remitente.split("@")[-1] if "@" in remitente else None
    mensaje["Message-ID"] = make_msgid(domain=dominio)
    mensaje.set_content(cuerpo)
    mensaje.add_alternative(cuerpo_html, subtype="html")

    if solicitud.email_attach_report:
        ruta = _ruta_informe(solicitud)
        if ruta is None or not ruta.is_file():
            raise FileNotFoundError(
                "No se encontró el informe de la solicitud para adjuntar."
            )
        formato = (solicitud.report_format or ruta.suffix.lstrip(".")).lower()
        subtipo = (
            "pdf"
            if formato == "pdf"
            else "vnd.openxmlformats-officedocument.wordprocessingml.document"
            if formato == "docx"
            else "octet-stream"
        )
        mensaje.add_attachment(
            ruta.read_bytes(),
            maintype="application",
            subtype=subtipo,
            filename=solicitud.report_name or ruta.name,
        )
    return mensaje


def _guardar_eml(solicitud: ReviewRequest, mensaje: EmailMessage):
    carpeta = ruta_workspace(solicitud.job_id) / "revisiones"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"correo_{solicitud.id}.eml"
    ruta.write_bytes(mensaje.as_bytes())
    return ruta


def _enviar(mensaje: EmailMessage, config) -> None:
    host = _texto(config.get("MAIL_SERVER"))
    puerto = int(config.get("MAIL_PORT") or 25)
    timeout = int(config.get("MAIL_TIMEOUT") or 10)
    usuario = _texto(config.get("MAIL_USERNAME"))
    password = config.get("MAIL_PASSWORD") or ""
    contexto = ssl.create_default_context()

    if config.get("MAIL_USE_SSL"):
        cliente = smtplib.SMTP_SSL(
            host, puerto, context=contexto, timeout=timeout
        )
    else:
        cliente = smtplib.SMTP(host, puerto, timeout=timeout)
    with cliente:
        cliente.ehlo()
        if config.get("MAIL_USE_TLS") and not config.get("MAIL_USE_SSL"):
            cliente.starttls(context=contexto)
            cliente.ehlo()
        if usuario:
            cliente.login(usuario, password)
        cliente.send_message(mensaje)


def enviar_solicitud(
    solicitud: ReviewRequest,
    base_url: str = "",
    *,
    bcc: str = "",
    sender_id: int | None = None,
) -> bool:
    """Envía el aviso al analista asignado.

    Nunca propaga errores de SMTP: deja el detalle en ``email_error`` para que
    la solicitud siga visible y el creador pueda corregir la configuración.
    """
    if solicitud.email_sent_at is not None:
        return True

    config = current_app.config
    modo = _modo(config)
    analista = solicitud.assigned_to
    destinatario = _texto(getattr(analista, "email", ""))
    solicitud.email_to = destinatario or None

    def registrar_error(mensaje_error: str, destinatarios=None) -> bool:
        solicitud.email_error = mensaje_error[:500]
        registrar_notificacion(
            solicitud,
            sender_id=sender_id,
            status=NOTIFICACION_ERROR,
            channel=modo,
            message_id="",
            sent_at=None,
            error=solicitud.email_error,
            destinatarios=(
                destinatarios
                if destinatarios is not None
                else _destinatarios_previstos(
                    solicitud, bcc=bcc, destinatario=destinatario
                )
            ),
        )
        db.session.commit()
        return False

    if analista is None:
        return registrar_error("La solicitud no tiene analista asignado.")
    if not destinatario:
        return registrar_error(
            "El analista no tiene correo electrónico configurado."
        )

    if modo == "correo" and not solicitud.email_attach_report:
        return registrar_error("Para notificar debe adjuntar el PDF.")
    if solicitud.email_attach_report:
        ruta_informe = _ruta_informe(solicitud)
        if ruta_informe is None or not ruta_informe.is_file():
            return registrar_error(
                "No se encontró el informe de la solicitud para adjuntar."
            )

    try:
        mensaje = construir_mensaje(solicitud, base_url, bcc=bcc)
    except Exception as exc:  # noqa: BLE001 - se informa en el detalle
        log.exception("No se pudo preparar el correo %s", solicitud.id)
        return registrar_error(
            f"No se pudo preparar el correo: {exc}"
        )

    destinatarios = _destinatarios_mensaje(mensaje)
    message_id = _texto(mensaje.get("Message-ID"))

    if config.get("MAIL_SUPPRESS_SEND"):
        try:
            ruta = _guardar_eml(solicitud, mensaje)
        except Exception as exc:  # noqa: BLE001
            log.exception("No se pudo guardar el correo %s", solicitud.id)
            return registrar_error(
                f"No se pudo guardar el correo de prueba: {exc}",
                destinatarios,
            )
        ahora = utcnow()
        solicitud.email_sent_at = ahora
        solicitud.email_error = None
        registrar_notificacion(
            solicitud,
            sender_id=sender_id,
            status=NOTIFICACION_ENVIADA,
            channel=modo,
            message_id=message_id,
            sent_at=ahora,
            destinatarios=destinatarios,
        )
        db.session.commit()
        log.info("Correo suprimido; guardado en %s", ruta)
        return True

    if not _texto(config.get("MAIL_SERVER")):
        return registrar_error(
            "SMTP no configurado (MAIL_SERVER vacío).", destinatarios
        )

    try:
        _enviar(mensaje, config)
    except Exception as exc:  # noqa: BLE001 - se informa en el detalle
        log.exception("Error al enviar el correo %s", solicitud.id)
        return registrar_error(
            f"{type(exc).__name__}: {exc}", destinatarios
        )

    ahora = utcnow()
    solicitud.email_sent_at = ahora
    solicitud.email_error = None
    registrar_notificacion(
        solicitud,
        sender_id=sender_id,
        status=NOTIFICACION_ENVIADA,
        channel=modo,
        message_id=message_id,
        sent_at=ahora,
        destinatarios=destinatarios,
    )
    db.session.commit()
    return True
