# Manual técnico

Documentación de instalación, operación, almacenamiento y mantenimiento de
RCS Web.

**Versión:** 0.8.0 · **Actualizado:** diciembre de 2026

## Mapa de la documentación

| Tema | Dónde encontrarlo |
|---|---|
| Parámetros, variables de entorno y constantes | Anexo D |
| Variables de entorno (tabla completa) | Anexo D.1 |
| Constantes de módulos | Anexo D.2 |
| Parámetros de scripts | Anexo D.3 |
| Reglas y umbrales | Anexo D.5 |
| Adaptadores y fuentes | Anexo A |
| Consultas y tablas | Anexo B (fase 2) |
| Normalización canónica | Anexo C (fase 2) |
| Glosario | Anexo F (fase 3) |

El registro completo de parámetros vive en `docs/parametros.toml`. Las tablas
del Anexo D se generan con `scripts/generar_parametros.py --write` y se
validan con `--check` en las pruebas.

## Arquitectura

RCS Web es una aplicación Flask con tareas asíncronas en Celery. La interfaz
web y el worker comparten el mismo código y el mismo espacio de trabajo. El
core sísmico está incorporado en `core/` y sus datos grandes en `core_data/`.

![Arquitectura de RCS Web](img/arquitectura.png "Arquitectura de RCS Web: Flask, worker Celery, PostgreSQL, Redis y workspace")

| Componente | Función |
|---|---|
| **Flask web** | Interfaz, autenticación, permisos, tablas, paneles y descargas |
| **Celery worker** | Ejecuta el pipeline del core incorporado |
| **PostgreSQL** | Usuarios, trabajos, archivos, pasos, artefactos, solicitudes, trazabilidad y auditoría técnica |
| **Redis** | Cola de Celery |
| **Core sísmico** | Scripts incorporados en `core/` |
| **Workspace** | Archivos de entrada y salida de cada trabajo |

![Flujo de datos de RCS Web](img/flujo_datos.png "Flujo de datos: fuentes, adaptadores, catálogo canónico, pipeline y salidas persistentes")

## Puesta en marcha

### Requisitos

- Docker y Docker Compose.
- El código del core en `core/`.
- Los datos grandes del core en `core_data/`, instalados con
  `scripts/instalar_core_data.sh` o copiados desde una instalación existente.
- Los datos sísmicos externos y Cartopy en el host.
- El archivo `.env` configurado.

### Variables principales

| Variable | Uso | Valor por defecto |
|---|---|---|
| `DATABASE_URL` | Conexión SQLAlchemy | `postgresql+psycopg://rcs:rcs@db:5432/rcs` |
| `WORKSPACE_ROOT` | Carpeta de trabajos dentro del contenedor | `/workspace` |
| `RCS_CORE_PATH` | Código del core dentro del contenedor | `/app/core` |
| `RCS_CORE_DATA` | Datos grandes del core | `/app/core_data` |
| `DATOS_PATH` | Datos externos dentro del contenedor | `/data` |
| `CARTOPY_DATA_DIR` | Datos de Cartopy | `/data/cartopy` |
| `MAPS_MODE` | `auto`, `online` u `offline` | `auto` |
| `RCS_NOTIFICAR_REVISION_DEFAULT` | Preselección del correo en solicitudes de revisión (`0` = No) | `0` |
| `RCS_NOTIFICACION_MODO` | `correo` = aviso con informe adjunto; `plataforma` = enlace a la solicitud | `correo` |
| `RCS_NOTIFICACION_COPIAS_OBLIGATORIAS` | Exige las copias disponibles al notificar (`0` = optativas) | `0` |
| `RCS_NOTIFICACION_OBLIGATORIA` | Exige notificar al enviar una solicitud (`0` = se puede omitir) | `0` |
| `ADMIN_USERNAME` | Administrador inicial | `admin` |
| `ADMIN_PASSWORD` | Clave inicial del administrador | `admin` |

Esta tabla es un resumen de arranque. El listado completo, con el módulo y la
línea donde se define cada variable, está en el **Anexo D.1**.

Cambie `ADMIN_PASSWORD` antes de la primera puesta en marcha. `seed-admin`
solo crea el usuario si no existe; no cambia una clave existente.

### Arranque

```bash
docker compose up -d --build
docker compose ps
```

Las migraciones y el administrador inicial se ejecutan al iniciar el servicio
`web`:

```bash
docker compose exec web flask --app app db upgrade
docker compose exec web flask --app app seed-admin
```

La aplicación queda en `http://127.0.0.1:8000`.

## Servicios, puertos y volúmenes

| Servicio | Puerto host | Descripción |
|---|---|---|
| `web` | `8000` | Flask / Gunicorn |
| `db` | `5434` | PostgreSQL 16 |
| `redis` | `6380` | Redis |

| Volumen | Tipo | Contenido |
|---|---|---|
| `pgdata` | Volumen Docker | Datos de PostgreSQL |
| `redisdata` | Volumen Docker | Persistencia de Redis |
| `./workspace` | Bind mount | Archivos de los trabajos |
| `./core` | Bind mount en solo lectura | Código del core incorporado |
| `./core_data` | Bind mount en solo lectura | Datos grandes del core |

El servicio `web` monta además `./app`, `./tasks` y `./migrations`. El código
del core y sus datos grandes se montan en solo lectura desde `./core` y
`./core_data`.

## Almacenamiento

### Base de datos

- Contenedor: **`rcsweb-db`**.
- Imagen: **`postgres:16`**.
- Base de datos: **`rcs`**.
- Usuario: **`rcs`**.
- Puerto del host: **`127.0.0.1:5434`**.
- Volumen Docker: **`rcsweb_pgdata`**.
- Ruta física en el host:
  **`/var/lib/docker/volumes/rcsweb_pgdata/_data`**.
- Ruta dentro del contenedor:
  **`/var/lib/postgresql/data`**.

El volumen es un directorio de PostgreSQL, no un archivo `.db`. No se debe
editar ni copiar con la base encendida. Para inspeccionarlo:

```bash
sudo docker volume inspect rcsweb_pgdata
sudo ls -la /var/lib/docker/volumes/rcsweb_pgdata/_data
sudo du -sh /var/lib/docker/volumes/rcsweb_pgdata/_data
df -h /var/lib/docker
```

### Esquema relacional

RCS Web usa una base PostgreSQL 16 para el estado de la aplicación. La base
guarda usuarios, solicitudes, trabajos, archivos, pasos, artefactos, fuentes,
historial de trazabilidad y auditoría técnica; **no guarda los catálogos
sísmicos, los resultados ni los mapas**.
Esos archivos viven en el workspace de cada trabajo.

![Arquitectura de datos de RCS Web](img/esquema_bd.png "Arquitectura de datos: dominios, tablas y enlaces principales")

El diagrama general agrupa las tablas por dominio y muestra los enlaces
principales entre seguridad, trabajos, revisión, seguimiento de calidad,
catálogo canónico y señal. Las líneas continuas representan claves foráneas
físicas; las discontinuas indican tablas reservadas, archivos o vínculos
lógicos por `source_id` y `source_event_id`. Los detalles por dominio muestran
las columnas relevantes, PK/FK y cardinalidades:

![Esquema de trabajos, fuentes y seguridad](img/esquema_bd_trabajos.png "Esquema detallado de trabajos, fuentes, archivos y seguridad")

![Esquema de revisiones, notificaciones y calidad](img/esquema_bd_revisiones.png "Esquema detallado de solicitudes de revisión, notificaciones y seguimiento de calidad")

![Esquema de catálogo canónico y señal de picks](img/esquema_bd_senal_catalogos.png "Esquema detallado de catálogo canónico y señal de picks")

Los diagramas se regeneran con:

```bash
.venv/bin/python scripts/generar_esquema_bd.py
```

El script genera también `flujo_datos.png` y `esquema_workspace.png`, y cubre
todas las tablas activas de `app/models`. `DIAGRAMAS_DETALLE` mantiene la
correspondencia entre cada tabla y su diagrama para evitar que el esquema
gráfico quede desactualizado.

#### Grupos de tablas

| Grupo | Tablas | Función |
|---|---|---|
| Seguridad | `users`, `user_roles`, `user_analyst_aliases`, `audit_log` | Cuentas, roles, alias de analista y registro técnico de acciones |
| Trazabilidad | `user_history`, `review_request_history` | Historial de negocio de cuentas y solicitudes de revisión |
| Seguimiento de calidad | `event_cases`, `event_case_episodes`, `event_case_observations` | Casos persistentes por evento revisado, sus episodios de solicitud y verificaciones posteriores |
| Solicitudes | `catalog_requests`, `catalog_request_files`, `catalog_request_sources` | Pedidos de catálogos, archivos asociados y fuentes directas |
| Trabajos | `jobs`, `job_files`, `job_sources`, `job_source_capabilities`, `job_steps`, `job_artifacts` | Ejecución, insumos, fuentes, capacidades, pasos y descargas |
| Revisión | `event_review_requests`, `review_requests`, `review_request_cc_recipients`, `review_request_events`, `review_request_event_waveforms`, `review_request_notifications`, `review_request_notification_recipients` | Solicitudes de revisión: histórico por evento, flujo vigente, copias, disponibilidad de ondas y trazabilidad normalizada de notificaciones y destinatarios |
| Catálogo canónico reservado | `catalog_events`, `stations`, `arrivals`, `waveform_availability` | Esquema futuro; en esta versión los eventos, arribos y estaciones se guardan en archivos JSONL del workspace |
| Señal de picks | `picks_signal_results`, `picks_signal_runs`, `picks_signal_run_items` | Resultados persistentes y corridas del análisis de señal |
| Migraciones | `alembic_version` | Revisión aplicada por Alembic |

La relación de propiedad es `jobs.created_by_id → users.id`. Los trabajos
creados por solicitud usan el usuario que hizo la solicitud. Los trabajos sin
creador (datos antiguos o de demostración) solo los ven administradores y
supervisores.

#### Relaciones y borrado

| Tabla hija / campo | Tabla padre | Cardinalidad | Al borrar |
|---|---|---|---|
| `catalog_requests.requested_by_id` | `users` | N:1 | `SET NULL` |
| `user_roles.user_id` | `users` | N:1 | `CASCADE` |
| `user_analyst_aliases.user_id` | `users` | N:1 | `CASCADE` |
| `user_history.user_id` | `users` | N:1 | `SET NULL` |
| `user_history.actor_id` | `users` | N:1 | `SET NULL` |
| `review_request_history.actor_id` | `users` | N:1 | `SET NULL` |
| `jobs.created_by_id` | `users` | N:1 | `SET NULL` |
| `audit_log.user_id` | `users` | N:1 | `SET NULL` |
| `catalog_request_files.request_id` | `catalog_requests` | N:1 | `CASCADE` |
| `catalog_request_sources.request_id` | `catalog_requests` | N:1 | `CASCADE` |
| `jobs.catalog_request_id` | `catalog_requests` | N:1 | `SET NULL` |
| `job_sources.catalog_file_id` | `catalog_request_files` | N:1 | `SET NULL` |
| `job_files.job_id` | `jobs` | N:1 | `CASCADE` |
| `job_sources.job_id` | `jobs` | N:1 | `CASCADE` |
| `job_source_capabilities.job_source_id` | `job_sources` | N:1 | `CASCADE` |
| `job_steps.job_id` | `jobs` | N:1 | `CASCADE` |
| `job_artifacts.job_id` | `jobs` | N:1 | `CASCADE` |
| `event_review_requests.job_id` | `jobs` | N:1 | `CASCADE` |
| `event_review_requests.requested_by_id` | `users` | N:1 | `SET NULL` |
| `review_requests.job_id` | `jobs` | N:1 | `CASCADE` |
| `review_requests.created_by_id` | `users` | N:1 | `SET NULL` |
| `review_requests.assigned_to_id` | `users` | N:1 | `SET NULL` |
| `review_request_cc_recipients.request_id` | `review_requests` | N:1 | `CASCADE` |
| `review_request_notifications.request_id` | `review_requests` | N:1 | `CASCADE` |
| `review_request_notifications.sender_id` | `users` | N:1 | `SET NULL` |
| `review_request_notification_recipients.notification_id` | `review_request_notifications` | N:1 | `CASCADE` |
| `review_request_notification_recipients.user_id` | `users` | N:1 | `SET NULL` |
| `review_request_events.request_id` | `review_requests` | N:1 | `CASCADE` |
| `review_request_event_waveforms.event_id` | `review_request_events` | 1:1 | `CASCADE` |
| `event_case_episodes.case_id` | `event_cases` | N:1 | `CASCADE` |
| `event_case_episodes.created_by_id` | `users` | N:1 | `SET NULL` |
| `event_case_episodes.assigned_to_id` | `users` | N:1 | `SET NULL` |
| `event_case_observations.case_id` | `event_cases` | N:1 | `CASCADE` |
| `event_case_observations.episode_id` | `event_case_episodes` | N:1 | `CASCADE` |
| `catalog_events.job_id` | `jobs` | N:1 | `CASCADE` |
| `stations.job_id` | `jobs` | N:1 | `CASCADE` |
| `arrivals.job_id` | `jobs` | N:1 | `CASCADE` |
| `waveform_availability.job_id` | `jobs` | N:1 | `CASCADE` |

Al eliminar un trabajo con `catalog_request_id`, `eliminar_trabajo()` marca
`catalog_requests.job_deleted_at` antes de borrar el trabajo. La solicitud se
conserva como historial. Si se crea un trabajo nuevo desde la misma solicitud,
`acquisition` limpia esa marca.

En la interfaz, `_estado_inicial()` traduce el estado de descarga y
`_estado_final()` decide entre «Trabajo vigente», «Trabajo eliminado»,
«Preparando trabajo» y «Sin trabajo». El listado y el detalle muestran ambos
estados por separado; la fecha de `job_deleted_at` aparece en la columna
**Eliminado** y en el detalle.

`catalog_events`, `stations`, `arrivals` y `waveform_availability` no tienen
claves foráneas hacia `job_sources`: `source_id` y `event_id` son claves
lógicas del catálogo canónico.

#### Diccionario de tablas

##### `users`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `username` | String(80) | No | UNIQUE | Nombre de acceso |
| `email` | String(255) | Sí | UNIQUE, IDX | Correo para notificar solicitudes de revisión |
| `password_hash` | String(255) | No | — | Hash de la contraseña |
| `role` | String(32) | No | — | Rol principal/legado; la autorización usa `user_roles` |
| `analyst_code` | String(80) | Sí | — | Código corto de analista |
| `active` | Boolean | No | — | Cuenta habilitada |
| `created_at` | DateTime(tz) | No | — | Fecha de creación |

##### `user_roles`

Roles efectivos de cada usuario. Un usuario puede tener más de uno y sus
permisos son la unión de todos.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `user_id` | Integer | No | PK, FK → `users.id` | Usuario |
| `role` | String(32) | No | PK, IDX | `admin`, `supervisor`, `analista`, `observador` o `catalogos` |

Restricción: `PRIMARY KEY (user_id, role)`.

##### `user_analyst_aliases`

Alias atómicos de analista de cada usuario. La propiedad Python
`User.analyst_aliases` mantiene la API de texto separado por comas o punto y
coma: devuelve los alias unidos con `, ` y, al asignarla, reemplaza las filas
reutilizando las que ya comparten clave natural.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `user_id` | Integer | No | FK → `users.id`, IDX | Usuario |
| `alias` | String(255) | No | UNIQUE (`user_id`, `alias`) | Alias atómico |
| `orden` | Integer | No | — | Orden de presentación |

Restricción: `UNIQUE (user_id, alias)`.

##### `audit_log`

Registro técnico de acciones del sistema y del worker. Su consulta
(`/admin/auditoria`) está restringida exclusivamente al rol `admin`; no se usa
como historial de negocio.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `user_id` | Integer | Sí | FK → `users.id` | Usuario que ejecutó la acción |
| `action` | String(64) | No | IDX | Acción registrada |
| `entity` | String(80) | Sí | — | Entidad afectada |
| `meta` | JSON | Sí | — | Datos adicionales |
| `created_at` | DateTime(tz) | No | IDX | Fecha de la acción |

##### `user_history`

Historial de negocio de cuentas de usuario, visible solo para `admin`.
Registra creación, cambios de roles/estado/código/alias/correo y
restablecimiento de contraseña, sin guardar contraseñas ni hashes.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `user_id` | Integer | Sí | FK → `users.id`, IDX | Usuario afectado |
| `username` | String(80) | No | — | Nombre de usuario al momento del evento |
| `action` | String(64) | No | IDX | `user.create`, `user.update` o `user.password_reset` |
| `actor_id` | Integer | Sí | FK → `users.id`, IDX | Usuario que ejecutó el cambio |
| `actor_username` | String(80) | Sí | — | Nombre del actor al momento del evento |
| `meta` | JSON | Sí | — | Estado anterior y posterior, origen y detalle |
| `created_at` | DateTime(tz) | No | IDX | Fecha del cambio |

##### `review_request_history`

Historial de negocio de solicitudes de revisión, visible solo para usuarios
con rol `supervisor` (un usuario con ese rol entre sus roles compuestos
accede). Conserva `request_id` como copia estable sin clave foránea, por lo
que el historial permanece después de eliminar la solicitud.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `request_id` | Integer | No | IDX | Identificador de la solicitud, conservado tras eliminarla |
| `job_id` | String(36) | Sí | — | Trabajo asociado |
| `source_id` | String(64) | Sí | — | Fuente de los eventos |
| `action` | String(64) | No | IDX | Acción del ciclo de vida (`revision.crear`, `revision.enviar`, etc.) |
| `status` | String(20) | Sí | — | Estado de la solicitud al ocurrir el evento |
| `actor_id` | Integer | Sí | FK → `users.id`, IDX | Usuario que ejecutó la acción |
| `actor_username` | String(80) | Sí | — | Nombre del actor al momento del evento |
| `meta` | JSON | Sí | — | Detalle de la acción, como destinatarios o cambios de cierre |
| `created_at` | DateTime(tz) | No | IDX | Fecha del evento |

##### `event_cases`

Caso persistente de un evento revisado a través de distintos trabajos. Guarda
la identidad estable disponible: fuente local + `source_event_id` cuando existe,
o una huella del snapshot publicado como respaldo para eventos sin contraparte
local.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `source_id` | String(64) | No | IDX | Fuente original de la solicitud |
| `local_source_id` | String(64) | Sí | IDX | Fuente local relacionada |
| `local_source_event_id` | String(128) | Sí | IDX, UNIQUE parcial | `source_event_id` local estable |
| `fingerprint` | String(64) | Sí | IDX | Huella del snapshot publicado de respaldo |
| `event_time` | String(32) | No | — | Fecha y hora del snapshot inicial |
| `latitude` | Float | Sí | — | Latitud del snapshot inicial |
| `longitude` | Float | Sí | — | Longitud del snapshot inicial |
| `depth_km` | Float | Sí | — | Profundidad del snapshot inicial |
| `magnitude` | Float | Sí | — | Magnitud del snapshot inicial |
| `original_analyst` | String(80) | No | — | Analista original del catálogo |
| `snapshot` | JSON | Sí | — | Snapshot normalizado del evento |
| `status` | String(24) | No | — | Estado general del caso |
| `created_at` | DateTime(tz) | No | — | Creación |
| `updated_at` | DateTime(tz) | No | — | Última actualización |

Restricción: `UNIQUE (local_source_id, local_source_event_id)`.

##### `event_case_episodes`

Episodio de revisión de un caso, asociado a una solicitud histórica. Conserva
`request_id` y `request_event_id` como referencias estables aunque la solicitud
o sus eventos se eliminen.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `case_id` | Integer | No | FK → `event_cases.id`, IDX | Caso |
| `request_id` | Integer | No | IDX | Solicitud de revisión |
| `request_event_id` | Integer | No | UNIQUE (`request_id`, `request_event_id`) | Evento de la solicitud |
| `job_id` | String(36) | Sí | IDX | Trabajo origen |
| `source_id` | String(64) | No | — | Fuente revisada |
| `event_time` | String(32) | No | — | Fecha y hora del evento |
| `latitude` | Float | Sí | — | Latitud |
| `longitude` | Float | Sí | — | Longitud |
| `depth_km` | Float | Sí | — | Profundidad |
| `magnitude` | Float | Sí | — | Magnitud |
| `analyst` | String(80) | No | — | Analista original |
| `created_by_id` | Integer | Sí | FK → `users.id`, IDX | Usuario solicitante |
| `created_by_username` | String(80) | Sí | — | Nombre del solicitante |
| `assigned_to_id` | Integer | Sí | FK → `users.id`, IDX | Analista asignado |
| `assigned_to_username` | String(80) | Sí | — | Nombre del analista asignado |
| `request_status` | String(20) | Sí | — | Estado de la solicitud |
| `episode_status` | String(24) | No | — | Estado del episodio: `abierto`, `pendiente_verificacion`, `confirmado`, `discrepancia` o `no_verificable` |
| `reported_outcome` | String(24) | Sí | — | Resultado informado: `actualizado`, `despublicado`, `sin_cambios` u `otro` |
| `reported_parameters_changed` | Boolean | No | — | Campo informado de cambios de parámetros |
| `reported_unpublished` | Boolean | No | — | Campo informado de despublicación |
| `reported_updated_url` | String(1000) | Sí | — | URL actualizada informada |
| `reported_observation` | Text | Sí | — | Observación del revisor |
| `request_closing_note` | Text | Sí | — | Antecedentes de cierre de la solicitud |
| `snapshot` | JSON | Sí | — | Snapshot del evento al abrir el episodio |
| `opened_at` | DateTime(tz) | Sí | — | Fecha de apertura de la solicitud |
| `notified_at` | DateTime(tz) | Sí | — | Fecha de notificación |
| `closed_at` | DateTime(tz) | Sí | — | Fecha de cierre |
| `created_at` | DateTime(tz) | No | — | Creación |
| `updated_at` | DateTime(tz) | No | — | Última actualización |

Restricción: `UNIQUE (request_id, request_event_id)`.

##### `event_case_observations`

Resultado de verificar un caso contra un trabajo posterior. Guarda el snapshot
anterior, el observado, los cambios y la evidencia de emparejamiento.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `case_id` | Integer | No | FK → `event_cases.id`, IDX | Caso |
| `episode_id` | Integer | No | FK → `event_case_episodes.id`, IDX | Episodio verificado |
| `job_id` | String(36) | No | IDX | Trabajo que verifica |
| `verification_job_created_at` | DateTime(tz) | Sí | — | Fecha de creación del trabajo que verifica |
| `matched_method` | String(32) | Sí | — | Método de emparejamiento usado |
| `observed_status` | String(24) | No | — | Estado observado en el catálogo nuevo |
| `verification_status` | String(24) | No | — | Resultado de contrastar lo observado con lo informado |
| `before_snapshot` | JSON | Sí | — | Snapshot anterior del evento |
| `observed_snapshot` | JSON | Sí | — | Snapshot observado en el trabajo nuevo |
| `changes` | JSON | Sí | — | Diferencias detectadas |
| `evidence` | JSON | Sí | — | Evidencia del emparejamiento y cobertura |
| `observed_at` | DateTime(tz) | No | — | Fecha de la observación |
| `created_at` | DateTime(tz) | No | — | Creación |

Restricción: `UNIQUE (episode_id, job_id)`.

##### `catalog_requests`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | String(36) | No | PK | UUID de la solicitud |
| `mode` | String(16) | No | — | `upload` o `ssh` |
| `period_start` | DateTime(tz) | Sí | — | Inicio del período solicitado |
| `period_end` | DateTime(tz) | Sí | — | Fin del período solicitado |
| `status` | String(20) | No | IDX | Estado de la solicitud |
| `progress` | Integer | No | — | Porcentaje de avance |
| `current_step` | String(80) | Sí | — | Paso actual |
| `primary_source` | String(32) | Sí | — | Fuente principal |
| `station_radius_km` | Integer | Sí | — | Radio de estaciones |
| `requested_by_id` | Integer | Sí | FK → `users.id` | Usuario solicitante |
| `server` | String(255) | Sí | — | Servidor SSH |
| `remote_user` | String(80) | Sí | — | Usuario remoto |
| `created_at` | DateTime(tz) | No | IDX | Fecha de creación |
| `started_at` | DateTime(tz) | Sí | — | Inicio de ejecución |
| `finished_at` | DateTime(tz) | Sí | — | Fin de ejecución |
| `job_deleted_at` | DateTime(tz) | Sí | — | Fecha en que se eliminó el trabajo asociado |
| `error` | Text | Sí | — | Error, si corresponde |

##### `catalog_request_files`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `request_id` | String(36) | No | FK → `catalog_requests.id`, IDX | Solicitud asociada |
| `kind` | String(32) | No | — | Tipo de catálogo |
| `format` | String(32) | No | — | Formato efectivo |
| `display_name` | String(80) | Sí | — | Nombre visible del catálogo |
| `progress` | Integer | No | — | Avance de la extracción, 0–100 |
| `status` | String(20) | No | — | Estado del archivo |
| `stored_path` | String(255) | Sí | — | Ruta de almacenamiento |
| `original_name` | String(255) | Sí | — | Nombre original |
| `size` | Integer | No | — | Tamaño en bytes |
| `sha256` | String(64) | Sí | IDX | Huella del archivo |
| `message` | Text | Sí | — | Mensaje de error o validación |

##### `catalog_request_sources`

Fuentes directas sin archivo asociadas a una solicitud, como Central. La
propiedad Python `CatalogRequest.direct_sources` expone y asigna la lista de
diccionarios `{id, alias, format}` compatible con la API anterior.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `request_id` | String(36) | No | FK → `catalog_requests.id`, IDX | Solicitud asociada |
| `source_id` | String(64) | No | UNIQUE (`request_id`, `source_id`) | Identificador de la fuente |
| `alias` | String(80) | No | — | Nombre visible |
| `formato` | String(32) | No | — | Formato de la fuente |
| `orden` | Integer | No | — | Orden de presentación |

Restricción: `UNIQUE (request_id, source_id)`.

##### `jobs`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | String(36) | No | PK | UUID del trabajo |
| `period_start` | DateTime(tz) | Sí | — | Inicio del período |
| `period_end` | DateTime(tz) | Sí | — | Fin del período |
| `status` | String(20) | No | IDX | Estado del trabajo |
| `progress` | Integer | No | — | Porcentaje de avance |
| `current_step` | String(80) | Sí | — | Paso actual |
| `station_radius_km` | Integer | Sí | — | Radio de estaciones |
| `created_by_id` | Integer | Sí | FK → `users.id` | Creador |
| `created_at` | DateTime(tz) | No | IDX | Fecha de creación |
| `started_at` | DateTime(tz) | Sí | — | Inicio de ejecución |
| `finished_at` | DateTime(tz) | Sí | — | Fin de ejecución |
| `error` | Text | Sí | — | Error, si corresponde |
| `origin` | String(16) | No | — | `ssh`; `upload` solo en trabajos históricos |
| `catalog_request_id` | String(36) | Sí | FK → `catalog_requests.id` | Solicitud de origen |

##### `job_files`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `kind` | String(32) | No | — | `seisan`, `eventquery` o `seiscomp` |
| `original_name` | String(255) | No | — | Nombre original |
| `stored_name` | String(255) | No | — | Nombre almacenado |
| `size` | Integer | No | — | Tamaño en bytes |
| `sha256` | String(64) | Sí | IDX | Huella del archivo |
| `uploaded_at` | DateTime(tz) | No | — | Fecha de carga |

##### `job_sources`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `kind` | String(64) | No | UNIQUE (`job_id`, `kind`) | Código de la fuente |
| `alias` | String(80) | No | — | Nombre visible |
| `format` | String(32) | No | — | Formato efectivo |
| `role` | String(24) | No | — | `local_principal` o `local_secundaria` |
| `priority` | Integer | No | — | Prioridad de la fuente |
| `status` | String(20) | No | — | `ok` o `error` |
| `message` | Text | Sí | — | Detalle del error |
| `catalog_file_id` | Integer | Sí | FK → `catalog_request_files.id` | Archivo de origen |

##### `job_source_capabilities`

Capacidades atómicas declaradas por una fuente del trabajo. La propiedad
Python `JobSource.capabilities` devuelve una lista o `None` y acepta listas,
diccionarios o texto al asignarse.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_source_id` | Integer | No | FK → `job_sources.id`, IDX | Fuente del trabajo |
| `capability` | String(64) | No | UNIQUE (`job_source_id`, `capability`) | Capacidad declarada |
| `orden` | Integer | No | — | Orden de presentación |

Restricción: `UNIQUE (job_source_id, capability)`.

##### `job_steps`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `orden` | Integer | No | — | Orden de ejecución |
| `script` | String(120) | No | — | Script ejecutado |
| `status` | String(20) | No | — | Estado del paso |
| `exit_code` | Integer | Sí | — | Código de salida |
| `started_at` | DateTime(tz) | Sí | — | Inicio |
| `finished_at` | DateTime(tz) | Sí | — | Fin |
| `log_path` | String(255) | Sí | — | Ruta del registro |

##### `job_artifacts`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `tipo` | String(48) | No | — | Tipo de artefacto |
| `ruta` | String(255) | No | — | Ruta relativa al workspace |
| `mime` | String(80) | Sí | — | Tipo MIME |
| `size` | Integer | No | — | Tamaño en bytes |

##### `event_review_requests`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `source_id` | String(64) | No | IDX | Fuente local del evento |
| `event_id` | String(128) | No | IDX | Identificador canónico del evento |
| `source_event_id` | String(128) | No | — | Identificador estable en la fuente |
| `requested_by_id` | Integer | Sí | FK → `users.id` | Usuario que solicitó la revisión |
| `note` | Text | Sí | — | Nota de la solicitud |
| `status` | String(20) | No | — | Estado de la solicitud |
| `created_at` | DateTime(tz) | No | IDX | Fecha de la solicitud |

Restricción: `UNIQUE (job_id, source_id, event_id)`.

##### `review_requests`

Solicitud vigente: agrupa varios eventos de un mismo analista y adjunta el
informe generado.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `source_id` | String(64) | No | IDX | Fuente local de los eventos |
| `created_by_id` | Integer | Sí | FK → `users.id`, IDX | Usuario que solicitó la revisión |
| `assigned_to_id` | Integer | Sí | FK → `users.id`, IDX | Analista asignado |
| `status` | String(20) | No | IDX | `borrador`, `notificada`, `en_proceso` o `cerrada` |
| `note` | Text | Sí | — | Nota del creador |
| `report_path` | String(255) | Sí | — | Ruta del informe relativa al workspace |
| `report_name` | String(255) | Sí | — | Nombre de descarga del informe |
| `report_format` | String(8) | No | — | `pdf` o `docx` |
| `notified_at` | DateTime(tz) | No | IDX | Elaboración del borrador; se actualiza al enviar |
| `accepted_at` | DateTime(tz) | Sí | — | Fecha de aceptación |
| `closed_at` | DateTime(tz) | Sí | — | Fecha de cierre |
| `closing_note` | Text | Sí | — | Antecedentes escritos al cerrar |
| `email_to` | String(255) | Sí | — | Destinatario usado para la notificación |
| `email_sent_at` | DateTime(tz) | Sí | — | Fecha de envío del correo |
| `email_skipped` | Boolean | No | `false` | La solicitud se creó sin enviar correo |
| `email_error` | Text | Sí | — | Último error de envío |
| `evidence_path` | String(255) | Sí | — | Ruta de la evidencia relativa al workspace |
| `evidence_name` | String(255) | Sí | — | Nombre original de la evidencia |
| `evidence_size` | Integer | Sí | — | Tamaño en bytes |
| `evidence_sha256` | String(64) | Sí | — | SHA-256 del archivo |
| `evidence_uploaded_at` | DateTime(tz) | Sí | — | Fecha de carga de la evidencia |
| `created_at` | DateTime(tz) | No | — | Fecha de creación |

##### `review_request_cc_recipients`

Destinatarios individuales en copia de una solicitud de revisión. La propiedad
Python `ReviewRequest.email_cc` mantiene la API de texto separado por comas o
punto y coma, deduplicando por correo sin distinguir mayúsculas y reutilizando
las filas existentes al actualizar.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `request_id` | Integer | No | FK → `review_requests.id`, IDX | Solicitud asociada |
| `email` | String(255) | No | UNIQUE (`request_id`, `email`) | Correo en copia |
| `orden` | Integer | No | — | Orden de presentación |

Restricción: `UNIQUE (request_id, email)`.

##### `review_request_notifications`

Trazabilidad normalizada de cada intento de notificación de una solicitud.
El estado vigente de la solicitud no se replica aquí: se consulta en
`review_requests.status`.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `request_id` | Integer | No | FK → `review_requests.id`, IDX | Solicitud notificada |
| `sender_id` | Integer | Sí | FK → `users.id`, IDX | Revisor que realizó el envío |
| `channel` | String(20) | No | — | `correo` o `plataforma` |
| `status` | String(20) | No | IDX | `enviado`, `omitido` o `error` |
| `attach_report` | Boolean | No | — | Si se adjuntó el informe |
| `message_id` | String(255) | Sí | — | `Message-ID` del correo enviado |
| `sent_at` | DateTime(tz) | Sí | — | Fecha/hora de envío efectivo |
| `error` | Text | Sí | — | Motivo del error u omisión |
| `created_at` | DateTime(tz) | No | — | Registro del intento |

##### `review_request_notification_recipients`

Destinatarios individuales de cada notificación, normalizados para no guardar
listas de correos en una sola columna.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `notification_id` | Integer | No | FK → `review_request_notifications.id`, IDX | Notificación |
| `user_id` | Integer | Sí | FK → `users.id`, IDX | Usuario si el correo coincide con una cuenta |
| `email` | String(255) | No | UNIQUE (`notification_id`, `kind`, `email`) | Correo usado en el envío |
| `kind` | String(8) | No | — | `to`, `cc` o `bcc` |
| `created_at` | DateTime(tz) | No | — | Fecha de registro |

##### `review_request_events`

Eventos incluidos en cada solicitud, con la foto de los datos usados en el
informe.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `request_id` | Integer | No | FK → `review_requests.id`, IDX | Solicitud |
| `source_id` | String(64) | No | IDX | Fuente del evento |
| `event_id` | String(128) | No | IDX | Identificador canónico |
| `source_event_id` | String(128) | No | — | Identificador de la fuente |
| `fila_catalogo` | Integer | Sí | — | Fila del catálogo para el enlace al detalle |
| `event_time` | String(32) | No | — | Fecha y hora mostradas |
| `latitude` | Float | Sí | — | Latitud |
| `longitude` | Float | Sí | — | Longitud |
| `depth_km` | Float | Sí | — | Profundidad |
| `magnitude` | Float | Sí | — | Magnitud |
| `magnitude_type` | String(16) | No | — | Tipo de magnitud |
| `analyst` | String(80) | No | — | Analista de la fuente |
| `priority` | String(20) | No | — | Prioridad calculada |
| `motive` | String(20) | No | — | Motivo del evento |
| `parameters_changed` | Boolean | No | — | El evento cambió sus parámetros |
| `unpublished` | Boolean | No | — | El evento se despublicó |
| `updated_url` | String(1000) | Sí | — | URL actualizada del evento |
| `observation` | Text | Sí | — | Observación del analista para el evento |

Restricción: `UNIQUE (request_id, source_id, event_id)`.

##### `review_request_event_waveforms`

Resumen 1:1 de disponibilidad de formas de onda consultado al crear el evento
de la solicitud. La propiedad Python `ReviewRequestEvent.ondas` devuelve el
diccionario `{consultadas, disponibles, sin_datos, consultado_en}` o `None` y
actualiza la fila existente.

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `event_id` | Integer | No | PK, FK → `review_request_events.id` | Evento de la solicitud |
| `disponibles` | Integer | No | — | Ondas disponibles sin usar |
| `consultadas` | Integer | No | — | Ondas consultadas |
| `sin_datos` | Integer | No | — | Consultas sin datos |
| `consultado_en` | String(64) | No | — | Marca de la última consulta |

##### `alembic_version`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `version_num` | String(32) | No | PK | Revisión de Alembic aplicada |

#### Tablas canónicas reservadas

Las cuatro tablas siguientes existen por migración, pero el pipeline actual no
las llena. Se documentan para que el esquema quede completo y para futuras
extensiones de la app.

##### `catalog_events`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `source_id` | String(64) | No | IDX | Fuente lógica |
| `event_id` | String(128) | No | IDX | Identificador en la fuente |
| `event_time` | DateTime(tz) | Sí | — | Fecha y hora |
| `latitude` | Float | Sí | — | Latitud |
| `longitude` | Float | Sí | — | Longitud |
| `depth_km` | Float | Sí | — | Profundidad |
| `magnitude` | Float | Sí | — | Magnitud |
| `magnitude_type` | String(16) | No | — | Tipo de magnitud |
| `agency` | String(80) | No | — | Agencia |
| `analyst` | String(80) | No | — | Analista |
| `status` | String(32) | No | — | `published` o `reported` |
| `is_preferred` | Boolean | No | — | Solución preferida |
| `is_published` | Boolean | No | — | Publicado en Eventquery |
| `raw` | JSON | Sí | — | Registro original |

Restricción: `UNIQUE (job_id, source_id, event_id)`.

##### `stations`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `source_id` | String(64) | No | IDX | Fuente lógica |
| `network` | String(16) | No | — | Red |
| `station` | String(16) | No | — | Estación |
| `location` | String(16) | No | — | Localización |
| `channel` | String(16) | No | — | Canal |
| `latitude` | Float | Sí | — | Latitud |
| `longitude` | Float | Sí | — | Longitud |
| `elevation_m` | Float | Sí | — | Elevación |
| `depth_m` | Float | Sí | — | Profundidad |
| `start_time` | DateTime(tz) | Sí | — | Inicio de operación |
| `end_time` | DateTime(tz) | Sí | — | Fin de operación |
| `sample_rate` | Float | Sí | — | Frecuencia de muestreo |
| `response` | Text | Sí | — | Respuesta instrumental |
| `status` | String(32) | No | — | Estado |

##### `arrivals`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `source_id` | String(64) | No | IDX | Fuente lógica |
| `event_id` | String(128) | No | IDX | Evento lógico |
| `origin_id` | String(128) | No | — | Origen lógico |
| `network` | String(16) | No | — | Red |
| `station` | String(16) | No | — | Estación |
| `location` | String(16) | No | — | Localización |
| `channel` | String(16) | No | — | Canal |
| `phase` | String(16) | No | — | Fase |
| `pick_time` | DateTime(tz) | Sí | — | Instante del pick |
| `pick_status` | String(16) | No | — | `manual` o `automatic` |
| `is_used_in_solution` | Boolean | Sí | — | Usado en la solución |
| `weight` | Float | Sí | — | Peso |
| `polarity` | String(16) | No | — | Polaridad |
| `residual` | Float | Sí | — | Residuo |
| `distance_km` | Float | Sí | — | Distancia |
| `azimuth` | Float | Sí | — | Azimut |
| `snr` | Float | Sí | — | Relación señal/ruido |
| `qc` | String(32) | No | — | Control de calidad |
| `picker_probability` | Float | Sí | — | Probabilidad del picker |

##### `waveform_availability`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `source_id` | String(64) | No | IDX | Fuente lógica |
| `event_id` | String(128) | No | IDX | Evento lógico |
| `network` | String(16) | No | — | Red |
| `station` | String(16) | No | — | Estación |
| `location` | String(16) | No | — | Localización |
| `channel` | String(16) | No | — | Canal |
| `window_start` | DateTime(tz) | Sí | — | Inicio de ventana |
| `window_end` | DateTime(tz) | Sí | — | Fin de ventana |
| `status` | String(20) | No | — | Estado de disponibilidad |
| `source` | String(32) | No | — | Origen del chequeo |
| `coverage_from` | DateTime(tz) | Sí | — | Inicio de cobertura |
| `coverage_to` | DateTime(tz) | Sí | — | Fin de cobertura |
| `checked_at` | DateTime(tz) | Sí | — | Fecha del chequeo |
| `error` | Text | Sí | — | Error |

##### `picks_signal_results`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | String(36) | No | PK | Identificador |
| `source_id` | String(64) | No | IDX | Fuente lógica |
| `event_id` | String(160) | No | IDX | Evento lógico |
| `fingerprint` | String(64) | No | IDX | Huella del evento y candidatas |
| `rule_version` | String(64) | No | IDX | Huella de los parámetros de la regla |
| `estado` | String(24) | No | IDX | `analizado`, `sin_datos` o `sin_candidatas` |
| `senal_n` | Integer | No | — | Estaciones con señal clara |
| `senal_estaciones` | Text | No | — | Estaciones y bandas confirmadas |
| `detalle` | JSON | Sí | — | Detalle por estación y banda |
| `error` | Text | Sí | — | Error del análisis |
| `analizado_en` | DateTime(tz) | Sí | — | Fecha del análisis (UTC) |
| `actualizado_en` | DateTime(tz) | No | — | Última actualización (UTC) |

##### `picks_signal_runs`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | String(36) | No | PK | Identificador |
| `job_id` | String(36) | No | FK → `jobs.id`, IDX | Trabajo asociado |
| `source_id` | String(64) | No | IDX | Fuente lógica |
| `status` | String(24) | No | IDX | `queued`, `running`, `paused`, `done`, `cancelled` o `error` |
| `scope` | String(24) | No | — | `todos` o `seleccionados` |
| `total` | Integer | No | — | Eventos de la corrida |
| `processed` | Integer | No | — | Eventos terminados o con error |
| `con_senal` | Integer | No | — | Eventos con señal clara |
| `sin_senal` | Integer | No | — | Eventos sin señal clara |
| `sin_datos` | Integer | No | — | Eventos sin datos |
| `errores` | Integer | No | — | Eventos con error |
| `batch_size` | Integer | No | — | Eventos por lote |
| `current_event` | String(160) | No | — | Evento en curso |
| `message` | Text | Sí | — | Mensaje de estado |
| `created_by_id` | Integer | Sí | FK → `users.id` | Usuario que inició |
| `created_at` | DateTime(tz) | No | IDX | Creación |
| `started_at` | DateTime(tz) | Sí | — | Inicio |
| `updated_at` | DateTime(tz) | No | — | Última actualización |
| `finished_at` | DateTime(tz) | Sí | — | Término o cancelación |

##### `picks_signal_run_items`

| Columna | Tipo | Nulo | Clave / índice | Descripción |
|---|---|:---:|---|---|
| `id` | Integer | No | PK | Identificador |
| `run_id` | String(36) | No | FK → `picks_signal_runs.id`, IDX | Corrida |
| `event_id` | String(160) | No | IDX | Evento lógico |
| `position` | Integer | No | — | Orden dentro de la corrida |
| `status` | String(24) | No | IDX | `pending`, `running`, `done` o `error` |
| `error` | Text | Sí | — | Error del evento |
| `analyzed_at` | DateTime(tz) | Sí | — | Fecha de análisis |

#### Estados usados

| Campo | Valores |
|---|---|
| `jobs.status` | `draft`, `queued`, `running`, `cancelling`, `cancelled`, `done`, `failed` |
| `catalog_requests.status` | `draft`, `queued`, `running`, `partial`, `done`, `failed`, `cancelled` |
| `catalog_request_files.status` | `pending`, `downloading`, `ok`, `error` |
| `job_sources.status` | `ok`, `error` |
| `job_steps.status` | `pending`, `running`, `skipped`, `done`, `failed`; `skipped` muestra el motivo (`sin excluidos` o `no aplica`) |
| `waveform_availability.status` | `not_checked` y estados de la extensión |

#### Índices y restricciones

| Tabla | Índice o restricción |
|---|---|
| `users` | `UNIQUE (username)` |
| `user_roles` | `PK (user_id, role)`, `IDX (role)` |
| `user_analyst_aliases` | `UNIQUE (user_id, alias)`, `IDX (user_id)` |
| `user_history` | `IDX (user_id)`, `IDX (action)`, `IDX (actor_id)`, `IDX (created_at)` |
| `review_request_history` | `IDX (request_id)`, `IDX (action)`, `IDX (actor_id)`, `IDX (created_at)` |
| `event_cases` | `UNIQUE (local_source_id, local_source_event_id)`, `IDX (source_id)`, `IDX (local_source_id)`, `IDX (local_source_event_id)`, `IDX (fingerprint)` |
| `event_case_episodes` | `UNIQUE (request_id, request_event_id)`, `IDX (case_id)`, `IDX (request_id)`, `IDX (job_id)`, `IDX (created_by_id)`, `IDX (assigned_to_id)` |
| `event_case_observations` | `UNIQUE (episode_id, job_id)`, `IDX (case_id)`, `IDX (episode_id)`, `IDX (job_id)` |
| `catalog_requests` | `IDX (status)`, `IDX (created_at)` |
| `catalog_request_files` | `IDX (request_id)`, `IDX (sha256)` |
| `catalog_request_sources` | `UNIQUE (request_id, source_id)`, `IDX (request_id)` |
| `jobs` | `IDX (status)`, `IDX (created_at)` |
| `job_files` | `IDX (job_id)`, `IDX (sha256)` |
| `job_sources` | `UNIQUE (job_id, kind)`, `IDX (job_id)` |
| `job_source_capabilities` | `UNIQUE (job_source_id, capability)`, `IDX (job_source_id)` |
| `job_steps` | `IDX (job_id)` |
| `job_artifacts` | `IDX (job_id)` |
| `event_review_requests` | `UNIQUE (job_id, source_id, event_id)`, `IDX (job_id)`, `IDX (source_id)`, `IDX (event_id)`, `IDX (created_at)` |
| `review_requests` | `IDX (job_id)`, `IDX (source_id)`, `IDX (created_by_id)`, `IDX (assigned_to_id)`, `IDX (status)`, `IDX (notified_at)` |
| `review_request_cc_recipients` | `UNIQUE (request_id, email)`, `IDX (request_id)` |
| `review_request_notifications` | `IDX (request_id)`, `IDX (sender_id)`, `IDX (status)` |
| `review_request_notification_recipients` | `UNIQUE (notification_id, kind, email)`, `IDX (notification_id)`, `IDX (user_id)` |
| `review_request_events` | `UNIQUE (request_id, source_id, event_id)`, `IDX (request_id)`, `IDX (source_id)`, `IDX (event_id)` |
| `review_request_event_waveforms` | `PK (event_id)` |
| `audit_log` | `IDX (action)`, `IDX (created_at)` |
| `catalog_events` | `UNIQUE (job_id, source_id, event_id)`, `IDX (job_id, source_id, event_id)` |
| `stations` | `IDX (job_id, source_id)` |
| `arrivals` | `IDX (job_id, source_id, event_id)` |
| `waveform_availability` | `IDX (job_id, source_id, event_id)` |
| `picks_signal_results` | `UNIQUE (source_id, event_id, fingerprint, rule_version)`, `IDX (source_id)`, `IDX (event_id)`, `IDX (fingerprint)`, `IDX (rule_version)`, `IDX (estado)` |
| `picks_signal_runs` | `IDX (job_id)`, `IDX (source_id)`, `IDX (status)`, `IDX (created_at)` |
| `picks_signal_run_items` | `UNIQUE (run_id, event_id)`, `IDX (run_id)`, `IDX (event_id)`, `IDX (status)`, `IDX (run_id, status, position)` |

#### Migraciones

| Revisión | Cambio |
|---|---|
| `cb10aab37264` | Esquema base |
| `87eb5ccba2fe` | Catálogo canónico y extensiones |
| `5b45ba75d014` | Progreso de solicitudes |
| `7457da261ab1` | Fuente principal en solicitudes |
| `ccd1bba64919` | Radio de estaciones |
| `9f1c2a7b4d10` | Alias visibles sin mecanismo de origen |
| `b7e4c1a9d2f3` | Nombre visible de archivos de catálogo |
| `c2a8f5d7e901` | Progreso por archivo de solicitud |
| `d4f7a1c9e502` | Marca de trabajo eliminado en la solicitud |
| `e5a1c2b3d604` | Código corto y alias de analista en usuarios |
| `f3c1a7d9e205` | Fuentes directas en solicitudes |
| `8f2b6c1d4a7e` | Solicitudes de revisión de eventos con indicios |
| `a4d2f7c9b1e0` | Revisiones con varios eventos, PDF y estados |
| `d9f3a2c7b8e1` | Multirrol de usuarios |
| `c7e2a4f9b6d1` | Correo de usuario y evidencia de revisión |
| `e1a5c8d2f7b3` | Despublicado y observación por evento de revisión |
| `f2b6d9c4a1e7` | Antecedente de formas de onda por evento de revisión |
| `b3d7e9f1c2a4` | Tipo de solicitud de revisión |
| `d4a7c2e9f1b8` | Notificación omitida en solicitudes de revisión |
| `a7c4e9b1d2f6` | Resultados persistentes de señal de cobertura de picks |
| `b8e1f3c5d7a9` | Corridas persistentes de señal de cobertura de picks |
| `a7c9e1f4b2d8` | Copias y adjunto en la notificación de revisión |
| `b6f1c8d2a4e7` | Snapshot del evento en solicitudes de revisión |
| `c3f7a9d1e8b2` | Normalización de columnas multivaluadas y JSON estructurados |
| `d7a1c4e9b2f6` | Historial de trazabilidad de usuarios y solicitudes de revisión |
| `f1b6d8a3c9e4` | Seguimiento de calidad: casos, episodios y observaciones |

La migración `f1b6d8a3c9e4` crea las tablas `event_cases`,
`event_case_episodes` y `event_case_observations` para el seguimiento continuo
de eventos revisados. Su `downgrade` elimina esas tres tablas sin alterar las
solicitudes ni el historial existente. Los casos de solicitudes ya creadas se
pueden completar con:

```bash
flask --app app backfill-quality-cases
flask --app app backfill-quality-cases --job <job_id>
```

El servicio `app/services/quality_tracking.py` resuelve la identidad local por
`source_id` + `source_event_id` (o por el candidato local guardado en el
snapshot de publicación), usa una huella del snapshot como respaldo y crea o
actualiza los episodios al registrar una solicitud o cerrarla.

Al terminar un trabajo (`jobs.status = done`), `pipeline._terminar()` ejecuta
`verificar_casos_trabajo(job_id)`. Para cada episodio pendiente cuyo evento cae
dentro del período del trabajo y cuya fuente está disponible y en estado `ok`,
compara el snapshot anterior con el evento nuevo:

- busca primero la contraparte local por `source_id` + `source_event_id`;
- para publicaciones, determina si sigue apareciendo en Eventquery mediante
  `calidad_<fuente>.csv` o la atribución del trabajo;
- si no hay vínculo local, usa una búsqueda aproximada por tiempo y distancia
  en el catálogo publicado;
- clasifica el estado observado como `actualizado`, `despublicado`,
  `sin_cambios`, `ambiguo` o `no_verificable`;
- contrasta con el resultado informado (`actualizado`, `despublicado`,
  `sin_cambios` u `otro`) y guarda `confirmado`, `discrepancia`, `pendiente`,
  `ambiguo` o `no_verificable` en `event_case_observations`.

La verificación es idempotente por `(episode_id, job_id)`. Para procesar
trabajos ya terminados antes de esta función se puede ejecutar:

```bash
flask --app app verify-quality-cases
flask --app app verify-quality-cases --job <job_id>
```

Los supervisores ven el panel **Trazabilidad de revisiones anteriores** en el
detalle del trabajo y el bloque **Seguimiento posterior** en el detalle de cada
solicitud. El panel del trabajo relaciona los episodios de solicitudes cerradas
cuyo evento cae dentro del período y cuya fuente está disponible (`status="ok"`)
en ese trabajo, y exige que la solicitud se haya cerrado antes de crear el
trabajo. El panel agrupa esos episodios por evento (`EventCase`) y reconstruye
la cadena completa de solicitudes y comprobaciones, incluidas las de otros
trabajos anteriores o posteriores; si no existe observación, el evento aparece
pendiente. Un episodio confirmado o con discrepancia no se vuelve a verificar
ni se duplica.

En el detalle del trabajo el panel muestra solo el resumen por estado, el
desglose entre verificaciones de este trabajo y verificaciones previas de otro
trabajo, el enlace a `GET /jobs/<job_id>/seguimiento` y accesos directos con
`?estado=discrepancia` o `?estado=pendiente`. No renderiza tarjetas de eventos
para evitar que la ficha crezca con la historia. La vista dedicada pagina de a
20 eventos. Cada tarjeta muestra un resumen visible (resultado reciente, número
de solicitudes y trabajos, y última comprobación) y deja la línea de tiempo
dentro de un `<details>` cerrado por defecto con el texto **Ver historia entre
trabajos**. La historia se arma con `HistoriaCaso`
e `HitoTrazabilidad`: reúne todos los episodios del `EventCase` y todas sus
`EventCaseObservation`, no solo la última, y los ordena cronológicamente. Cada
hito puede ser una solicitud (trabajo origen), una respuesta del analista o una
comprobación (trabajo verificador); el trabajo actual se marca con
`es_trabajo_actual`. La identidad visible usa `episodio_contexto`, mientras que
`item_relacionado` conserva la relación con el trabajo consultado para los
conteos de verificación propia o previa. Si no existe observación posterior,
`HistoriaCaso.verification_status` queda en `pendiente` y la interfaz lo
etiqueta como **Pendiente de comprobación posterior**, no como una revisión
pendiente del analista. `listar_observaciones_trabajo()`
agrupa por caso, acepta `desde`/`hasta` por fecha del evento, la ruta
`GET /jobs/<job_id>/seguimiento` pide páginas de 20 eventos, prioriza
discrepancias, pendientes, ambiguos y luego confirmados, y usa el resultado de
la observación más reciente del evento para el filtro `estado`. El texto busca
en todos los episodios y observaciones de la historia, incluidas solicitudes y
trabajos posteriores.

La vista global `GET /revisiones/seguimiento/eventos` usa
`quality_tracking.listar_historias_eventos()`, disponible solo para
supervisores. Selecciona los `EventCase` que tienen algún episodio y filtra
por `EventCase.event_time` en el rango inclusivo `desde`/`hasta`; si las fechas
llegan invertidas se intercambian. Luego carga todos los episodios y
observaciones de esos casos para mostrar la cadena completa, aunque las
solicitudes o comprobaciones estén fuera del rango. Ordena por fecha del evento
descendente, pagina de a 20, calcula el resumen por estado y opciones de filtro
sobre los casos del rango, y reutiliza las mismas tarjetas, búsqueda y tabla
técnica. El filtro de fechas es por fecha del evento; la vista por trabajo
también incorpora `desde`/`hasta` con el mismo criterio. La
respuesta incluye `filas_tecnicas` con todas las observaciones (y una fila
pendiente por episodio sin observación) para **Ver tabla técnica detallada**,
que conserva las columnas **Resultado informado**, **Estado del evento**,
**Verificación de calidad**, **Cambios detectados** y **Verificado por**.
`seguimiento_solicitud()` devuelve un `HistoriaCaso` por evento de la solicitud
con la misma cadena completa. En `/revisiones/seguimiento`, el listado
de casos reincidentes se limita a los primeros 20 ordenados por cantidad de
episodios y muestra el total disponible.

El panel histórico está en `GET /revisiones/seguimiento`
(`app/services/quality_stats.py`), disponible solo con rol `supervisor`. Filtra
por rango de fechas, fuente, analista original, revisor, estado del episodio y
agrupación temporal. Usa los mismos componentes visuales adaptativos:
`barra_distribucion` para estado de episodios, estado observado y verificación;
`evolucion_compacta` o Plotly para la tendencia según la cantidad de períodos;
y `resumen_tiempo` o histograma para el tiempo hasta verificación. El cálculo
agrega `histogramas.verificacion` con los mismos buckets de tiempos. Muestra:

- resumen de casos, episodios, confirmados, discrepancias, pendientes,
  observaciones, tasa de confirmación y tasa de discrepancia;
- tiempo hasta verificación desde el cierre de la solicitud hasta la creación
  del trabajo que verifica (promedio, mediana y P90);
- distribuciones por estado del episodio, estado observado y resultado de
  verificación;
- tablas agrupadas por fuente, analista original, revisor y motivo del evento,
  incluyendo casos reincidentes y tasas de confirmación;
- listado de casos con más de un episodio, con sus solicitudes y estado;
- tendencia por mes o semana.

La migración `d7a1c4e9b2f6` crea `user_history` y
`review_request_history` y copia el historial existente desde `audit_log`
(acciones `user.*` y `revision.*` con entidad `review:<id>`), conservando
fecha, actor y metadatos originales. Su `downgrade` elimina ambas tablas sin
tocar `audit_log`. Desde entonces `audit_log` es el registro técnico visible
solo para administradores, mientras la trazabilidad de negocio se registra en
las tablas de historial.

La migración `c3f7a9d1e8b2` crea las cinco tablas hijas
(`user_analyst_aliases`, `catalog_request_sources`,
`job_source_capabilities`, `review_request_cc_recipients` y
`review_request_event_waveforms`), copia los valores de las columnas legadas
(`users.analyst_aliases`, `catalog_requests.direct_sources`,
`job_sources.capabilities`, `review_requests.email_cc` y
`review_request_events.ondas`) y luego elimina esas columnas. El `downgrade`
reconstruye las columnas legadas desde las tablas hijas y elimina las tablas
nuevas. Las propiedades Python de los modelos (`User.analyst_aliases`,
`CatalogRequest.direct_sources`, `JobSource.capabilities`,
`ReviewRequest.email_cc` y `ReviewRequestEvent.ondas`) conservan la API
anterior para servicios, plantillas y pruebas.

Para consultar o aplicar migraciones:

```bash
flask --app app db current
flask --app app db history
flask --app app db upgrade
```

En Docker:

```bash
make migrate    # aplica migraciones pendientes
make up         # aplica migraciones y levanta web, worker, db y redis
make restart    # reinicia web y worker
```

`make up` ejecuta `make migrate` antes de levantar los servicios. El comando
`flask db upgrade` del contenedor `web` corre al arrancar, pero el recargador de
Flask no lo repite cuando cambia el código. Si se actualiza el repositorio sin
reiniciar, hay que ejecutar `make migrate` y luego reiniciar `web` y `worker`.
El `worker` depende de que `web` esté saludable para no procesar solicitudes con
un esquema incompleto.

Las pruebas usan SQLite en memoria (`TestConfig`), por lo que no reproducen
todas las diferencias de PostgreSQL. La base de producción es PostgreSQL 16.

### Catálogos de fuentes y catálogo canónico

#### No hay tablas relacionales por fuente

Las fuentes **Eventquery**, **SeisComp** y **Seisan** no se cargan en
PostgreSQL. El pipeline las lee desde archivos, las normaliza y escribe un
catálogo canónico JSONL en el workspace. La base solo conserva los metadatos de
qué fuente y qué archivo se usaron.

La fuente **Central** es la excepción: no recibe archivo, consulta la base CSN
directamente en modo de solo lectura para el período del trabajo y genera los
mismos archivos intermedios y el mismo catálogo canónico. No se agrega ni se
modifica nada en el esquema de la base central.

![Catálogos de fuentes y catálogo canónico](img/esquema_catalogos.png "Catálogos de fuentes, normalización y catálogo canónico JSONL")

#### Manifiesto de fuentes

El contrato objetivo es que los programas que preparan los catálogos entreguen
un manifiesto junto con los datos canónicos. La app no debe conocer de antemano
los nombres ni la cantidad de fuentes.

Ejemplo:

```json
{
  "schema_version": "1.2",
  "sources": [
    {
      "id": "referencia",
      "label": "Eventquery",
      "description": "Catálogo público de referencia",
      "role": "reference",
      "visible_in_observaciones": false,
      "catalog_file": "catalogo/referencia/eventos.jsonl",
      "capabilities": ["eventos", "origenes", "magnitudes"]
    },
    {
      "id": "local_a",
      "label": "SeisComp",
      "role": "local",
      "visible_in_observaciones": true,
      "priority": 1,
      "catalog_file": "catalogo/local_a/eventos.jsonl",
      "capabilities": ["eventos", "origenes", "magnitudes", "arribos"]
    },
    {
      "id": "central",
      "label": "Central",
      "role": "local",
      "format": "local_db",
      "description": "Base central CSN, solo lectura",
      "requires_file": false,
      "extraction_name": "central_{inicio}_{fin}.csv",
      "dsn_env": "RCS_CENTRAL_DSN",
      "derived": true
    }
  ]
}
```

Campos principales:

| Campo | Uso |
|---|---|
| `id` | Identificador técnico y estable; se usa en rutas y comparaciones |
| `label` | Nombre visible para el usuario |
| `description` | Texto opcional para identificar el catálogo |
| `role` | `reference` para la fuente de comparación; `local` para las fuentes locales |
| `visible_in_observaciones` | Si aparece en los filtros de Resultados |
| `priority` | Prioridad cuando hay varias fuentes locales |
| `catalog_file` | Ruta del catálogo canónico JSONL |
| `capabilities` | Datos que aporta la fuente |
| `requires_file` | `false` para fuentes que se consultan directamente y no reciben archivo |
| `extraction_name` | Nombre sugerido de la extracción, con `{inicio}` y `{fin}` |
| `dsn_env` | Variable de entorno con la cadena de conexión de solo lectura |
| `derived` | `true` para fuentes derivadas de otras fuentes locales; no se usan como referencia de publicación ni suman al conteo de cruces |

La app debe usar `role=local` para los filtros de Resultados y excluir
`role=reference`. No debe comparar el texto `eventquery`, `seisan` o
`seiscomp`.

**Estado de esta versión:** la app carga el manifiesto desde
`app/domain/catalogs/sources.json`, o desde la ruta indicada por
`CATALOG_SOURCES_MANIFEST`. Los formularios de solicitud y carga, los filtros de
Paneles, las pestañas de catálogos, Resultados, Detalle y la adquisición usan
las fuentes del manifiesto. Los adaptadores del pipeline siguen indexados por
`format`: una fuente nueva con un formato existente funciona sin tocar la app;
un formato nuevo requiere su adaptador o preparación externa. Las claves
internas del registro son `referencia`, `local_select`, `local_export` y
`local_db`, con alias para los nombres históricos.

El manifiesto se valida al arrancar. Debe tener exactamente una fuente con
`role=reference`, al menos una fuente local, IDs únicos y seguros, formatos,
validadores y handlers conocidos. Para comprobarlo manualmente:

```bash
flask --app app sources validate
```

El comando muestra cada fuente y termina con error si el manifiesto no es
válido.

#### Nombres visibles de catálogos

El nombre visible es un metadato de presentación; no es la identidad técnica:

- `source_id`: identifica la fuente en rutas, archivos y comparaciones.
- `label` o alias: se muestra en filtros, tablas, paneles y encabezados de PNG.
- `description`: texto opcional para distinguir dos catálogos del mismo tipo.

Ubicaciones previstas:

| Nivel | Campo |
|---|---|
| Solicitud o carga completa | `CatalogRequest.title` |
| Archivo descargado | `CatalogRequestFile.display_name` |
| Fuente dentro del trabajo | `JobSource.alias` (ya existe) |
| Manifiesto canónico | `label` y `description` |

Reglas:

- El nombre visible es opcional.
- Si falta, se usa el `label` del manifiesto o el `source_id`.
- Puede repetirse, con una advertencia de desambiguación.
- No se usa para construir rutas ni para decidir roles.
- Cambiar el nombre visible no invalida catálogos ni resultados.

#### Archivos y normalización

El manifiesto por defecto declara las fuentes de la tabla. Un manifiesto
distinto puede declarar otras fuentes o cambiar sus nombres visibles.

| Fuente | Entrada y normalización | Capacidades |
|---|---|---|
| Eventquery | `eventquery_<inicio>_<fin>.csv`; el adaptador usa `datos/new_2_<eventquery>.csv` como catálogo publicado de referencia | `eventos`, `origenes`, `magnitudes`, `percibidos` |
| SeisComp | `seiscomp_<inicio>_<fin>.csv` → `datos/seiscomp_parametros.csv` | `eventos`, `origenes`, `magnitudes`, `arribos`, `inventario`, `disponibilidad_ondas` |
| Seisan | `select.out` → `datos/salida_collect.csv` y `datos/<source_id>_fases.csv` | `eventos`, `origenes`, `magnitudes`, `arribos`, `excluidos` |
| Central | Consulta directa a la base CSN → `datos/<source_id>_parametros.csv`, `datos/<source_id>_tensores.csv` y `datos/<source_id>_fases.csv` | `eventos`, `origenes`, `magnitudes`, `arribos`, `tensores` |

Columnas mínimas que valida la app:

| Fuente | Estructura mínima |
|---|---|
| Eventquery | `time`, `lat`, `lon`, `depth`, `mag`, `tipo_mag`, `ref`, `perc` |
| SeisComp | `ot_utc`, `latitud`, `longitud`, `profundidad_km`, `magnitud`, `tipo_magnitud`, `operador` |
| Seisan | `select.out`: líneas con año, mes, día, hora, minuto y segundo |
| Central | Conexión de solo lectura y al menos un evento en el período |

Los adaptadores normalizan a `Fecha_Hora`, `Latitud`, `Longitud`, `Prof.`,
`Mag.`, `Tipo_mag.` y `Analista`. El catálogo canónico agrega `source_id`,
`event_id`, `agency`, `status`, `is_preferred`, `is_published`, `raw`,
`source_event_id`, `origin_id`, `database` y `raw_index`. `source_event_id` y
`origin_id` conservan la identidad de la fila en la exportación original;
`database` indica la base de SeisComp de la que salió la solución; `raw_index`
es la
posición de esa fila, recuperada de la columna 0 del CSV normalizado. Esos tres
campos permiten enlazar las extensiones de estaciones sin una tabla relacional.

SeisComp agrega además `seiscomp_<inicio>_<fin>_origenes.csv`, que el adaptador
convierte en la extensión `origenes.jsonl`. Tiene una fila por origen del evento
(incluido el preferido) con fases usadas, estaciones usadas, fases asociadas,
RMS, azimutal gap, estado, modo de evaluación, agencia, operador y la magnitud
del origen. La relación evento-origen sale de `originreference`; las magnitudes
cuelgan de `magnitude._parent_oid = origin._oid`. La app sigue usando el evento
canónico preferido y no reemplaza la solución; la extensión sirve para informar
y para solicitar revisión. El criterio y la prioridad están en
`app/services/origins.py` (`UMBRAL_DIFERENCIA_MEDIA = 4`).
`filas_para_revision(..., incluir_todas=True)` también enriquece filas que ya
existen en Revisión por otros indicios con `origen_alternativo` aunque ninguna
alternativa tenga más fases; esas filas no se agregan como nuevos indicios ni
cambian la prioridad, y la plantilla muestra **Comparar soluciones** en lugar de
**Alt. +N fases**. La pestaña `Soluciones alternativas` y el conteo de alerta
siguen considerando solo `tiene_alternativa_mejor`.
En `_filas_revision()` cada fila recibe `estado_origenes`: `con_alternativas`
cuando tiene `origen_alternativo`, `solo_preferida` cuando el evento existe en
`origenes.jsonl` sin alternativas, y `sin_datos` cuando no hay orígenes para el
evento o la fuente. La plantilla usa esos estados para mostrar en la columna
**Inconsist. fase** los textos breves **Sin alternativas** o **Sin datos de
orígenes** con un tooltip explicativo, sin afectar prioridades, filtros ni
exportaciones.

Para comparar fases por estación se exporta además la extensión compacta
`origenes_fases.jsonl` (desde `seiscomp_<inicio>_<fin>_origenes_fases.csv`). La
consulta `CONSULTA_FASES_ORIGENES_SQL` se ejecuta solo para los eventos que
tienen una alternativa con más fases y extrae las llegadas con
`a.m_timeUsed = true`, estación, fase (`P`/`S`), y `p.m_evaluationmode`
(manual/automático). El adaptador la convierte en `origenes_fases.jsonl`
(`FaseOrigenCanonica`) y `canonical.leer_origenes_fases_eventos()` la lee por
evento con el índice JSONL. No se amplía `arribos.jsonl` ni se cargan todas las
fases en el listado principal.

El endpoint `results.origen_alternativo_fases`
(`/jobs/<job>/indicios/origenes/<evento>/fases?fuente=...`) devuelve preferida,
alternativas, `disponible` si existe `origenes_fases.jsonl`, `tiene_fases` si
hay filas P/S del evento en `tabla_mejor`, `tabla_mejor` con los modos P/S por
estación y `perfil_mapa`. `disponible` puede ser verdadero con `tiene_fases`
falso porque el exportador solo genera fases para eventos con alternativa de
más fases; en ese caso el detalle y el modal muestran **Sin fases P/S
registradas para este evento.** y mantienen los mapas. Para
los mapas reutiliza `plots.perfil_para_evento()`, `plots.proyectar_en_perfil()`
y `panels.perfiles_grafico()`, agregando `along_km`/`perp_km` a cada origen. El
componente compartido `app/static/js/mapas_origenes.js` dibuja con Plotly
(scattergeo para planta y scatter para perfil) la preferida y la alternativa,
con zoom/pan nativos; lo usan el modal de `origenes_alternativos.js` y la
tarjeta **Soluciones del evento** del detalle. La alternativa dibujada es
`mejor_alternativa`, exista o no mejora de fases. El listado del detalle y el
modal resaltan siempre esa alternativa de referencia; `tiene_alternativa_mejor`
solo controla el aviso cuando aporta más fases. Los colores suaves de fila,
badges, tarjetas y relleno de los puntos son `#eef4fa` para la preferida,
`#fff1e6` para la alternativa normal y `#fff8e1` para la alternativa con más
fases; los bordes usan `#0d6efd`, `#fd7e14` y `#e0a800`. Las clases
`.badge-solucion-*` y las filas `.fila-preferida`,
`.fila-alternativa-referencia` y `.fila-alternativa-mejor` comparten esos
colores en el detalle y en el modal. El
encuadre inicial de planta
usa los mismos mínimos que `mapa_detalle.js`: `SPAN_MIN_LAT_PLOTLY = 5.0`,
`SPAN_MIN_LON = 8.0` y `FACTOR_SPAN = 1.2`, de modo que los pares cercanos
mantienen contexto regional y los separados reciben un margen proporcional.
El detalle del evento usa el mismo servicio y renderiza la comparación en
**Soluciones del evento**.
En Revisión, el parámetro `cruce` (`con_cruce`, `sin_cruce`, `sin_evaluar`)
filtra por `cruce_eventquery` y `conteos_cruce`/`url_cruce()` alimentan los
contadores de la pestaña de alternativas.

En Revisión, `app/static/js/origenes_alternativos.js` abre el modal de
comparación desde el enlace **Alt. +N fases**. El modal usa
`.modal-origenes-resumen` para las tarjetas de preferida/mejor alternativa y
`.tabla-origenes` para una tabla agrupada de 8 columnas con localización
(fecha/hora, coordenadas y profundidad combinadas), fases/estaciones, RMS,
azgap, magnitud y procedencia; `.origenes-fases-seccion` agrupa la comparación
P/S por estación con `.tabla-fases-estaciones`. La ficha
del evento muestra las mismas columnas y `review_report._resumen()` incorpora
esa localización a las líneas de solución preferida y alternativa. Los datos
salen de `event_time`, `latitude`, `longitude` y `depth_km` de
`origenes.jsonl`. El botón **Marcar para revisión**
marca la casilla del evento y dispara el evento `change` que ya usa
`revision_seleccion.js`, para respetar el analista, el máximo de eventos y los
eventos que ya están en una solicitud activa. Si la casilla está deshabilitada,
el modal explica el motivo. El botón usa la clase
`.btn-origen-alternativo` (`font-size: 0.78rem`) y usa `btn-danger` cuando
`clasificacion_mejor` es `manual`, `btn-info text-dark` cuando es `mixta` y
`btn-warning text-dark` cuando es `automatica`. La clasificación se obtiene de
los conteos por modo de `origenes_fases.jsonl` cargados por `origins.leer()`
solo para eventos con alternativa mejor: `manual` si `delta_fases_manuales > 0`;
`mixta` si no hay más manuales pero el origen alternativo es manual y
`delta_fases_automaticas > 0`; en otro caso `automatica`. Sin detalle por fase
se mantiene el respaldo por `evaluation_mode`. `texto_alerta`,
`delta_fases_manuales` y `delta_fases_automaticas` acompañan la clasificación.
La leyenda `.leyenda-origenes` de `indicios.html` muestra tres puntos de color
pequeños y discretos sobre el listado.

#### Referencia de minas

`app/data/minas.csv` es un catálogo global de referencia para eventos someros.
No es un insumo del pipeline ni se copia al workspace: lo carga
`app/services/minas.py` y la ruta se puede cambiar con `RCS_MINAS_CSV`. Si la
variable no está definida, usa `app/data/minas.csv`.

Columnas:

`nombre,lat,lon,pais,region,comuna,tipo,estado,empresa,recurso,fuente,id_origen,nombre_fuente,dist_frontera_km`

Las coordenadas están en WGS84. `fuente` distingue `SERNAGEOMIN 2020` de
`USGS MRDS 2022`; `id_origen` y `nombre_fuente` permiten auditar el registro
original.

El catálogo se genera con `scripts/generar_minas.py`:

- Chile: catastro público de faenas de SERNAGEOMIN/Ministerio de Minería
  (`datos.gob.cl`), solo minas subterráneas, rajo abierto, canteras, lavaderos
  y bocas mina.
- Sur de Chile: USGS MRDS, productores o productores pasados al sur de -36°.
- Países vecinos: USGS MRDS, minas nombradas, productores o productores
  pasados, dentro de 40 km de la frontera chilena, sin “Unnamed”,
  “Occurrence” ni canteras.
- Deduplicación por nombre normalizado y coordenadas redondeadas.

`mina_cercana(lat, lon, profundidad_km)` devuelve la mina más cercana dentro de
`RADIO_KM = 30` km y solo si la profundidad es menor o igual a
`PROFUNDIDAD_MAX_KM = 40` km. Si faltan coordenadas o profundidad, devuelve
`None`. El cálculo es epicentral y usa un índice por celdas de
`PASO_CELDA = 0.5°`, con caché por coordenada y firma del archivo. El resultado
incluye nombre, distancia, dirección cardinal, país, región, comuna, tipo,
estado, recurso, empresa, fuente, texto corto y tooltip. No cambia prioridad,
solución ni cruce.

La referencia se integra en:

- Paneles: `panels._evento`, `panels._eventos_vista` y la firma de caché
  `panels._fingerprint`. En `panels.cargar`, cada mina se proyecta al perfil
  del evento con `plots.proyectar_en_perfil()` y se le agregan `along_km`,
  `perp_km` y `altitud_km`. `_puntos_grupo()` copia `mina` a cada punto del
  mapa y `paneles.js` dibuja solo la mina del evento seleccionado.
- Revisión: `results._filas_revision`.
- Detalle de la solicitud: `revisiones.detalle` y `revisiones/detail.html`.
- Informe: `review_report._resumen`.
- Detalle del evento: `results.detalle` y `results/event.html`. La mina
  proyectada se pasa como `mina_mapa` y `_mapa_detalle.html` la publica en
  `#mapa-mina`; el mapa la muestra siempre porque la ficha es de un solo
  evento.

El marcador se dibuja con `app/static/js/minas_mapa.js`: diamante violeta
(`#6f42c1`), borde blanco y tooltip con el detalle. `paneles.js` y
`mapa_detalle.js` usan las trazas de planta y perfil del helper; en el perfil
la mina se ubica en su `along_km` y a la altura de la topografía. La leyenda
agrega **Mina cercana**.

El PNG del informe se genera con `plots.generar_mapa()`. Esa función calcula la
mina del evento de referencia con `_mina_para_mapa()`, la proyecta al perfil y
la pasa al subproceso `plot_cli.py`, que dibuja el diamante y el nombre en la
planta y el perfil con `_dibujar_mina()`. La ruta de caché del PNG incluye un
hash de `minas.firma()` para regenerarlo si cambia el catálogo. El PNG del
evento en la ficha también pasa por `generar_mapa()`.

**Seisan no es una base de datos.** Sus datos se obtienen de un servidor
remoto con el programa `select`, que produce `select.out`; luego
`revisaselect.py` y `revisacollect.py` lo normalizan y el adaptador lo lleva al
catálogo canónico. El detalle completo, con servidor, plantilla, comando y
estructura de `select.out`, está en el **Anexo A.4**. El resto de las fuentes
y sus adaptadores están en el **Anexo A**.

`job_sources` registra las fuentes locales del trabajo: `kind`, `format`,
`role`, `priority`, `capabilities` y el `catalog_file_id` cuando el archivo vino
de una solicitud. `job_files` registra los archivos de entrada del trabajo;
`catalog_request_files` registra los archivos descargados por SSH. Una fuente
con `requires_file=false`, como Central, tiene `job_sources` pero no
`job_files`.

#### Fuente Central

Central consulta la base CSN para el período del trabajo y exporta todos los
eventos, publicados y no publicados:

- `event.published` se conserva en la columna `Publicado` (`Sí`/`No`).
- `origin.status` se normaliza en la columna `Revisión`
  (`Revisado`, `Final`, `Confirmado`, `Automático`, `Manual`).
- `origin.author` se usa como `Analista`.
- Solo se consultan el evento, el origen preferido y la magnitud preferida.
- Los tensores del origen preferido se exportan a la extensión `tensores.jsonl`.
- La tabla `tensor` no declara unidades de momento; por ahora los valores se
  conservan tal como vienen y no se calcula `moment_magnitude` hasta que la
  fuente declare la unidad.
- La conexión se abre con `default_transaction_read_only=on`.
- No se agrega ni se modifica ninguna tabla de la base central.

El detalle de la exportación y sus archivos está en el **Anexo A.5**; las
consultas y tablas, en el Anexo B.3 (fase 2); la normalización, en el Anexo C.5
(fase 2).

#### Estaciones para Seisan y Central

Los adaptadores resuelven las coordenadas de estación **antes** de escribir el
archivo canónico. La app sigue leyendo solo `arribos.jsonl`; no conoce listas de
estaciones ni sistemas de procesamiento.

- **Seisan** lee todos los archivos `STATION*.HYP` del directorio configurado.
  Un mismo código puede aparecer en varias listas; se elige la entrada cuya
  distancia al epicentro mejor coincide con la columna `DIS` del pick.
- **Central** elige el proveedor según el `software` del origen local. Las
  reglas viven en el manifiesto, no en el código. Para orígenes procesados con
  SeisComp se usa su inventario con épocas; si la estación no está en el
  inventario, se usa la lista de Seisan como respaldo.
- Si una estación no aparece en ninguna lista, el pick queda en la tabla de
  arribos pero no se dibuja en el mapa ni entra a la propagación.
- Las coordenadas resueltas se copian al `arribos.jsonl` del trabajo. Un trabajo
  antiguo conserva la posición que usó, aunque la lista cambie después.
- La procedencia (`est_lista`, `est_vigencia`, `software`, `origen_local`) se
  conserva en `raw`, sin agregar campos al contrato canónico.

El detalle de proveedores, reglas y resolución está en el **Anexo A.7**.

La configuración del manifiesto tiene esta forma:

```json
"stations": {
  "providers": {
    "seisan": {
      "kind": "seisan_hyp",
      "dir_env": "RCS_SEISAN_STATIONS_DIR",
      "glob": "STATION*.HYP"
    },
    "seiscomp": {
      "kind": "seiscomp_inventory"
    }
  },
  "rules": [
    {"match": "Seisan", "provider": "seisan"},
    {"match": "SeisComP", "provider": "seiscomp", "fallback": "seisan"}
  ],
  "default": "seisan"
}
```

`RCS_SEISAN_STATIONS_DIR` apunta al directorio con las listas. En los
contenedores, `${DATOS_PATH_HOST}/csn/datseisan` se monta como
`/data/csn/datseisan`.


La conexión se guarda fuera del repositorio, junto a los datos del CSN:

```text
/home/hriquelmez/datos/csn/credenciales.env
```

con `RCS_CENTRAL_DSN=postgresql://rcs_central_ro:...@host:5433/csn_test`. `web` y
`worker` la cargan como `env_file` adicional:

```yaml
env_file:
  - .env
  - path: ${DATOS_PATH_HOST}/csn/credenciales.env
    required: false
```

Si el archivo no existe, la app arranca igual y Central queda sin configurar.
Para ejecución local con `.venv`, cárguelo antes de iniciar Flask y Celery:

```bash
set -a
source /home/hriquelmez/datos/csn/credenciales.env
set +a
```

El rol se crea una sola vez en la base:

```sql
CREATE ROLE rcs_central_ro LOGIN PASSWORD '...';
ALTER ROLE rcs_central_ro SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE csn_test TO rcs_central_ro;
GRANT USAGE ON SCHEMA public TO rcs_central_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO rcs_central_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT ON TABLES TO rcs_central_ro;
```

No se usan credenciales de `aprende` en tiempo de ejecución.

En **Nuevo trabajo**, Central se preselecciona como fuente directa. Si la
conexión no está configurada, aparece sin seleccionar y se muestra el aviso de
rango no disponible. La solicitud guarda las fuentes directas en
`catalog_request_sources` (expuestas como `CatalogRequest.direct_sources`) y,
cuando termina la descarga, crea el `JobSource` de Central sin `JobFile`.

Permisos:

- **admin y supervisor:** ven todos los eventos.
- **analista y consulta:** solo los eventos cuyo `origin.author` coincida con su
  código o alias. Los publicados tienen autor `eventquery_catalog`, así que un
  analista no los ve.

Rango de fechas:

- El formulario **Nuevo trabajo** muestra el rango global de la base, por
  ejemplo `18/09/1982 → 31/03/2025` para el dump de prueba.
- Es informativo: no limita el período del trabajo ni la extracción de las
  demás fuentes. Se cachea 5 minutos.
- Si el período queda fuera del rango y hay otras fuentes locales, Central deja
  una advertencia y aporta un catálogo vacío; el trabajo se crea igual.
- Si Central es la única fuente local y el período no tiene eventos, el alta
  falla con un error y no se crea el trabajo.
- Un error de conexión o credenciales siempre es error, sin importar las otras
  fuentes.

La validación de una fuente directa se guarda en `job_sources.status` y
`job_sources.message`:

- al crear el trabajo por solicitud;
- al abrir un trabajo `done` o `failed` cuya fuente directa todavía no tiene
  mensaje, se valida una vez y se guarda el resultado;
- `message = ""` marca «validada sin observaciones» y evita repetir la consulta.

Al terminar el pipeline, si una fuente local quedó con 0 eventos y no tiene un
mensaje específico, se guarda:

```text
La fuente no devolvió eventos en el período seleccionado.
```

La página del trabajo muestra el bloque **Advertencias de fuentes** con esos
mensajes. El trabajo puede continuar aunque una fuente no aporte datos.

#### Fuentes sin eventos

Un archivo válido pero sin eventos ya no invalida la solicitud. Los validadores
de Eventquery, Seisan y SeisComp devuelven `ok=True`, `eventos=0` y una
advertencia; el `JobSource` queda con `status="empty"` y el mensaje
correspondiente. Un archivo descargado de 0 bytes también se considera sin
datos. Siguen siendo error un archivo inexistente, con columnas faltantes o
ilegible.

La conexión SSH distingue el motivo en el mensaje: credenciales rechazadas
(`Permission denied`), clave de servidor cambiada, red/servicio no disponible o
error genérico. El detalle completo queda en `logs/fetch.log`.

El alta:

- encola si al menos una fuente local tiene eventos;
- omite las fuentes vacías;
- deja el trabajo en borrador si todas las fuentes locales están vacías;
- permite Eventquery vacío.

La carga manual de catálogos (`POST /jobs/new/subir`) fue retirada porque no
encajaba con el flujo de solicitudes ni con la trazabilidad temporal de calidad.
`GET /jobs/new` queda como redirección a `/solicitudes/nueva`. Los trabajos
históricos con `origin="upload"` y sus archivos se conservan sin migración.

El pipeline clasifica las fuentes antes de construir el plan:

- si Eventquery está vacío, omite `normalizar_eventquery`, las comparaciones,
  `cruzar_no_publicados` y `detectar_repetidos`;
- si una fuente local está vacía, omite sus pasos de conversión;
- mantiene la conversión y el catálogo de las fuentes locales activas,
  `generar_indicios`, Paneles, cobertura, señal y revisión local;
- `construir_resultados()` recibe solo las fuentes activas y aplica
  `preferred_results` a los listados derivados: excluye soluciones no
  preferentes en `no_actualizados` y `no_publicados`, y en `repetidos` conserva
  solo grupos con al menos dos soluciones preferidas tras excluir las no
  preferentes. Los eventos sin atribución Eventquery se conservan como
  desconocidos para no perder datos. El índice guarda
  `resultados_preferidas` con la versión del filtro; `cargar_indice()` actualiza
  de forma perezosa los resultados normalizados de trabajos existentes que no
  tengan esa marca.

Resultado sin Eventquery:

```text
Sí:  catálogos locales, Paneles locales, indicios locales,
     calidad, cobertura, señal y revisión.
No:  no publicados, no actualizados, repetidos contra Eventquery,
     cruce Eventquery y panel Eventquery.
```

La ficha del trabajo y el índice de Paneles muestran el aviso
**Eventquery no tiene eventos en el período** cuando corresponde.

Comparación:

- **No publicados:** solo eventos con `Publicado = No` que no aparecen en
  Eventquery. Es una estimación local de ausencia de cruce, no una declaración
  de la fuente.
- **No actualizados:** eventos publicados o locales que sí aparecen pero cuyos
  parámetros difieren.
- **Repetidos:** se calculan sobre el catálogo completo de Central, de modo que
  un evento publicado con una copia local también se detecta.
- **Publicados sin cruce:** los eventos con `Publicado = Sí` que no encuentran
  su par en Eventquery, por tiempo o por espacio, se escriben en
  `informes/publicados_sin_cruce_<fuente>_<filtro>.txt`. No se mezclan con
  «No publicados» porque no lo son.

El detalle de **No publicados** usa `app/services/no_publicados.py`. Para el
evento abierto busca coincidencias en **todas las demás fuentes locales** del
trabajo, no solo en una pareja fija. Por cada fuente devuelve:

- si el evento existe en esa fuente;
- si esa solución tiene cruce Eventquery;
- diferencia de tiempo, distancia y analista;
- número de candidatos y si el caso es ambiguo.

Ventanas: confirmación con Δt ≤ 6 s y coordenadas ≤ 0.5°; revisión con
Δt ≤ 120 s y coordenadas ≤ 2°. Las fuentes `derived=true`, como Central, se
muestran como derivadas y no se usan para concluir publicación.

#### Catálogo canónico JSONL

Ruta:

```text
workspace/<job_id>/catalogo/<source_id>/eventos.jsonl
```

Cada línea es un objeto `EventoCanonico`:

| Campo | Tipo | Descripción |
|---|---|---|
| `source_id` | texto | Fuente que aportó el evento |
| `event_id` | texto | Identificador dentro de la fuente |
| `event_time` | texto / fecha | Fecha y hora del evento |
| `latitude` | decimal | Latitud |
| `longitude` | decimal | Longitud |
| `depth_km` | decimal | Profundidad |
| `magnitude` | decimal | Magnitud |
| `magnitude_type` | texto | Tipo de magnitud |
| `agency` | texto | Agencia o fuente |
| `analyst` | texto | Analista |
| `status` | texto | `published` o `reported` |
| `revision` | texto | Estado de revisión de la fuente, cuando existe |
| `is_preferred` | booleano | Solución preferida |
| `is_published` | booleano | Publicado en Eventquery |
| `source_event_id` | texto | Identificador del evento en la exportación original |
| `origin_id` | texto | Origen preferido de la solución en la fuente |
| `database` | texto | Base de SeisComp de la que salió la solución |
| `raw_index` | entero | Posición de la fila en el archivo crudo |
| `origin_quality` | JSON | Calidad del origen; vacío si la fuente no la aporta |
| `origin_uncertainty` | JSON | Incertidumbres del origen |
| `origin_metadata` | JSON | Tipo, modo de evaluación, método, modelo y estado |
| `magnitude_metadata` | JSON | Incertidumbre y metadatos de la magnitud |
| `raw` | JSON | Fila original normalizada |

Los cuatro bloques de calidad se agregaron en el esquema **1.3**. Cada bloque
incluye `source`, `derived` y `derived_fields`: `source` indica la fuente,
`derived=false` significa dato directo y `derived=true`, dato calculado.
`derived_fields` lista los campos calculados cuando el bloque mezcla datos
directos y derivados.

En esta etapa SeisComp, Central y Seisan los llenan. En Seisan, el error
estándar y el azimutal gap salen del encabezado de `select.out`, y ERH/ERZ se
mapean a incertidumbre horizontal y de profundidad.

Las distancias de calidad se guardan en **km**. SeisComp entrega
`OriginQuality.minimumDistance`, `maximumDistance` y `medianDistance` en grados;
el conversor las pasa a km y conserva el valor original en el CSV crudo.

La conversión al canónico escribe en un archivo temporal y valida que los
bloques requeridos por el formato tengan datos antes de reemplazar
`eventos.jsonl`. Si la validación falla, el trabajo queda fallido con un
mensaje que indica el bloque faltante y el canónico anterior no se modifica.

Los formatos locales declaran qué bloques requieren:

- SeisComp y Central: los cuatro bloques.
- Seisan: calidad, incertidumbre y metadatos de origen; magnitud es opcional.

`meta.json` guarda un resumen `quality_blocks` con el número de eventos que
tienen datos en cada bloque. La vista **Eventos y arribos descargados** muestra
un aviso si un trabajo viejo no tiene ese resumen; en ese caso conviene
eliminarlo y regenerarlo.

El worker de Celery no recarga código automáticamente. Después de actualizar la
aplicación hay que reiniciar `web` y `worker`; de lo contrario los trabajos
nuevos se generan con el código anterior.

#### Descarga del catálogo completo

La descarga vive en la página **Catálogos**, no en el detalle del trabajo.
Para la fuente ya seleccionada hay tres opciones:

| Opción | Contenido | Arribos | Mapas |
|---|---|---|---|
| **Descargar CSV** | Tabla de eventos filtrada, como la vista del catálogo | No | No |
| **Descargar ZIP** | Tabla de eventos + mapas de planta y perfiles | No | Sí |
| **Descargar catálogo completo** | Eventos + arribos + resumen por estación + LEEME | Sí | No |

El catálogo completo se descarga como
`catalogo_completo_<fuente>_<inicio>_<fin>.zip` y contiene:

```text
eventos.csv
eventos.json
arribos.csv
estaciones_resumen.csv
LEEME.txt
```

- `eventos.csv`: eventos con los bloques de calidad aplanados.
- `eventos.json`: eventos completos indexados por fecha y hora UTC. La clave
  es `YYYY-MM-DD HH:MM:SS`; si hay colisión, agrega `#<event_id>`. El valor
  conserva los cuatro bloques y `raw`.
- `arribos.csv`: los arribos de los eventos filtrados.
- `estaciones_resumen.csv`: RMS de residuales y de incertidumbres, conteos,
  distancias y azimut por estación.
- `LEEME.txt`: unidades, procedencia, filtros aplicados y versión del esquema.

La descarga respeta los filtros actuales de la página. Para bajar todo el
catálogo, se limpian los filtros. El botón muestra el número de eventos
filtrados y un aviso de progreso mientras se genera. En catálogos grandes
puede tardar varios minutos; conviene filtrar. Solo está disponible para
**admin/supervisor**, con `catalogos.ver` y `trabajos.descargar`.

La opción **Ver eventos y arribos** abre una vista separada de la tabla del
catálogo, con pestañas:

- **Eventos**: tabla agrupada con los parámetros principales y ficha completa
  por evento.
- **Arribos**: todos los arribos de los eventos filtrados, con filtros por
  evento, estación, fase y uso.
- **Estaciones**: resumen derivado por estación.
- **LEEME**: el mismo texto del ZIP.

La vista usa los mismos `ids_filtrados` y las mismas funciones que el ZIP, así
que los totales coinciden con la descarga.

Cada evento tiene una ficha propia con:

- mapa de epicentro y estaciones construido desde los arribos descargados;
- tabla de arribos del evento, agrupada por estación;
- resumen derivado de las estaciones del evento;
- parámetros completos y JSON canónico.

El mapa respeta el modo online/offline y no se incluye en el ZIP. Cuando el
evento tiene `raw_index`, la ficha ofrece **Mapa completo (perfil)** para abrir
el detalle del catálogo con el perfil de subducción y la revisión de
estaciones. Las celdas vacías indican que la fuente no aporta ese dato.

En Central no hay un residual de tiempo separado: `pick_uncertainty` conserva
la incertidumbre del pick y el resumen usa `uncertainty_*`. En SeisComp y
Seisan, el residual está en `residual` y el resumen usa `residual_*`.

En Seisan, el RMS y el azimutal gap salen del encabezado de `select.out`; ERH
y ERZ se mapean a incertidumbre horizontal y de profundidad. No hay
incertidumbre por pick.

El resumen por estación se calcula al exportar desde `arribos.jsonl`; no se
persiste. Las distancias se calculan desde coordenadas y quedan en km. El
`distance_km` de `arribos.csv` conserva el valor nativo de la fuente, que en
SeisComp está en grados; `distance_km_calc` es la distancia en km.

La opción se controla con `RCS_CATALOGO_COMPLETO_ACTIVO` (activa por defecto).
Si se pone en `0`, el botón desaparece y la ruta responde 404. El catálogo
canónico sigue guardando los bloques extendidos aunque la exportación esté
desactivada.

Los contratos de estación, arribo y disponibilidad de onda están definidos en
`app/domain/catalogs/schema.py`:

| Contrato | Campos principales |
|---|---|
| `EstacionCanonica` | `source_id`, `network`, `station`, `location`, `channel`, coordenadas, elevación, profundidad, vigencia, `sample_rate`, `response`, `status` |
| `ArriboCanonico` | `source_id`, `event_id`, `origin_id`, estación/canal, `phase`, `pick_time`, `pick_status`, `weight`, `residual`, `distance_km`, `azimuth`, `snr`, `qc`, `picker_probability`; además `source_event_id`, `pick_id`, corrección, autor/agencia/método del pick, magnitud de estación, inventario y `raw` |
| `EstacionSinArribosCanonica` | `source_id`, `event_id`, `source_event_id`, `origin_id`, estación/canal, streams vigentes, distancia, inventario, `radio_km`, `actividad_ventana`, `evidencia`, `waveform_status`, cobertura y `raw` |
| `DisponibilidadOnda` | `source_id`, `event_id`, estación/canal, ventana, `status`, `source`, cobertura, `checked_at`, `error` |
| `TensorMomentoCanonico` | `source_id`, `event_id`, `origin_id`, `tensor_id`, `method`, `mechanism`, dos planos nodales, componentes `m_rr`…`m_tp`, `scalar_moment`, `moment_units`, `moment_units_original`, `moment_magnitude`, `is_preferred`, `raw` |

#### Extensiones del catálogo

Además de `eventos.jsonl`, cada fuente puede escribir extensiones opcionales en
la misma carpeta:

```text
workspace/<job_id>/catalogo/<source_id>/
  eventos.jsonl
  arribos.jsonl
  estaciones_sin_arribos.jsonl
  tensores.jsonl
  disponibilidad.jsonl      # caché generada por la consulta bajo demanda
  ampliaciones/             # resultados de ampliación contra SeisComp
  meta.json
```

`meta.json` registra la versión del contrato, el formato, las capacidades, la
fecha de generación, el radio de estaciones y qué extensiones están presentes.
Una extensión ausente no invalida el trabajo: queda con `present: false` y la
revisión de estaciones muestra «no evaluable» en lugar de ocultar la sección.

#### Tensores de momento

La extensión `tensores.jsonl` guarda el mecanismo focal y el tensor de momento
de un origen. Se enlaza por `event_id` y `origin_id`; un evento puede tener
varios tensores y `is_preferred` marca el del origen preferido.

- Las componentes y `scalar_moment` se normalizan a **Nm** cuando la unidad de
  origen es conocida.
- `moment_units_original` conserva la unidad tal como vino (`Nm`, `dyn-cm`, …).
- Si la unidad no se reconoce, los valores se guardan sin convertir y no se
  calcula `moment_magnitude`.
- Si no viene `moment_magnitude`, se calcula desde `scalar_moment` en Nm:
  ```text
  Mw = (2/3) * (log10(M0) - 9.1)
  ```
- La conversión de `dyn-cm` a Nm es `× 1e-7`.

La extensión es opcional: los catálogos 1.1 sin tensores siguen siendo válidos.

La escritura es tolerante a archivos faltantes. Si una fuente declara la
capacidad `arribos` pero el trabajo no trae los archivos, la app sigue
funcionando y explica el motivo con un mensaje genérico.

#### Revisión de estaciones por evento

El detalle de un evento local muestra la sección **Revisión de estaciones**
cuando la fuente declara la capacidad `arribos`. La sección se arma con
`app/services/station_review.py` y tiene dos solapas:

- **Con arribos:** llegadas de la solución agrupadas por estación, con fase,
  hora, canal, residual, azimut, distancia, uso, procedencia del pick, peso,
  SNR, magnitud de estación, QC e inventario. El peso se muestra en escala 0–4
  (0 = mejor, 4 = no usada) y el valor original queda en el tooltip. El filtro
  **Solo no utilizadas** deja únicamente los arribos que la solución no usó.
- **Sin arribos:** estaciones del inventario que quedaron dentro del radio de
  exportación y no tienen arribos en el origen preferido. La sección recuerda
  que «sin arribos» no significa «no grabó»: indica solo que la estación estaba
  configurada y no aparece en la solución. La columna **Formas de onda** y el
  botón **Consultar formas de onda** permiten verificar si la estación estaba
  grabando; sin esa consulta, el estado es **No consultado**.

Las tablas usan encabezados cortos y un glosario plegable (**«Qué significa
cada columna»**), sin tooltips de encabezado para no recargar la interfaz. Los
valores de tipo de pick y control de calidad se traducen a **Manual**,
**Automático**, **Aprobado**, **Rechazado** y **Sin evaluar**. La columna
**Streams** muestra solo el stream de referencia; el enlace **Ver todos** abre
la lista completa en un modal. El CSV conserva la lista completa en la columna
`streams_vigentes`.

Los botones **Estaciones en el mapa**, **Tiempos de llegada** y **Propagación**
aparecen para cualquier fuente que declare `arribos` y cuyos arribos tengan
coordenadas. No hay código específico por fuente: Seisan, Central y SeisComp
usan la misma revisión y el mismo JavaScript. Si una fuente declara `arribos`
pero el trabajo no trae el archivo, la sección muestra «no evaluable».

La procedencia de la coordenada se conserva en `raw` y no se agrega al contrato:
`est_lista` indica el archivo o inventario usado, `est_vigencia` distingue
`current` de `event_epoch`, y `software` indica el sistema que procesó el
origen. El popup de la estación muestra esos datos; si el arribo no trae
`est_lista` pero sí `database`, se muestra el inventario de SeisComp de esa
base. Los puntos sin arribos muestran «inventario de estaciones de la fuente».

#### Identificadores de evento

Las tablas de Resultados, el listado de Paneles, Revisión y el detalle muestran
dos identificadores por evento:

- **ID de fuente**: `source_event_id` del evento canónico. En SeisComp es
  `id_evento` (`csn_...`), en Central el `event_id` de la base y en Seisan el
  índice de fila que usa su catálogo.
- **ID interno**: `event_id` de la app (`seiscomp:000055`, `eventquery:000000`).

`resolver_evento_en()` (`app/services/station_review.py`) resuelve la fila
contra la lista canónica ya cargada, primero por índice crudo y luego por tiempo
y coordenadas. `results._anotar_identificadores()` anota las filas de las tablas
y `panels._eventos_*` hace lo mismo al construir los datasets de Paneles. Las
exportaciones CSV agregan `ID_fuente` e `ID_interno`.

Eventquery no trae un ID nativo en su CSV: se muestra el ID interno. Si una
fuente no se puede resolver contra el catálogo canónico, el ID de fuente queda
vacío y la interfaz conserva el ID interno disponible. La caché de Paneles usa
la versión `v10` para regenerar los JSON con los campos y optimizaciones
actuales.

#### Revisión de eventos

`app/services/indicios.py` calcula, después del procesamiento, las dos señales
que alimentan la revisión: fases inconsistentes y solución sospechosa. Las
fases se evalúan en este módulo; la solución se reutiliza de la clasificación de
los paneles. Ambas se combinan en el listado de revisión, pero se calculan por
separado.

Los indicadores se calculan solo con fases influyentes: arribos usados en la
solución cuyo peso canónico supera `0.125` (peso 0–3 en pantalla). Las fases con
peso 4 no influyeron en la solución y se excluyen del análisis. Un peso ausente
se considera influyente para no descartar picks por falta de dato. P y S se
evalúan por separado.

| Indicador | Regla |
|---|---|
| Residual alto | `abs(residual) > 5 s`; es fuerte con `peso >= 0.5` y débil con peso 3 (`0.125 < peso < 0.5`) |
| Fase fuera de orden | primera fase por estación y tipo (P o S), separación `>= 20 km`, `residual(cercana) - residual(lejana) > 5 s`, con al menos 3 estaciones de esa fase y `peso >= 0.5` |
| Fase fuera de orden débil | fases influyentes (peso 0–3), primera por estación y tipo, separación `>= 20 km`, la cercana llega después de la lejana por `> 2 s`, `abs(residual)` de la cercana `> 5 s` y al menos uno de los dos pesos `< 0.5` |
| Pick antes del origen | `t (s) < 0` y `peso >= 0.5` |

La **fuerza** distingue los indicios:

```text
fuerte = residual alto con peso 0–2, fase fuera de orden o pick antes del origen
débil  = residual alto con peso 3 o fase fuera de orden débil
```

La fase fuera de orden débil sirve para fases con peso 3, que influyeron poco
pero influyeron. La fuerza no decide por sí sola la revisión: una anomalía
fuerte con solución normal queda como calidad de catálogo.

La **prioridad** combina cruce Eventquery, solución y fuerza:

| Prioridad | Combinación |
|---|---|
| Alta | con cruce preferente + solución sospechosa (cualquier fase) |
| Media | con cruce preferente + solución normal + fase fuerte |
| Baja | sin cruce o cruce no preferente + sospechoso + fase fuerte |
| Informativa | resto de las combinaciones |
| Sin evaluar | no se pudo determinar el cruce con Eventquery |

`indicios.indice_preferencias_cruce()` agrupa las filas de
`datos/atribucion_*.csv` de fuentes no derivadas por `n_fila_eventquery` y elige
el candidato con menor `dist_km` y, en empate, menor `dt_seg`. Una solución es
`cruce_no_preferente` solo si otro candidato tiene una puntuación estrictamente
mejor. El estado `cruce_eventquery="con_cruce"` se conserva para filtros,
conteos y etiquetas; para prioridad se usa
`publicado_para_prioridad(con_cruce, cruce_preferente)`, de modo que un cruce no
preferente se evalúa como no publicado. El índice se cachea por huella de las
atribuciones y catálogos. Las vistas de Revisión y Paneles calculan el estado
también para trabajos antiguos; el generador de indicios lo aplica a trabajos
nuevos. En el detalle del evento y en las celdas de cruce se muestra la
advertencia con la solución preferente, su analista y sus métricas de Δt y
distancia, sin enlazar al detalle de eventos de otro analista.
La misma atribución estructurada se expone por referencia mediante
`indicios.atribucion_referencias(workspace)` y se renderiza con el componente
`app/templates/components/atribucion.html` en Paneles (listado, vista previa y
modal de soluciones locales), Resultados → Catálogos, Revisión de eventos y la
ficha de evento de Eventquery. El texto combinado `Analista probable` se
conserva para filtros y exportaciones.
En Revisión de eventos, el parámetro `cruce` acepta además
`con_cruce_preferente` y `con_cruce_no_preferente`; `con_cruce` mantiene el
comportamiento anterior de mostrar todos los cruces. Los avisos incluyen
`fecha_referencia` (fila publicada) y `fecha_local` (solución candidata).

Cada candidato de atribución se enriquece con `source_event_id`, `origin_id`,
`fases_usadas`, `fases_manuales`, `fases_automaticas`, `fases_sin_dato`,
`fases_por_tipo` y `estaciones_usadas`. El desglose se obtiene de los arribos
canónicos del origen preferido con `is_used_in_solution=True` y `pick_status`
normalizado a `manual`/`automatic`; si no hay arribos o no informan el modo, los
conteos de modo quedan en `None` y la interfaz muestra «sin detalle
manual/automático». La huella de caché de preferencias incluye
`catalogo/*/arribos.jsonl` para invalidar el desglose cuando cambia.

`app/services/preference_changes.py` compara el trabajo actual con el trabajo
finalizado anterior visible para el usuario cuyo período se solapa y que
contiene el mismo evento de Eventquery. La referencia se empareja por
fecha/hora y coordenadas (sin depender de `n_fila_eventquery`). Se genera un
cambio cuando difiere la clave de solución preferente (`fuente`,
`source_event_id` o evento local, `origin_id` y `analista`). El cambio incluye
`delta_fases`, `delta_manuales`, `delta_automaticas`, `delta_estaciones` y
`clasificacion_fases` (`manual`, `mixta`, `automatica`, `sin_mas_fases`,
`menos_fases` o `sin_dato`). Cuando cambia `origin_id` de la misma solución y
analista, el cambio se marca como `nueva_version` para explicar que hubo un
reprocesamiento. El aviso se muestra en el detalle del trabajo, en la ficha de
Eventquery, en Paneles y en la revisión de publicación; nunca crea solicitudes
ni modifica la publicación.

`revision_prioritaria` es verdadero para **Alta** y **Media**. **Alta** es duda
de localización: un evento publicado y sospechoso es Alta aunque sus fases sean
consistentes. **Media** es calidad de catálogo: evento publicado, solución
normal y fase fuerte. `sospechoso` decide la prioridad de localización; la fase
distingue la calidad de catálogo. El orden por defecto del listado sigue siendo
prioridad, solución, mayor residual y fecha.

El **patrón** resume la evidencia: `puntual`, `sistemático`, `fuera_de_orden`,
`fuera_de_orden_debil`, `mixto`, `pick_antes_origen` o `sin_patron`. Un residual
es **extremo** si supera 60 s o 10 veces la mediana del evento.

Un patrón `sistemático` se detecta también sin outliers: al menos 5 fases
influyentes con residual, 70 % o más con el mismo signo y mediana absoluta de
2 s o más. En ese caso `fuerza` queda vacía (no concluyente) y el patrón no
sube la prioridad; puede deberse a modelo, profundidad u origen. Si hay algún
residual individual > 5 s, se mantiene la fuerza fuerte.

El listado principal y la tabla de evidencia se pueden ordenar en el navegador
haciendo clic en cualquier encabezado, sin recargar la página. El segundo clic
invierte el orden. La tabla de revisión de estaciones no entra en este
ordenamiento.

El **patrón** resume la evidencia: `puntual`, `sistemático`, `fuera_de_orden`,
`fuera_de_orden_debil`, `mixto`, `pick_antes_origen` o `sin_patron`. Un residual
es **extremo** si supera 60 s o 10 veces la mediana del evento. La **cobertura**
es `fuerte` o `débil` según estaciones disponibles y usadas, azimutal gap y
disponibilidad de perfil. Si el trabajo no trae la lista de estaciones sin
arribo, la cobertura fuerte exige al menos 8 estaciones usadas, porque solo se
conoce una cota inferior de la cobertura. El campo interno y del CSV sigue
llamándose `contexto`; la interfaz muestra **Cobertura**.

##### Peso, formato y presentación

El peso canónico se normaliza a 0–1 en los adaptadores. Seisan usa `W` de 0 a 4
(0 = mayor influencia, 4 = sin influencia); el adaptador guarda `1 - W/4` en
`weight` y conserva el valor original en `raw.peso_w`. Central y SeisComp ya
entregan 0–1. El análisis usa siempre 0–1 y descarta las fases con
`weight <= 0.125`, que corresponden a peso 4 en pantalla.

La pantalla del detalle muestra `Peso (0-4)` con `4 × (1 - weight)` y el valor
original en el tooltip. El listado de indicios no muestra peso.

Formato numérico de tablas, detalles y reportes:

| Dato | Decimales |
|---|---:|
| Residual | 2 |
| Peso 0–4 | 0 |
| Distancia | 1 |
| Tiempo | 1 |
| Azimut / azimutal gap | 1 |
| Magnitud / profundidad | 1 |
| Conteos | 0 |

Si un valor distinto de cero redondea a cero, se muestra `<0,01` o `<0,1` según
corresponda. El JSONL canónico conserva la precisión completa.

La sección **Revisión del evento** del detalle del catálogo muestra patrón,
cobertura, publicación y solución, sin badges de estado. Debajo aparece
`evidencia_principal`, la fila de evidencia con mayor residual absoluto, por
ejemplo:

```text
Evidencia principal: C1 AP01 P — residual +7.27 s · peso 1
```

Si no hay anomalía de fases, la sección muestra **Sin inconsistencia de fases** y
la explicación de la solución (`explicacion_sospechoso`), por ejemplo el residuo
al slab. La tabla completa queda dentro de **Ver evidencia del indicio**, con
las cifras secundarias (`Disponibles`, `Azimutal gap`, `Residuales altos`,
`Fases inconsistentes`, `Picks antes del origen`).

El listado enlaza cada evento al detalle del catálogo en `#indicios-fases`. No
existe una página separada de indicio ni un botón **Mapa** en el listado: el
detalle del catálogo es el destino único.

La sección de indicios no tiene botones de navegación propios. El mapa, el
perfil y los controles de tiempos viven en `_mapa_detalle.html` y
`_estaciones_mapa_tiempos.html`. El **Listado comparativo de llegadas** se
movió a `results/_listado_llegadas.html`, se incluye después del mapa y
`abrirPropagacion()` lo muestra; `cerrarPropagacion()` lo oculta. Los analistas
pueden abrir el detalle del catálogo de sus propios eventos; el resto sigue
restringido.

La clasificación **sospechoso** se reutiliza de `plots.clasificar_eventos` y
`sismicidad.es_sospechoso`. El listado de revisión la toma de la caché de
paneles (`paneles/catalogo_<fuente>.json`), que incluye `sospechoso`,
`perfil`, `along_km`, `perp_km` y `residuo_km`. `_filas_revision()` arma un
mapa por `origen.fila` y no vuelve a leer el catálogo ni a clasificar cada
evento; las candidatas de orígenes alternativos usan el mismo mapa. Si el panel
no está disponible, usa `_clasificacion_sospechoso()` como respaldo. Agrega,
con `_filas_sospechosas_sin_fase`, las soluciones con cruce Eventquery y
solución sospechosa que no tienen indicio de fase. Las soluciones sin cruce y
sin fase no se listan; quedan en los paneles.

`leer_csv()`/`leer_filas()`, `cargar_indice()` y `picks_coverage.leer()`
mantienen una caché en memoria por `(ruta, mtime_ns, tamaño)`, acotada a 4, 8 y
4 entradas. Devuelven copias superficiales de las filas para que los filtros y
el orden no modifiquen la caché de primer nivel. Si el worker reescribe el
archivo, cambia `mtime`/tamaño y la entrada se reemplaza; los errores no se
cachean. La caché de paneles es un JSON persistente y se comparte entre
workers; la de CSV es por proceso. La huella del panel usa `v10` para invalidar
los JSON anteriores a `residuo_km`/`perp_km` y a las optimizaciones de listados.

Los JSON Lines grandes (`arribos.jsonl`, `estaciones_sin_arribos.jsonl`) tienen
un índice en memoria por `event_id` y firma del archivo, acotado a 6 entradas.
`leer_arribos_eventos()` y `leer_estaciones_sin_arribos_eventos()` usan los
desplazamientos para leer solo las líneas de los eventos candidatos, sin
decodificar cientos de miles de registros. `_filas_sospechosas_sin_fase()`
primero filtra los candidatos con cruce y luego pide únicamente sus arribos y
estaciones. Si el archivo cambia durante la indexación, se descarta el índice y
se vuelve a leer completo.

`_combinar_picks()` usa `picks_coverage.leer_crudo()`, que no decodifica
`detalle`, y solo decodifica las filas que tienen señal analizada o un
resultado persistente. `picks_signal.resultados_por_evento()` consulta los
resultados vigentes por `event_id` sin calcular huellas; la huella se calcula
solo para los eventos que tienen resultado. `distancias_canonicas()` acepta
`event_ids` y usa los lectores indexados de canónicos, de modo que no recorre
todos los arribos cuando solo hay unos pocos eventos analizados.

`indicios._indice_cruces_eventquery()` cachea el índice de
`atribucion_<fuente>.csv` por firma del archivo, acotado a 8 entradas.
`_filas_revision()` lo carga una vez y lo pasa a `estado_cruce_eventquery()`.

`panels._antecedentes_panel()` también consulta resultados por evento y solo
decodifica/calcula huella de filas con estado terminal; las distancias
canónicas se calculan solo para eventos analizados.
`referencias._buscar_evento()` usa un índice por clave de tiempo para no
recorrer todo el catálogo por cada fila de atribución.

`catalog_export._clasificaciones_panel()` reutiliza el panel cacheado para
asignar `perfil`, `along_km`, `perp_km`, `residuo_km` y `sospechoso` a los
eventos del catálogo. `plots.eventos_catalogo()` evita volver a ejecutar
`asigna_perfiles` cuando recibe esas clasificaciones.

##### Rendimiento medido

Medición local sobre el trabajo de noviembre de 2026: 2 990 filas de revisión,
2 979 filas de cobertura de picks y un `revision_picks_seiscomp.csv` de 47 MB,
con la caché de paneles del catálogo ya generada en disco. "Después" es el
primer request de un proceso nuevo (cachés en memoria frías); entre paréntesis,
el segundo request.

| Vista | Antes | Después |
|---|---:|---:|
| Listado de Revisión (`/indicios`, Todos) | 62,9 s | 4,7 s (1,9 s) |
| Listado de Revisión (`/indicios`, Prioritarios) | 62,9 s | 1,4 s |
| Paneles (`/paneles?dataset=catalogo_seiscomp`) | 13,1 s | 1,0 s |
| Paneles detalle de perfil P001 | 12,8 s | 0,6 s |
| Resultados catálogo (`seiscomp`) | 11,5 s | 2,6 s (0,7 s) |

La primera visita después de desplegar o de cambiar la huella del panel agrega
la regeneración única de `paneles/catalogo_<fuente>.json`. Las cifras son
orientativas y dependen del tamaño del catálogo y del disco. El HTML de
Revisión con **Todos** sigue siendo grande (unos 22 MB) y Paneles incrusta el
JSON del panel; la paginación y el JSON diferido son la siguiente etapa.

##### Veto por tendencia histórica

Un evento puede seguir la tendencia local de profundidad de la sismicidad
histórica aunque el residual al slab y el `knn` lo marquen. Para evitar ese
falso positivo, `core/sismicidad.py` aplica un veto:

- ventana de 20 km horizontal y ±20 km de profundidad;
- al menos 2 vecinos históricos;
- profundidad a ≤ 20 km de la mediana local;
- `d_knn` ≤ 20 km.

El resultado conserva `vetado_por_tendencia`, `tendencia_vecinos` y
`tendencia_mediana_km`. No se aplica a eventos sin perfil.

Para revertir sin cambiar código:

```text
# .env
RCS_VETO_TENDENCIA=0
```

Reiniciar `web` y `worker`. La caché de paneles incluye una huella de
`CRITERIOS_SOSPECHOSO`, así que se recalcula sola con los criterios anteriores.

La salida queda en:

```text
resultados/indicios/indicios_<fuente>.csv
resultados/indicios/calidad_<fuente>.csv
resultados/indicios/indicios_<fuente>_detalle.csv
resultados/indicios/resumen.json
resultados/revision_picks_<fuente>.csv
```

El CSV conserva las filas de fase. Como el generador no conoce la clasificación
de solución, sus campos `revision_prioritaria` y `prioridad` son conservadores:
un evento con cruce y fase fuerte queda en **Media** (calidad de catálogo), no
en Alta. El listado y el detalle recalculan la prioridad con la solución. La
columna `cruce_eventquery` contiene `con_cruce`, `sin_cruce` o `sin_evaluar`. El
esquema actual de estos reportes es 8; al cambiarlo, `asegurar_indicios` los
regenera.

El esquema 8 agrega la cobertura de picks. `picks_coverage.generar` corre al
final de `generar_indicios` y escribe
`resultados/revision_picks_<fuente>.csv`. Para cada evento cuenta:

- estaciones cercanas sin arribo (`sin_picar_n`);
- estaciones sin ninguna fase usada (`no_usadas_n`);
- fases no usadas de estaciones que sí aportaron con otra fase
  (`fases_no_usadas_n`), guardadas aparte en `fases_no_usadas`;
- total, distancia mínima, prioridad y lista compacta de estaciones.

Una estación con una fase usada no se cuenta como «sin aportar» aunque otra de
sus fases haya quedado fuera. Esas fases se informan en
`fases_no_usadas` y no suman a `no_usadas_n` ni a `total_n`.

El radio y los umbrales se controlan con:

```text
RCS_PICKS_RADIO_KM=400
RCS_PICKS_CERCA_KM=100
RCS_PICKS_MAX_CANDIDATAS=60
RCS_SENAL_MAX_CANDIDATAS=30
```

El listado de revisión une `indicios_<fuente>.csv` con
`revision_picks_<fuente>.csv`. Un evento que solo tiene cobertura de picks se
agrega con `tipos_indicio=picks_faltantes` y aparece en la pestaña
**Sin aportar**. La prioridad final es la mayor entre la prioridad de
fases/solución y la de picks. La columna **Sin aportar** muestra
`sin picar + no usadas`.

Además, `_filas_revision()` carga `calidad_<fuente>.csv` en un índice por
evento y completa las filas que entraron por picks, solución sospechosa o
soluciones alternativas con `cruce_eventquery`, `n_disponibles`, `n_usadas`,
`patron`, `contexto`, `max_residual_usado`, outliers y `wadati_*` cuando están
vacíos. La clasificación del panel (`sospechoso` y `sospechoso_residuo_km`) se
aplica después a todas las filas, de modo que una fila de picks evaluada
muestra su cruce, solución y calidad reales en vez de columnas vacías.

`_combinar_picks` marca esas filas con `motivo=picks`; `_filas_revision` las
expone como `solo_picks` solo cuando no existe una evaluación de fases con
estaciones usadas (`n_usadas > 0` en `calidad_<fuente>.csv`). Aunque su
prioridad de picks sea Alta o Media, las filas que entraron solo por picks no
se marcan como `revision_prioritaria`, para que la pestaña **Revisión
prioritaria** siga significando cruce/solución o fases. En la plantilla, las
filas realmente sin evaluación de fases muestran **No evaluado (solo picks)** en
**Cruce / pub.** y **No evaluada** en Solución, y **Solo cobertura de picks**
como motivo de prioridad. Si la fila también tiene fases o solución, `motivo`
pasa a `ambas` y sí puede entrar en la revisión prioritaria. Si la fila nace
por picks pero luego se enriquece con una solución alternativa,
`_filas_revision` copia el cruce y la clasificación de la solución preferida
(aunque la alternativa no sea mejor) y deja de marcarla como `solo_picks` si
tiene evaluación de fases: la pestaña **Soluciones alternativas** muestra el
cruce y la solución reales, no las etiquetas de solo picks.

La confirmación de señal es una segunda etapa bajo demanda. El reporte guarda
`senal_n`, `senal_estaciones`, `senal_estado` y `senal_actualizado`. Los estados
son `pendiente`, `analizado`, `sin_datos` y `sin_candidatas`. Las marcas de
ejecución del análisis (`analizado_en`, `senal_actualizado`, `analyzed_at` y
`actualizado`) se mantienen en UTC y se serializan con offset explícito
(`+00:00`); la interfaz las muestra con la etiqueta **UTC**. Las horas de eventos
y fuentes no se modifican.

Las candidatas de señal salen de `detalle`, que ya excluye a las estaciones con
alguna fase usada. El detalle de la ficha muestra esas fases aparte en
**Fases no usadas en estaciones que sí aportaron** y no las suma al conteo de
estaciones sin aportar. `_anotar_senal` lee `fases_no_usadas` del reporte y las
expone en `revision["senal"]["fases_no_usadas"]`.

La tarjeta **Cola de señal** de la pestaña **Sin aportar** llama a
`POST /jobs/<job_id>/indicios/senal`. La ruta exige el permiso
`trabajos.crear`, valida que el servicio de correlación esté configurado y
encola `tasks.analizar_senal_picks`. La tarea procesa hasta 50 eventos
pendientes y omite los que ya tienen un estado terminal. El avance se consulta
en `GET /jobs/<job_id>/indicios/senal/<task_id>`.

El POST acepta `fuente` y una lista de `eventos`. Si `eventos` viene vacío,
toma los pendientes en el orden del reporte; si viene con IDs, procesa
exactamente esos eventos. El mismo endpoint sirve para **Analizar estos N**,
**Analizar seleccionados** de la cola, el botón **Analizar señal** de la tabla
de revisión y el enlace **Analizar** de una fila.

En la tabla de revisión, `senal_picks.js` reutiliza las casillas
`.seleccion-revision` que tienen `data-senal-pendiente="1"` y envía sus
`data-evento`. Solo incluye eventos con cobertura y señal pendiente, y no
modifica la selección ni el flujo de **Agregar a la bandeja**.

La celda **N con señal** incluye un botón `.js-senal-detalle` con
`data-senal-estaciones`, el mismo texto de `picks_senal_estaciones`
(`ETIQUETA (bandas); ...`), y `data-senal-distancias`, un JSON con
`{etiqueta: km}`. Además recibe `data-senal-detalle`, un JSON con `claras`,
`dudosas`, `debiles`, `solo_p`, `distancias`, `origenes`, `referencia` y un
resumen compacto de `metricas` por estación (`cc_max`, `lag_s`, `sta_lta_max`,
`s_sta_lta_max`, `s_p_observado_s`, `s_p_esperado_s`, `componente`, `motivo` y
`banda`). `senal_picks.js` inicializa un popover de Bootstrap con la clase
`rcs-senal-popover` que muestra una tabla ordenada por distancia:
**Distancia · Estación · Origen · Bandas · Evidencia · Estado**. El popover
mantiene `sanitize: true` pero extiende el `allowList` de Bootstrap con las
etiquetas de tabla (`table`, `thead`, `tbody`, `tr`, `th`, `td`) y `title`;
sin eso el sanitizador elimina la tabla y deja solo los encabezados de
referencia y verificación P+S. Cada estación queda en una fila y el origen
distingue **Sin picar**, **Picada no usada** y la **Referencia usada**. Si no
hay detalle nuevo, mantiene el respaldo de `senal_estaciones`. El detalle del
evento reutiliza
`picks_signal.filas_senal`, que entrega la misma clasificación en el bloque
desplegable **Ver detalle por estación**. El resumen de la alerta usa chips
separados para los conteos y no imprime `senal_estaciones` como texto corrido;
ese campo se conserva como respaldo de datos y para el CSV. En Revisión, la
leyenda **Colores de señal** y el término de glosario `colores_senal` explican
los estados; `senal_picks.js` pinta los badges del globo con las mismas clases
de color. El glosario incluye además `origen_preferido` y
`origen_alternativo` para distinguir la solución preferida de la alternativa y
de la solución preferente del cruce con Eventquery.

Las distancias se completan con `picks_signal.distancias_canonicas`, que
calcula la separación geodésica de todas las estaciones canónicas del evento
(`estaciones_sin_arribos` + `arribos`). Así un resultado antiguo con
`detalle = null` también muestra la distancia de estaciones detectadas que no
están en el `detalle` de cobertura. La distancia del resultado tiene prioridad
sobre la canónica; si no existe en ninguna fuente, no se inventa.

El análisis de señal usa el radio del trabajo (`station_radius_km`, 400 km en
la configuración habitual) y construye candidatas desde los archivos
canónicos, no solo desde el `detalle` del reporte. `detalle_ampliado`
agrega estaciones sin picar y arribos no usados hasta ese radio, sin duplicar.
La referencia se elige primero entre los picks verticales usados
(`is_used_in_solution=True`); si no hay, cae a los no usados. Así una estación
cercana picada pero no usada queda como candidata.

Cada estación aporta hasta tres streams (`MAX_STREAMS_ESTACION=3`):
verticales para la P y hasta dos horizontales para la S. `_candidatos`
marca cada stream con `componente` (`vertical` u `horizontal`), reserva al
menos una horizontal cuando existe y no deja que las horizontales cuenten como
un vertical adicional en la regla de **Dudosa**. Para una estación picada pero
no usada, `detalle_ampliado` conserva su `pick_time` y `pick_s_time`; la
ventana de esa candidata se centra en sus propios picks. El detalle se
reconstruye desde los archivos canónicos y no reutiliza el detalle antiguo de
una estación presente en `arribos` o `estaciones_sin_arribos`; así se aplican
las horizontales y los picks nuevos al reanalizar. Para una estación sin picar
se usa el ajuste `t = a + b·distancia` de los picks usados. Las horas del
catálogo ya están en UTC; al construir el payload del sidecar se normalizan a
UTC sin desplazarlas (si una hora trae un offset explícito, se convierte el
instante a UTC).

La regla incluye una banda baja `0.5–5 Hz` y conserva `senal_debil` en
`detalle["debiles"]` cuando la correlación es aceptable pero STA/LTA no
alcanza el umbral de señal clara. Esas estaciones se muestran como **Débil**,
no suman a `senal_n` y no se confunden con una detección clara.

La verificación S-P se calcula así: `_candidatos` estima el S-P con
`(Vp/Vs - 1) * pendiente_P * distancia_hipocentral`, usando `pendiente_P` del
ajuste de picks y `Vp/Vs = RCS_SENAL_VP_VS` (1.73 por defecto). El candidato
lleva `expected_s_time` al sidecar. `core.correlacion.analizar` extiende la
ventana de la traza hasta el S esperado y calcula `s_sta_lta_max`,
`s_sta_lta_racha_s`, `s_p_observado_s` y `s_p_esperado_s`.

Cada banda se consulta con dos escalas: `PARAMETROS` (impulsiva: `STA 0.5`,
`LTA 10`, `STA/LTA 3`, racha `0.7`) y `PARAMETROS_EMERGENTE` (emergente:
`STA 1.0`, `LTA 20`, búsqueda 3 s antes / 8 s después, `STA/LTA 2`, racha
`0.2`). Para la pasada impulsiva, las candidatas se agrupan por
`_p_after_candidato`: la búsqueda de P llega hasta `S_esperado - 1 s`, con un
máximo de `P_AFTER_MAX_S` (12 s). Así se cubren llegadas P que el ajuste 1D
predice varios segundos antes. `_fusionar_respuestas` conserva la P de la
ventana que mejor la confirma y la S de la ventana que mejor la confirma; si
ninguna confirma, conserva el mayor pico como evidencia. `_pasa_p` exige
umbral, racha y pico P dentro de `[P_esperado - 3 s, min(P_esperado + 12 s,
S_esperado - 1 s)]` (o ±4 s en picks propios). `_pasa_s` exige umbral, racha y
coherencia S-P. La P se acepta desde verticales y, para estaciones con pick
propio, desde horizontales como respaldo; la S se busca en horizontales o, como
respaldo, en el vertical. En picks propios se acepta un onset impulsivo: P
desde `STA/LTA >= 3` con `racha >= RACHA_MIN_PROPIO` (0.2 s) y S desde
`s_sta_lta_max >= S_STA_LTA_MIN_PROPIO` (2.0), sin exigir la racha de 0.7 s. En
ambos casos se exigen al menos dos bandas con S y
`|S-P observado - esperado| <= RCS_SENAL_SP_TOLERANCIA_S` para confirmar la
estación. Si no hay P pero la S es clara, `_s_tiempo_ok` confirma la S por su
tiempo respecto del S esperado (`±TOLERANCIA_S_SOLA_S`, 8 s) y la estación se
mueve a `detalle["solo_s"]`. Las que solo tienen P se mueven a
`detalle["solo_p"]`. Ninguna se cuenta en `senal_n`; `senal_n` sigue siendo
P+S. Si el sidecar no envía métricas de S, `detalle["s_verificada"]` queda en
`false` y se mantiene el criterio P anterior.
`RCS_SENAL_SP_VERIFICAR=0` desactiva la exigencia S-P sin reconstruir el
sidecar. `RCS_SENAL_EMERGENTE=0` desactiva la segunda escala y deja solo la
ventana impulsiva. El límite del sidecar (`core.correlacion.MAX_CANDIDATOS`) es
500 para cubrir las estaciones de 400 km con hasta tres componentes; si se
cambia, hay que reconstruir la imagen `disponibilidad`.

Al terminar un lote o una corrida, el componente compartido
`app/static/js/senal_progreso.js` muestra la tarjeta flotante de progreso, con
`position-fixed`, spinner, barra, porcentaje, tiempo transcurrido y el paso en
curso. `senal_picks.js` delega en `window.RCSSenalProgreso` y mantiene su barra
interna como resumen. Antes de recargar guarda `window.scrollY` en
`sessionStorage` bajo `rcs:senal-scroll`; al cargar vuelve a esa posición y
muestra un aviso temporal con el resultado. Los errores, pausas y
cancelaciones muestran la tarjeta, pero no recargan. La selección de Revisión
se conserva en `localStorage` aunque el filtro actual oculte algún evento
analizado; en ese caso se avisa cuántos quedaron fuera del filtro.

La tarea informa `fase`, `procesados`, `total`, `evento`, `paso` y
`paso_total` en el estado `PROGRESS`. `analizar_evento` avisa antes y después
de cada banda con la referencia en curso; el frontend usa `paso/paso_total`
para la barra y `fase` para el texto. Así un análisis de un solo evento
también muestra avance (por banda) y no queda fijo en `1 de 1`.
Al terminar guarda un resumen en `resultados/senal_ultimo_<fuente>.json`, que la
pantalla muestra como **Último análisis**; su fecha se muestra en UTC.

La revisión acepta los parámetros `orden`, `senal` y `q`. `orden` puede ser
`recomendado`, `fecha`, `sin_aportar`, `distancia` o `cobertura`; `senal` puede
ser `pendiente`, `con_senal`, `sin_senal` o `sin_datos`. `q` filtra por evento,
ID de fuente, fecha/hora, región o analista antes de ordenar y de armar la cola.
El orden recomendado usa los niveles A–E descritos abajo y, dentro de cada
nivel, cobertura fuerte, cantidad y proporción de estaciones sin aportar,
distancia mínima y fecha. Además, las filas con `cruce_preferencia.multiple`
que comparten la misma referencia Eventquery se agrupan como un bloque: el
bloque se ordena por la mejor clave recomendada entre sus integrantes y, dentro
de él, la solución preferente aparece primero. La paginación usa esos bloques
contiguos para no partir un grupo entre páginas (`_paginas_revision_agrupadas`).
El selector muestra una ayuda breve del criterio activo (`AYUDAS_ORDEN`).

El orden recomendado se aplica también a la cola: los próximos 50 que muestra
la tarjeta son los mismos que se envían al análisis.

Los niveles del orden recomendado son:

- **A:** `con_cruce` + `sospechoso` + prioridad base Alta.
- **B:** `con_cruce` + (`sospechoso` o prioridad base Media).
- **C:** `sin_cruce` + `sospechoso` + prioridad base Alta/Media.
- **D:** fase fuerte sin cruce.
- **E:** solo cobertura de picks.

Las corridas largas se guardan en `picks_signal_runs` y
`picks_signal_run_items`. `POST /jobs/<job_id>/indicios/senal/corrida` crea la
corrida con los eventos pendientes en el orden activo y encola
`tasks.procesar_corrida_senal`. La tarea procesa un lote de 25 eventos, actualiza
contadores y se reencola mientras queden pendientes.

Estados de la corrida: `queued`, `running`, `paused`, `done`, `cancelled` y
`error`. Los endpoints de estado, pausa, reanudación y cancelación son:

```text
GET  /jobs/<job_id>/indicios/senal/corrida/<run_id>
POST /jobs/<job_id>/indicios/senal/corrida/<run_id>/pausar
POST /jobs/<job_id>/indicios/senal/corrida/<run_id>/reanudar
POST /jobs/<job_id>/indicios/senal/corrida/<run_id>/cancelar
```

El POST de creación acepta `modo`:

- `pendientes`: solo eventos sin resultado terminal;
- `sin_datos`: solo eventos con estado `sin_datos`;
- `todo`: todos los eventos con cobertura de picks, incluidos los ya analizados.

Los modos de reanálisis usan `incluir_terminales=True` al crear la cola. El
endpoint corto `POST /jobs/<job_id>/indicios/senal` acepta `forzar=1` para
reanalizar un evento terminal concreto; sin ese campo mantiene el
comportamiento normal de solo pendientes.

Cada evento de la cola pasa por `pending`, `running`, `done` o `error`. Si el
servicio de correlación no responde, la corrida queda `paused`, el evento vuelve
a `pending` y se puede reanudar. Los resultados ya calculados se guardan en
`picks_signal_results`, así que cancelar o pausar no los pierde.

`picks_signal.analizar_evento` calcula el tiempo esperado de P con un ajuste
lineal sobre la distancia hipocentral; si hay menos de tres picks usa
`t ≈ d/6`. Luego consulta el servicio `disponibilidad` con las bandas 1–5,
1–10, 2–15, 3–10 y 2–25 Hz. El lote se cuenta por estación (30 por defecto,
configurable con `RCS_SENAL_MAX_CANDIDATAS`): se incluyen todos los verticales
de las estaciones seleccionadas. Una estación cuenta como señal clara si
aparece en al menos dos bandas con `sta_lta_racha_s >= 0.7` y clasificación
`podria_picarse` o `senal_detectada`. La correlación no es obligatoria: se
guarda como contexto. La regla se aplica por estación y solo en el canal
vertical. Si la estación tiene al menos dos verticales con datos y solo uno
supera la regla, `_combinar` la marca como **dudosa** en
`detalle["dudosas"]` y no la suma a las señales claras. Así se evita que un
transitorio de un único canal, como `C.GO01..HNZ` sin señal en `BHZ`, cuente
como señal confirmada.

`_streams_verticales` ordena los canales verticales de la estación por utilidad
para 1–25 Hz: HHZ/HNZ/EHZ/SHZ, luego BHZ y al final LHZ/VHZ. Incluye hasta tres
verticales por estación y `_combinar` agrupa por estación, de modo que si un
vertical no tiene datos pero otro sí, la estación puede confirmarse. El detalle
guardado incluye `candidatas_labels`, la estación de referencia y las métricas
por stream y banda (`cc_max`, `lag_s`, `sta_lta_max`, `sta_lta_racha_s`,
`clasificacion` y `motivo`).

La ficha del evento anota el resumen de señal y una columna **Señal** en
**Sin arribos**; `picks_signal.resultado_evento` busca el resultado vigente por
evento y huella.

Los resultados se guardan en la tabla `picks_signal_results`, separada del CSV
de cobertura. Cada fila tiene una huella calculada con los datos del evento,
las candidatas y una huella de los parámetros de la regla. Al leer la revisión
se usa el resultado solo si la huella coincide; si el evento o sus candidatas
cambiaron, la fila vuelve a quedar pendiente. Así una regeneración de
`revision_picks_<fuente>.csv` no borra el análisis ya hecho. La tabla guarda
también el detalle por estación y banda, el estado, el error y las fechas de
análisis.

`picks_coverage.actualizar_senales` actualiza el CSV en una sola escritura y
`picks_signal.completar_reporte` lo repuebla desde la base después de regenerar
la cobertura. La base es la fuente de verdad; el CSV queda como reporte y caché
de lectura.

Antes de eliminar un trabajo, `eliminar_trabajo` llama a
`picks_signal.importar_reporte` para guardar en la base los resultados que solo
están en el CSV. Si el respaldo falla, la eliminación se cancela con
`JobNoEliminable` y el workspace se conserva. Así, borrar el trabajo no pierde
el análisis de señal; queda disponible por fuente, evento y huella para un
trabajo futuro.

El esquema 7 agregó el resultado de Wadati por evento, calculado en
`evaluar_evento` con los arribos que ya están en memoria: `wadati_n`,
`wadati_vp_vs`, `wadati_r2`, `wadati_dispersion` y `wadati_calidad`
(`consistente`, `preliminar`, `dudoso`, `insuficiente`). Es un dato descriptivo:
no interviene en `prioridad`, `revision_prioritaria`, el orden por defecto ni
los informes. El listado muestra la columna **Wadati** con un badge de color
según `wadati_calidad`; si la calidad es `dudoso` y `wadati_vp_vs ≤ 1`, el badge
es **Vp/Vs inválido** en rojo. Debajo se muestran `N` y `Vp/Vs`, y el detalle
completo queda en el tooltip. La columna `wadati_orden` se calcula al leer el
listado para permitir ordenar; no se guarda.

El listado agrega, además, las soluciones con cruce Eventquery y solución
sospechosa que no tienen anomalía de fases. Esas filas se construyen desde la
caché de paneles y se completan con una evaluación de sus arribos y estaciones
para mostrar `n_disponibles`, `n_usadas`, `max_residual_usado` y `contexto`
(cobertura). Conservan el motivo **Solución sospechosa** y el patrón **Sin
inconsistencia de fases**.

##### Cruce con la referencia: extras y sin cruce

`indicios.detalle_cruce()` reúne los dos antecedentes del cruce y los guarda en
un único artefacto:

```text
resultados/indicios/cruce_eventquery.json
{
  "version": 4, "generado", "huella",
  "extras":    { "total", "grupos": [] },
  "sin_cruce": { "total", "eventos": [] }
}
```

**Coincidencias extra.** Agrupa `datos/atribucion_<fuente>.csv` por
`n_fila_eventquery`, deduplica las filas y conserva las referencias con más de
una solución local. Cada solución se resuelve a su evento canónico por hora y
posición (`_buscar_evento_local`) para obtener `event_id` y `raw_index`.
`extras.total` es la suma de `len(soluciones) - 1` por grupo.

**Eventos sin cruce.** `_eventos_sin_cruce()` toma el catálogo de la fuente de
referencia (`fuentes_manifest.referencia()`) y conserva los eventos cuyo
`raw_index` no aparece en ninguna atribución. Para cada uno busca el candidato
local más cercano en las fuentes locales no derivadas con estas ventanas:

| Constante | Valor | Uso |
|---|---|---|
| `VENTANA_CANDIDATO_SEG` | 120 s | ventana de revisión |
| `VENTANA_CANDIDATO_KM` | 50 km | límite de distancia (~0.5°) |
| `VENTANA_COMPATIBLE_SEG` | 6 s | diferencia de tiempo compatible |
| `VENTANA_COMPATIBLE_PROF_KM` | 20 km | diferencia de profundidad compatible |
| `VENTANA_COMPATIBLE_MAG` | 0.5 | diferencia de magnitud compatible |

El evento guarda además `criterio` con `estricto`, `amplio` y `texto`. Los
umbrales espejo de `core/compara.py` son `MAX_SEG_ESTRICTO=3`,
`MAX_LAT_LON_ESTRICTO=1.0`, `MAX_SEG_AMPLIO=6` y `MAX_LAT_LON_AMPLIO=2.0`. El
texto explica si el par quedó fuera del cruce estricto pero dentro del amplio
(visible en `informes/no_act_<fuente>_amplio.txt`), o fuera de ambos. Si el par
cumple el estricto, el texto queda vacío.

El candidato se elige por el menor puntaje `dt/120 + dist/50`. Se marca
`compatible` solo si `dt <= 6 s`, `|Δprofundidad| <= 20 km` y
`|Δmagnitud| <= 0.5`; si falta profundidad o magnitud, no se puede confirmar.
En cualquier otro caso dentro de la ventana se marca `cercano` y
`motivo_clasificacion` acumula las causas (`Δt`, `Δprofundidad`,
`Δmagnitud`, `sin profundidad comparable`, `sin magnitud comparable`). Si los
tipos de magnitud difieren, `nota_magnitud` lo indica sin bloquear la
compatibilidad.
Fuera de la ventana estricta no se descarta el evento: se busca un
`candidato_ampliado` con `VENTANA_AMPLIADA_SEG=600` y
`VENTANA_AMPLIADA_KM=300`, usando el mismo puntaje normalizado. Ese candidato
se marca `clasificacion="ampliado"` y `motivo_clasificacion` indica que es una
posible relación fuera de los criterios automáticos. Si el evento local ya
tiene una fila en `atribucion_<fuente>.csv`, se agrega `atribuido_a` con la fila
Eventquery, fecha y parámetros. Si tampoco hay candidato ampliado, se guarda
`MOTIVO_SIN_CANDIDATO` («Sin evento local dentro de 120 s y 50 km»).

El evento de referencia conserva `fila`, `evento`, `fecha`, coordenadas,
profundidad, magnitud, tipo, región y percibido. El candidato agrega `lat`,
`lon`, `profundidad`, `magnitud`, `tipo_mag`, `analista` y `region`. El evento
guarda además `diferencias` (lat, lon, profundidad, magnitud) calculadas solo
cuando ambos valores existen; se usa la convención candidato − referencia.

La huella incluye el `tamaño-mtime` de cada `atribucion_*.csv`, del
`catalogo/<referencia>/eventos.jsonl` **y** del catálogo local de cada fuente con
atribución, porque el candidato depende de esos eventos. El artefacto guarda
también `parametros` con las ventanas estricta y ampliada. Si no coincide la
huella, la versión, o cambian los parámetros, `leer_detalle_cruce()` recalcula y
reescribe el artefacto. La versión actual es `VERSION_CRUCE=5`. Se genera al
final de `generar_indicios` y
también de forma perezosa la primera vez que se abre el detalle de un trabajo
anterior. Leerlo cuesta ~0.1 ms; recalcular, ~40–55 ms.

La información de preferencia por candidato agrega `misma_fuente_multiple`,
`otras_fuentes`, `fuentes_alternativas`, `preferente_sobre_otras_fuentes` y
`tooltip_otras_fuentes`. La preferencia sigue siendo global entre fuentes
locales; cuando la contraparte está en otra fuente, Revisión y Paneles muestran
«Preferente sobre <fuente>» y el tooltip con el candidato alternativo, sin
mezclar filas de fuentes distintas en la tabla.

`indicios.relaciones_sin_cruce_por_evento()` invierte ese mismo cálculo para
obtener un mapa `(fuente, evento_local) -> relación` con el tooltip de alerta.
`results._filas_revision` y `panels._eventos_vista` agregan el campo
`posible_relacion_sin_cruce` solo a las filas locales con `cruce_eventquery` =
`sin_cruce`; las plantillas de Revisión y Paneles (y `paneles.js`) muestran el
símbolo `⚠` y el tooltip únicamente cuando ese campo existe. El resto de los
`Sin cruce` conserva un tooltip neutro sin sugerir una publicación
desactualizada.

`jobs._contexto_detalle` lo carga solo para usuarios con `trabajos.todos` y usa
`extras.total` y `sin_cruce.total` para los conteos de la tarjeta, de modo que
los números y las tablas siempre coinciden. La plantilla `jobs/_page.html`
muestra **Ver extras** y **Ver sin cruce** con un `collapse` cada uno. Dentro de
**Ver sin cruce**, la tabla incluye una columna **Fuente** con
`candidato.etiqueta` o `candidato.fuente`; el botón **Comparar** expande una
fila (`<tr class="collapse">`) con la tabla lado a lado y una fila **Fuente**.
Los enlaces a cada evento abren el detalle en la misma pestaña. El detalle
calcula `volver_es_trabajo` comparando la ruta de `volver` con `jobs.detalle`:
si coinciden, oculta el botón fijo **Volver al trabajo** y deja solo el botón
contextual, con su ancla y etiqueta (**Volver a Sin cruce** para los enlaces de
la tabla).

Dentro de la comparación, **Ver mapa comparativo** carga
`/jobs/<job>/indicios/sin-cruce/<fila>/mapa.png`. El endpoint lee el artefacto
(no vuelve a resolver catálogos) y llama a `plots.mapa_comparacion_cruce()`, que
reutiliza `generar_mapa_grupo()` con dos eventos: `rol="publicado"` para la
referencia y `rol="local"` para el candidato. `modo="auto"` dibuja planta y
perfil, igual que No actualizados. Para no quedar con un zoom de pocos
kilómetros, pasa `contexto=(lat_media, lon_media)` y
`contexto_margen=MARGEN_CONTEXTO_COMPARACION (1.0°, 0.75°)`; así la planta cubre
unos 200 × 150 km con costa y localidades. `plot_cli.py` aplica ese margen en
`_extent_con_contexto`. La clave de caché incluye job, fila, evento local, fecha
y margen. La imagen se pide recién al pulsar el botón (`data-src` +
`app.js`), para no generar mapas al abrir el trabajo. Si el renderizador falla,
el motor devuelve el PNG de «Mapa no disponible».

La columna **Analista** muestra el nombre de la fuente. Si no coincide con un
usuario activo, se agrega ` · sin usuario` en texto pequeño y el evento queda
visible pero no asignable. El filtro de analista incluye los nombres de la fuente
sin usuario con el prefijo `fuente:`; en ese caso las casillas de selección se
deshabilitan.

El listado muestra un aviso **Filtro activo** con el alcance seleccionado y el
conteo de eventos. El botón **Quitar filtro** vuelve a **Todos los indicios**.

La columna **Inconsist. fase** detalla los indicios de fases. Para
eventos que solo tienen solución sospechosa se muestra **Sin inconsistencia de
fases**. La vista no tiene una columna **Motivo** separada: la combinación se
deduce de **Solución** y **Inconsist. fase**.

La celda **Solución** muestra el residuo al slab en la misma línea como
`slab X km`. Es la diferencia vertical entre la profundidad del evento y el slab
de subducción; no es un residual de tiempos de fase.

El pipeline ejecuta el paso `generar_indicios` después de las comparaciones y
antes de `detectar_repetidos`. El reporte no modifica el catálogo canónico ni la
base de la fuente.

`generar_indicios` **no ejecuta el sidecar de señal**. Después de generar la
cobertura de picks, lee los resultados ya guardados en `picks_signal_results` y
llama a `_senal_evento()` para enriquecer cada evento con `senal_estado`,
`senal_n`, `senal_solo_p_n`, `senal_solo_s_n`, `senal_pendiente`,
`senal_fuerza` y `senal_estaciones`. Si no hay análisis, la fila queda como
`senal_pendiente` y no cambia la prioridad.

Los tipos nuevos son `senal_sin_pick`, `pick_no_usado_con_senal`, `solo_s`,
`p_desfasada` y `cobertura_senal`. `senal_sin_pick` y
`pick_no_usado_con_senal` pueden subir la fuerza; `solo_s` y `p_desfasada`
quedan como calidad salvo que coincidan con una solución sospechosa.
`p_desfasada` usa `UMBRAL_P_DESFASADA` y compara `sta_lta_time` con
`expected_time` de la métrica cruda. El esquema de indicios sube a la versión
`9`; un análisis de señal posterior actualiza solo la fila del evento cuando se
vuelve a generar la revisión, sin recalcular todo el lote.

El estado de **cruce Eventquery** se usa como contexto, tomado de
`datos/atribucion_<fuente>.csv`; no es un resultado del análisis.
`revision_prioritaria` es verdadero cuando la solución tiene cruce Eventquery y
solución sospechosa (prioridad Alta o Media).

La referencia de publicación es **Eventquery**. Cada fuente local con arribos se
cruza contra ella y deja una atribución por fuente. El resumen separa
`eventos_referencia` (eventos únicos de Eventquery) de `soluciones_con_cruce`
(soluciones locales que cruzaron, sumadas por fuente). Una referencia puede
tener varias soluciones locales; por eso `soluciones_con_cruce` puede superar a
`eventos_referencia`. `coincidencias_extra` es la diferencia entre ambas.
`referencias_con_cruce` y `referencias_sin_cruce` indican cuántas referencias
tienen o no al menos una solución local asociada. Las fuentes con `derived=true`,
como Central, no se usan como referencia ni suman a los conteos de cruce.

La comparación temporal usa la diferencia absoluta del instante completo, no la
hora del día. Así dos eventos de fechas distintas con la misma hora no se
confunden.

La vista **Revisión de eventos** permite ver **Prioritarios**, **Con cruce
Eventquery** o **Todos**. El parámetro de URL es
`alcance=cruce_eventquery`; `alcance=publicados` se acepta como alias y redirige
al valor nuevo. Los eventos con fase y solución normal se muestran en **Con
cruce Eventquery** y **Todos**. Los analistas ven solo sus propios eventos;
administradores y supervisores ven todo. La revisión se
solicita desde el listado: se filtra por analista, se seleccionan varios eventos
del mismo analista y se genera un informe en segundo plano. La generación crea
un **borrador** con el PDF en `review_requests` y sus eventos en
`review_request_events`; no envía correo. La tabla `event_review_requests` se
conserva como histórico del flujo anterior.

En el detalle del evento, el aviso de revisión distingue si se abrió desde
**Ver revisión** (`desde_indicios`) o desde otra tabla. En el primer caso enlaza
de vuelta al listado de revisión; en No publicados, No actualizados o Repetidos
enlaza a **Ver revisión** del trabajo y aclara que ese evento no forma parte del
listado de selección.

La generación usa Celery (`tasks.generar_informe_revision`) y deja el progreso
en Redis bajo `rcs:revision:<report_id>` durante 24 horas. El PDF se construye
con ReportLab y el respaldo DOCX con python-docx, en A4 horizontal. El informe
se guarda en `workspace/<job>/revisiones/<report_id>.<pdf|docx>`. Es compacto:
por evento incluye identificación, fecha, coordenadas, profundidad, magnitud,
analista, cruce Eventquery, solución, prioridad, motivo de prioridad, una línea
Wadati y mapa. La línea Wadati se arma con `wadati_n`, `wadati_vp_vs`,
`wadati_r2`, `wadati_dispersion` y `wadati_calidad`, que ya vienen en
`indicios_<fuente>.csv`; no se recalculan en la tarea. Solo se imprime con
`N >= 3`. No se incluye el gráfico.
No imprime el residuo al slab, el perfil, la cobertura, las estaciones usadas,
el máximo residual, la tabla de evidencia ni el enlace; esos datos quedan en la
app. El máximo de eventos por solicitud se configura con
`RCS_INFORME_MAX_EVENTOS` (50 por defecto). Los conflictos se validan dos veces:
al encolar y dentro de la tarea, antes de insertar la solicitud.

Permisos: `revisiones.ver` para consultar, `revisiones.crear` para solicitar,
`revisiones.responder` para aceptar y cerrar y `revisiones.eliminar` para
borrar. El analista asignado es el único que puede responder; administradores y
supervisores ven todas las solicitudes y los analistas solo las asignadas.
`revisiones.eliminar` es exclusivo de administradores: ni supervisores ni
analistas lo reciben.

##### Estadísticas de revisión

`GET /revisiones/estadisticas` está disponible solo para usuarios con rol
`supervisor`, comprobado con `tiene_rol(current_user, "supervisor")`. Un
usuario compuesto accede si incluye `supervisor`; un `admin` solo no accede
aunque `tiene_permiso()` lo considere global. El botón **Estadísticas** de
`revisiones/index.html` se muestra con `puede_estadisticas`.

El cálculo vive en `app/services/review_stats.py`. Consulta `ReviewRequest` con
`selectinload(events)` y `joinedload(created_by, assigned_to)`, aplica los
filtros de fecha (`notified_at`), trabajo, analista, creador, fuente, tipo,
estado y agrupación (`mes`/`semana`), y calcula en Python:

- resumen por estado, tasas de aceptación y cierre;
- tiempos de aceptación (`accepted_at - notified_at`), resolución
  (`closed_at - accepted_at`) y ciclo total (`closed_at - notified_at`), con
  promedio, mediana y P90;
- carga por analista y creador, y solicitudes por trabajo;
- motivos de `ReviewRequestEvent.motive`, tipos, prioridades e indicadores
  secundarios de `fila.tipos_indicio`;
- resultados (`parameters_changed`, `unpublished`, URL y observación);
- tendencia temporal de notificadas, aceptadas, cerradas y eventos.

`estadisticas()` agrega `histogramas.aceptacion` y
`histogramas.resolucion` con buckets fijos (`< 1 h`, `1–4 h`, `4–12 h`,
`12 h–1 d`, `1–3 d`, `> 3 d`) y porcentajes.

La plantilla `app/templates/revisiones/estadisticas.html` presenta el resumen,
las tablas, los filtros y los gráficos adaptativos. Los componentes compartidos
viven en `app/templates/components/estadisticas.html`: `barra_distribucion`
para estados y tipos, `ranking_barras` para motivos y carga por analista,
`evolucion_compacta` para menos de 3 períodos y `resumen_tiempo` para menos de 6
muestras. Sus estilos están en `app/static/css/app.css` con el prefijo
`.estadistica-`.

Con datos suficientes, la plantilla incrusta `#estadisticas-datos` y carga
`plotly.min.js` solo cuando hay algún gráfico Plotly. El JS compartido
`app/static/js/revisiones_estadisticas.js` dibuja la evolución temporal y los
histogramas de aceptación y resolución con `Plotly.newPlot` en modo responsive;
también procesa `#calidad-estadisticas-datos` en Seguimiento de calidad. Si no
hay contenedores de gráfico no carga Plotly y el JS no hace nada.
`opciones_filtros()` arma los selectores con las solicitudes visibles. No
requiere migraciones ni cambios en los modelos.

La eliminación usa `POST /revisiones/<id>/eliminar` con `revisiones.eliminar`.
El detalle calcula `puede_eliminar` y solo entonces muestra el botón y el modal
de confirmación. El modal advierte cuando el estado no es **Cerrada**. La ruta
borra el informe (`report_path`), la carpeta
`revisiones/evidencia/<request_id>` y la solicitud; sus
`review_request_events` se eliminan por cascada. Después registra
`revision.eliminar` con el trabajo, la fuente y los eventos eliminados en la
auditoría técnica y en `review_request_history`. El historial de negocio conserva
`request_id` y el detalle aunque la solicitud ya no exista, y solo es visible
para supervisores.

#### Flujo de borrador y envío

Los formularios de Paneles (`revision_publicacion`, `revision_local`), la
bandeja y el endpoint `results.solicitar_revision` solo generan borradores.
`review_reports.ejecutar()` construye el PDF/DOCX, crea la solicitud con
`status="borrador"` y no envía correo. El estado `borrador` está en
`ESTADOS_ACTIVOS`, por lo que reserva los eventos y aparece en los conflictos.

Visibilidad y permisos:

- `revisiones._puede_ver()` deja ver un borrador solo a su creador o a quien
  tenga alcance total; el analista asignado recibe 403 hasta el envío.
- El listado sin alcance total muestra los borradores propios y las solicitudes
  asignadas que ya no son borrador.
- `puede_enviar` exige `revisiones.crear` y que el usuario sea creador o tenga
  alcance total. `puede_descartar` permite al creador liberar su borrador;
  además, `revisiones.eliminar` puede descartar cualquier borrador.
- `puede_notificar` habilita la notificación posterior solo si la solicitud no
  está cerrada, no tiene `email_sent_at` y el usuario es creador o tiene
  alcance total con `revisiones.crear`.
- `puede_editar` exige estado `borrador`, `revisiones.crear` y que el usuario
  sea creador o tenga alcance total.
- El detalle muestra el PDF con **Ver/Revisar** (descarga en línea) y el
  formulario final con notificación, copias, adjunto y la casilla obligatoria
  `revisado`. Para un borrador agrega **Editar borrador** con nota, formato y
  responsable.

Rutas:

```text
POST /revisiones/<id>/enviar       # revisado, notificar, cc_1, cc_2, adjuntar_pdf
POST /revisiones/<id>/editar       # nota, formato, asignado; regenera el informe
POST /revisiones/<id>/notificar    # notificación pendiente: cc_1, cc_2, adjuntar_pdf
POST /revisiones/<id>/descartar    # borra el PDF y libera los eventos
POST /revisiones/<id>/reabrir      # solo admin/supervisor: motivo; limpia cierre
GET  /revisiones/<id>/pdf?inline=1
GET  /revisiones/historial         # historial de negocio, solo supervisor
GET  /revisiones/<id>/historial    # historial de una solicitud, solo supervisor
```

`revisiones.index` agrupa las solicitudes visibles con `_agrupar_por_trabajo()`
después de aplicar los filtros de estado y analista. El orden de la consulta
(`notified_at DESC, id DESC`) define el orden de los grupos por su solicitud
más reciente y el de las filas dentro de cada uno. Cada grupo expone `total`,
`por_estado`, `activas` (estados de `review.ESTADOS_ACTIVOS`) y
`solo_cerradas`; la plantilla usa `<details>` sin `open`, por lo que todos los
trabajos parten colapsados. La cabecera reutiliza el macro
`resumen_solicitudes`, usa un chevron CSS propio (`grupo-revisiones-resumen`) y
distingue con texto y color **Activas: N** (ámbar, solicitudes visibles en `borrador`, `notificada` o
`en_proceso`) de **Solo cerradas** (gris, todas las visibles en `cerrada`). El
glosario (`app/services/glossary.py`) explica además la agrupación por trabajo,
las etiquetas de tipo y los estados del correo **Enviado** y **Pendiente**; el
panel contextual de `/revisiones` incluye esas definiciones.
La tabla interna (`tabla-revisiones-compacta`) omite la columna Trabajo,
compacta el padding y los botones, agrupa creador y asignado en
**Responsables** (`creador → asignado`) y conserva las etiquetas de tipo junto
al estado.

Las acciones `revision.crear`, `revision.editar`, `revision.enviar`,
`revision.notificar`, `revision.aceptar`, `revision.cerrar`,
`revision.reabrir`, `revision.descartar` y `revision.eliminar` registran su
trazabilidad en `review_request_history` con actor, estado y detalle. El botón
**Historial** se muestra solo a usuarios con rol `supervisor`, y en el listado
se conservan las solicitudes eliminadas.

`reabrir` exige rol `admin` o `supervisor`, una solicitud cerrada y
`RCS_REABRIR_REVISIONES_ACTIVO=1`. Pide un motivo obligatorio, guarda en el
historial el cierre previo y devuelve la solicitud a `en_proceso`: limpia
`closed_at`, `closing_note`, la evidencia del cierre (y su archivo dentro de
`revisiones/evidencia/<id>/`) y los campos de respuesta de cada evento
(`parameters_changed`, `unpublished`, `updated_url`, `observation`). Luego
sincroniza el episodio de seguimiento de calidad. El cierre equivocado no se
borra del historial; se agrega `revision.reabrir`. Con el flag en `0` o ausente
la tarjeta no se renderiza y `POST /revisiones/<id>/reabrir` responde `404`.

`editar` valida el responsable con la misma regla de `revisiones.responder` y
rol analista/supervisor. Actualiza `note`, `report_format` y `assigned_to_id`
solo después de regenerar correctamente. `review_reports.regenerar_solicitud()`
usa el snapshot JSON `review_request_events.fila` (migración
`b6f1c8d2a4e7`) para reconstruir los eventos con sus antecedentes. Genera en un
archivo temporal, lo reemplaza al terminar y conserva el anterior si falla. La
operación es síncrona y se registra como `revision.editar`. Los borradores
anteriores sin snapshot se regeneran con los datos disponibles y muestran un
aviso.

`enviar` valida `revisado`, interpreta `notificar` y llama a
`review.leer_notificacion()` para copias y adjunto. Si
`RCS_NOTIFICACION_OBLIGATORIA=1`, fuerza `notificar=True` y la plantilla oculta
la opción de omitir el correo. Si notifica, asigna `email_cc` y
`email_attach_report`, limpia `email_error` y ejecuta
`notifications.enviar_solicitud()` de forma síncrona. Si el correo falla, el
borrador permanece para reintentar y se registra `revision.enviar` con
`ok=False`. Si tiene éxito, o si se elige no notificar, el estado pasa a
`notificada`, se actualiza `notified_at` con la hora del envío y se registra el
resultado. Sin correo se marca `email_skipped=True`.

`notificar` envía el correo de una solicitud ya enviada y sin
`email_sent_at`, mientras su estado sea `notificada` o `en_proceso`. Reutiliza
`review.leer_notificacion()` y `notifications.enviar_solicitud()`. Si tiene
éxito, limpia `email_skipped` y conserva el estado y `notified_at`; la fecha
real del correo queda en `email_sent_at`. Si falla, guarda `email_error` y
permite reintentar. El listado muestra **Pendiente** y el enlace **Notificar**
solo a quien puede hacerlo.

`notified_at` conserva la fecha de elaboración mientras la solicitud es
borrador y se actualiza al enviar. El PDF usa esa fecha bajo la etiqueta
**Elaboración**. `descartar` elimina el informe, la evidencia y la solicitud;
los eventos quedan disponibles de inmediato.

#### Notificación por correo

`app/services/notifications.py` envía el aviso al analista asignado cuando se
envía el borrador desde su detalle. Usa `smtplib` de la biblioteca estándar,
sin dependencias nuevas. El asunto es
`[RCS] Solicitud de revisión #<id>`.

La elección se toma en el paso final y viaja en el formulario `enviar`. Se usa
`RCS_NOTIFICAR_REVISION_DEFAULT` (`0` por defecto) solo si `notificar` falta.
Si es falso, la solicitud pasa a `notificada` con `email_skipped=True` y se
omite `notifications.enviar_solicitud()`. El detalle distingue ese caso de un
error SMTP y ofrece **Enviar notificación** mientras la solicitud no esté
cerrada.

`RCS_NOTIFICACION_OBLIGATORIA=0` permite omitir el correo en desarrollo. Con
`1`, el formulario de envío no ofrece la opción de omitirlo, el servidor fuerza
la notificación y, en modo `correo`, exige el informe adjunto. Las solicitudes
que ya quedaron pendientes pueden notificarse después aunque la variable esté
activa; si la solicitud ya está en proceso, el cuerpo del correo lo advierte.

- Si `MAIL_SUPPRESS_SEND=1`, guarda el correo en
  `workspace/<job>/revisiones/correo_<id>.eml` en vez de enviarlo.
- Si `MAIL_SERVER` está vacío, deja el motivo en `review_requests.email_error`
  y el borrador sigue disponible.
- Si el SMTP falla, guarda `email_error` y registra `revision.enviar` en la
  auditoría técnica y en `review_request_history`; la solicitud sigue visible
  como borrador.
- No se reenvía si `email_sent_at` ya está definido.
- `RCS_NOTIFICACION_MODO=correo` (actual) envía un aviso autónomo que comienza
  con **Estimado(a) <username>:**, pide revisar el **archivo PDF o DOCX
  adjunto** e incluye la nota de la solicitud. No menciona el trabajo ni la
  fuente y no incluye enlace a la plataforma. En este modo la notificación
  exige adjuntar el informe; si cae a DOCX se adjunta ese formato y el texto lo
  indica.
- `RCS_NOTIFICACION_MODO=plataforma` conserva el enlace a
  `/revisiones/<id>`, sin mencionar el trabajo ni la fuente. El enlace usa el
  `base_url` de la tarea o, si falta, `RCS_PUBLIC_URL`.
- Ambos modos incluyen la nota: “Si como resultado de la revisión cambian los
  parámetros de un evento publicado, actualícelo también en Publica.” También
  se incluye en la versión HTML.
- Las copias son optativas por defecto. El formulario pregunta si se agregan
  destinatarios en copia; al marcarlo se eligen usuarios activos con rol
  supervisor y correo. `email_cc` guarda la lista efectiva ya deduplicada
  contra el destinatario principal.
- El remitente recibe una copia oculta automática: se agrega su correo de
  usuario en `Bcc`, deduplicado contra `To` y `Cc`. Si no tiene correo o ya está
  en esas cabeceras, el envío continúa sin `Bcc`. `smtplib.send_message`
  entrega la copia sin exponer el encabezado a los demás destinatarios.
- Cada envío registra una fila en `review_request_notifications` con remitente,
  canal, estado (`enviado`, `omitido` o `error`), adjunto, `Message-ID`, fecha y
  error; sus destinatarios `to`/`cc`/`bcc` se guardan en
  `review_request_notification_recipients`. La migración
  `a9f4c7e2b1d6` crea ambas tablas y reconstruye las notificaciones existentes
  desde `review_requests` y `review_request_history`.
- La alerta de **Mi perfil** consulta `review_requests.status` y las
  notificaciones: muestra solicitudes en `notificada` o `en_proceso` al
  analista asignado que recibió correo y al revisor remitente; al pasar a
  `cerrada` desaparecen sin borrar la trazabilidad.
- `review.alertas_perfil(current_user)` se inyecta como
  `alertas_revision_global` en el procesador de contexto de
  `app/__init__.py` y se cachea por usuario en el `environ` de la petición
  durante la petición.
  `templates/base.html` muestra un botón con contador y menú de solicitudes
  activas en todas las páginas; el mismo contador aparece en **Mi perfil**.
- `review.actualizaciones_solicitud()` compara los eventos de una solicitud
  activa con el trabajo terminado más reciente que los contiene. Recorre los
  trabajos `done` posteriores al trabajo de origen, exige la fuente en estado
  `ok`, descarta trabajos cuyo período no cubre la fecha del evento y reutiliza
  `_datos_evento_solicitud`, `_indice_eventos_trabajo`,
  `_resolver_evento_otro_trabajo` y `_cambios_evento`. Devuelve
  `datos_cambiados`, `eventos_cambiados`, `trabajos_actualizados`, `cambios`,
  `resumen_cambios` y `detalle_eventos`. `alertas_perfil()` adjunta ese
  resultado a cada alerta; el globo, **Mi perfil** y el detalle de la solicitud
  muestran el aviso. Los índices de eventos por trabajo se cachean por petición
  en `_rcs_review_eventos_cache`, igual que en `estados_eventos()`.
- `RCS_NOTIFICACION_COPIAS_OBLIGATORIAS=0` permite notificar sin copias;
  `1` vuelve a exigir las copias disponibles.
- `email_attach_report` indica si el informe fue adjuntado. El archivo se lee
  desde `report_path` del workspace y se adjunta con su nombre real.

Variables: `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_SSL`, `MAIL_USE_TLS`,
`MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_DEFAULT_SENDER`, `MAIL_FROM_NAME`,
`MAIL_SIGNATURE` (líneas separadas por `|`), `MAIL_TIMEOUT`,
`MAIL_SUPPRESS_SEND`, `RCS_NOTIFICAR_REVISION_DEFAULT` y
`RCS_NOTIFICACION_MODO`.

#### Evidencia y URL por evento

El cierre exige `closing_note`; la evidencia es opcional.

- Se guarda en
  `workspace/<job>/revisiones/evidencia/<request_id>/<uuid>_<nombre>`.
- Se valida la extensión: PDF, PNG, JPG/JPEG, WEBP, DOC/DOCX, XLS/XLSX, TXT,
  CSV o ZIP.
- El tamaño máximo es `RCS_EVIDENCIA_MAX_MB` (20 MB por defecto). El guardado
  corta el archivo en streaming y borra el parcial si se excede.
- Se conserva el tamaño y el SHA-256 en `review_requests`.
- La descarga usa `GET /revisiones/<id>/evidencia` con `revisiones.ver`.
- Cada `review_request_events` guarda `parameters_changed`, `unpublished`,
  `updated_url` y `observation`.
- El campo URL no se deshabilita en la interfaz y `revision_cierre.js` solo
  ajusta `required`; al escribir una URL se marca automáticamente **¿Cambió?**.
  En el backend, si llega una URL no vacía sin `cambio_<id>`, se guarda y se
  marca `parameters_changed = True` en lugar de descartarla.
- Si el evento se marca como cambiado **y no** despublicado, la URL es
  obligatoria, debe ser `http://` o `https://` y admite hasta 1000 caracteres.
- Si el evento se marca como despublicado, la URL no se exige. Puede quedar
  vacía aunque también haya cambiado sus parámetros.
- La observación por evento es opcional y admite hasta 1000 caracteres.
- El formulario recorre los eventos de la solicitud, por lo que pide
  exactamente una fila por evento, hasta el máximo de
  `RCS_INFORME_MAX_EVENTOS`.

Si una fuente no trae residual y otra fuente local lo aporta, el adaptador lo
completa para el trabajo y deja la procedencia en `raw.residual_fuente` y
`raw.residual_temporal`. La aplicación muestra un aviso cuando el análisis usa
esos residuales temporales. No se escribe en la base de la fuente: cuando el
dato llegue a la base, el adaptador lo usará como residual nativo y el aviso
desaparecerá.

La capa agregada por estación, analista, región y fase queda para una segunda
iteración.

#### Filtros y categorías visuales

Los filtros de **Sin arribos** viajan por la URL:

| Parámetro | Uso |
|---|---|
| `radio_km` | Radio de recorte de la lista; se limita al radio exportado |
| `cerca_km` | Umbral de cercanía para colores y negritas; por defecto 50 km |
| `solo_cercanas=1` | Deja solo las filas dentro de `cerca_km` |
| `disponibles=1` | Filtro existente de disponibles y no usadas |

`station_review._filtros_sin_arribos()` calcula `radio_exportado`,
`radio_mostrar`, `radio_limitado`, `mostradas`, `resaltadas` y `texto_estado`.
Las filas no se eliminan del servicio para el render: el parcial las incluye
todas y el JavaScript las oculta o muestra. El CSV sí se filtra en el servidor
con `filas_visibles()`.

Cada fila de sin arribos lleva `_categoria`:

| Categoría | Condición | Clase CSS |
|---|---|---|
| `verificado` | Hay formas de onda (`CON_DATOS`) | `no-picada-verificada` (cerca) o `no-picada-verificada-lejos` |
| `indicio` | Evidencia por actividad ±2 h | `no-picada-indicio` (cerca) o `no-picada-indicio-lejos` |
| `sin_evidencia` | Se consultó y no hay ondas ni actividad | `no-picada-sin-evidencia` solo si está cerca |
| `normal` | Sin consultar o lejos sin evidencia | Sin clase |

Los colores y las negritas siguen al proyecto base:

- cerca y verificado: fondo verde y negrita;
- cerca e indicio: fondo ámbar y negrita;
- cerca y sin evidencia: solo negrita;
- lejos y verificado: texto verde;
- lejos e indicio: texto ámbar;
- sin consultar: sin resaltado.

En **Con arribos**, cada fila recibe `pick-manual-usada` si el pick manual entró
en la solución, `pick-manual-sin-usar` si quedó fuera, y ninguna clase si es
automático.

Reglas de visualización:

- Si la fuente no declara `arribos`, la sección no se muestra.
- Si la fuente declara `arribos` pero faltan los archivos canónicos, se muestra
  **No evaluable** con un motivo genérico, sin nombres de fuente.
- Si la fuente declara `inventario`, se muestra la solapa **Sin arribos**; si no
  lo declara, solo se muestra **Con arribos**.
- Los trabajos anteriores a esta versión no se reprocesan: quedan como
  **No evaluable**.
- El enlace entre la fila de resultados y el evento canónico usa primero
  `raw_index` (columna 0 del CSV) y, si no está, el identificador del evento o
  una coincidencia de tiempo y posición.
- Las descargas de arribos y estaciones sin arribos respetan el filtro activo y
  los permisos del detalle. Un analista o usuario de consulta solo puede
  descargar los eventos que tiene permitidos.

#### Disponibilidad de formas de onda

El contenedor `web` no tiene `scart`, el archivo SDS ni el recordstream. Por eso
la consulta real corre en un servicio auxiliar (`disponibilidad`) construido
con `Dockerfile.disponibilidad` sobre Ubuntu 24.04, la misma base del SeisComp
del host.

El servicio monta en solo lectura:

```text
${SEISCOMP_HOST_ROOT}  → /opt/seiscomp
${SDS_HOST_ROOT}       → /mnt/sds
```

y configura el entorno equivalente a `seiscomp print env`:

```dotenv
SEISCOMP_ROOT=/opt/seiscomp
PATH=/opt/seiscomp/bin:...
LD_LIBRARY_PATH=/opt/seiscomp/lib
PYTHONPATH=/app:/opt/seiscomp/lib/python
RCS_SDS_ROOT=/mnt/sds/archive
RCS_RECORDSTREAM=            # vacío: se lee global.cfg
```

Para eventos recientes que todavía no están en el SDS, la correlación usa el
recordstream como respaldo. `core.correlacion._leer_scart()` ejecuta
`scart -I <recordstream> --stdout`; sin `--stdout`, `scart` entra en modo
importación e intenta escribir en el archivo SDS, que es de solo lectura, por lo
que la correlación falla aunque los datos existan en tiempo real. El cambio está
en `core/`, que se copia a la imagen del servicio auxiliar: después de
modificarlo hay que reconstruir `disponibilidad`.

`core.correlacion.leer_traza()` mantiene una caché en memoria acotada a 64
trazas durante 600 s, con clave `(stream, desde, hasta)` redondeada a
milisegundos. Las bandas y ventanas impulsiva/emergente del mismo análisis
reutilizan la lectura de referencia y candidatas en vez de repetir SDS o
recordstream. La caché se limpia al reiniciar el servicio o con
`limpiar_cache_trazas()`.

En el navegador, las tareas cortas de análisis de señal (`senal_acciones.js` y
`senal_picks.js`) guardan el `task_id` en `sessionStorage` y siguen consultando
el estado sin el límite fijo de 600 intentos. Si se recarga la misma página,
retoman el seguimiento de la tarea guardada; al terminar o fallar borran la
clave. El intervalo se vuelve más espaciado en tareas largas y los errores
transitorios de red reintentan en vez de cerrar el seguimiento.

API interna, sin puerto publicado:

| Método | Ruta | Uso |
|---|---|---|
| `GET` | `/health` | `scart`, SDS y recordstream disponibles |
| `POST` | `/consultar` | Consulta una lista de streams para una hora de evento |

`POST /consultar` recibe:

```json
{
  "event_time": "2026-10-22T00:00:00",
  "streams": ["AI.DSPA.02.BHZ"]
}
```

y devuelve el estado por stream (`CON_DATOS`, `SIN_DATOS` o `NO_CONSULTADO`),
la fuente (`SDS` o `RECORDSTREAM`) y la cobertura encontrada. La ventana es de
±10 minutos alrededor del evento.

Flujo:

1. Al abrir la solapa **Sin arribos**, el detalle encola
   `tasks.consultar_disponibilidad` en Celery si no hay caché ni una consulta en
   curso.
2. El worker llama al servicio auxiliar.
3. El servicio ejecuta `core/disponibilidad.py` y consulta primero SDS y luego
   tiempo real.
4. El worker aplica el resultado y escribe
   `catalogo/<source_id>/disponibilidad.jsonl`.
5. El detalle consulta el estado de la tarea y, al terminar, recibe el HTML del
   parcial `_estaciones_sin_arribos.html` y lo reemplaza en el lugar, sin
   recargar la página. Luego muestra el aviso **Disponibilidad actualizada**.

El estado de la consulta se guarda en Redis:

```text
rcs:disponibilidad:<job_id>:<event_id>  →  <task_id>
```

- `SET NX EX` evita lanzar dos consultas del mismo evento.
- El TTL es de 15 minutos.
- La tarea borra la clave al terminar, incluso si falla.
- Si el usuario recarga o navega, el detalle lee la clave y reanuda el polling.
- Si ya existe la caché, no se vuelve a consultar.

El botón **Volver a consultar** fuerza una consulta nueva. Los enlaces de
descarga llevan `download` para que el overlay de navegación no quede visible
mientras el navegador descarga el CSV.

El mismo criterio se aplica al PDF/DOCX de una solicitud de revisión y a los
artefactos del trabajo. `app.js` no muestra el overlay para rutas que contienen
`/exportar`, `/descargar`, `/pdf` o `/docx`, ni para enlaces con `download`.

#### Ampliación contra la base de SeisComp

Cuando el radio pedido supera el de exportación o se marca **Sin límite**, la
app recalcula el inventario vigente contra la base de SeisComp. Esta consulta
**no** la hace el sidecar: corre en el worker, que ya tiene `psycopg2` y las
credenciales `SEISCOMP_DB_*`.

La tarea `tasks.ampliar_sin_arribos`:

1. expone `SEISCOMP_DB_*` como `RCS_DB_*` durante la consulta;
2. fuerza la conexión de solo lectura, como el runner de SeisComp;
3. llama a `core/exporta_ventana_seiscomp.no_picadas_de_evento_desde_base(...)`;
4. convierte las filas al contrato canónico;
5. escribe:
   ```text
   catalogo/<source_id>/ampliaciones/<evento>_<clave>.jsonl
   ```
   donde `<clave>` es `sinlimite` o `radio500`.

El estado se guarda en Redis:

```text
rcs:ampliacion:<job_id>:<event_id>:<clave>  →  <task_id>
```

con TTL de 15 minutos. La tarea borra la clave al terminar.

La vista ampliada se sirve en la misma página con el parámetro:

```text
.../detalle?...&ampliado=sinlimite
.../detalle?...&ampliado=radio500
```

El detalle lee el archivo de ampliación y reutiliza el parcial de estaciones,
los filtros, los colores, la descarga CSV y la consulta de formas de onda. El
CSV y la consulta de disponibilidad reciben el mismo parámetro `ampliado`, y la
clave de Redis de disponibilidad incluye la vista para no mezclar la lista
exportada con la ampliada.

La ampliación necesita que el evento canónico tenga `database` y
`source_event_id`. Los trabajos nuevos los traen; si falta `database`, se usa
`SEISCOMP_DB_NAME`. Un evento sin esos datos muestra un error claro y requiere
reexportar.

La ampliación devuelve inventario y actividad, no formas de onda. Una vez
abierta la vista ampliada, **Consultar formas de onda** funciona igual sobre sus
estaciones.

#### Límite y troceo de la consulta de ondas

Para listas ampliadas grandes se aplica un límite antes de consultar:

- `station_review.seleccionar_disponibilidad()` filtra las filas visibles
  (radio y “Solo cercanas”) y prioriza las más cercanas.
- Por defecto se consultan como máximo `RCS_DISPONIBILIDAD_MAX_ESTACIONES`
  estaciones (150).
- `RCS_DISPONIBILIDAD_MAX_STREAMS` (5000) es el máximo duro de streams.
- Las filas omitidas quedan en `NO_CONSULTADO`; no se eliminan.
- El enlace **Consultar todas** envía `todas=1`: omite el tope de estaciones,
  pero sigue respetando el máximo de streams.
- La interfaz muestra cuántas se consultan y cuántas quedan fuera.

El sidecar divide los streams en lotes de 300 (`TAMANO_LOTE`) y une los
resultados. Cada lote consulta SDS y tiempo real con su propio timeout de 20 s.
El cliente web espera hasta `RCS_DISPONIBILIDAD_TIMEOUT` (240 s) y la interfaz
hasta 300 s para “Consultar todas”.

La clave de Redis de disponibilidad incluye la vista y los filtros
(`availability.vista_clave()`), de modo que una consulta filtrada no se
confunde con la consulta completa. La clave con `todas=1` es distinta de la
automática; si el usuario recarga durante una consulta “todas”, el detalle no
la reanuda, pero la tarea sigue y deja la caché actualizada.

#### Estaciones en el mapa, propagación y tiempos de llegada

La revisión calcula dos datos derivados y los expone en el contexto:

- `tiene_coordenadas`: hay al menos una estación con coordenadas, sea de un
  arribo o de una estación sin arribos;
- `tiene_tiempos`: hay `event_time` y al menos un arribo graficable o una
  estación sin arribos con distancia.

`station_review._datos_mapa_tiempos()` arma:

- `estaciones_mapa`: puntos agrupados por `(red, estación)`. Si la estación
  tiene arribos, el punto es de tipo `arribo` y contiene `fases` con fase, hora,
  segundos, modo y uso en la solución. Si no tiene arribos, el punto es de tipo
  `sin_arribo` y conserva la categoría de evidencia, formas de onda y streams.
  Las distancias de los arribos se calculan con haversine; si faltan
  coordenadas, se usa el valor canónico (`distance_km`, en grados) multiplicado
  por 111.19.
- `tiempos_llegada`: `event_time`, posición del evento, `arribos` individuales
  con `distancia_km` y `segundos`, y `estaciones` sin arribos que no tengan ya
  un pick, para no duplicar puntos en la curva.

Los datos se calculan con las listas **completas** del evento, antes de aplicar
los filtros de tabla `solo_disponibles` y `solo_no_usadas`. El filtro de
distancia se aplica en el cliente a **todas** las estaciones, incluidas las que
tienen arribos.

`estacionesMapaFiltradas()` concentra el filtro del mapa y devuelve
`{ visibles, resumen }`:

1. Descarta por distancia. Con **Solo cercanas** usa `cerca_km` y exige una
   distancia conocida; en caso contrario usa `radio_km` si tiene valor y
   conserva las estaciones sin distancia. Sin radio, no recorta.
2. Descarta por estado según `#mapa-mostrar-arribos`,
   `#mapa-mostrar-disponibles`, `#mapa-mostrar-sin-datos` y
   `#mapa-mostrar-sin-consultar`. **Sin datos** empieza desmarcado.
3. Aplica el tope de 20 estaciones sin arribos, salvo **Mostrar todas**. El
   tope se cuenta después del filtro de estado.
4. Devuelve el resumen con `fueraRadio`, `ocultasEstado` y `capadas`.

`puntosMapaVisibles()` conserva la firma anterior para el resto del código y
devuelve `estacionesMapaFiltradas().visibles`. El resumen del mapa suma esos
conteos. Si no queda ninguna estación, `#mapa-estaciones-vacio` explica la causa
y **Quitar filtros** desmarca **Solo cercanas**, restaura el radio exportado y
vuelve a marcar todos los estados. `#mapa-estaciones-todas` solo quita el tope,
no el radio.

La plantilla `results/_controles_estaciones.html` concentra los controles y
se incluye desde `_mapa_detalle.html`, justo arriba de `#mapa-detalle`. Solo se
renderiza si el contexto define `controles_estaciones`; `results/event.html` lo
asigna a `revision_estaciones`, mientras que `panels/grupo.html` no lo define.
Así el detalle de un evento único —incluido el que se abre con **Ver** desde
Paneles— muestra los controles, y el mapa de grupo con varios eventos no. La
propagación requiere además que el evento tenga latitud y longitud.

El modal de tiempos y los datos compartidos viven en
`results/_estaciones_mapa_tiempos.html`, fuera de las solapas. El JSON se
incluye a nivel de página cuando la fuente no tiene extensión de inventario; si
la tiene, queda dentro del panel de sin arribos para que se actualice al
consultar disponibilidad.

##### Wadati

`app/services/wadati.py` implementa el ajuste Wadati por evento:

1. Agrupa los arribos por `(red, estación)`.
2. Toma el primer P y el primer S con tiempo finito, prefiriendo los usados en
   la solución.
3. Excluye pares sin P o S, con `Ts <= Tp` o con peso sin influencia (peso 4).
4. Pondera por el peso canónico (1.0 = máxima influencia; excluye 0.0) y
   ajusta `Ts - Tp = a + b·Tp` por mínimos cuadrados.
5. Calcula `Vp/Vs = 1 + b`, `R²` y dispersión. Calcula `T0 = -a/b` solo si
   `Vp/Vs > 1`.
6. Clasifica como insuficiente (<3 pares), preliminar (3), consistente (≥4,
   R² ≥ 0,90, Vp/Vs 1,5–2,0, dispersión ≤ 0,5 s) o dudoso. Si `Vp/Vs ≤ 1`, el
   ajuste no es válido: `T0` queda vacío y la calidad es dudosa.

El resultado se calcula en `station_review._datos_mapa_tiempos()` y viaja en
`revision_estaciones.wadati`. La plantilla `_controles_estaciones.html` muestra
el botón **Wadati**; `_estaciones_mapa_tiempos.html` incluye el modal y el JSON
`#wadati-datos`.

`wadati.analizar()` agrega `residuo` a cada punto del ajuste (`observado −
ajustado`, en segundos). Es solo informativo: no interviene en la calidad ni en
el cálculo de `Vp/Vs`. Lo usan la traza de residuos y la tabla por estación.

La barra de opciones del modal (`data-wadati-toggle`) se genera en la plantilla
y la maneja `estaciones.js`:

- `residuos`: muestra la traza naranja punto → recta, las marcas del punto
  ajustado y un panel inferior propio (`[data-wadati-residuos]`) con eje
  autoescalado a los residuos, graficado con `Plotly.react`.
- `tabla`: muestra la tabla por estación ordenada por `|residuo|` descendente.
- `banda`: muestra las rectas guía `Vp/Vs` 1,5 y 2,0 ancladas al intercepto.
- `etiquetas`: alterna `markers+text` y `markers` en la traza de estaciones.

Los toggles buscan las trazas por nombre (`indiceTraza`), usan
`Plotly.restyle`, conservan el zoom (`uirevision`) y guardan la elección en
`localStorage` bajo `rcsweb:wadati:vista`. Si el navegador no permite
almacenamiento, se usa el estado base. El clic en un punto (`plotly_click`,
`curveNumber === 0`) muestra la tarjeta de detalle y resalta la fila de la
tabla. En el evento local la tarjeta ofrece **Ver en tiempos de llegada**, que
redibuja `#grafico-tiempos` y agrega una traza de anillo con los picks P y S de
la estación elegida; en el respaldo de Eventquery ese botón no se muestra.

El análisis es complementario: no modifica la prioridad, el listado, el PDF ni
el DOCX.

##### Wadati del respaldo local en Eventquery

`app/services/referencias.py` resuelve una fila de Eventquery a sus soluciones
locales:

1. Lee `datos/atribucion_<fuente>.csv` y filtra por `n_fila_eventquery`.
2. Descarta fuentes derivadas.
3. Busca el evento local en `canonical.leer_canonico()` por `event_time` y
   posición; si no hay coincidencia exacta, acepta hasta 3 s y 0,02°.
4. Calcula Wadati con `station_review.revisar_evento()` sobre el evento local.
5. Ordena por fuente probable (`analista probable` del Eventquery), distancia y
   diferencia de tiempo.

El detalle de Eventquery incluye `results/_wadati_respaldo.html`, con selector
si hay varias soluciones, resumen, enlace al evento local y un modal propio.
`static/js/estaciones.js` dibuja el Wadati de la solución seleccionada.

El detalle de Eventquery incluye además
`results/_senal_respaldo_local.html`, que muestra la advertencia de que
Eventquery no tiene formas de onda y lista las soluciones locales con
`permite_senal` y `senal`. `referencias.soluciones_locales()` calcula esos
campos con `picks_signal.resultado_evento()` y
`fuentes_manifest.permite_senal()`; la capacidad se declara como
`disponibilidad_ondas` en el manifiesto. La ruta
`results.analizar_senal_picks` rechaza fuentes sin esa capacidad.

El detalle local agrega los botones en la tarjeta **Revisión de estaciones**
(`results/event.html`) y pasa `senal_url`, `senal_estado_url`, `senal_fuente`,
`senal_evento_id` y `senal_disponible` al contexto.
`static/js/senal_acciones.js` escucha `[data-analizar-senal]`, envía
`fuente`, `eventos` y `forzar`, consulta `estado_senal_picks` y usa
`window.RCSSenalProgreso` para mostrar fase, paso y tiempo. Al completar,
recarga la página y conserva la posición.

Si no hay atribución o la fuente no está en el trabajo, el panel muestra
**Sin contraparte local con fases**. No se inventa un Wadati para Eventquery.

##### Propagación en el cliente

`static/js/estaciones.js` implementa el controlador de propagación:

1. `datosPropagacion()` toma `estacionesMapaFiltradas().visibles` y los arribos,
   y separa los picks **P** y **S** por estación.
2. `crearEnvolvente()` construye los nudos `(tiempo, distancia)` de cada fase
   con el máximo acumulado, partiendo de `(0, 0)`.
3. `radioEnvolvente(t, velocidad)` interpola el radio de cada frente. Si no hay
   picks de una fase, usa `Vp = 6.0 km/s` o `Vs = 3.5 km/s`.
4. `tiempoParaDistancia(d, velocidad)` invierte la envolvente para estimar
   cuándo cada frente alcanza una estación sin pick.
5. En cada cuadro se calcula `p_estado` y `s_estado` (`pendiente`,
   `observada` o `estimada`) y se envía una instantánea con `frentes.p` y
   `frentes.s` a `window.RCSMapaDetalle`.
6. Los interruptores `#propagacion-mostrar-p` y `#propagacion-mostrar-s`
   controlan la visibilidad de cada frente; `actualizarResumenFrentes()`
   actualiza el conteo de alcanzadas y pendientes.
7. `leerListadoPropagacion()` arma el listado comparativo con las estaciones
   que tienen al menos un pick. Agrupa por estación, ordena los grupos por la
   primera llegada teórica y deja P y S en filas separadas. Usa la misma
   `tiempoParaDistancia()` que el frente para calcular el `t teórico`.
8. `renderListadoPropagacion()` escribe el listado en
   `#propagacion-llegadas-cuerpo`. Cada fila muestra fase, `t teórico`,
   `t observado`, `Δ = observado − teórico` y `Orden` en formato
   `teórico→observado`. El orden se calcula por fase: P contra P y S contra S.
   Una estación con solo S aparece como un grupo con una única fila S. La tabla
   usa `.tabla-llegadas` para quedar compacta y sin scroll interno; el grupo
   muestra solo la estación.
9. `marcarListadoPropagacion(t)` ilumina el grupo y la fila que el frente va
   alcanzando. Las filas futuras quedan con `opacity-50`; la fila actual usa
   `table-active` y `fw-semibold`. No se reordena ni se reconstruye durante la
   animación.

La revisión expone `tiene_estimadas` para mostrar el botón de consulta solo
cuando hay estaciones sin arribos en el mapa. La revisión agrega
`estado_ondas` a cada punto de `estaciones_mapa` en
`_datos_mapa_tiempos()`:

| Situación | `estado_ondas` |
|---|---|
| punto de tipo `arribo` | `observada` |
| `disponible == "Sí"` | `disponible` |
| `disponible == "No"` | `sin_datos` |
| `disponible == "—"` o vacío | `sin_consultar` |

La consulta de formas de onda vive solo en la solapa **Sin arribos**: no hay
un botón equivalente en la barra de propagación. `encolar`, `consultarEstado`,
`actualizarPanel` y `prepararPropagacion` siguen siendo los responsables del
POST, el sondeo, la actualización del panel y el redibujo. `mostrarEstado`
escribe el progreso en el panel y `bloquearBotonesConsulta` habilita o
deshabilita los botones de la solapa.

Cuando el detalle se abre desde el listado de indicios, el controlador calcula
`desde_indicios` a partir de `volver`, pero eso solo afecta el aviso del flujo
de solicitud de revisión. La disponibilidad de formas de onda mantiene el mismo
comportamiento sin importar el origen: los botones de consulta se muestran con
los mismos permisos y `data-puede-consultar="1"` permite que `autoConsultar`
inicie la consulta al abrir la solapa. La solapa y la tabla de disponibilidad
siguen visibles.
`actualizarResumenEstados` cuenta las estaciones visibles por estado y actualiza
la leyenda y el resumen de la barra de propagación.

Además, `mostrarEstado` controla el indicador global
`#consulta-ondas-indicador`, incluido desde `results/event.html` cuando
`puede_consultar`. Con `alert-info` llama a `mostrarIndicadorConsulta()` y
muestra el spinner y el texto con tiempo y avance; con éxito, warning o error
llama a `ocultarIndicadorConsulta()`. Como ambos puntos de consulta pasan por
`encolar()` y `mostrarEstado()`, el indicador aparece desde **Sin arribos**,
**Consultar todas** o **Propagación** sin lógica adicional.

La consulta no genera tiempos de arribo: si una fase no tiene pick, su llegada
sigue siendo estimada. Solo cambia la certeza sobre la disponibilidad de ondas.

##### Antecedente de formas de onda en la solicitud

`availability.resumen_eventos(workspace, source_id, event_ids)` lee
`catalogo/<fuente>/disponibilidad.jsonl` una sola vez y devuelve, por evento:
`consultadas` (`CON_DATOS` + `SIN_DATOS`), `disponibles` (`CON_DATOS`),
`sin_datos` y `consultado_en` (mayor `checked_at`). Los eventos sin consultas no
aparecen.

`revisar_evento()` expone `disponibilidad_consultado_en` y
`disponibilidad_consultado_texto` a partir de la caché que ya lee. El encabezado
de **Revisión de estaciones** muestra el resumen y un enlace con
`data-bs-toggle="tab"` a `#panel-sin-arribos`.

Al crear la solicitud, `solicitar_revision` agrega `fila["ondas"]` con ese
resumen. El valor viaja en el estado del informe, se imprime en `_resumen` como
**Formas de onda** y se guarda en la tabla hija
`review_request_event_waveforms` (expuesta como `ReviewRequestEvent.ondas`;
migración `f2b6d9c4a1e7`, normalizada en `c3f7a9d1e8b2`). El valor es un
snapshot: volver a consultar el evento no
cambia lo que muestra una solicitud ya creada. La línea solo se imprime si
`consultadas > 0`; la cifra corresponde a lo consultado, no al inventario total.

La reproducción usa `requestAnimationFrame` con un avance de
`maxT / 15` segundos de evento por segundo real, multiplicado por 1x, 2x o 5x.
Los redibujos se limitan a ~20 por segundo. El control de tiempo también se
puede arrastrar; al hacerlo se pausa la reproducción.

##### Render del mapa

`mapa_detalle.js` expone en `window.RCSMapaDetalle`:

- `mostrarEstaciones(puntos)` y `ocultarEstaciones()` para la vista estática;
- `mostrarPropagacion(datos)` y `ocultarPropagacion()` para la animación.

En **Leaflet**:

- cada estación es un `divIcon` con un triángulo SVG;
- las estaciones se dibujan con `L.marker` y se actualizan cambiando el
  `fill`/`stroke` del polígono;
- el icono incluye un badge `×` para `sin_datos` y `•` para `disponible`, tanto
  en la vista estática como en propagación;
- el borde es discontinuo para `sin_datos`, más grueso para `disponible` y la
  opacidad baja para `sin_consultar`;
- los anillos P/S son `L.circleMarker` concéntricos: azul para P y naranja para
  S, sólidos si son observados y tenues si son estimados;
- los frentes son dos grupos de cuatro `L.circle`: `capaFrentesP` y
  `capaFrentesS`, actualizados con `frentes.p.radio_km` y
  `frentes.s.radio_km`.

En **Plotly**:

- las estaciones son trazas `scattergeo` con `symbol: "triangle-up"`;
- los frentes P y S son trazas de línea con un polígono geodésico generado con
  `circuloGeo()`;
- los anillos P/S son trazas `symbol: "circle-open"` con opacidad según
  `p_estado`/`s_estado`;
- los estados de ondas se dibujan como trazas superpuestas con `symbol: "x"` y
  `symbol: "circle"`, tanto en la vista estática como en propagación;
- las trazas se agregan una vez y se actualizan con `Plotly.restyle`.

El color de los picks/estaciones sigue siendo `#0b7285`. Los frentes usan
`#4c6ef5` para P y `#f08c00` para S. La leyenda
`#leyenda-estados-estaciones` y el resumen `#resumen-estados-estaciones` se
muestran cuando hay una capa activa; `#propagacion-leyenda-frentes` explica los
anillos y `#propagacion-alcanzadas` muestra el conteo por frente.

##### Perfil

`dibujarPerfilCompleto()` extiende `window.RCSMapaDetalle` con:

- `mostrarEstacionesPerfil(puntos)`;
- `ocultarEstacionesPerfil()`;
- `mostrarPropagacionPerfil(datos)`;
- `ocultarPropagacionPerfil()`.

La proyección usa la polilínea del slab (`slab_lat`, `slab_lon`, `slab_p`):

1. `proyectarEnPerfil()` busca el segmento más cercano y devuelve `along_km` y
   `perp_km`.
2. `elevacionSuperficie()` interpola `topo_p`/`topo_alt` para ubicar la estación
   en la superficie.
3. `proyectarEstacionesPerfil()` descarta las estaciones con `perp_km > 150` o
   fuera del rango del perfil.
4. `actualizarNotaPerfil()` escribe la nota:
   ```text
   Perfil: N de M estaciones a ≤150 km. Las lejanas no son representativas.
   ```

En el perfil, las estaciones se dibujan como triángulos en
`(along_km, elevación)`, con las mismas trazas superpuestas `x`/`circle` para
los estados de ondas. La propagación agrega dos grupos de cuatro círculos
`Perfil propagación · Frente P` y `Perfil propagación · Frente S`, centrados en
el evento seleccionado, usando `along_km` y `-prof`. El radio de cada círculo es
el hipocentral equivalente `sqrt(radio_epicentral² + profundidad²)`, para que la
intersección con la superficie coincida con el radio epicentral de la planta.
También agrega las trazas `Perfil propagación · Anillos P` y
`Perfil propagación · Anillos S`. El evento se elige por `rol` (`local` o
`seleccionado`) y, si no existe, por el primero con `along_km` y `prof` válidos.

La nota `#perfil-estaciones-nota` indica cuántas estaciones quedaron fuera del
rango y cuántas están a más de `PERFIL_PERP_AVISO_KM = 20` km de la línea. En
ese caso advierte que su posición es una proyección y que el frente puede no
pasar por ellas. El tooltip de cada estación muestra `along_km` y su distancia
fuera del plano.

Al redibujar el perfil por la sismicidad histórica se emite
`rcs:perfil-redibujado`; `estaciones.js` reaplica la capa activa. Las trazas se
eliminan por prefijo (`Perfil estático ·` y `Perfil propagación ·`) y no
interfieren con el índice de la traza de eventos.

##### Curva de tiempos

La curva usa Plotly con:

- curvas P/S de referencia: P azul `#4c6ef5` discontinua y S naranja
  `#f08c00` punteada, con anotaciones directas **P** y **S**;
- picks observados como triángulos azul petróleo (relleno manual, hueco
  automático);
- estaciones sin arribos como triángulos huecos grises;
- una traza `Tiempo actual` que se actualiza con `Plotly.restyle` y sincroniza
  la línea vertical con la animación.

El eje Y se fija con un rango calculado para que la línea de tiempo no cambie
la escala durante la reproducción. No se agregan rutas HTTP nuevas: los datos
ya vienen en el detalle y solo se dibujan bajo demanda.

Estados de evidencia:

| Estado | Significado |
|---|---|
| `VERIFICADO` / **Verificado (SDS)** | Hay formas de onda: estaba grabando y no se usó |
| `VERIFICADO` / **Verificado (tiempo real)** | Hay formas de onda en el recordstream |
| `INDICIO` | Picó otros eventos dentro de ±2 h; es una deducción |
| `SIN_EVIDENCIA` | Se consultaron las ondas y no hay, ni actividad |
| `NO_CONSULTADO` | No se consultaron las ondas |

La columna **Disp. no usada** queda en **Sí** solo cuando
`waveform_status == CON_DATOS`. El filtro **Solo disponibles no usadas** usa ese
valor. El CSV incluye **Formas de onda**, **Evidencia**, **Cobertura** y
**Disponible y no usada**.

Si el servicio auxiliar no está configurado o no responde, la interfaz muestra
un mensaje claro y no oculta la revisión de estaciones.

#### Contrato canónico de resultados

Para que una fuente nueva no obligue a cambiar Resultados, los programas de
preparación deben emitir archivos con nombres y columnas genéricas:

```text
resultados/
  no_publicados_<source_id>.csv
  no_actualizados_<source_id>.csv
  repetidos_<source_id>_<informe>.csv
```

Las columnas de comparación deben usar nombres genéricos:

- `fecha_referencia`, `lat_referencia`, `lon_referencia`,
  `prof_referencia`, `mag_referencia`;
- `fecha_local`, `lat_local`, `lon_local`, `prof_local`, `mag_local`;
- `analista`;
- atribución de analistas por fuente, sin nombres de fuente en el código;
- motivo de la clasificación (`revision_motivo`), con mensajes genéricos como
  «falta la atribución de otra fuente de datos».

Los mapas de catálogo incluyen en el encabezado el resultado de
`_texto_filtros_catalogo(q, filtros)`: búsqueda de texto y cada filtro de
columna con su título y valor. La app leerá el rol de referencia y las fuentes
locales desde el manifiesto, no
desde el nombre de las columnas.

**Estado de esta versión:** los resultados actuales todavía usan columnas
`*_eventquery` y atribuciones como `analista_seisan` / `analista_seiscomp`. El
contrato genérico es el objetivo de la migración.

#### Progreso de las descargas

La solicitud conserva `started_at` y `finished_at` para calcular el tiempo
transcurrido. Cada `CatalogRequestFile` conserva `progress` entre 0 y 100.

Los handlers de descarga reciben un callback de progreso y lo llaman con una
fracción entre 0 y 1. La app actualiza el progreso del archivo y calcula el
progreso general como el promedio de los archivos de la solicitud. Si un
handler no reporta fracciones, el archivo mantiene su estado y el reloj de la
solicitud sigue avanzando.

#### Solicitudes estancadas y eliminación

Al abrir **Trabajos** se ejecuta `reconciliar_solicitudes_estancadas(horas=2)`.
Una solicitud `queued` o `running` con más de 2 horas se marca como `failed`,
con el mensaje «Solicitud interrumpida: no hay una descarga activa». Así deja de
aparecer como «Preparando catálogos» y queda disponible para reintentar.

También se puede ejecutar manualmente:

```bash
flask --app app reconcile-requests
```

El detalle de la solicitud permite **Eliminar solicitud** a administradores y
supervisores cuando no tiene un trabajo asociado y no está activa. La ruta es
`POST /solicitudes/<id>/eliminar`; registra `catalog.delete` y borra el registro,
sus archivos y su workspace.

#### Qué se guarda en cada lugar

| Dato | PostgreSQL | Workspace |
|---|---|---|
| Usuarios, roles y preferencias de cuenta | `users` | — |
| Solicitudes y archivos de origen | `catalog_requests`, `catalog_request_files` | Archivos descargados |
| Trabajos, pasos y artefactos | `jobs`, `job_files`, `job_steps`, `job_artifacts` | Archivos de entrada y logs |
| Fuentes usadas | `job_sources` | — |
| Catálogos normalizados | Solo metadatos | `datos/*.csv`, `inputs/*` |
| Catálogo canónico | Tablas reservadas, no pobladas | `catalogo/<source_id>/eventos.jsonl`, `arribos.jsonl`, `estaciones_sin_arribos.jsonl`, `tensores.jsonl`, `disponibilidad.jsonl`, `ampliaciones/`, `meta.json` |
| Resultados | — | `resultados/*.csv` |
| Mapas y paneles | — | `plots/`, `paneles/` |
| Auditoría técnica | `audit_log` | — |
| Historial de usuarios | `user_history` | — |
| Historial de solicitudes de revisión | `review_request_history` | — |
| Seguimiento de calidad | `event_cases`, `event_case_episodes`, `event_case_observations` | — |

La copia de seguridad debe incluir la base y el workspace: la base sin los
archivos no permite reproducir un trabajo.

### Workspace

Cada trabajo tiene una carpeta:

```text
~/Desarrollo/rcsweb/workspace/<job_id>/
```

En el contenedor se ve como `/workspace/<job_id>/`. Allí quedan los catálogos
de entrada, los resultados, los mapas, las miniaturas, los paneles y los
registros. La base guarda los metadatos; el workspace guarda los archivos.

![Workspace y metadatos de RCS Web](img/esquema_workspace.png "Workspace y metadatos: archivos del trabajo, rutas y trazabilidad en PostgreSQL")

El diagrama relaciona las carpetas `datos`, `resultados`, `paneles`, `plots` y
`revisiones` con las tablas que guardan sus metadatos, rutas y responsables. La
continuidad de un evento entre archivos y tablas usa `source_id` y
`source_event_id` cuando no existe una clave foránea física.

Al eliminar un trabajo se borran su registro, sus tablas relacionadas y su
carpeta. La entrada de auditoría de la eliminación se conserva.

### Consultas útiles

```bash
sudo docker compose exec db psql -U rcs -d rcs -c "\dt"
sudo docker compose exec db psql -U rcs -d rcs \
  -c "select id, created_by_id, status, created_at from jobs order by created_at desc;"
ls ~/Desarrollo/rcsweb/workspace
```

## Respaldo y restauración

### Base de datos

Respaldo en texto:

```bash
sudo docker compose exec -T db pg_dump -U rcs -d rcs > respaldo_rcs.sql
```

Respaldo comprimido y restaurable con `pg_restore`:

```bash
sudo docker compose exec -T db pg_dump -Fc -U rcs -d rcs > respaldo_rcs.dump
```

Restauración en una base vacía:

```bash
sudo docker compose exec -T db pg_restore -U rcs -d rcs --clean --if-exists < respaldo_rcs.dump
```

### Workspace

```bash
tar -czf respaldo_workspace.tar.gz -C ~/Desarrollo/rcsweb workspace
# o
rsync -a ~/Desarrollo/rcsweb/workspace/ /respaldo/workspace/
```

La base y el workspace deben respaldarse juntos: un trabajo sin sus archivos
no se puede procesar ni descargar. Para una copia consistente, detenga el
worker y el web antes de copiar el workspace, o hágalo en una ventana sin
trabajos activos.

### Advertencias

- `docker compose down` conserva los volúmenes.
- `docker compose down -v` **elimina** `rcsweb_pgdata` y `redisdata`, y con
  ellos la base y la cola.
- No copie `/var/lib/docker/volumes/...` con PostgreSQL encendido; use
  `pg_dump`.
- Para migrar a otro servidor: lleve el dump, el workspace y el `.env`.

## Roles, permisos y propiedad

### Matriz

| Opción | Administrador | Supervisor | Analista | Consulta |
|---|:---:|:---:|:---:|:---:|
| Ver trabajos | Sí | Sí | Solo propios | Solo propios |
| Nuevo trabajo | Sí | Sí | Sí | — |
| Cancelar trabajo | Todos | Todos | Solo propios | — |
| Eliminar trabajo | Todos | Todos | Solo propios | — |
| Descargar artefactos | Sí | Sí | Sí | — |
| Solicitar catálogos | Sí | Sí | Sí | — |
| Ver solicitudes | Sí | Sí | Solo propias | — |
| Reintentar solicitud | Todas | Todas | Solo propias | — |
| Paneles | Sí | Sí | Sí | Sí |
| Catálogos y resultados | Sí | Sí | Sí | Sí |
| Exportar listados | Sí | Sí | Sí | — |
| Ver revisiones | Todas | Todas | Solo asignadas | — |
| Solicitar revisiones | Sí | Sí | — | — |
| Aceptar y cerrar revisiones | — | — | Solo asignadas | — |
| Auditoría técnica | Sí | — | — | — |
| Historial de usuarios | Sí | — | — | — |
| Historial de revisiones | — | Sí | — | — |
| Gestión de usuarios | Sí | — | — | — |

Los roles se acumulan: si un usuario tiene varios, sus permisos son la unión.
Por ejemplo, **Supervisor + Analista** conserva la visibilidad global y además
puede recibir solicitudes de revisión como analista. En las vistas restringidas
por rol manda la presencia del rol: un usuario con `admin + supervisor` ve
tanto la auditoría y el historial de usuarios como el historial de revisiones;
`admin` solo no accede al historial de revisiones y `supervisor` solo no accede
a la auditoría ni al historial de usuarios.

### Implementación

- `app/security.py` define los permisos, los roles, las etiquetas y los
  decoradores.
- Un usuario puede tener varios roles en `user_roles`; sus permisos son la unión
  de todos. `users.role` se conserva como rol principal/legado.
- `@permiso_requerido("...")` exige sesión y permiso; sin permiso responde
  **403**.
- El administrador tiene todos los permisos.
- `puede_ver_trabajo` y `puede_ver_solicitud` aplican la propiedad: el
  administrador y el supervisor ven todo; el analista y la consulta solo lo
  propio.
- El panel filtra la lista, las estadísticas y **Preparando catálogos** por
  creador cuando el usuario tiene rol `supervisor` u `observador`; el parámetro
  es `?creador=<user_id>`. Los demás roles no ven el selector: el analista y
  Catálogos mantienen el filtro automático por sus propios trabajos.
- La sesión de una cuenta desactivada se cierra en la siguiente petición.
- `audit_log` registra las acciones técnicas del sistema y se consulta solo con
  rol `admin`.
- `user_history` guarda la trazabilidad de negocio de los cambios de cuentas y
  se consulta en `/admin/usuarios/<id>/historial`, solo con rol `admin`.
- `review_request_history` guarda la trazabilidad de negocio de las
  solicitudes y se consulta en `/revisiones/historial` o
  `/revisiones/<id>/historial`, solo con rol `supervisor`.

Los permisos se aplican en el servidor. Ocultar un botón en la plantilla es
solo la parte visual.

### Gestión de usuarios

La pantalla **Usuarios** está disponible solo para administradores:

- crear cuentas;
- cambiar rol;
- activar o desactivar;
- restablecer contraseña.

No permite dejar el sistema sin administradores activos. El detalle de cada
usuario permite cambiar rol/estado, código corto de analista, alias y
restablecer la clave. Desde el botón **Historial** se consulta la trazabilidad
de negocio de esa cuenta (`user_history`). Los cambios hechos desde la web y la
CLI (`create-user`, `set-role`, `set-analyst-code`, `reset-password`) quedan
registrados allí con actor y estado anterior/posterior, sin almacenar
contraseñas.

#### Restricción por código de analista

El rol `analista` se filtra por `users.analyst_code` y
`user_analyst_aliases` (expuesta como `User.analyst_aliases`).
`app/services/analysts.py` normaliza mayúsculas,
acentos, espacios y puntuación, y compara por igualdad o por prefijo de al menos
tres caracteres. Si un nombre coincide con dos usuarios, no se muestra y se
registra una advertencia.

El filtro se aplica en:

- tablas de Resultados, antes de paginar, contar y exportar;
- detalle, miniatura y mapa PNG de eventos;
- Paneles, sus grupos, conteos y PNG;
- exportaciones de Resultados.

En Catálogos, el analista ve todas las fuentes y usa los filtros, pero la tabla
oculta las columnas de analista, no permite detalle, miniaturas ni Web, y solo
ofrece **Explorar catálogo**. El observador y el rol Catálogos ven el catálogo
completo, incluido el detalle y las miniaturas. El resto de las descargas queda
bloqueada también por URL.

En la tabla de Catálogos, administrador y supervisor ven además el desplegable
**Exportar tabla**, con **Filtrada (CSV)** y **Completa (CSV)**. Ninguna de
esas exportaciones incluye arribos; el catálogo completo con arribos se descarga
desde la página que abre **Explorar catálogo**.

El enlace **Web** al catálogo diario de sismologia.cl no se muestra en las
tablas. Se muestra solo en el detalle cuando existe una fecha de referencia
válida: evento de Eventquery, evento local con cruce, No actualizados y
Repetidos.

`Explorar catálogo` usa `app/services/catalog_export.py`. Cada evento se asigna
individualmente a su perfil más cercano con `asigna_perfiles.asignar_eventos`;
no se usa el perfil de referencia del grupo. Luego se categoriza por territorio
con `panels.categorizar_territorio` y se generan plantas separadas para
`Nacional`, `Insular`, `Antártico` y `Otros`. Un evento en `Otros` pasa a
`Nacional` si su distancia a Chile no supera el radio de influencia según la
magnitud: 200 km para M<4, 300 para M4, 400 para M5 y 500 para M6 o más.

`plot_cli.py` acepta `territorio` para encuadrar las plantas y `modo`:

- `planta`: solo planta;
- `auto`: planta + perfil;
- `perfil`: recorta el panel derecho del renderizador.

`catalog_export.mapa_perfil()` usa `MARGEN_CONTEXTO_PERFIL = (2.0, 1.5)`
cuando `modo="auto"`. `_centro_eventos()` calcula el promedio `(lon, lat)` y lo
pasa como `contexto`; `plot_cli.extender_extent()` garantiza ese contexto
mínimo antes de aplicar el zoom. Así el panel de planta de **planta/perfil** no
queda pegado a la caja de los eventos. En `modo="perfil"` no se pasa contexto.

Las plantas del catálogo aceptan `vista=regional|local`.
`catalog_export._tiene_vista_local()` la habilita cuando el mayor span de los
eventos es menor o igual a `SPAN_LOCAL_PLANTA = 6.0°`.
`catalog_export._extent_local()` calcula la caja de eventos más
`MARGEN_LOCAL_PLANTA = 0.5°`; `mapa_planta()` la envía como `extent` forzado.
`plots.generar_mapa_grupo()` y `plot_cli.py` usan esa extensión en lugar de la
del territorio y después aplican el zoom. La caché incluye `vista`, `zoom` y
`extent`. El ZIP genera `planta_<clave>.png` y, si existe,
`planta_<clave>_local.png`. Los perfiles y planta/perfil no usan `vista`.

El payload acepta `zoom` entre 0.5 y 2.0. `plot_cli.py` lo aplica en
`_extent_con_contexto()` mediante `extent.aplicar_zoom()`, centrado en los
eventos: menos de 1 amplía la extensión y más de 1 la reduce. El zoom entra en
la clave de caché de `catalog_export.mapa_planta()`/`mapa_perfil()` y en el
hash de `plots.generar_mapa_grupo()`, por lo que cada nivel tiene su PNG. Las
rutas de planta, perfil y ZIP leen `zoom` con `_zoom_solicitado()`; el selector
global, los botones del visor y el ZIP comparten el mismo valor. El perfil puro
mantiene su encuadre y oculta los controles de zoom.

Los mapas de catálogo se solicitan a demanda desde
`app/static/js/catalogo_mapas.js`: la vista previa no contiene imágenes y cada
botón pide el PNG, muestra un indicador de actividad y lo presenta en un modal.
El ZIP recibe `plantas=0|1`, `perfiles=solo|con_planta|ambos` y
`sin_leyenda=1` para incluir solo lo seleccionado. Con `sin_leyenda=1`,
`catalog_export.mapa_planta()` y `mapa_perfil()` pasan `resumen=None` y
`leyenda_items=None` al renderizador y agregan `|sinleyenda` a la clave de
caché, de modo que el PNG queda solo con los puntos, sin leyenda ni encabezado.
`catalogo_mapas.js` agrega el parámetro a las URLs de **Ver** y **Descargar**
según el interruptor global.

La vista `catalogo.html` incluye un formulario GET que envía `q`, `sort`, `dir`
y filtros `f_<columna>_min` / `f_<columna>_max`. El cuadrante geográfico usa
`f_Latitud_min`, `f_Latitud_max`, `f_Longitud_min` y `f_Longitud_max`; las
fechas usan `f_Fecha_Hora_min` y `f_Fecha_Hora_max` con campos de texto,
`pattern` y `placeholder` `AAAA-MM-DD HH:MM:SS`.
`catalogo_filtros.js` completa la hora (`00:00:00` o `23:59:59`) y los
segundos, y valida el formato antes de enviar. `_limites_fechas_job()` toma
`period_start` y `period_end` del trabajo; `_form_filtros_catalogo()` los usa
como valores por defecto y agrega `data-fecha-min` / `data-fecha-max` para que
el navegador impida salir del período. `_acotar_fechas_catalogo()` repite la
validación en el servidor y ajusta los filtros al período del trabajo.
`_completar_fecha_filtro()` normaliza los valores a `AAAA-MM-DD HH:MM:SS`
(inicio o fin del día si solo hay fecha). `_filtros()` normaliza los
pares a rangos `min..max` u operadores `>=`/`<=`, y `_params_catalogo()` los
propaga a mapas y descargas. `_texto_filtros_catalogo()` reemplaza `T` por
espacio en el resumen. El formulario envía `aplicado=1` y el enlace de limpiar
usa `limpiado=1`; la vista `catalogo()` responde con `flash()` para confirmar
la acción con el total de eventos. Estos parámetros no se propagan a descargas,
vistas previas ni enlaces de vuelta, por lo que el aviso aparece una sola vez. `catalog_export._columnas_filtro()` publica en
`datos["columnas_filtro"]` solo las columnas principales presentes en la
fuente, excluyendo las de analista para usuarios restringidos.
`catalog_export._opciones_filtro()` lee la fuente completa con `leer_csv()` y
publica `datos["opciones_analista"]` y `datos["opciones_tipo_mag"]`; el
formulario los muestra como desplegables con **Todos** por defecto. El resultado
queda cacheado por firma del archivo y por si se ocultan los campos de analista,
para no recorrer el catálogo completo en cada combinación de filtros. El motor de
`_pasa_filtro()` acepta fechas ISO con `..`, `>=`, `<=`, `>` y `<`; una fecha
final sin hora se interpreta como el final del día.

`catalog_export` cachea el catálogo preparado por archivo y
parámetros, y los PNG quedan cacheados en el workspace. Las URLs de mapas
incluyen `v=<VERSION_MAPAS>`, los PNG de catálogo se envían con `max_age=0` y
`catalogo_mapas.js` usa `cache: "no-store"` para que el navegador no muestre una
imagen anterior.

`preparar_catalogo()` acepta `incluir_txt`; la vista del catálogo y los mapas no
generan el TXT completo, que se calcula solo para la descarga, la vista previa
TXT y el ZIP. `_datos_catalogo()` también recibe `incluir_origenes`: la anotación
**Solución alternativa** por fila se agrega solo a CSV/ZIP, mientras la página
usa únicamente el resumen y reutiliza la misma lectura de `origins.leer()` para
calcularlo, evitando leer dos veces el JSONL de orígenes.

Para estos mapas se pasa `sospechosos=False`, `leyenda_items` y se ordenan los
eventos con `_orden_para_mapa()`: los no percibidos se dibujan primero y los
percibidos al final, de modo que quedan encima. La leyenda se arma con los
eventos: amarillo para no percibidos (o «Sismo registrado» si la fuente no
informa percepción) y rojo solo si hay percibidos. `plot_cli.py` recibe también
la etiqueta visible del catálogo y la clave visual que espera el core; así una
fuente renombrada conserva el color y muestra su nombre. El mapa de Otros
recibe un `contexto` con el punto más cercano de Chile continental para incluir
la costa como referencia. La extensión se amplía en latitud para limitar la
proporción ancho/alto a 2:1, de modo que el mapa de Otros muestre más contexto
hacia el norte y el sur. De las localidades que dibuja el core se conserva solo
la etiqueta y el punto de la más cercana a los sismos ploteados; las demás
etiquetas y puntos negros se ocultan para no llenar el mapa. El resto de los mapas de la aplicación conserva su
leyenda, sus anillos de sospechoso y su orden habitual.

Los mapas interactivos de Paneles aplican el mismo criterio en el navegador:
`paneles.js` ordena con `eventosParaPlot()` y `mapa_detalle.js` con
`ordenarPuntosPlot()`. Ambos dejan los eventos con `percibido == "S"` al final
de la traza, de modo que los percibidos quedan por encima de los no percibidos
sin cambiar el color, el borde ni el resaltado de la selección.

Se generan dos PNG por perfil: `perfil_<id>.png` (solo perfil) y
`perfil_<id>_planta.png` (perfil + planta), ambos solo con los eventos de ese
perfil. En el PNG de solo perfil la leyenda se dibuja debajo del panel y se
incluye en el recorte final, fuera del área donde se plotean los eventos. El CSV contiene fecha y hora, coordenadas, profundidad, magnitud, tipo
de magnitud y referencia geográfica cuando existe; nunca incluye al analista.

`catalog_export.txt_catalogo()` genera `catalogo.txt` sin encabezado, con una
línea por evento y ocho campos separados por tabulación: fecha y hora,
latitud, longitud, profundidad, magnitud, tipo, percibido y referencia. Se
calcula bajo demanda al abrir la vista previa TXT, descargar el archivo o
generar el ZIP. La fecha se normaliza a `AAAA-MM-DD HH:MM:SS`, las coordenadas
usan 3 decimales y
la profundidad y magnitud 1 decimal. Los datos ausentes se escriben como `--`;
el percibido no se estima. Si la fuente no trae referencia, se calcula con
`_referencia_localidad()` usando `localidades.csv` del workspace o, como
respaldo, `core_data/localidades.csv`; el formato es
`31.95 km al NO de Quintero`. `catalog_export.leeme_catalogo()` produce el
`LEEME.txt` del ZIP con el formato, los filtros y las notas sobre `--` y la
referencia calculada. La ruta `catalogo.txt` descarga solo ese archivo y el ZIP
incluye `catalogo.csv`, `catalogo.txt`, `LEEME.txt` y los PNG seleccionados.

La ruta `catalogo_ver(job_id, opcion, formato)` renderiza
`results/catalogo_ver.html` para revisar antes de descargar. Con `csv` usa
`datos["campos"]` y `datos["filas"][:100]`; con `txt` muestra las primeras 100
líneas de `datos["txt"]`; con `zip` calcula la lista de nombres y tamaños sin
generar los PNG, e incluye el `LEEME.txt`. Los botones **Ver** de la vista del
catálogo apuntan a esta ruta con los mismos filtros; el botón **Ver contenido**
del formulario agrega `plantas`, `perfiles` y `sin_leyenda` desde JavaScript.
La muestra es solo de 100 filas o líneas; la descarga sigue completa.

Con `embed=1`, la ruta renderiza `results/catalogo_ver_embed.html`, una página
mínima sin navegación ni pie. `catalogo_mapas.js` intercepta `.js-ver-archivo`
y carga esa página dentro del modal `#modalArchivoCatalogo` con un iframe; al
cerrar, el iframe queda en `about:blank`. Los enlaces conservan su `href` como
respaldo sin JavaScript y ya no usan `target="_blank"`, para no acumular
pestañas. El contenido compartido vive en `_catalogo_ver_contenido.html`.

Administrador y supervisor no se filtran. Sin código asignado, un analista o
consulta no accede a eventos, incluido Catálogos.

### Fuentes definidas por el manifiesto

Ninguna lógica de la aplicación identifica una fuente por su nombre. El
manifiesto declara `id`, `label`, `role` y `format`; la app usa el rol
(`reference`/`local`), las capacidades del formato y el adaptador. Los códigos
internos del registro son `referencia`, `local_select` y `local_export`, con
alias de compatibilidad para los manifiestos históricos. Los nombres de archivo
intermedios que exige el core quedan encapsulados en cada adaptador. Las
columnas `*_eventquery` son contrato de datos del core, no nombres visibles.

### Comandos

```bash
sudo docker compose exec web flask --app app list-users
sudo docker compose exec web flask --app app set-role <usuario> <rol1,rol2>
sudo docker compose exec web flask --app app reset-password <usuario>
sudo docker compose exec web flask --app app create-user <usuario> --role supervisor,analista \
  --analyst-code Jere --analyst-aliases "JereV,jerez"
sudo docker compose exec web flask --app app set-analyst-code gjerez Jere \
  --aliases "JereV,jerez"
```

Roles válidos: `admin`, `supervisor`, `analista`, `observador`, `catalogos`.

## Autenticación y recuperación

- Las contraseñas se guardan con hash de Werkzeug.
- El login incluye **«¿Olvidó su contraseña?»**, que explica el procedimiento.
- Las claves no se recuperan: se restablecen.
- El administrador puede restablecer desde **Usuarios**.
- Si el administrador olvidó su clave, use el comando CLI.

```bash
sudo docker compose exec web flask --app app reset-password admin
```

Si el comando no existe, el contenedor está usando código antiguo:

```bash
sudo docker compose restart web
```

Si el socket de Docker responde «permission denied», ejecute con `sudo` o
agregue el usuario al grupo `docker`. Pertenecer a `docker` equivale a permisos
de root.

## Pipeline y datos

1. Se crea el trabajo por solicitud SSH o por **Nuevo trabajo** (archivos o
   fuente directa).
2. El formulario valida los archivos, la conexión y el período. Si algo falla,
   queda en **Borrador** con el detalle.
3. El trabajo se encola en Redis y lo ejecuta el worker.
4. El worker corre los scripts del core con `cwd` en el workspace:
   eventquery, SeisComp, Seisan, Central, comparaciones, revisión de eventos y
   repetidos. Para Seisan, el detalle de la adquisición y normalización está en
   el **Anexo A.4**.
5. Los resultados se normalizan en `workspace/<job_id>/resultados/`.
6. La interfaz lee esos archivos para las tablas, miniaturas, mapas y paneles.

### Comparación con agencias

La comparación con agencias es una etapa **bajo demanda** posterior al pipeline.
No se ejecuta al procesar el trabajo: consulta APIs externas y puede tardar o
fallar por red.

| Pieza | Ruta | Función |
|---|---|---|
| Servicio | `app/services/agencies.py` | Descarga, normalización, asociación y artefactos. |
| Tarea | `tasks/agencies.py` | Ejecuta la comparación en el worker y reporta progreso. |
| Rutas | `app/blueprints/agencies.py` | Página, ejecución, estado, mapas y descargas. |
| Plantilla | `app/templates/results/agencias.html` | Formulario, conteos, cobertura y tablas. |
| JavaScript | `app/static/js/agencias.js` | Envío del formulario y sondeo del estado. |

La tarea se registra en `tasks.celery_app.celery` como
`tasks.comparar_agencias`. El estado se guarda en
`resultados/agencias/estado.json` para poder retomarlo tras una recarga; el
resultado completo queda en `resultados/agencias/comparacion_agencias.json` y
el resumen liviano en `resumen.json`.

El servicio no depende de Flask. Recibe el workspace, la referencia, las
agencias, el período y un callback de progreso. Las agencias se consultan en
paralelo, una tarea por agencia y cuadrante:

- EMSC: `seismicportal.eu/fdsnws/event/1/query` con `format=json`.
- USGS: `earthquake.usgs.gov/fdsnws/event/1/query` con `format=geojson`.
- GFZ: `geofon.gfz.de/fdsnws/event/1/query` con `format=text`.

Los cuadrantes son los mismos de la aplicación de referencia: continental,
Pacífico Sur Oriental y Territorio Antártico Chileno. USGS y GFZ aceptan el día
completo; el servicio filtra después a la ventana solicitada con una tolerancia
de `VENTANA_SEG` en cada extremo para no perder cruces de borde.

Criterio de asociación:

```text
mismo evento = |Δt| ≤ VENTANA_SEG (6 s) y distancia ≤ TOL_KM (75 km)
```

Criterio de fuera de rango dentro de un par asociado:

```text
Δt > UMBRAL_TIEMPO_FLAG (3 s)
distancia > UMBRAL_DISTANCIA_FLAG (30 km)
|Δprof| > UMBRAL_PROF_FLAG (20 km)
|Δmag| > TOL_MAG (0.2)
tipo de magnitud distinto entre referencia y agencia
```

Cada detalle guarda `flag_tiempo`, `flag_dist`, `flag_prof`, `flag_mag` y
`flag_tipo_mag`, además del resumen textual `flags` (`time`, `dist`, `prof`,
`mag`, `type`). La fila principal de la tabla agrega los badges
correspondientes con las agencias afectadas en el tooltip. El esquema de la
comparación sube a `ESQUEMA_AGENCIAS = 2`; una comparación guardada con el
esquema anterior debe regenerarse para incorporar los nuevos flags.

La distancia se calcula con la fórmula de Haversine, no con una caja de grados.
Se elige la referencia con menor `Δt` y, en empate, la de menor distancia. Los
eventos de agencia sin contraparte se agrupan en cadena: si A y B coinciden y B
y C coinciden, las tres quedan en el mismo grupo, sin repetir una agencia dentro
del grupo.

Los artefactos se escriben en `workspace/<job>/resultados/agencias/`:

```text
consulta_EMSC.csv
consulta_NEIC.csv
consulta_GFZ.csv
comparacion_agencias.json
comparacion_agencias.csv
comparacion_agencias_larga.csv
agencias_sin_contraparte.csv
agencias_sin_contraparte_listado.csv
cobertura_agencias.csv
resumen.json
estado.json
```

Las rutas web son:

```text
GET  /jobs/<job_id>/agencias
POST /jobs/<job_id>/agencias/comparar
GET  /jobs/<job_id>/agencias/estado/<task_id>
GET  /jobs/<job_id>/agencias/mapa.png?vista=comparacion|sin_contraparte
GET  /jobs/<job_id>/agencias/mapa/<fila>.png?vista=...
GET  /jobs/<job_id>/agencias/descargar/<tipo>.csv
```

Permisos: ver con `resultados.ver`, ejecutar con `trabajos.crear` y descargar
con `resultados.exportar`. El trabajo debe estar terminado para ejecutar la
comparación. No hay migración de base de datos: todo el resultado vive en el
workspace y se elimina con el trabajo.

Los mapas usan `plots.generar_mapa_grupo`. La vista nacional se dibuja en planta
para no proyectar eventos de perfiles distintos sobre un solo perfil; el mapa
por fila usa planta y perfil cuando el core puede asignarlo. `core/plotear.py`
ya reconoce `COLOR_AGENCIA`, el rol `agencia` y las soluciones superpuestas.

El mapa general está colapsado por defecto y se genera con
`localidades=False`, `diferencias=False` y `titulos=False`. Así no se superponen
los nombres de localidades, no se dibujan las líneas referencia–agencia y no
aparece el título interno «Eventos sin perfil». La imagen conserva los puntos y
la leyenda.

El encuadre general no usa la proporción fija `2:1` del core: `plots.extent_eventos_mapa()`
calcula la caja de todos los eventos y sus agencias, agrega un margen de
`MARGEN_MAPA_GENERAL_AGENCIAS = 0.6°` y, si el área queda demasiado alta y
angosta, amplía solo la longitud hasta `ASPECTO_MINIMO_MAPA_GENERAL_AGENCIAS = 0.8`.
`plot_cli.py` ajusta la figura al aspecto real del encuadre forzado y envuelve
la leyenda en dos columnas. En la página la imagen usa la clase
`.mapa-general-agencias`, centrada y con ancho máximo de `720px`. La caché usa
el prefijo `agencias:v6`.

El mapa por fila acepta `alcance=regional|detalle`:

- `regional` (por defecto): centra el encuadre en el evento de referencia con
  `contexto=(lat, lon)` y `plots.MARGEN_CONTEXTO_AGENCIAS = (2.0, 1.5)`. Muestra
  costa, fronteras y varios cientos de kilómetros de contexto.
- `detalle`: no agrega contexto; conserva el encuadre ajustado a las soluciones
  para distinguir separaciones pequeñas.

Ambos modos usan `localidades=False`, `diferencias=True` y `titulos=True`. El
modal de la web permite alternar entre Regional y Detalle sin abrir pestañas
nuevas. La clave de caché incluye `alcance` y el prefijo `agencias:v3`, para no
reutilizar imágenes generadas con el encuadre anterior.

`plot_cli.py` implementa los tres apagados sin modificar el core:
`localidades=False` anula `plotear._localidades_planta`,
`diferencias=False` anula `plotear._dibujar_diferencia` y `titulos=False` anula
`plotear._titulo_subtitulo_fig` y limpia los títulos de los ejes.

La comparación no se reutiliza por TTL. Si el usuario vuelve a ejecutarla, se
vuelven a consultar las agencias y se reemplazan los artefactos. Para conservar
una comparación anterior hay que descargarla antes de volver a ejecutar.

### Reanálisis de trabajos retirado

La opción **Re-analizar** y la ruta `POST /jobs/<id>/reanalizar` fueron
eliminadas. Reutilizar el mismo `job_id`, borrar sus pasos, artefactos y
directorios generados e interrumpir el flujo de verificación impedía conservar
la evidencia del seguimiento de calidad. El detalle del trabajo ya no muestra
el botón ni el modal asociado.

Para recalcular o actualizar catálogos debe crearse un trabajo nuevo, con su
propio workspace, historial y observaciones de calidad. Los trabajos anteriores
y sus verificaciones permanecen intactos.

El core incorporado no se modifica en tiempo de ejecución. Las miniaturas, mapas
y paneles se cachean en el workspace. `plots._ruta_cache()` conserva la
ruta relativa del archivo de resultados y rechaza rutas absolutas o con `..`.
Así los catálogos usan, por ejemplo,
`plots/miniaturas/catalogos/resultados/catalogo_eventquery/0.png`.

El listado de **Revisión de eventos** reutiliza el macro
`app/templates/components/miniaturas.html`. La ruta `results.miniatura` se llama
con `tabla=catalogos`, la fuente y `fila_catalogo`. El JavaScript detecta la
tabla con `data-miniaturas-tabla`, activa la carga diferida con
`data-toggle-miniaturas` y permite abrir las miniaturas de una fila con
`data-toggle-miniaturas-fila`.

En Paneles, el enlace de vuelta del detalle incluye `grupo` e `ident`. En el
índice se usa el grupo del propio evento (`perfil` o `territorio`), así que al
volver se marca el mismo panel desde el que se abrió el detalle. `paneles.js`
también actualiza la URL con `history.replaceState` al cambiar de grupo, para
conservar la selección al recargar. El índice valida que el grupo exista en el
conjunto filtrado y lo preselecciona al cargar; si ya no existe, vuelve al
primer perfil o territorio.

Los PNG de evento llevan un encabezado con una fila por evento: fecha, magnitud,
profundidad, coordenadas, analista, frontera y estado en otras fuentes. En los
no actualizados se agregan las filas local y publicada y la diferencia; en los
repetidos, una fila por solución. El resumen se arma en `app/services/plots.py`
y la caché usa el sufijo `_resumen2` para no servir imágenes antiguas sin datos.

##### Calidad y señal en Paneles

El listado de eventos de Paneles muestra los mismos antecedentes de calidad que
Revisión. `_antecedentes_panel()` carga `calidad_<fuente>.csv` y
`revision_picks_<fuente>.csv`; `_eventos_vista()` une por `evento_id` canónico
y, si no lo resuelve, por `(fuente, fila_catalogo)`. Agrega estaciones
disponibles/usadas, sin picar, no usadas, distancia mínima, residual, patrón,
cobertura, Wadati, prioridad y estado de señal. La lectura usa
`picks_coverage.leer_crudo()` y solo decodifica `detalle` para eventos con señal
confirmada, para no penalizar el listado completo.

`generar_indicios()` escribe `calidad_<fuente>.csv` con **todos** los eventos
evaluados, incluidos los que no tienen anomalía. `indicios_<fuente>.csv` sigue
guardando solo los anómalos, para que Revisión mantenga su alcance. Si el
archivo de calidad no existe, Paneles usa `indicios_<fuente>.csv` como respaldo
y muestra un aviso con las fuentes afectadas y el comando de regeneración. Para
trabajos anteriores al cambio hay que regenerar una vez:

```text
flask --app app generar-calidad --job <job_id>
```

El comando también se puede ejecutar sin `--job` para regenerar todos los
trabajos.

La columna **Sin aportar** muestra `pendiente`, `N con señal`,
`sin señal clara`, `sin datos` o `sin candidatas`. `N con señal` usa el mismo
popover de `senal_picks.js` que Revisión: estaciones, bandas y distancia. Los
resultados salen del CSV guardado, que el worker actualiza al terminar el
análisis; no se consulta la base de señal en cada carga.

La columna **Prioridad** usa la prioridad local del evento o, en
**No actualizados**, el campo `revision` de la comparación (`Alta`/`Baja`). La
columna **Solicitud** es el estado de la solicitud de revisión, no la prioridad.
Paneles ya no muestra una columna **Revisión** separada; en Resultados, para
**No actualizados**, el encabezado de `revision` es **Prioridad**.

Los listados extensos usan el contenedor `.table-responsive.tabla-listado-scroll`:
`app/static/js/scroll_tablas.js` agrega la barra horizontal superior sincronizada
y fija cada fila del `thead` dentro del scroll vertical del contenedor. En
Resultados, la fila de filtros queda debajo de los títulos midiendo la altura de
la primera fila; las columnas fijas de Revisión y Resultados conservan un
`z-index` superior en la cabecera. `paneles.js` ajusta la altura del listado
según el filtro fijo y conserva `scrollLeft` al volver a renderizar las filas.
Los nombres de las columnas se centran globalmente desde `.table thead th`; las
celdas de datos mantienen su alineación y los campos de filtro quedan a la
izquierda.

En Paneles, la celda **Sin aportar** usa `.celda-sin-aportar` y
`.celda-sin-aportar-td` para mantener una sola línea con badge, distancia,
estado de señal y acciones. Cuando hay varias soluciones locales,
`app/static/js/soluciones_panel.js` abre un modal con el detalle completo desde
el botón `+N`; tanto la plantilla de grupo como `paneles.js` generan la misma
estructura compacta y los botones **Ver** y **Revisión**. La clase
`.acciones-lista` usa `inline-flex` y botones compactos para no apilar acciones
en la celda. El glosario incluye el grupo **Seguimiento de calidad** y las
vistas de seguimiento reutilizan `components/ayuda.html` para su ayuda
contextual.

El listado de Revisión (`results.indicios_eventos`) se pagina en el servidor con
`RCS_REVISION_POR_PAGINA` (100 por defecto) y el parámetro `pagina`. El orden por
encabezado usa `sort` y `dir`, se aplica después de los filtros de alcance,
analista, búsqueda y señal, y antes de recortar la página; las URL se generan con
`url_pagina()` y `url_orden_columna()`, conservando los filtros. La tabla dejó de
ordenarse en el navegador para no ordenar solo la página visible.
`revision_seleccion.js` guarda la selección completa en `localStorage` y una
cuenta de detalles (`:detalles`); las casillas de la página actual se sincronizan
con ese conjunto, el contador y el envío usan todos los IDs seleccionados, y la
selección sobrevive al cambio de página. Esto reduce el HTML de Revisión de
~22 MB a menos de 1 MB por página en el trabajo de referencia.

La columna **Cruce / pub.** y la columna **Analista** solo aparecen
cuando el conjunto incluye fuentes locales. Los eventos que coinciden con
Eventquery muestran **Podría estar publicado**; el responsable es el analista
del evento local. En el índice hay un interruptor **Solo con cruce** para
mostrar únicamente esos eventos; el conteo junto al interruptor indica cuántos
hay en el grupo. El filtro se guarda en la URL como `cruce=1`,
`sospechosos=1` y `analista=<nombre>`, y la página de grupo tiene los mismos
controles con `?cruce=1` y `?analista=...`. El selector **Analista** usa el
mismo campo que **Analista** y filtra listado, mapa de planta y perfil. Si
no hay coincidencias, el listado explica si faltan eventos con cruce, si ambos
filtros no se cruzan o si el analista no tiene eventos. En la fuente de
referencia se oculta **Cruce / pub.**, pero se muestra **Analista
probable** y el selector de analista con los responsables inferidos del cruce
con las fuentes locales.

Los enlaces **Ver** y **Revisión** (tooltip **Solicitar revisión**) conservan
`analista`, `cruce` y `sospechosos` en su `volver`. En el índice, `paneles.js`
reescribe esos enlaces al renderizar las filas para incluir el estado actual de
los filtros; en la página de grupo el servidor arma el `volver` con los mismos
parámetros.

En las fuentes que informan percepción, Paneles agrega el conteo de eventos
percibidos. `panels._resumen_perfil()` y `panels._resumen_territorio()` calculan
`percibidos` (eventos con `percibido == "S"`) y `tiene_percibidos` (la fuente
trae el dato, aunque el valor sea `N`). `_resumir()` agrega el total y
`muestra_percibidos`, que solo es verdadero si alguna fuente del conjunto
distingue percibidos o si al menos un evento trae el campo. El índice muestra
**Percibidos: N** junto a **Grupos**, la columna **Perc.** en las tablas de
perfiles y territorios, y el detalle del grupo agrega **Percibido** por evento y
en el CSV. Si `muestra_percibidos` es falso, esas columnas y el total no se
renderizan, para no sugerir que la fuente informa percepción cuando no lo hace.
El dataset `observaciones` de Paneles combina solo `no_actualizados_*.csv` y
`repetidos_*.csv`. El tipo legacy `no_publicado` ya no se carga en Paneles: los
eventos locales sin cruce se ven en los catálogos locales, Revisión y la columna
**Cruce / pub.**, no como un tipo de observación. La caché sube a `v11`.

La caché de Paneles sube a `v8` para invalidar resúmenes anteriores sin estos
campos.

Los filtros **Solo sospechosos**, **Solo con cruce** y **Analista** también se
aplican a la tabla de grupos y a sus tarjetas de resumen. `panels.resumir_visibles()`
conserva todos los perfiles y territorios, pero agrega un bloque `visibles` con
los conteos del subconjunto filtrado. Los grupos sin coincidencias permanecen en
la tabla con todos sus conteos en `0` y la fila atenuada, para que el revisor
compruebe que el filtro está activo. `paneles.js` recalcula esos conteos en el
navegador al cambiar un filtro, sin recargar, y actualiza los enlaces **Ver**
para que el detalle del grupo, el CSV y el PNG usen los mismos filtros. La página
de grupo aplica los tres filtros antes de construir el listado, el mapa, el
perfil y el PNG.

Las columnas **Solicitudes** de **Grupos** y las franjas bajo **Planta del
grupo** y **Perfil** se alimentan de `review.solicitudes_eventos()`, que
conserva todas las solicitudes formales (incluidas las cerradas) asociadas a
cada evento, de este u otros trabajos con el mismo evento, y propaga las
contrapartes equivalentes. Cada evento recibe `revision_solicitudes` como lista
de `{id, estado, etiqueta, job_id, otro_trabajo}`; `paneles.js` deduplica por
id y `review.contar_solicitudes_por_estado()` hace lo mismo en el servidor.
Los conteos solo se renderizan con permiso `revisiones.ver`, usan el macro
`resumen_solicitudes` y se recalculan en el cliente junto con los demás
conteos de grupo.

Para Eventquery, `referencias.soluciones_por_referencia()` lee una vez
`atribucion_*.csv` y resuelve cada fila publicada a sus eventos locales
canónicos. `_eventos_vista()` enlaza esos eventos con `revision_picks_<fuente>.csv`
y `calidad_<fuente>.csv`, y expone `soluciones_senal` con todas las soluciones
locales. El listado muestra todas las señales disponibles y el botón
**Analizar** usa el `evento_local` y la fuente local, porque Eventquery no tiene
arribos ni formas de onda. Los avisos explican esa relación en el índice y en
la página de grupo.

Con permiso `trabajos.crear` y `resultados.ver`, y con la correlación
configurada, aparecen **Analizar** por evento y **Analizar señal** para la
selección del índice. `paneles_senal.js` envía a `results.analizar_senal_picks`,
agrupa las fuentes cuando el dataset es `observaciones`, consulta
`results.estado_senal_picks` y recarga conservando el perfil o territorio. La
selección de Paneles se guarda en `sessionStorage` bajo
`rcs-paneles-seleccion:<job>:<dataset>` y se restaura al cargar; solo un cambio
explícito de grupo la limpia. El progreso usa `window.RCSSenalProgreso`
(`senal_progreso.js`), que conserva `window.scrollY` y muestra el aviso de
éxito después de la recarga. `senal_picks.js` expone
`window.RCSSenalPicks.inicializarPopovers()` porque las filas del índice se
renderizan dinámicamente.

##### Sincronización mapa ↔ listado

`app/static/js/mapa_detalle.js` emite `rcs:punto-seleccionado` y
`rcs:punto-deseleccionado` al seleccionar o limpiar un punto, y escucha
`rcs:seleccionar-punto` para seleccionar desde el listado. La clave usada es
`clave_lista` si existe (Repetidos) o `clave` (Paneles).

`app/static/js/lista_mapa.js` se incluye en las páginas con
`data-lista-mapa`; resalta la fila con `data-clave` coincidente, la desplaza a
la vista y emite `rcs:seleccionar-punto` al hacer clic en una fila. Ignora
enlaces, botones, formularios y filas con `data-href` para no interferir con la
navegación existente.

En el índice de Paneles, `paneles.js` emite los mismos eventos
`rcs:punto-seleccionado`/`rcs:punto-deseleccionado` desde `seleccionarEvento`,
`seleccionarGrupo` y `limpiarEvento`, y la tabla `#panel-eventos` lleva
`data-lista-mapa` con filas `data-clave=evento.id`. Así `lista_mapa.js` resalta
la fila del evento seleccionado en el mapa o perfil del índice.

Paneles agrega `clave=evento.id` en `_puntos_grupo()` y
`data-clave`/`data-lista-mapa` en `panels/grupo.html`. En la página de grupo, el
enlace **Ver** de `_eventos_vista()` pasa `volver_etiqueta="Volver al listado"`
y usa como `volver` la URL del grupo (`panels.grupo`), no el índice. En el
índice, `_eventos_vista()` recibe `volver_por_evento` y arma la URL con el
perfil o territorio del evento. Además agrega
`sel=<id>` a esa URL; `panels.grupo` lee `request.args["sel"]`, marca la fila
`table-active` y pasa `data-clave-inicial` al mapa. `mapa_detalle.js` selecciona
ese punto al cargar, restaurando el panel y el resaltado. El encabezado
**Volver a Paneles** usa `volver_paneles`, que sí apunta al índice. En Repetidos,
`detail.puntos_mapa()` agrega `clave_lista=fila` y la tabla del grupo usa
`data-clave=_fila`. No hay lógica específica por página.

Los grupos de Paneles tienen dos rutas: el detalle interactivo en
`/jobs/<job>/paneles/<dataset>/<perfil|territorio>/<id>` y el PNG en la misma
ruta con `/mapa.png`. El PNG usa `generar_mapa_grupo` de
`app/services/plots.py`, no incluye filas de eventos y su encabezado declara el
dataset, la fuente, el filtro de tipo y los conteos. El PNG aplica también
`sospechosos`, `cruce` y `analista`, de modo que coincida con el listado y el
mapa interactivo. Los perfiles usan `modo="auto"` (planta + perfil) y los
territorios `modo="planta"`. La caché de
`workspace/<job>/plots/paneles/` incluye el grupo y los filtros en la huella.

El índice de Paneles ya no incrusta `panel-datos` ni todas las series de
perfiles en el HTML. `panels.js` pide `/jobs/<job>/paneles/datos` con los filtros
actuales; el endpoint reutiliza `_datos_panel_vista()` y serializa los eventos
en columnas dispersas (`campos_evento`, `defectos_evento`) para omitir valores
por defecto, además de responder con gzip cuando el navegador lo acepta.
`_respuesta_json_panel()` convierte fechas `datetime`/`date` a ISO mediante
`default=_serializar_json_panel`; así `revision_info` puede incluir
`notificada`, `cerrada` o `creada_en` sin romper la carga JSON del índice. Las
series de cada perfil se piden al seleccionarlo a
`/jobs/<job>/paneles/perfil/<ident>/grafico` y se cachean en memoria; el HTML
solo incluye el perfil inicial. En el trabajo de referencia el HTML de Paneles
bajó de ~10 MB a ~90 KB y el JSON comprimido quedó en ~0,7 MB.

El detalle de un grupo reutiliza el parcial `app/templates/_mapa_detalle.html` y
`app/static/js/mapa_detalle.js`, igual que Resultados y Catálogos. La vista
general de Paneles mantiene el mapa liviano de `app/static/js/paneles.js`.

La columna de grupos tiene `panel-grupos-scroll`: en pantallas `xl` limita su
alto al viewport y usa scroll interno con cabecera de tabla fija, para que la
planta y el perfil no desaparezcan al recorrer muchos perfiles.

La bandeja se abre en un modal Bootstrap cargado bajo demanda desde
`panels.bandeja_fragmento`, que renderiza
`app/templates/panels/_bandeja_contenido.html`. El enlace sin JavaScript sigue
apuntando a `panels.bandeja`, que reutiliza el mismo parcial. `panels.index()`
calcula `bandeja_total` con `review_drafts.listar()` cuando el usuario tiene
`revisiones.crear` y lo muestra como **Bandeja (N)** en el encabezado, con
`data-bandeja-modal` y `volver_etiqueta='Volver a Paneles'`; el grupo conserva
su propio enlace **Bandeja (N)**. Las acciones de la bandeja conservan `volver`
y cierran el modal al regresar al origen.

### Revisión de publicación desde Paneles

`panels.revision_publicacion` atiende
`/jobs/<job>/paneles/publicacion/<fila>` (GET/POST). Requiere `paneles.ver` y
`revisiones.crear`.

- `_contexto_publicacion()` lee el evento de referencia por `raw_index` y busca
  su grupo en `cruce_eventquery.json`. Si no está en `sin_cruce`,
  `_candidato_atribucion()` busca el candidato en
  `referencias.soluciones_locales()`; así **No actualizados** y **Repetidos
  publicados** muestran el antecedente local aunque estén fuera de los
  umbrales. Si no hay candidato estricto ni de atribución, usa
  `candidato_ampliado`. El contexto marca `cruce` como `sin_cruce`,
  `con_cruce`, `ampliado` o `sin_evaluar` para el PDF. Cuando el candidato es
  ampliado, sugiere al analista del evento local pero **no lo preselecciona**;
  el formulario exige elegir responsable y precarga una nota editable con la
  relación objetiva y la atribución a otra referencia, si existe.
- `review.usuarios_respondedores()` devuelve los usuarios activos con permiso
  `revisiones.responder` y rol `analista` o `supervisor`. Excluye al
  administrador que solo tiene rol `admin`; si el administrador además tiene
  rol de analista o supervisor, sí se incluye. El formulario, la bandeja y
  `review_reports` usan la misma regla.
- El POST construye una fila `kind="publicacion"` con
  `fuente=<referencia>`, `fila_catalogo=<fila>` y `cruce` (candidato,
  diferencias, criterio), y encola `generar_informe_revision`.
- `_resumen()` agrega **Tipo de solicitud**, **Solución local (antecedente)**,
  **Comparación**, **Criterio de cruce** y **Acción solicitada**. Si el
  candidato tiene `fuente="eventquery"`, la etiqueta cambia a
  **Referencia Eventquery (antecedente)**. No incluye **Prioridad** ni
  **Motivo de prioridad**; el índice de eventos del PDF/DOCX usa solo
  **Fecha y hora** e **ID de fuente**. La prioridad sigue calculándose y
  visible en la app.
- `review_reports` acepta usuarios activos con `revisiones.responder` y rol
  de analista o supervisor para `kind="publicacion"` y `kind="mixta"`.
- El modelo agrega `review_requests.kind` (migración
  `b3d7e9f1c2a4`), con `solucion` por defecto y `mixta` para la bandeja. El listado y el detalle muestran
  la etiqueta **Publicación**.

`panels.revision_local` atiende
`/jobs/<job>/paneles/revision-local?fuente=<fuente>&evento=<event_id>`
(GET/POST). Resuelve el evento canónico, su fila de indicios si existe, el
resumen de formas de onda y el caso sin cruce; arma una fila
`kind="solucion"` y la encola igual que `solicitar_revision`. La asignación es
el analista del evento (`_usuario_por_codigo` sobre `analyst_code`); si no hay
usuario activo, el formulario queda bloqueado.

`indicios.atribucion_eventquery()` busca la fila inversa en
`datos/atribucion_<fuente>.csv` con `_atribucion_evento()` y construye el
cruce: candidato `eventquery:<fila>`, fecha, coordenadas, profundidad,
magnitud, `Δt`, distancia y diferencias. `revision_local` lo usa para
`cruce_eventquery="con_cruce"` y para el bloque `cruce` del informe, aunque el
evento no esté en `indicios_<fuente>.csv` ni en `sin_cruce`.
`review_reports.regenerar_solicitud()` repite esa búsqueda al regenerar
borradores antiguos que no traían el cruce en el snapshot.

#### Revisión desde Paneles y tablas de resultados

`_eventos_vista()` agrega `revision_url` a cada evento de Paneles cuando el
usuario tiene `revisiones.crear`. La URL apunta a:

```text
GET /jobs/<job>/resultados/<tabla>/<opcion>/<fila>/revisar
```

`results.revisar_evento` valida la tabla, la opción, la fila, la visibilidad
del usuario y los conflictos activos; luego redirige al formulario de Paneles:

- `catalogos/eventquery` → `panels.revision_publicacion`;
- `no_publicados`, `catalogos` local y `repetidos` local →
  `panels.revision_local`;
- `no_actualizados` → publicación de la fila Eventquery resuelta por fecha y
  coordenadas; si no se resuelve, revisión local;
- `repetidos_publica_*` → publicación de la fila Eventquery resuelta.

La misma ruta se usa desde las tablas **No publicados**, **No actualizados**,
**Repetidos**, la lista **Sin cruce** y la tarjeta de revisión del detalle.
`url_revisar()` conserva filtros, orden y página en `volver`. Los formularios
de Paneles reciben `volver` y `volver_etiqueta`; `_volver_panel()` acepta solo
rutas internas y los conserva en campos ocultos para volver al origen después
del POST.

El detalle resuelve también la solicitud activa de un evento Eventquery con
`solicitud_de_evento(job, referencia.id, event_id)`. Así muestra el estado y el
enlace **Ver solicitud** aunque la fila publicada no tenga un evento local con
indicios.

`indicios._eventos_sin_cruce()` mantiene el candidato estricto y agrega
`candidato_ampliado` cuando no existe uno dentro de 120 s / 50 km. La ventana
ampliada es `VENTANA_AMPLIADA_SEG=600` y `VENTANA_AMPLIADA_KM=300`. El candidato
ampliado incluye `clasificacion="ampliado"` y, si el evento local ya tiene
atribución, `atribuido_a` con la fila Eventquery, fecha y parámetros. No se
considera un cruce ni modifica `_referencias_cruzadas()`.

`VERSION_CRUCE` sube a 5 y `cruce_eventquery.json` guarda `parametros` con las
ventanas estricta y ampliada. `leer_detalle_cruce()` invalida el artefacto si
cambian la versión, la huella o los parámetros.

La tabla del grupo en Paneles agrega la columna **Cruce / prioridad** con datos
de `indicios_<fuente>.csv` y del artefacto de cruce, cargados una vez por
página mediante `_antecedentes_panel()`. También resuelve el evento canónico
(`evento_id`) por `raw_index` o por hora/posición para enlazar la solicitud
local.

##### Estado de revisión en los listados

`review.estados_eventos()` reúne, por trabajo y fuente, las solicitudes de
`ReviewRequest`/`ReviewRequestEvent` y las bandejas Redis de todos los usuarios.
Con `incluir_otros_trabajos=True` —que usan Paneles, Revisión de eventos, las
tablas de Resultados y el detalle de evento— también incorpora solicitudes de
otros trabajos. Devuelve un mapa `(fuente, evento) → estado` con:

```text
estado, etiqueta, solicitud_id, solicitud_job_id, otro_trabajo,
creada_por, asignada, activa, bandeja_usuario, propia, origen,
evento, fecha, coordenadas, datos_cambiados, cambios
```

Los estados son `en_bandeja`, `enviando`, `borrador`, `notificada`,
`en_proceso` y `cerrada`. Una solicitud activa tiene prioridad sobre una
bandeja, y la bandeja sobre una solicitud cerrada. Las bandejas ajenas se leen
con `review_drafts.listar_bandejas()`, que recorre
`rcs:revision:bandeja:<job_id>:*` y resuelve el `username` del propietario.

La macro `estado_revision` de `_macros.html` muestra el badge, el enlace a la
solicitud y una segunda línea con `creada_por → asignada` o
`Bandeja de <username>`. Si la solicitud es de otro trabajo agrega
`Trabajo <id>`, si los datos cambiaron muestra **Datos actualizados** con el
detalle en el tooltip y, cuando hay más de una solicitud relacionada, indica
`+N solicitud(es) relacionada(s)`. Se usa en Revisión, en las tablas de
Resultados, en el detalle del evento y en Paneles. Los grupos de Paneles
agregan la columna **Solicitud** en el listado y en su detalle.

Para cruzar solicitudes de otros trabajos, `_indice_eventos_trabajo()` lee los
catálogos canónicos del trabajo actual y `_resolver_evento_otro_trabajo()`
empareja por `source_event_id` cuando existe; luego por `event_id` con hora
compatible y, si el identificador secuencial cambió entre extracciones, por
cercanía temporal (60 s) y geográfica (20 km). Así se evitan colisiones de IDs
secuenciales entre trabajos de períodos distintos. `_cambios_evento()` compara
el snapshot de la solicitud con el evento actual (hora, ubicación, profundidad,
magnitud y tipo) y marca `datos_cambiados`.

`estados_eventos()` también construye un mapa simétrico de equivalencias por
trabajo entre la fuente de referencia y las fuentes locales. Reutiliza
`referencias.soluciones_por_referencia()`, los candidatos guardados en
`fila.cruce.candidato` de solicitudes/bandejas y, si existe el artefacto,
`indicios.leer_detalle_cruce()` para candidatos ampliados o sin cruce estricto.
Propaga cada estado a las claves equivalentes respetando la prioridad
solicitud activa > bandeja > solicitud cerrada y copia los metadatos del evento
destino (`event_time`, coordenadas, `fila_catalogo`, `source_event_id`). Las
tablas de Resultados buscan primero por `(fuente, evento)` y mantienen la
búsqueda por fecha/coordenadas como respaldo. El estado propagado conserva
`fuente_original`/`evento_original` y marca `equivalente = True`.

`review.conflictos(..., incluir_bandeja=True)` bloquea agregar a bandeja o crear
una solicitud cuando el evento ya está en la bandeja propia, en la de otro
usuario, en borrador, notificada o en proceso, tanto por la clave exacta como
por una contraparte equivalente entre referencia y solución local. También
considera solicitudes activas de otros trabajos con el mismo evento; si los
datos del evento cambiaron respecto del snapshot solicitado, no bloquea una
nueva revisión. Al enviar una bandeja se excluye la bandeja propia
(`excluir_bandeja_user_id`) para no bloquear los eventos que se están enviando.
Una solicitud cerrada no bloquea una revisión nueva.

`review.crear_solicitud()` guarda en cada `ReviewRequestEvent` la fuente de su
propio snapshot (`fila.fuente`) en vez de reutilizar siempre la fuente de la
solicitud completa. Para solicitudes antiguas o creadas desde bandejas mixtas,
`estados_eventos()` y `conflictos()` usan `_claves_evento_solicitud()` para
priorizar `fila.fuente`/`fila.evento` y mantener también la clave de las columnas
como respaldo. Así un evento aceptado sigue mostrando **En proceso** en
Revisión, Paneles, Resultados y el detalle aunque su `ReviewRequestEvent`
histórico tenga la fuente de la solicitud completa.

##### Bandeja temporal de revisión

`app/services/review_drafts.py` guarda en Redis
`rcs:revision:bandeja:<job_id>:<user_id>` con TTL de 12 horas. Cada ítem es un
snapshot:

```text
fila (dict del informe), nota, assigned_to_id, kind, agregado_en,
estado (pendiente | enviando), report_id, enviado_en
```

La nota se guarda por evento. En la bandeja se edita en una columna propia y
viaja en el formulario `bandeja/enviar` con el nombre
`nota__<fuente>|<evento>`. Al agrupar por responsable, `review_reports` recibe
una nota compuesta solo con las notas de los eventos de ese grupo:

```text
Evento <ID>: <nota>
Evento <ID>: <nota>
```

Así una nota no se copia a solicitudes de otros responsables.

`listar()` renueva el TTL con `EXPIRE` en cada lectura. Un envío marcado como
`enviando` que supere `MAX_ENVIO_SEG` (2 h) vuelve a `pendiente` como red de
seguridad.

Los formularios `panels.revision_publicacion` y `panels.revision_local` aceptan
`accion=bandeja` y agregan el ítem sin encolar el informe. El listado de
Revisión también: `results.solicitar_revision` acepta `accion=bandeja`, valida
la selección como siempre y agrega cada fila de indicios a la bandeja con
`assigned_to_id` y `kind="solucion"`, devolviendo `{"estado": "bandeja"}`.
`revision_seleccion.js` envía esa acción, limpia la selección local y abre el
modal de la bandeja con `panels.bandeja_fragmento`; al cerrar ese modal
recarga el listado para mostrar **En bandeja**, deshabilitar la casilla y
reflejar el estado real sin repetir la solicitud. `bandeja_modal.js` acepta un
callback `alCerrar` en `RCSBandeja.abrir(url, opciones)` que se ejecuta una
sola vez en `hidden.bs.modal`; el enlace **Ver bandeja** no pasa callback. Sin
`accion`, el endpoint también crea un borrador; ya no envía correo ni elige
notificación en este paso.

Rutas de la bandeja:

```text
GET  /jobs/<job>/paneles/bandeja
POST /jobs/<job>/paneles/bandeja/quitar
POST /jobs/<job>/paneles/bandeja/vaciar
POST /jobs/<job>/paneles/bandeja/enviar
```

`_destino_bandeja()` lee `volver` y `volver_etiqueta` de la query o del
formulario, exige que `volver` empiece con `/` y no con `//`, y cae en
`panels.index` con **Volver a Paneles** si no es válido. Las acciones de la
bandeja conservan ambos campos en formularios ocultos y redirigen con
`_url_bandeja()`. **Ver bandeja** en Revisión envía `volver=request.full_path` y
**Volver a revisión**; desde Paneles se envía **Volver al listado**.

El botón **Generar borradores** agrupa por `assigned_to_id`, valida que el
responsable esté activo y tenga rol, revisa conflictos por evento, aplica
`RCS_INFORME_MAX_EVENTOS` y encola un estado por grupo. Si un grupo mezcla
`solucion` y `publicacion`, el `kind` de la solicitud es `mixta`;
`review_reports` permite analista o supervisor para `publicacion` y `mixta`.
El PDF incluye todos los eventos del grupo, cada uno con sus antecedentes. Los
eventos con conflicto o los grupos excedidos permanecen en la bandeja con un
aviso. Los grupos enviados se marcan `enviando` con su `report_id`;
`review_reports.ejecutar()` los elimina al crear el borrador y los restaura si
la generación falla. El estado `bandeja: true` viaja en el estado de Redis para
ese cierre. La notificación, las copias y el adjunto se eligen después en el
detalle de cada borrador; la bandeja solo genera el PDF y la solicitud.

La asignación se fija al agregar el ítem, no al generar los borradores. Una
fuente local usa el usuario activo cuyo `analyst_code` coincide con el analista
del evento; si no existe, el formulario local queda bloqueado. Eventquery usa
el analista del candidato local (de `sin_cruce` o de la atribución); si no hay
candidato o el usuario no está activo, el formulario de publicación exige
elegir un supervisor. Por eso dos analistas distintos producen dos borradores,
mientras un local y un publicado con el mismo responsable producen uno mixto.

En la vista general, el detalle del evento seleccionado se dibuja en
`#panel-evento-detalle`, debajo de los mini mapas. La vista de detalle mantiene
el panel lateral derecho. Los ejes de ambos perfiles agregan margen sobre el
rango real para que los eventos profundos no queden recortados.

Los eventos usan `hoverinfo: "none"` en las trazas de Plotly. Así se mantienen
los eventos `plotly_hover` y `plotly_unhover`, pero no se dibuja la etiqueta
flotante que tapaba los marcadores vecinos. El hover actualiza el panel fijo; el
clic fija la selección. Leaflet no usa `bindTooltip` por la misma razón. El
cursor de zoom del perfil se anula con CSS sobre `.nsewdrag` para no mostrar una
cruz al apuntar.

`puntos_mapa()` agrega `comparacion` y `referencia` a cada punto. `comparacion`
es verdadero solo cuando hay más de una solución; `referencia` marca el punto
desde el cual se calculan las distancias. En `no_actualizados` se prefiere el
punto con `rol="publicado"` (Eventquery); si no tiene coordenadas válidas se usa
la solución local. En `repetidos` la referencia es la fila abierta. El panel
muestra «0 km (referencia)» en ese punto y la distancia en los demás. En eventos
únicos no muestra la fila. En el encabezado, `construir_detalle()` expone
`dist_km` solo para `no_actualizados` y `repetidos`.

Las soluciones del detalle se construyen una sola vez en
`construir_soluciones()` (`app/services/detail.py`). `puntos_mapa()` y
`perfil_desde_eventos()` consumen ese modelo, de modo que la planta y el perfil
no pueden mostrar analistas distintos. `plots._eventos()` solo adapta los
nombres de campo al modelo interno de los mapas.

En `no_actualizados`, el punto publicado recibe `analista_publicado`, calculado
con `texto_analista_probable()` a partir de `atribucion_seisan.csv` y
`atribucion_seiscomp.csv`. El panel lo muestra como «Analista probable» y
conserva todos los autores; el punto local conserva «Analista». En Catálogos, el
punto de Eventquery usa la columna «Analista probable» del catálogo enriquecido.

Todos los detalles usan una columna de mapas de 7/12 y un panel de evento de
5/12. El panel reemplaza a la viñeta flotante. En modo offline,
`app/static/js/regiones_mapa.js` dibuja el contorno nacional y las divisiones
regionales con el mismo `chile_regiones.json` de las miniaturas, recortados al
marco del geo de Plotly. Las vistas de detalle usan el contenedor ancho
`.container-detalle`.

`app/services/maps.py` elige online u offline en el servidor con un `HEAD` a
`https://tile.openstreetmap.org/0/0/0.png` (timeout 2 s, caché 5 min).
`mapa_detalle.js` repite la comprobación desde el navegador antes de inicializar
Leaflet: si falla, dibuja Plotly y actualiza el badge a **Offline**. Si la
comprobación pasa pero fallan dos tiles, `irAOffline()` destruye el mapa Leaflet,
limpia sus clases, redibuja en Plotly y muestra el aviso. El enlace del badge
pasa a **Intentar online**.

Los mapas PNG no dependen de internet: usan el relieve local y los shapefiles de
`CARTOPY_DATA_DIR`. El comparativo de `jobs/_page.html` escucha `load` y `error`;
si la imagen falla, muestra `[data-mapa-cruce-estado]` con **Reintentar**, que
vuelve a pedirla con `reintento=<timestamp>` para no reutilizar el error previo.

La vista en planta del PNG ajusta el margen en `app/services/extent.py`. Con un
solo evento usa 2.0° de contexto; con varias soluciones usa
`clamp(separación × 0.5, 0.01°, 0.6°)`, donde la separación es la mayor
diferencia en grados entre las soluciones. `app/services/plot_cli.py` intercepta
`plotear._extent_planta_por_eventos` para aplicar ese margen sin modificar el
core. El perfil conserva su escala.

`plot_cli.py` carga `extent.py` directamente por ruta con `importlib`, porque el
subproceso corre con `cwd` en el workspace y no debe depender de que el paquete
`app` esté instalado o resuelto en `sys.path`. Si falla el renderizador, el PNG
muestra «Mapa no disponible» y el traceback completo queda en el log de `web`.

## Operación y diagnóstico

### Estado de los servicios

```bash
sudo docker compose ps
sudo docker compose logs --tail=100 web
sudo docker compose logs --tail=100 worker
curl -s http://127.0.0.1:8000/health
```

### Errores frecuentes

| Síntoma | Causa / solución |
|---|---|
| `no configuration file provided` | Ejecutar desde la carpeta que contiene `docker-compose.yml` |
| `permission denied ... docker.sock` | Usar `sudo` o agregar el usuario al grupo `docker` |
| `No such command 'reset-password'` | Reiniciar o reconstruir `web` con el código nuevo |
| La web no responde | Revisar `docker compose ps` y los logs de `web` |
| No hay trabajos procesados | Revisar `worker`, Redis y el log del trabajo |
| Se perdió la base | Verificar que no se ejecutó `docker compose down -v` |
| Disco lleno | Revisar `df -h /var/lib/docker` y el tamaño del workspace |

### Espacio y limpieza

- Los trabajos eliminados liberan su carpeta del workspace.
- El volumen de PostgreSQL crece con la base; use `pg_dump` para respaldos y
  limpieza controlada.
- No borre archivos sueltos del volumen de PostgreSQL.

## Desarrollo

### Entorno local

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
.venv/bin/ruff check app tests scripts
```

### Estructura

```text
app/
  blueprints/      # auth, jobs, results, panels, admin, solicitudes
  services/        # almacenamiento, permisos, pipeline, mapas, paneles
  static/          # CSS, JavaScript y datos de regiones
  templates/       # interfaz
docs/              # manuales y capturas
scripts/           # utilidades de mantenimiento y documentación
tests/             # suite de pruebas
workspace/         # archivos por trabajo (no versionado)
```

### Ayuda contextual

- `app/services/glossary.py` concentra las definiciones y los grupos del
  glosario.
- `app/templates/components/ayuda.html` define el macro `panel`, que genera un
  `<details>` cerrado por defecto y enlaza al glosario completo.
- `app/blueprints/ayuda.py` sirve `/ayuda` para usuarios autenticados.
- El enlace al glosario incluye `volver` con la ruta actual. La ruta se valida:
  debe ser interna, no puede apuntar a `/ayuda` ni usar esquema, host, `//` o
  barras invertidas; si no es válida, el botón vuelve a `dashboard.index`.
- El contexto de Jinja expone `definicion_glosario` para que el macro reutilice
  las mismas definiciones en todas las pantallas.
- Los paneles se incluyen en Revisión de eventos, detalle del evento, tablas de
  resultados, Paneles, Revisiones, Usuarios y resumen del trabajo.

### Documentación

Los manuales se escriben en Markdown y se convierten a `.docx` con
`scripts/generar_docs.py`, que usa `markdown`, `beautifulsoup4`, `python-docx`
y `Pillow`. No requiere LibreOffice.

```bash
.venv/bin/python scripts/generar_docs.py
```

Genera:

- `docs/manual_usuario.docx`
- `docs/manual_tecnico.docx`
- `docs/guia_despliegue_prueba.docx`

Cada imagen de Markdown se convierte en una figura numerada con estilo
`Caption` y campo `SEQ Figura`; el título de la imagen (`![...](... "leyenda")`)
se usa como leyenda. El DOCX incluye un **Índice de figuras** con campo
`TOC \h \z \c "Figura"`, además del índice general.

El manual técnico incluye el Anexo D, que se genera antes con:

```bash
.venv/bin/python scripts/generar_parametros.py --write
```

Los esquemas de datos se regeneran con:

```bash
.venv/bin/python scripts/generar_esquema_bd.py
```

Las capturas de pantalla se pueden actualizar con Playwright contra una
instancia local; el script no forma parte de la ejecución normal de la app:

```bash
RCS_CAPTURA_USUARIO=admin RCS_CAPTURA_CLAVE=... \
  .venv/bin/python scripts/capturar_manual.py --url http://127.0.0.1:8000
```

Los índices del DOCX son campos TOC de Word. Se actualizan al abrir el
documento; si se abre en LibreOffice, presione F9 o use
**Herramientas → Actualizar → Actualizar todo** para ver las páginas y las
figuras.

Los Markdown son la fuente de verdad; no edite los `.docx` a mano.

## Seguridad

- Use contraseñas largas y cambie la clave inicial del administrador.
- No comparta el archivo `.env` ni lo versione con secretos.
- El grupo `docker` da permisos equivalentes a root; úselo solo en equipos de
  confianza.
- Restrinja el acceso a `127.0.0.1:8000` o publíquelo detrás de un proxy con
  HTTPS.
- Mantenga respaldos de la base y del workspace.
- Revise la auditoría y desactive las cuentas que ya no se usan.
- No modifique `core/` desde la aplicación; los cambios de código se hacen en
  el repositorio y se despliegan con el resto de RCS Web.

## Anexos

Los anexos amplían la información de referencia. El Anexo A se mantiene en
Markdown y se valida con pruebas; los cuadros del Anexo D se generan desde
`docs/parametros.toml`.

| Anexo | Contenido | Estado |
|---|---|---|
| A. Fuentes y adaptadores | Origen, transporte, archivos y adaptador de cada fuente | Disponible |
| B. Consultas y tablas | SQL, tablas, columnas y filtros de cada fuente | Fase 2 |
| C. Normalización canónica | Mapeo campo a campo y unidades | Fase 2 |
| D. Parámetros y configuración | Variables, constantes, scripts y reglas | Disponible |
| E. Reglas y umbrales | Indicios, prioridad, cobertura y señal | Fase 3 |
| F. Glosario | Siglas, estados y clasificaciones | Fase 3 |

Para regenerar el Anexo D después de cambiar un parámetro:

```bash
python scripts/generar_parametros.py --write
python scripts/generar_parametros.py --check
python scripts/generar_docs.py
```
