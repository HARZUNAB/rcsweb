# Manual de usuario

RCS Web es el revisor de catálogos sísmicos de la red. Permite solicitar
catálogos, preparar trabajos con fuentes locales, procesarlos, revisar los
resultados, abrir el detalle de cada evento y consultar los paneles de contexto
sismotectónico.

**Versión:** 0.8.0 · **Actualizado:** diciembre de 2026

## Acceso

Ingrese desde el navegador con el usuario y la contraseña que le entregó el
administrador.

![Pantalla de ingreso](img/login.png "Pantalla de ingreso a RCS Web")

Si no recuerda la contraseña, use el enlace **«¿Olvidó su contraseña?»**. Por
seguridad, las claves no se recuperan: un administrador debe restablecerla
desde **Usuarios**. Si usted es el administrador, el manual técnico explica el
comando de recuperación.

### Roles

| Rol | Alcance |
|---|---|
| **Administrador** | Acceso total, usuarios, auditoría técnica e historial de usuarios |
| **Supervisor** | Toda la operación, estadísticas e historial de revisiones, sin gestión de usuarios ni auditoría técnica |
| **Analista** | Operación diaria sobre sus propios trabajos y solicitudes |
| **Observador** | Solo lectura de todos los trabajos, resultados, paneles y catálogos |
| **Catálogos** | Solicita extracciones y accede solo a la sección Catálogos de esos trabajos |

Un usuario puede tener **más de un rol**. Por ejemplo, una persona puede ser
**Supervisor + Analista**: conserva la visibilidad global del supervisor y
además puede recibir y responder solicitudes de revisión como analista. Los
permisos efectivos son la unión de todos sus roles. El administrador define los
roles desde **Usuarios** con casillas de selección múltiple.

El **analista** y el rol **Catálogos** solo ven los trabajos que crearon o que
provienen de sus solicitudes. El **observador**, el administrador y el
supervisor ven todos. Si un usuario combina un rol global con Analista, conserva
la visibilidad global. La columna **Creador** del panel y la línea «por …» del
detalle identifican al autor.

Cada usuario que tenga el rol **Analista** necesita un **código corto de
analista** y, opcionalmente, alias. El código no tiene que coincidir con el
nombre de usuario de la app. Por ejemplo, el usuario `gjerez` puede tener código
`Jere` y alias `JereV, jerez`. Si un supervisor también es analista, debe
configurar el código o alias que aparece en la fuente; por ejemplo, el código
`cris` para los eventos cuyo analista es `cris`.

En Resultados y Paneles, el analista solo ve los eventos cuyo campo de analista
coincide con su código o alias. La comparación ignora mayúsculas, acentos y
espacios, y tolera variantes por prefijo de al menos tres caracteres, como
`Jere` con `Jerez` o `JereV`. Si un nombre coincide con dos usuarios, no se
muestra y queda para revisión del administrador.

Sin código corto asignado, el analista no ve eventos. El observador no se
filtra por este código y ve el total.

## Panel de trabajos

Al ingresar verá el resumen de trabajos y la lista de los más recientes.

![Panel de trabajos](img/panel.png "Panel de trabajos: resumen y listado de trabajos")

- **Total, En curso, Terminados y Fallidos** muestran los trabajos que puede
  ver.
- **Creador** permite filtrar los trabajos, los conteos y la tabla
  **Preparando catálogos** por el usuario que los creó. Está disponible para
  **Supervisor** y **Observador**; el administrador, los analistas y el rol
  Catálogos no lo ven.
- Cada fila indica período, estado, creador, paso actual y fecha de creación.
- **Ver** abre el detalle.
- **Eliminar** aparece solo si tiene permiso y el trabajo es suyo, salvo para
  administradores y supervisores.

## Crear un trabajo

Hay dos formas de iniciar un trabajo.

### Nuevo trabajo

Use el botón **Nuevo trabajo** de la página **Trabajos** para solicitar los
catálogos al servidor. Es la forma habitual: la descarga y la creación del
trabajo son automáticas.

![Nuevo trabajo](img/solicitud.png "Formulario Nuevo trabajo: período, servidor y catálogos")

1. Indique el período, el servidor y las credenciales.
2. **Eventquery** se descarga siempre como referencia.
3. Los catálogos disponibles aparecen preseleccionados.
4. Puede cambiar los **nombres sugeridos** de cada fuente.
5. **Central** aparece como fuente directa, también preseleccionada. La tarjeta
   muestra el rango de fechas disponible en la base. Si el período queda fuera y
   hay otros catálogos, la solicitud se crea igual y Central no aporta eventos.
   Si Central es la única fuente local, el alta se rechaza para no crear un
   trabajo vacío. Si la base no está configurada, Central aparece sin seleccionar
   y se muestra el aviso de rango no disponible.
6. Elija la fuente principal.
7. Envíe **Solicitar y crear trabajo**.

Mientras se descargan los catálogos, el trabajo aparece en **Trabajos** como
**“Preparando catálogos”**. Si la descarga falla, aparece como **“Descarga
fallida”** y puede reintentarse desde el detalle. El detalle muestra el
progreso, el tiempo transcurrido y el avance de cada catálogo.

Si una descarga queda interrumpida, se marca automáticamente como fallida
después de 2 horas sin tarea activa. Un administrador o supervisor puede
**Eliminar solicitud** desde el detalle cuando no tiene un trabajo asociado.

### Advertencias de fuentes

Si una fuente no aporta datos, el detalle del trabajo muestra el bloque
**Advertencias de fuentes** con el motivo. Por ejemplo:

```text
Central: La base central no tiene eventos en el período seleccionado.
```

La validación se hace al crear el trabajo y, si faltaba, al abrirlo. El trabajo
puede continuar con las otras fuentes; la advertencia sirve para que el usuario
sepa que esa fuente no aportó al análisis.

Un archivo válido pero sin eventos aparece como **Sin datos** y no bloquea el
trabajo. Si Eventquery no tiene eventos, se ejecutan igualmente los catálogos,
Paneles, revisión y señal de las fuentes locales; no se generan no publicados,
no actualizados ni repetidos. Si **ninguna** fuente local tiene eventos, el
trabajo queda en borrador y no se encola.

Un catálogo descargado de 0 bytes también aparece como **Sin datos**. Un archivo
inexistente, con columnas inválidas o ilegible sí es un error.

Si la descarga falla por SSH, el mensaje indica si el problema es de
credenciales, de red o de la clave del servidor.

La contraseña SSH se usa solo para la descarga y no se guarda. La fuente de
referencia se descarga siempre como catálogo de referencia; no es una fuente
local de Resultados.

La carga manual de archivos ya no está disponible: todos los trabajos se crean
mediante **Nuevo trabajo**, solicitando los catálogos al servidor. Si necesita
recalcular o actualizar datos, cree una solicitud nueva; así se conservan los
resultados y la trazabilidad de los trabajos anteriores.

## Seguimiento del trabajo

El detalle muestra el progreso, los pasos, el registro y los accesos a los
resultados.

![Detalle del trabajo](img/trabajo.png "Detalle del trabajo: progreso, pasos y accesos")

- **Resultados** lleva a las tablas del trabajo.
- **Paneles** abre el contexto sismotectónico.
- **Catálogos** permite revisar los catálogos procesados.
- **Descargas** reúne los archivos generados.
- **Cancelar trabajo** detiene un trabajo en cola o en ejecución.
- **Eliminar** borra el trabajo, sus archivos y sus resultados. La auditoría
  conserva el registro de la eliminación.
- Un paso que no aplica aparece como **Omitido** con el motivo; por ejemplo,
  `sin excluidos`.

![Descargas del trabajo](img/descarga.png "Descargas: tablas de resultados, entregables y catálogos procesados")

Un trabajo terminado no se reejecuta sobre sí mismo. Para recalcular con
catálogos actualizados o comprobar cambios, cree un trabajo nuevo. Así se
conservan los resultados anteriores y la evidencia del seguimiento de calidad.

## Resultados

Las tablas **No publicados**, **No actualizados**, **Repetidos** y **Excluidos**
permiten revisar los eventos. En **No publicados**, “no publicado” significa que el evento
local no encontró un cruce con Eventquery; es una estimación, no una declaración
de la fuente local. **Excluidos** lista los eventos descartados por la fuente
local con los datos disponibles (por ejemplo, fecha y analista); no se grafican
ni se usan en paneles.

Estos tres listados consideran únicamente **soluciones preferidas**. Las
soluciones no preferentes no se muestran como eventos independientes: quedan
disponibles en la atribución Eventquery y en los avisos para evaluar un posible
reemplazo. En **Repetidos**, un grupo se conserva solo si, tras excluir las no
preferentes, siguen existiendo al menos dos soluciones preferidas repetidas; si
queda una sola, deja de considerarse repetido. En **No actualizados** se excluye
la solución local que no sea la preferente para su referencia Eventquery.

![Listado de resultados](img/resultados.png "Listado de resultados No publicados")

- **Buscar en todas las columnas** aplica una búsqueda general.
- **Filtros por columna**: las columnas de texto filtran por contenido. Las
  numéricas aceptan un rango como `3..5`, o expresiones como `>=3`, `<=5` y
  `=3`.
- **Ordenar**: haga clic en el encabezado de una columna.
- **Miniaturas**: active el interruptor o use **Ver miniaturas** en una fila
  para ver el perfil y el mini mapa de planta lado a lado.
- **Repetidos** busca duplicados dentro de cada catálogo, no entre fuentes. Si
  no hay ninguno, muestra «Sin repetidos en el período».
- **Ficha de ubicación**: indica Chile continental, insular, costa, mar
  chileno, otro país o alta mar.
- **Publicado en otra fuente**: cuando el cruce antiguo entre pares dejó esa
  columna, indica una fuente donde se publicó el evento. El detalle actual
  muestra todas las demás fuentes locales, no solo una. **Tipo mag.** es el tipo
  de magnitud, no la fuente.
- **Descargar todo** incluye todas las filas del archivo.
- **Descargar filtrado** incluye todas las filas que cumplen el filtro, no solo
  la página visible.
- En **Catálogos**, esas dos opciones se agrupan en **Exportar tabla**:
  **Filtrada** respeta los filtros y **Completa** incluye todas las filas.
  Ninguna incluye arribos.
- **Descargar seleccionados** incluye solo las filas marcadas, aunque estén
  ocultas por el filtro.
- **Columna Evento**: muestra el ID de fuente como identificador principal
  (`csn_sc62026xrfxr`, `event_id` de Central o el índice de Seisan) y debajo el
  ID interno de la app (`seiscomp:000055`). Si la fuente no trae un ID propio,
  como Eventquery, se usa el ID interno. Las descargas agregan las columnas
  **ID de fuente** e **ID interno**.
- Los listados extensos tienen scroll propio: la fila de encabezados queda
  fija arriba y la barra horizontal superior sigue disponible mientras se baja
  por las filas. Los nombres de las columnas se muestran centrados; los datos
  conservan su alineación (números a la derecha, texto a la izquierda).

## Comparación con agencias

La tarjeta **Comparación con agencias** del trabajo abre una comparación entre
el catálogo de referencia y los catálogos públicos de **EMSC**, **USGS** y
**GFZ**. No se ejecuta automáticamente: se lanza desde **Comparar agencias**
porque consulta APIs externas.

La comparación asocia dos soluciones como el mismo evento cuando coinciden en:

- tiempo: `|Δt| ≤ 6 s`;
- distancia horizontal: `≤ 75 km`.

No se exige el mismo día, para no perder eventos que cruzan la medianoche. Por
cada par se muestran `Δt`, distancia, `Δprof` y `Δmag`. Se marcan como **fuera
de rango** los pares con `Δt > 3 s`, distancia `> 30 km`, `Δprof > 20 km` o
`Δmag > 0.2`, además de los pares cuyo tipo de magnitud difiere entre la
referencia y la agencia. Los mismos badges aparecen en la fila principal del
evento, con las agencias afectadas en el tooltip, para identificar rápidamente
los eventos de interés sin abrir cada detalle.

### Parámetros

El formulario permite elegir:

- **Catálogo de referencia**: Eventquery por defecto, o una fuente local del
  trabajo que tenga catálogo canónico.
- **Agencias**: EMSC, USGS y/o GFZ.
- **Magnitud mínima**: filtra el catálogo de referencia y se usa como mínimo en
  la consulta a las agencias. Por defecto, `4.0`.
- **Desde** y **Hasta** en UTC. Por defecto se usa el período del trabajo.

La descarga de agencias consulta tres cuadrantes que cubren el territorio
continental, el Pacífico Sur Oriental y el Territorio Antártico Chileno. GFZ
suele llegar con hasta un día de rezago; EMSC y USGS están casi en tiempo real.
Las soluciones muy recientes pueden ser preliminares.

### Resultados

Al terminar se muestran cuatro conteos: eventos de referencia, con contraparte,
eventos solo de agencias y pares asociados. Debajo aparecen la referencia, el
período, la magnitud mínima y la fecha de generación.

La tabla **Cobertura por agencia** indica, para cada agencia, cuántos eventos
devolvió, el primero y el último evento reportado y el rezago respecto del fin
solicitado. Son los eventos efectivamente reportados, no la cobertura total del
catálogo.

Hay dos pestañas:

- **Comparación**: una fila por evento de referencia. La columna **Agencias**
  lista las fuentes que reportaron el mismo evento; las soluciones que caen en
  la misma ubicación se unen con **`≡`**. Al expandir la fila se ve el detalle de
  cada agencia. El enlace **Ver** abre la planta y el perfil con la solución de
  referencia y las agencias en una ventana modal dentro de la misma página, sin
  abrir pestañas nuevas. La vista **Regional** muestra el evento con contexto
  geográfico y la vista **Detalle** se ajusta a las soluciones para separarlas.
  Ninguna de las dos dibuja nombres de localidades.
- **Agencias sin contraparte**: eventos reportados por agencias que no aparecen
  en el catálogo de referencia, agrupados cuando dos agencias reportan el mismo
  sismo.

El mapa general de cada pestaña está dentro de **Ver mapa general**, cerrado por
defecto. Se dibuja sin nombres de localidades y sin las líneas entre la
referencia y las agencias, para que los puntos y la leyenda se lean con claridad.
El encuadre se ajusta al área ocupada por los eventos, con un margen pequeño,
en vez de cubrir todo el país o el continente; si el área es más alta que
ancha, el mapa se muestra centrado con un ancho máximo para conservar la
legibilidad.

Si un listado supera las 2000 filas, la pantalla muestra las primeras y avisa
que la descarga trae el resultado completo.

### Descargas

El botón **Descargar** ofrece:

- comparación por par (`comparacion_agencias.csv`);
- comparación larga, una fila por solución
  (`comparacion_agencias_larga.csv`);
- agencias sin contraparte, una fila por evento de agencia;
- agencias sin contraparte agrupadas;
- cobertura por agencia.

Los archivos se generan en `resultados/agencias/` del workspace del trabajo y se
conservan hasta que se vuelve a comparar o se elimina el trabajo.

## Detalle del evento

Al pulsar **Ver** en una fila se abre la ficha del evento.

![Mapa y perfil del evento](img/detalle.png "Mapa interactivo y perfil del evento")

- La cabecera muestra el **Evento** interno y el **ID de fuente**. El ID de
  fuente queda como `—` cuando la fuente no lo entrega.
- Si el evento tiene hasta 40 km de profundidad y una mina a 30 km o menos,
  la cabecera agrega **Mina cercana** con el nombre, la distancia y la
  dirección. El tooltip incluye el detalle y la fuente. Es una referencia para
  evaluar el contexto sismotectónico, no una afirmación de relación causal.
  La mina también se dibuja como un **diamante violeta** en la planta y en el
  perfil, y se incluye en el PNG del evento.

- La columna izquierda muestra los parámetros de la solución local.
- La columna derecha muestra **Coincidencias en otras fuentes**: para cada
  fuente local indica si el evento existe, si esa solución tiene cruce con
  Eventquery, la diferencia de tiempo, la distancia y el analista. Central se
  marca como fuente derivada y no se usa para concluir publicación.
- La solicitud de revisión no se crea desde este detalle. Si el evento se abrió
  desde **Ver revisión**, el aviso permite volver a ese listado. Si se abrió
  desde **No publicados**, **No actualizados** o **Repetidos**, el aviso indica
  que el evento no forma parte del listado de selección y enlaza a **Ver
  revisión** del trabajo.
- El mapa interactivo permite acercar, alejar y seleccionar eventos.
- La planta abre con una vista regional para que el evento se ubique en el
  contexto del país.
- La planta y el perfil ocupan la columna izquierda; al hacer clic en un evento,
  sus parámetros aparecen en el panel fijo de la derecha. En pantallas angostas
  el panel pasa debajo de los mapas.
- En modo offline se resaltan el contorno nacional y las divisiones regionales
  de Chile.
- Antes de dibujar el mapa online, la app comprueba la conexión. Si no hay
  acceso a las tiles, cambia automáticamente al mapa local y muestra el aviso
  **Sin conexión: se muestra el mapa local.** El selector permite reintentar
  online cuando vuelva la conexión.

Más abajo está el perfil de subducción.

![Perfil con sismicidad histórica](img/detalle_perfil.png "Perfil de subducción del evento")

- **Sismicidad histórica (perfil)** agrega los sismos históricos en gris.
- El perfil conserva su escala al activar o desactivar la casilla.
- Al pasar el mouse por un evento, sus parámetros aparecen en el panel fijo y
  no se dibuja una etiqueta sobre los eventos vecinos. El clic fija la selección
  y resalta el evento en ambas vistas.
- El cursor del perfil se mantiene como puntero normal; el arrastre sigue
  permitiendo acercar una zona.
- En grupos con más de una solución, **Distancia** indica la separación respecto
  del evento de referencia. El punto de referencia se muestra como
  «0 km (referencia)». En **No actualizados** la referencia es la solución
  publicada (Eventquery); en **Repetidos** es la fila que abrió el detalle. En
  eventos únicos no se muestra la distancia, porque no hay otra solución con la
  cual comparar.
- En **No actualizados**, al seleccionar el evento publicado de Eventquery en
  la planta o en el perfil, el panel muestra **Analista probable** con todos los
  autores deducidos de las soluciones locales. El evento local conserva su
  **Analista** real.
- Si **Publicación probable** indica **No evaluable**, la ficha muestra el
  motivo, por ejemplo: **No evaluable: falta la atribución de otra fuente de
  datos**. Esto no invalida el evento: solo indica que no se pudo inferir la
  prioridad de revisión comparando las fuentes. En **Coincidencias en otras
  fuentes**, “Sin evaluar” significa que el evento existe en esa fuente pero no
  se pudo determinar su cruce con Eventquery.
- **Abrir PNG** y **Descargar PNG** generan una imagen del mapa.
- El PNG incluye un encabezado con una fila por evento: fecha y hora, magnitud,
  profundidad, coordenadas, analista y estado en otras fuentes, separados por
  «|». En los no actualizados se muestran el local y el publicado, y debajo la
  diferencia.
- La vista en planta se adapta a la cantidad de soluciones:
  - con un solo evento usa una vista regional (unos 8° × 4°) para ubicarlo en
    el país;
  - con varias soluciones cercanas se acerca lo necesario para distinguirlas;
  - si el grupo está disperso, mantiene todos los eventos a la vista.

## Revisión de estaciones

En el detalle de un evento de una fuente local aparece la sección **Revisión de
estaciones**, con dos solapas:

![Revisión de estaciones](img/estaciones.png "Revisión de estaciones: arribos, estaciones sin aportar y señal")

- **Con arribos:** muestra los arribos de la solución agrupados por estación. El
  botón **Solo no utilizadas** deja a la vista únicamente los arribos que la
  solución no usó; **Quitar filtro** vuelve a la lista completa. Si una estación
  aportó con una fase y dejó otra sin usar, el encabezado del grupo indica la
  fase no usada, por ejemplo `fase sin usar: P`.
- **Sin arribos:** muestra las estaciones del inventario que quedaron dentro del
  radio de exportación y no tienen arribos en el evento. «Sin arribos» **no**
  significa «no grabó»: significa que la fuente no registra una llegada de esa
  estación para este evento.

Una estación que tiene al menos una fase usada **sí aportó**, aunque otra fase
haya quedado fuera. Esas fases se muestran aparte y no se cuentan como
estaciones sin aportar.

Para saber si una estación **estaba grabando y no se usó**, la consulta de formas
de onda se inicia automáticamente al abrir la solapa **Sin arribos**. La
consulta revisa el archivo SDS y, si no encuentra datos, el tiempo real.

Cuando el evento ya tiene análisis de señal, arriba de las solapas aparece
**Señal de estaciones sin aportar** con chips separados para P+S, solo P, solo
S y débiles, además del estado **Verificación P+S activa**. Las marcas
**Actualizado** y **Último análisis** indican la hora de ejecución del análisis
en **UTC**, con esa etiqueta visible en la interfaz; no se convierten las horas
de eventos ni de fuentes. El detalle por estación y sus bandas se consulta en el
bloque desplegable **Ver detalle por estación**, que incluye todas las
estaciones clasificadas y está ordenado por distancia. Debajo del título **Revisión de estaciones** está el botón **Analizar
señal** o **Reanalizar señal** y el estado actual: pendiente, N con señal P+S,
N solo P, N débiles, sin datos o sin candidatas. El análisis usa las formas de
onda de la fuente local y muestra la tarjeta flotante de progreso con la
referencia, la banda y el tiempo transcurrido. Al terminar, la página se
recarga conservando la posición. Si el análisis tarda varios minutos, la
interfaz sigue consultando el estado en segundo plano y no muestra un corte
artificial; si se recarga la página, retoma el seguimiento de la misma tarea
cuando el navegador conserva la sesión.

En Revisión, la leyenda **Colores de señal** y el término **Colores de la señal**
de la ayuda explican que **verde** corresponde a P+S (señal clara), **amarillo**
a Solo P o Dudosa, **celeste** a Solo S y **gris** a Débil. En la celda
**Sin aportar**, el enlace se ve verde si incluye P+S y amarillo si solo tiene
indicios. El globo de detalle usa los mismos badges de color.

El bloque desplegable **Ver detalle por estación** resume cada estación
clasificada con distancia, estación, origen, bandas, evidencia de P y S
(`CC`, `STA/LTA`, `lag`, `S-P`) y estado. Los estados son **P+S** (señal
clara), **Solo P** (indicio, no señal clara), **Solo S** (S clara sin P
consistente), **Débil** (bajo el umbral) y **Dudosa** (solo un vertical
detecta). La P se confirma en verticales o, como respaldo, en horizontales; la
S se busca en horizontales o en el vertical. Una detección solo P o solo S no
se muestra como P+S.

La tabla **Sin arribos** agrega la columna **Señal**: **P+S** con las
bandas que pasaron, **Solo P**, **Señal débil**, **Sin señal clara**,
**Sin datos**, **Pendiente** o **Fuera del lote** para las estaciones que no
entraron en las candidatas analizadas. Si una estación tiene varios verticales
con datos y solo uno detecta señal, se muestra **Dudosa: solo HNZ; BHZ sin
señal** y no se cuenta como señal clara. La tabla **Con arribos** muestra el
mismo estado en las estaciones que tienen picks no usados; la estación que
sirvió de referencia se marca **Referencia**. La disponibilidad de la forma de
onda y la señal clara son datos distintos: una estación puede tener registro y
no superar la regla.

El botón solo aparece si la fuente declara capacidad de formas de onda. Si una
fuente local no la tiene, se indica **Esta fuente no tiene formas de onda
propias para analizar la señal**.

En el detalle de un evento **Eventquery** no hay formas de onda propias. La
tarjeta **Revisión de estaciones** muestra la advertencia y las soluciones
locales que cruzaron con el publicado. Cada solución local compatible tiene su
botón **Analizar señal** o **Reanalizar señal**, con el estado de señal de esa
solución y un enlace **Ver evento local**. Si no hay contraparte local, se
indica que no hay formas de onda para analizar.

Si alguna estación aportó con una fase y dejó otra sin usar, el mismo recuadro
agrega **Fases no usadas en estaciones que sí aportaron**, por ejemplo
`CX.PB15 P; CX.PB19 S`. Son informativas: no suman al conteo de estaciones sin
aportar ni al análisis de señal de esas estaciones.

Mientras corre:

- la tabla sin verificar se muestra de inmediato;
- aparece el estado **Consulta en curso**;
- se puede seguir usando la página o cambiar de solapa;
- al terminar, la tabla se actualiza en el lugar y aparece el aviso
  **Disponibilidad actualizada**, sin recargar toda la página.

Si se cambia de evento o se recarga la página, la consulta continúa en segundo
plano. Al volver, se retoma el estado o se muestra directamente el resultado
guardado en caché.

El botón **Consultar formas de onda** permite iniciar la consulta manualmente.
Cuando ya hay resultados, cambia a **Volver a consultar formas de onda** para
actualizarlos.

El comportamiento es el mismo sin importar desde dónde se abra el detalle:
Catálogo, Revisión de eventos, No publicados, No actualizados o Repetidos. Si la
consulta no se ha hecho, se inicia al abrir la solapa; también se puede lanzar
manualmente con el botón.

Después de la consulta:

- **Formas de onda** indica **SDS**, **Tiempo real**, **Sin datos** o
  **No consultado**.
- **Evidencia** distingue **Verificado (SDS)**, **Verificado (tiempo real)**,
  **Indicio (actividad)**, **Sin evidencia** y **Sin consultar**.
- **Disp. no usada** queda en **Sí** cuando hay formas de onda.
- El filtro **Solo disponibles no usadas** deja únicamente las estaciones que
  estaban grabando y no se usaron en la solución.
- Las filas verificadas se resaltan en verde; las que solo tienen indicio por
  actividad, en ámbar.

En el encabezado de **Revisión de estaciones** aparece un resumen siempre
visible:

```text
Formas de onda: 28 disponibles sin usar · consulta 2026-11-19 14:59
```

El enlace **Ver estaciones sin arribos** abre la solapa correspondiente. Antes
de consultar, el mismo lugar muestra **Formas de onda: sin consultar**. Es un
dato descriptivo: cuenta las estaciones consultadas que estaban grabando y no se
usaron, no el inventario completo.

La solapa **Sin arribos** solo aparece si la fuente declara esa capacidad. Cada
tabla se puede descargar como CSV y la descarga respeta el filtro activo.

La tabla usa encabezados cortos. El bloque **«Qué significa cada columna»**, que
aparece arriba de las tablas, explica los términos técnicos: **QC**, **SNR**,
**Resid.**, **Azimut**, **Dist.**, **Peso**, **Actividad ±2 h**, **Cobertura**,
**Evidencia** y **Disp. no usada**. El **Peso** se muestra en escala 0–4:
0 = mejor, 4 = no usada; el valor original de la fuente aparece al pasar el
cursor. Los valores de tipo de pick y control de calidad se muestran
traducidos: **Manual**, **Automático**, **Aprobado**, **Rechazado** y
**Sin evaluar**.

La columna **Streams** muestra el stream de referencia de la estación. Si hay
más de uno, el enlace **Ver todos** abre la lista completa en una ventana. El
CSV conserva la lista completa de streams, no solo el de referencia.

### Filtros de “Sin arribos”

Sobre la tabla hay tres controles:

- **Radio a mostrar (km):** recorta la lista ya exportada. Por defecto usa el
  radio con el que se generó el trabajo. Si se indica un radio mayor, al pulsar
  **Aplicar** se consulta el inventario de SeisComp y se abre una vista
  ampliada.
- **Resaltar cerca ≤ (km):** cambia los colores y las negritas. No recorta la
  lista. Por defecto son 50 km.
- **Solo cercanas:** deja únicamente las estaciones dentro del umbral de
  cercanía.
- **Sin límite:** consulta el inventario de SeisComp sin tope de distancia.

Los filtros locales se aplican en el momento. El botón **Aplicar** sirve como
respaldo si el navegador no ejecuta JavaScript. La línea de estado indica
cuántas estaciones se muestran y cuántas quedaron resaltadas. La descarga CSV
respeta los mismos filtros.

### Vista ampliada contra la base

Cuando el radio supera el exportado o se marca **Sin límite**, la aplicación
recalcula las estaciones contra el inventario vigente de SeisComp. Mientras
consulta muestra:

```text
Consultando la base de SeisComp…
```

Al terminar, la misma página muestra la **vista ampliada**, con un aviso y un
enlace **Volver a la lista exportada**. La tabla ampliada conserva los filtros,
los colores, la leyenda, las descargas y el botón **Consultar formas de onda**.

La ampliación consulta inventario y actividad; **no** comprueba formas de onda.
Para saber si una estación ampliada estaba grabando, use después **Consultar
formas de onda**.

Si el evento no trae la base de datos de origen, la ampliación no estará
disponible y habrá que reexportar la ventana con la versión actual.

### Límite de la consulta de formas de onda

Consultar las ondas de una lista ampliada puede tardar mucho. Por eso:

- por defecto se consultan las estaciones **visibles** y, si hay más de 150, las
  **150 más cercanas**;
- las estaciones que quedan fuera del límite permanecen como **No consultado**;
- si hay estaciones omitidas, aparece **Consultar todas (N)**;
- **Consultar todas** pide confirmación, se ejecuta por lotes en segundo plano y
  puede tardar varios minutos.

La línea de estado indica cuántas estaciones se están consultando. Al terminar,
si quedaron estaciones fuera del límite, se muestra un aviso.

Los límites se pueden ajustar en `.env`:

```dotenv
RCS_DISPONIBILIDAD_MAX_ESTACIONES=150
RCS_DISPONIBILIDAD_MAX_STREAMS=5000
```

### Estaciones en el mapa, propagación y tiempos de llegada

En el **detalle de un evento único**, cuando el canónico trae las coordenadas o
los tiempos necesarios, aparecen controles **justo arriba del mapa de planta**:

- **Estaciones en el mapa**
- **Propagación**
- **Tiempos de llegada**

No se dibuja nada al abrir el detalle: cada control trabaja solo cuando se
pulsa. Si faltan las coordenadas, no aparece el botón del mapa; si faltan los
tiempos, no aparece el de tiempos ni el de propagación.

Los controles también están disponibles al abrir un evento desde **Paneles**
con el botón **Ver**, porque esa acción abre el mismo detalle del evento. No
aparecen en los mapas de grupo con varios eventos.

#### Estaciones en el mapa

Agrega una capa de **triángulos** al mapa de planta:

- **triángulo relleno azul petróleo**: estación con pick observado;
- **triángulo hueco**: estación sin arribos.

Incluye las estaciones con arribos y hasta **20 estaciones sin arribos**, las
más cercanas. El **radio** y **Solo cercanas** se aplican a **todas** las
estaciones del mapa, incluidas las que tienen arribos. **Mostrar todas** quita
el tope de 20, pero no el radio.

Debajo de los botones aparecen las casillas de estado:

```text
[✓] ▲ con arribos   [✓] △• disponibles   [ ] △× sin datos   [✓] △ sin consultar
```

**Sin datos** empieza desmarcado: después de consultar formas de onda, las
estaciones donde no hay datos no se dibujan. Las demás se pueden ocultar o
mostrar en cualquier momento. El resumen indica cuántas quedaron fuera del
radio, ocultas por estado o fuera del tope.

Si ningún punto cumple los filtros, aparece un aviso con la causa y el botón
**Quitar filtros**, que desmarca **Solo cercanas**, restaura el radio exportado
y vuelve a mostrar todos los estados.

Cada triángulo abre un popup con estación, distancia, fase,
hora del pick, tiempo desde el origen, modo y uso en la solución. Cuando el
origen lo informa, el popup también muestra **Listado**, **Vigencia** y
**Procesado por**: de qué archivo o inventario salió la coordenada, si es una
lista actual o de la época del evento, y qué sistema procesó el origen.

Los estados de las formas de onda se muestran igual que en propagación:

```text
▲ observada · △ sin consultar · △× sin datos · △• disponible no usada
```

Y el resumen:

```text
En el mapa: 10 observadas · 0 sin consultar · 0 sin datos · 14 disponibles no usadas · 6 ocultas por estado
```

#### Propagación

Muestra cómo avanzan los **frentes P y S** desde el epicentro hacia las
estaciones.

```text
▶ Reproducir   [✓] P   [✓] S   t = 24.3 s   [=====|======]   1x   Reiniciar
P 374 km · S 179 km
P alcanzadas: 27 · S alcanzadas: 27 · pendientes: 3
```

- **Frente P**, azul: avanza más rápido.
- **Frente S**, naranja: avanza más lento, detrás de la P.
- Cada frente tiene su anillo principal y anillos secundarios tenues.
- **Reproducir / Pausar** controla la animación.
- **1x / 2x / 5x** cambia la velocidad.
- El control de tiempo también se puede arrastrar manualmente.
- **Reiniciar** vuelve a t = 0.
- La reproducción completa dura unos **15 segundos a 1x**.
- Los interruptores **P** y **S** muestran u ocultan cada frente.
- El rótulo indica el radio actual de cada frente y si es observado o
  estimado.
- El resumen muestra cuántas estaciones alcanzó cada frente y cuántas siguen
  pendientes.

La animación usa el mismo conjunto filtrado que **Estaciones en el mapa**:
radio, **Solo cercanas** y las casillas de estado. Si no queda ninguna
estación, se muestra el mismo aviso de filtros.

Cada estación se enciende en dos etapas:

- **anillo azul**: llegó la P;
- **anillo naranja**: llegó la S;
- **anillo sólido**: llegada observada;
- **anillo tenue**: llegada estimada.

Los tiempos P y S se calculan con el **primer pick de cada fase**. Si faltan
picks de una fase, se usa la envolvente de esa fase o la velocidad de respaldo:
`Vp = 6.0 km/s` y `Vs = 3.5 km/s`.

##### Listado comparativo de llegadas

Dentro de Propagación, el panel **Listado comparativo de llegadas** muestra las
estaciones que tienen al menos un pick, agrupadas por estación:

```text
AP01
  P   t teórico 26.2   t observado 32.5   Δ +6.3   Orden 2→3
  S   t teórico 44.9   t observado 44.9   Δ +0.0   Orden 2→2
```

- **t teórico:** tiempo de viaje calculado por el modelo, con la misma curva
  que usa el frente de propagación.
- **t observado:** el pick identificado por el analista.
- **Δ:** diferencia entre observado y teórico. Positivo = llegó tarde.
- **Orden:** posición teórica → posición observada dentro de la misma fase.
  `2→3` significa que debería haber sido la segunda y fue la tercera.
- P y S van en filas separadas. Si una estación tiene solo S, aparece solo con
  su fila S y no ocupa un lugar en el orden P.
- El orden de los grupos es por la primera llegada teórica de la estación; ese
  valor no se repite como texto para no recargar la lista.
- La tabla es compacta, sin scroll interno, para que se vea completa mientras
  avanza la reproducción.
- Durante la reproducción, el grupo y la fila que el frente va alcanzando se
  iluminan. Las filas futuras quedan tenues.
- `Δ` se marca en ámbar entre 2 y 5 s y en rojo sobre 5 s. `Orden` se resalta
  cuando la posición cambia.

##### Estado de las estaciones sin arribos

Tanto **Estaciones en el mapa** como **Propagación** distinguen tres estados
de disponibilidad de formas de onda:

| Estado | Marca | Significado |
|---|---|---|
| **Sin consultar** | sin marca | Todavía no se consultaron las formas de onda. La ausencia de arribo es una suposición. |
| **Sin datos (verificado)** | `×` | Se consultaron las ondas y no hay. La estación no estaba grabando o no hay datos. |
| **Disponible y no usada** | `•` | Hay formas de onda, pero la estación no tiene pick. Estaba operativa. |

- **Sin datos** empieza oculto en el mapa; se activa con la casilla
  `△× sin datos`. Las demás casillas permiten ocultar o mostrar cada estado.
- Los anillos **P** y **S** indican si cada frente ya la alcanzó.
- El triángulo conserva el estado de ondas.
- La marca `×` o `•` indica el estado de las ondas.
- En **sin datos** el borde es discontinuo; en **disponible** es más grueso.
- En **sin consultar** la estación se ve más tenue.
- El popup muestra:
  ```text
  Estado de ondas: Sin datos (verificado)
  ```
  o
  ```text
  Estado de ondas: Disponible y no usada
  ```
- La leyenda y el resumen están visibles cuando la capa está activa:
  ```text
  ▲ observada · △ sin consultar · △× sin datos · △• disponible no usada
  En el mapa: 10 observadas · 0 sin consultar · 0 sin datos · 14 disponibles no usadas · 6 ocultas por estado
  ```

La consulta de formas de onda se realiza desde la solapa **Sin arribos**, con
los mismos filtros, límites y sondeo. No hay un botón de consulta en la barra de
propagación. Al terminar, se actualizan el panel, el mapa y el contador. Las
estaciones que queden fuera de la consulta permanecen como **sin consultar**.

Al iniciar la consulta, desde cualquiera de los dos botones, aparece un
**indicador fijo en la esquina inferior derecha** con un spinner y el tiempo
transcurrido:

```text
⟳ Consultando 44 de 44 estaciones… (12 s)
```

El indicador permanece visible aunque cambie de solapa o esté mirando el mapa,
y desaparece al terminar, al fallar o al quedar detenida la consulta.

La consulta de formas de onda **no entrega un tiempo de arribo**. Por eso la
estación sigue siendo **estimada** para la propagación; lo que cambia es la
certeza sobre si había datos y no se usó, o si no hay datos.

La propagación es una representación **geométrica y temporal**: no carga las
formas de onda reales. Las estaciones sin coordenadas no se dibujan, pero
pueden aparecer en la curva de tiempos si tienen distancia.

#### Perfil

Las mismas capas se aplican al mapa de perfil:

- **Estaciones en el mapa** y **Propagación** también dibujan sobre el perfil.
- Las estaciones se proyectan sobre la línea del perfil y se ubican en la
  superficie.
- Se muestran solo las que están a **≤150 km** de la línea y dentro del rango
  del perfil. El resto se omite con una nota breve:
  ```text
  Perfil: 27 de 30 estaciones a ≤150 km. Las lejanas no son representativas.
  ```
- Mantienen los triángulos, los badges `×`/`•` y los estados de ondas.
- La propagación dibuja un **frente proyectado** con la misma llegada en la
  superficie que el mapa de planta. El círculo del perfil está centrado en el
  hipocentro y usa el radio hipocentral equivalente
  `sqrt(radio_epicentral² + profundidad²)`, de modo que su intersección con la
  superficie cae en `evento.along_km ± radio_epicentral`.
- Si hay estaciones a más de **20 km** de la línea del perfil, aparece un aviso
  con cuántas son y la máxima distancia. Su posición es una proyección: el
  frente puede no pasar por ellas aunque su tiempo de llegada sea correcto.
- Al activar o desactivar la sismicidad histórica, la capa se vuelve a aplicar
  automáticamente sobre el perfil redibujado.

#### Tiempos de llegada

Abre una gráfica de distancia contra tiempo desde el origen del evento:

- **picks observados**: triángulos azul petróleo;
- relleno si el pick es manual y hueco si es automático;
- **estaciones sin arribos**: triángulos huecos grises con su tiempo P
  estimado;
- **curvas P y S**: P en azul discontinuo y S en naranja punteado, con
  etiquetas directas **P** y **S**;
- **línea vertical**: marca el tiempo actual de la propagación.

Funciona aunque el evento no tenga estaciones sin arribos. Los campos **Vp** y
**Vs** permiten ajustar las curvas de referencia; **Actualizar** redibuja. Las
curvas son una **estimación** con velocidad constante, no un modelo de tierra
real.

#### Wadati

El botón **Wadati** abre un análisis de los tiempos P y S del evento. Requiere
al menos **3 estaciones con P y S**; si no hay suficientes, muestra
**Insuficiente**.

La gráfica usa:

```text
x = Tp
y = Ts − Tp
```

y ajusta una recta. De ahí obtiene:

- **Vp/Vs**: relación entre velocidades P y S.
- **T0**: corrección de la hora de origen respecto de la hora del catálogo.
- **R²**: qué tan bien siguen los pares P/S una recta.
- **N**: cantidad de pares P/S usados.
- **Dispersión**: error típico del ajuste, en segundos.

Calidad:

| Condición | Calidad |
|---|---|
| Menos de 3 pares | Insuficiente |
| Exactamente 3 pares | Preliminar |
| 4 o más, R² ≥ 0,90, Vp/Vs 1,5–2,0 y dispersión ≤ 0,5 s | Consistente |
| 4 o más y falla algún criterio | Dudoso |

Un `T0` fuera de ±2 s se muestra como advertencia para revisar la hora de
origen. Si el ajuste da **Vp/Vs ≤ 1**, se marca **Dudoso**, no se muestra `T0`
y se pide revisar los picks P/S. El Wadati es complementario: **no cambia la
prioridad** ni se imprime en el informe.

El gráfico parte con la vista simple y cada usuario decide qué detalle agregar
con los botones de la barra superior:

| Opción | Qué muestra |
|---|---|
| **Residuos** | Segmentos naranjos desde cada estación hasta la recta, marca del punto ajustado y un panel inferior con el residuo de cada estación |
| **Tabla** | Tabla por estación con `Tp`, `Ts − Tp`, residuo, peso y si se usó |
| **Banda Vp/Vs** | Rectas guía para los valores aceptados 1,5 y 2,0 |
| **Etiquetas** | Nombres de estación sobre los puntos; viene activado |

Todas las opciones parten apagadas, salvo **Etiquetas**. La elección se guarda
en el navegador, así que se mantiene entre sesiones; **Restablecer** vuelve al
estado inicial. Ninguna opción altera el ajuste ni la calidad: son ayudas de
lectura.

El panel de **Residuos** escala su eje a la magnitud de los residuos, así que
sirve incluso cuando el ajuste es bueno y las desviaciones son de décimas de
segundo. En un evento sano los puntos quedan cerca de la línea cero; con fases
mal identificadas se dispersan.

Al hacer clic en un punto aparece una tarjeta con `Tp`, `Ts − Tp`, residuo,
peso y uso de esa estación. La tabla, si está abierta, resalta la misma fila. En
el Wadati del evento local la tarjeta ofrece **Ver en tiempos de llegada**, que
abre el gráfico de tiempos y destaca los picks P y S de esa estación. En el
respaldo de Eventquery esa acción no está disponible.

El desplegable **¿Qué mide y cómo leerlo?** resume la interpretación:
Vp/Vs ≤ 1 es imposible y apunta a S mal identificada; R² bajo o una recta
fuera de la banda indican fases inconsistentes; un residuo positivo significa
S tardía o P temprana, y uno negativo lo contrario. La tabla se ordena por
`|residuo|`, así que su primera fila es la estación más desviada.

En el detalle de un evento del catálogo **Eventquery**, que no tiene fases, el
panel **Wadati del respaldo local** busca las soluciones locales que cruzaron
con ese publicado y calcula Wadati sobre ellas. No se calcula sobre Eventquery.
Si hay varias soluciones, se elige en un selector y se marca la **fuente
probable** según el analista probable del publicado. Si no hay contraparte
local, muestra **Sin contraparte local con fases**. El botón **Ver solución
local** abre el evento de la fuente que aportó las fases.

### Colores de “Sin arribos”

| Condición | Significado |
|---|---|
| **Cerca y verificado con ondas** | Fondo verde y negrita: estaba grabando y no se usó. |
| **Cerca y con indicio por actividad** | Fondo ámbar y negrita: probablemente operaba, pero es una deducción. |
| **Cerca y sin evidencia** | Solo negrita: se consultaron las ondas y no hay, ni actividad. Posible caída. |
| **Lejos y verificado** | Texto verde, sin fondo. |
| **Lejos y con indicio** | Texto ámbar, sin fondo. |
| Lejos sin evidencia, o sin consultar | Sin resaltado. |

### Colores de “Con arribos”

| Condición | Estilo |
|---|---|
| Pick **manual usado** en la solución | Rojo y negrita. |
| Pick **manual no usado** | Ámbar. |
| Pick automático | Sin resaltado. |

El color indica la procedencia del pick, no su calidad.

Si la fuente declara la revisión pero el trabajo no trae los archivos
necesarios, la sección muestra **No evaluable** con un motivo genérico. Los
trabajos generados antes de esta versión también quedan como **No evaluable**,
porque no se reprocesan.

Si el servicio de formas de onda no está disponible en el entorno, el botón no
aparece y la revisión de estaciones sigue funcionando con el estado
**No consultado**.

## Revisión de eventos

Después del procesamiento, la app reúne dos señales:

- **Solución sospechosa:** la localización no calza con el contexto
  sismotectónico.
- **Fases inconsistentes:** las lecturas de fase no respetan el orden
  distancia-tiempo.

La revisión es posterior a la publicación. La tarjeta **Revisión de eventos** de
la página del trabajo abre el listado. Hay cuatro alcances:

- **Revisión prioritaria:** eventos publicados con solución sospechosa
  (prioridad Alta) o con solución normal y fase fuerte (prioridad Media). La
  duda de localización manda; la fase distingue la calidad de catálogo. No
  incluye los eventos que solo tienen cobertura de picks; esos quedan en
  **Todos los indicios** y en **Sin aportar**.
- **Con cruce con la referencia:** soluciones locales que cruzan con la fuente
  de referencia, con solución sospechosa o con fases inconsistentes.
- **Todos:** agrega las soluciones sin cruce con la referencia que tienen fases
  inconsistentes, para revisar la calidad del catálogo. Las soluciones
  sospechosas sin cruce y sin fase quedan en los paneles.
- **Sin aportar:** eventos con estaciones cercanas que no aportaron a la
  solución, aunque no tengan una anomalía de fase. Una estación que usó al menos
  una fase no entra en este grupo; sus fases sobrantes se muestran como
  **fases no usadas**.

Cada pestaña es un filtro. La página muestra un aviso **Filtro activo** con el
nombre del alcance, el número de eventos y, cuando corresponde, el botón
**Quitar filtro**.

El campo **Buscar** filtra por identificador de evento, fecha y hora, región o
analista. La lista y la **Cola de señal** se recalculan con ese filtro, así se
puede encontrar un evento que no esté entre los próximos 50.

La publicación no viene como un campo de la fuente local: se **estima** cruzando
cada fuente local con **Eventquery**, que es la referencia publicada. Central no
se usa como referencia porque es una base derivada y puede estar desactualizada.

El resumen distingue estos conteos:

- **Eventos de referencia:** eventos únicos de Eventquery.
- **Soluciones con cruce Eventquery:** soluciones de SeisComp, Seisán u otras
  fuentes locales que cruzaron con Eventquery. Puede ser mayor que el conteo de
  referencia si dos soluciones locales representan el mismo evento de referencia.
- **Coincidencias extra:** soluciones adicionales para una misma referencia.
  Un botón **Ver extras** despliega esas referencias con sus soluciones
  locales, la fuente, el analista, el `Δt` y la distancia. Cada solución local
  enlaza a su evento cuando se puede resolver.
- **Eventos sin cruce:** eventos de Eventquery sin ninguna solución local
  atribuida. Un botón **Ver sin cruce** muestra sus datos y enlaza al evento en
  el catálogo Eventquery. Para explicar la ausencia, se muestra el candidato
  local más cercano si está dentro de **120 s y 50 km**; se marca
  **Compatible** solo si además la diferencia es de hasta **6 s**, la
  profundidad difiere en **≤ 20 km** y la magnitud en **≤ 0.5**. Si algún valor
  falta o no cumple, se marca **Cercano** con el motivo. Si no hay candidato
  estricto, se muestra una **Posible relación** con el evento local más cercano
  dentro de **600 s y 300 km**, indicando que está fuera de los criterios
  automáticos y si ya está atribuido a otra referencia. La columna **Fuente**
  indica la fuente local del candidato (SeisComp, SeisAn u otra), o `—` si no
  hay candidato. El botón **Comparar** despliega bajo la misma fila una tabla
  con ambos eventos lado a lado: fecha, coordenadas, fuente, profundidad,
  magnitud, región y analista, con sus diferencias. Los enlaces **Abrir en
  Eventquery** y **Abrir evento local**
  abren el detalle del evento en la misma pestaña; el botón de retorno vuelve a
  **Sin cruce** si se abrió desde la tabla, o al trabajo si se abrió desde la
  comparación. **Ver mapa comparativo** dibuja
  planta y perfil con los dos eventos en la misma imagen, para ver la cercanía
  epicentral y la diferencia de profundidad. La planta usa una vista regional
  de unos 200 × 150 km —con costa y localidades— para ubicar los eventos, no un
  zoom de pocos kilómetros. Si el par quedó fuera del cruce estricto pero dentro
  del amplio, la comparación lo explica y recuerda que ese cruce aparece en el
  informe de cobertura. Si no hay candidato en la ventana, se indica que no
  existen contraparte local comparable. Si la imagen no se puede cargar por un
  corte de conexión, el bloque muestra **Reintentar** para volver a pedirla.
- **Cobertura del cruce:** cuántas referencias tienen al menos un cruce local y
  cuántas no lo tienen.

Cada evento muestra una columna **Cruce / pub.** (título completo
**Cruce / publicación**) con estos valores:

- **Con cruce**
- **Sin cruce**
- **Sin evaluar**

No es una afirmación de que la fuente local haya publicado el evento: es una
estimación basada en la referencia.

Cada evento combina dos lecturas:

- **Solución:** indica si la localización es sospechosa, normal o no evaluable.
- **Inconsist. fase** (título completo **Inconsistencias de fase**): detalla
  los indicios de fases. Si el evento solo tiene solución sospechosa, muestra
  **Sin inconsistencia de fases**.

La columna **Mina** (título completo **Mina cercana**) agrega una referencia
geográfica para eventos someros: si el evento tiene hasta 40 km de profundidad
y hay una mina o faena a 30 km o menos del epicentro, muestra su nombre, la
distancia y la dirección cardinal. El tooltip incluye país, región, comuna,
tipo, estado, recurso, empresa y fuente. Si no hay mina en el radio o el evento
es más profundo, muestra `—`.

La mina es una referencia, no una conclusión: no cambia la prioridad, la
solución ni el cruce. Sirve para que el revisor evalúe si la localización
somera calza con el contexto minero de la zona y, si no calza, solicite una
revisión.

La vista ya no tiene una columna **Motivo** separada: esa información se deduce
de **Solución** y **Inconsist. fase**.

La opción **Vista compacta** oculta columnas secundarias para reducir el
desplazamiento horizontal; la preferencia se conserva en el navegador. La
columna **Evento** queda fija al desplazarse en horizontal para no perder el
contexto de la fila.

La columna **Sin aportar** muestra las estaciones cercanas con registro
disponible que no contribuyeron a la solución:

```text
4 + 1
```

significa **4 sin picar** y **1 picada no usada**. El tooltip lista las
estaciones y sus distancias. La pestaña **Sin aportar** filtra estos
eventos. El aviso se genera automáticamente al terminar el trabajo, sin leer
formas de onda.

En la pestaña **Sin aportar** aparece la tarjeta **Cola de señal**. Muestra
cuántos eventos quedan pendientes, el orden de análisis y los próximos 50.

- **Analizar estos N:** procesa exactamente los eventos de la vista previa.
- **Analizar seleccionados:** procesa solo los marcados en la vista previa.
- **Actualizar lista:** recarga la revisión después del análisis.
- Cada fila pendiente tiene un enlace **Analizar** para ejecutar un solo evento.

En la tabla **Revisión de eventos**, las mismas casillas de selección de la
bandeja permiten analizar en grupo la señal de los eventos pendientes. Con el
alcance **Sin aportar** aparece el botón **Analizar señal (N)**, que envía solo
los seleccionados con señal pendiente. No cambia la selección ni el flujo de
**Agregar a la bandeja**. Como se reutilizan esas casillas, se mantienen las
reglas actuales: filtrar por un analista, eventos del mismo analista y máximo
50 por lote.

Al terminar un análisis, la lista se recarga automáticamente para mostrar el
nuevo estado de las filas. Desde el primer momento aparece una tarjeta
flotante fija en la esquina inferior derecha, con spinner, barra, porcentaje,
tiempo transcurrido y el paso en curso; sigue visible aunque se desplace por
los grupos o el listado, y el botón cambia a **Analizando…**. El paso muestra
la referencia y la banda que se está consultando, por ejemplo
**Referencia 1/3: CX.PB20 · banda 2/6: 1-10 Hz**, y el tiempo se actualiza
cada segundo. Al completar, la tarjeta queda en verde con el resumen, la
cuenta atrás **Actualizando el listado en 3 s…** y el aviso de cuántos eventos
seleccionados se conservaron. Si falla, la tarjeta queda en rojo con el motivo
y un botón para cerrarla, sin recargar.

El análisis revisa **todas las estaciones dentro del radio de extracción del
trabajo** (400 km en la configuración habitual), sean **sin picar** o
**picadas no usadas**. Ambas categorías tienen el mismo peso y se ordenan por
distancia. La referencia se toma de una estación usada en la solución, para
que una estación cercana excluida por el analista no quede descartada por ser
la referencia. Las estaciones lejanas con señal atenuada se muestran como
**señal débil**, sin sumarse al conteo de señal clara.

La recarga conserva los filtros activos, el grupo o perfil seleccionado, la
posición de desplazamiento y los eventos marcados con casilla. Al volver a
cargar aparece un aviso temporal que confirma que el listado se actualizó.

Mientras el trabajo está en curso se muestra una barra con
`procesados de total` y el evento actual. Al terminar queda el resumen del
último análisis y el número de eventos que siguen pendientes.

El selector **Orden** permite cambiar el criterio de la lista y de la cola:
recomendado, fecha, estaciones sin aportar, distancia o cobertura. El selector
**Señal** filtra por pendientes, con señal, sin señal clara o sin datos.

**Reanalizar sin datos** vuelve a procesar solo los eventos que quedaron sin
formas de onda. **Reanalizar todo** fuerza el análisis de todos los eventos con
cobertura de picks, incluidos los ya analizados. Cada fila con resultado
terminado tiene además un enlace **Reanalizar** para repetir un evento puntual.

**Analizar todos los pendientes** crea una corrida en segundo plano para todos
los eventos que falten. La corrida se procesa por lotes y se puede:

- **Pausar:** termina el evento en curso y se detiene.
- **Reanudar:** continúa desde el siguiente evento pendiente.
- **Cancelar:** detiene la corrida; los resultados ya obtenidos se conservan.

El avance queda guardado. Puedes cerrar la página: el worker sigue procesando.
Al volver, la tarjeta muestra el estado de la corrida. Si el worker se reinicia,
usa **Pausar** y luego **Reanudar** para retomarla.

La celda **Sin aportar** cambia según el resultado:

- **señal pendiente:** todavía no se analizaron las formas de onda;
- **N P+S:** hay N estaciones con señal clara confirmada por P vertical y S
  horizontal coherentes en al menos dos bandas. Al hacer clic en **N P+S** se
  abre un globo con la tabla completa de estaciones ordenada por distancia:
  estación, origen, bandas, evidencia (`CC`, `STA/LTA`, `lag` y `S-P`) y estado.
  En el detalle del evento, el bloque **Ver detalle por estación** muestra la
  misma información. La
  distancia se completa desde las estaciones canónicas del evento, aunque el
  resultado sea antiguo y no tenga el detalle guardado;
- **N solo P:** se detectó P, pero no una S consistente con la distancia. No
  cuenta como señal clara; queda como indicio para revisión;
- **sin señal clara:** se analizó y ninguna estación superó la regla;
- **sin datos:** no se pudieron leer las formas de onda;
- **sin candidatas:** no quedaron estaciones para analizar.

La regla usa las bandas 0.5–5, 1–5, 1–10, 2–15, 3–10 y 2–25 Hz y evalúa cada
estación con dos ventanas para cubrir señales impulsivas y emergentes:

- **Impulsiva:** `STA 0.5 s`, `LTA 10 s`, `STA/LTA ≥3` y racha `≥0.7 s`.
- **Emergente:** `STA 1.0 s`, `LTA 20 s`, `STA/LTA ≥2` y racha `≥0.2 s`.

Se conserva la mejor evidencia de las dos ventanas. La P se confirma en al menos
dos bandas y con su pico dentro de la tolerancia del tiempo esperado. La
búsqueda de P se extiende hasta 1 s antes del S esperado, para cubrir eventos
donde el modelo 1D predice la P varios segundos antes de la llegada real. Para
estaciones picadas pero no usadas, la ventana se centra en sus propios picks P y
S, se acepta un onset impulsivo con racha `≥0.2 s` y la P puede venir de una
horizontal como respaldo. Para contar como **señal clara** se exige una S
coherente en al menos dos bandas: la S se busca en canales horizontales
(`HHE`/`HHN`, `HNE`/`HNN`) y, como respaldo, en el vertical. En picks propios
basta con `S STA/LTA ≥2`; en estaciones sin pick se usa el umbral de la ventana
que la detectó. El S-P observado debe estar dentro de la tolerancia configurada
(6 s por defecto) del S-P esperado para la distancia, usando Vp/Vs 1.73 si el
evento no tiene un Wadati válido. Si la S es clara en dos bandas pero no hay P,
la estación queda como **Solo S**; si hay P pero la S no alcanza dos bandas,
queda como **Solo P**. No se fuerza un P+S. Si la verificación S-P está
desactivada o el servicio no devuelve datos de S, se mantiene el criterio P
anterior. Para estaciones sin picar se usa el ajuste de picks usados. El lote
revisa las estaciones dentro del radio de extracción del trabajo (400 km en la
configuración habitual) y usa un máximo configurable de candidatas (120 por
defecto). Cada estación aporta hasta tres streams: verticales para P,
horizontales para S y, en picks propios, una horizontal adicional como respaldo
de P. La tabla **Ver detalle por estación** indica si la evidencia vino de la
ventana **impuls.** o **emerg.**. La correlación se muestra como evidencia. Una
estación muy cercana o varias estaciones candidatas suben la prioridad.

### Señal en los indicios

El análisis de señal **no se ejecuta al generar los indicios**. Es una etapa
bajo demanda. Si el evento ya tiene señal analizada, la revisión y el CSV de
indicios muestran:

- `senal_estado`, `senal_n`, `senal_solo_p_n`, `senal_solo_s_n`;
- `senal_pendiente` si todavía no se analizó;
- `senal_fuerza` y los tipos `senal_sin_pick`, `pick_no_usado_con_senal`,
  `solo_s`, `p_desfasada` y `cobertura_senal`.

`senal_sin_pick` y `pick_no_usado_con_senal` pueden subir la prioridad.
`solo_s` y `p_desfasada` quedan como indicios de calidad salvo que coincidan
con una solución sospechosa. Si la señal está pendiente, no se penaliza el
evento ni se bloquea la generación de indicios.

Los eventos que solo tienen cobertura de picks no se evaluaron contra la fuente
de referencia ni con la clasificación de solución. Por eso, en **Cruce /
publicación** y **Solución** muestran **No evaluado (solo picks)** y
**No evaluada**, y bajo la prioridad aparece **Solo cobertura de picks**. Esas
filas no entran en **Revisión prioritaria**; se revisan desde **Todos los
indicios** o desde **Sin aportar**.

Si el mismo evento además tiene una solución alternativa, la fila deja de ser
solo de picks: en **Soluciones alternativas** muestra el cruce y la solución
reales del evento preferido, no las etiquetas de solo picks.

El resultado del análisis de señal se conserva aunque se vuelva a generar el
reporte de cobertura. Solo se repite si cambian el evento, sus estaciones
candidatas o la regla de análisis, o si se solicita manualmente.

Al eliminar un trabajo, los resultados de señal que solo estaban en el CSV se
guardan en la base antes de borrar los archivos. Si no se pueden guardar, la
eliminación no se completa y el trabajo se conserva.

La columna **Wadati** muestra el resultado por evento con un badge de color:

- **Consistente:** verde.
- **Preliminar:** azul.
- **Dudoso:** amarillo.
- **Vp/Vs inválido:** rojo, cuando el ajuste es dudoso y `Vp/Vs ≤ 1`.
- **Insuficiente:** gris, cuando hay menos de 3 pares P/S.

Debajo del badge se muestra la línea compacta:

```text
N 5 · Vp/Vs 0.95
```

El detalle completo, con `R²`, dispersión y estación más desviada, aparece en
el tooltip y en el modal **Wadati** del detalle del evento. Es un dato
**informativo**: describe la coherencia interna de los tiempos P y S y no
cambia la prioridad, la revisión prioritaria ni los informes. La columna
permanece visible en **Vista compacta**.

Cada evento muestra también el **patrón** de las fases y la **cobertura**:

| Patrón | Lectura posible |
|---|---|
| `puntual` | Una o pocas estaciones con residual extremo; asociación o pick erróneo |
| `sistemático` | Muchas estaciones con residuales del mismo signo; modelo, profundidad u origen |
| `fuera_de_orden` | Una fase no respeta el orden esperado por distancia: la estación más cercana tiene mayor residual que una más lejana |
| `fuera_de_orden_debil` | La estación más cercana llega después, pero su fase influyó poco en la solución (peso 3) |
| `Varias señales` | Se combinan residuales altos, fases fuera de orden o picks antes del origen |
| `pick_antes_origen` | El pick es anterior al origen |

Una **fase inconsistente con la distancia** solo indica que su tiempo o
residual no corresponde al orden esperado por distancia. Se evalúa por separado
para P y para S.

La **fuerza** de las fases es `fuerte` o `débil`. Un residual alto en una fase
con peso 0–2 genera una anomalía fuerte; en una fase con peso 3 genera una
anomalía débil. Una anomalía débil se muestra igual, con la etiqueta **indicio
débil**, para que el usuario decida si solicita la revisión.

Si al menos 5 estaciones influyentes tienen residuales del mismo signo (70 % o
más) y la mediana absoluta es de 2 s o más, pero ningún residual individual
supera 5 s, el patrón se marca **sistemático (no concluyente)**. Se muestra,
pero no sube la prioridad: puede deberse al modelo, la profundidad o el origen.

Un residual es **extremo** si su valor absoluto supera **60 s** o **10 veces la
mediana** del evento. En el listado se marca con el badge **extremo** y, al
pasar el mouse, se explica el umbral; la definición completa está en el
glosario.

El **peso** se muestra en la escala 0–4 que usan los analistas: 0 = mayor
influencia, 4 = sin influencia. Solo las fases con peso 0–3 entran al análisis;
las de peso 4 no aportaron a la solución y no generan indicios. El valor
original de la fuente aparece al pasar el cursor sobre el peso. El listado de
indicios no muestra peso; solo el detalle.

Los números se muestran con pocos decimales: residual 2, distancia y tiempo 1,
azimut 1, magnitud y profundidad 1, conteos enteros. Un valor distinto de cero
que redondea a cero se muestra como `<0,01` o `<0,1`.

La columna **Prioridad** combina cruce Eventquery, solución y fuerza de las
fases:

| Prioridad | Combinación |
|---|---|
| Alta | publicado (con cruce) + solución sospechosa, con cualquier fase |
| Media | publicado + solución normal + fase fuerte |
| Baja | sin cruce + solución sospechosa + fase fuerte |
| Informativa | resto de las combinaciones |
| Sin evaluar | no se pudo determinar el cruce con Eventquery |

La **Revisión prioritaria** incluye Alta y Media. **Alta** es duda de
localización: un evento publicado y sospechoso es Alta aunque sus fases sean
consistentes. **Media** es calidad de catálogo: evento publicado, solución
normal y fase fuerte. Un evento publicado con solución normal y fase débil o sin
fase queda en **Informativa**. La columna **Solución** decide la prioridad de
localización; la fase distingue la calidad de catálogo.

Cuando varias soluciones locales cruzan con el mismo evento publicado, solo la
**solución preferente** —menor distancia y, en empate, menor diferencia de
tiempo— cuenta como publicada para calcular la prioridad. Las demás mantienen
el estado **Con cruce** y una marca compacta en la misma celda: icono ✓ para la
solución preferente o ⚠ para la no preferente, con una segunda línea que indica
la solución preferente y la fecha/hora publicada cuando corresponde. El
tooltip y el detalle del evento muestran las métricas completas de ambas
soluciones (Δt, distancia y fechas), pero no habilitan las reglas de prioridad
de un evento publicado. Esta excepción de atribución no entrega acceso al
detalle de eventos de otros analistas.
Esta jerarquía se repite en Paneles, Resultados → Catálogos, Revisión de
eventos y las fichas de evento: la solución preferente aparece destacada y las
demás se muestran como **También cruza**, sin reemplazar la columna combinada
de analistas usada por filtros y exportaciones.

#### Aviso por cambio de solución preferente entre trabajos

Al abrir un trabajo nuevo, la aplicación lo compara con el trabajo finalizado
anterior que contiene el mismo evento de Eventquery y muestra el aviso
**Cambió la solución preferente** cuando la atribución preferente cambió. El
aviso aparece en el detalle del trabajo, en la ficha del evento publicado y en
Paneles, y se incluye en la nota sugerida de **Revisión de publicación**.

El aviso muestra la solución anterior y la actual con analista, evento local,
fases usadas, estaciones, Δt y distancia. Para las fases usadas se muestra el
desglose **manuales / automáticas** y, en el tooltip o detalle, el desglose P/S.
La regla de atribución preferente no se modifica: las fases son evidencia para
que el revisor decida.

- Si la nueva solución tiene más fases, se destaca cuántas y si son manuales,
  automáticas o mixtas.
- Si las fases adicionales son automáticas, el revisor puede descartar la
  revisión si no hay otros antecedentes.
- Es solo un aviso: no crea ni envía solicitudes automáticamente, no cambia la
  publicación y no modifica el trabajo anterior.
- El aviso también aparece cuando la misma solución local fue reprocesada por el
  mismo analista y cambió la versión del origen, aunque el nombre del analista
  no cambie.
- El revisor debe verificar las fuentes locales antes de pedir una revisión o
  evaluar el reemplazo de la publicación actual.

Junto a la prioridad se muestra el **motivo**:

- **Localización:** Alta por solución sospechosa.
- **Localización + fases:** Alta por solución sospechosa y fase fuerte.
- **Fases:** Media por fase fuerte con solución normal.
- **No publicado:** Baja por no cruzar con Eventquery.

El listado principal se ordena haciendo clic en cualquier encabezado: el orden
se aplica en el servidor sobre todos los eventos filtrados y el segundo clic
invierte la dirección. Por defecto se usa **Recomendado**, que combina
urgencia, cobertura fuerte, estaciones sin aportar, proporción sin aportar,
distancia mínima y fecha. Las soluciones locales que cruzan con el mismo evento
publicado se muestran juntas y con la solución preferente primero. La página
muestra una ayuda breve bajo el selector **Orden** con el criterio activo.
El listado se muestra paginado en bloques de 100 eventos; los grupos de
soluciones relacionadas no se parten entre páginas. Use **Primera**,
**Anterior**, **Siguiente** y **Última** para recorrerlo. La selección para
revisión se conserva entre páginas y la solicitud incluye todos los eventos
marcados aunque estén en otra página. La barra horizontal superior y la
cabecera quedan fijas al recorrer la página.

El filtro **Cruce / pub.** permite elegir **Todas**, **Con cruce (todos)**,
**Con cruce preferente**, **Con cruce no preferente**, **Sin cruce** o
**Sin evaluar** y se combina con el alcance, la búsqueda, el analista y la
paginación. El resumen separa las soluciones preferentes de las no preferentes.
La celda **Cruce / pub.** se mantiene compacta en dos líneas: icono de estado
(✓ o ⚠) y, si hay varias soluciones, la indicación **Preferente** o
**Preferente: analista · fecha/hora** abreviada. El tooltip muestra la fecha y
hora completas, la fecha local de la solución preferente, Δt y distancia. En
**Soluciones alternativas** se muestra además el conteo por estado de cruce con
enlaces directos; así se identifican los eventos que tienen alternativa pero no
aparecen en un cruce preferente.

La preferencia se calcula entre todas las fuentes locales. Si la única
alternativa del evento publicado está en otra fuente, el listado por fuente no
puede mostrar ambas filas juntas; en ese caso la celda indica **Preferente
sobre Seisán** (o la fuente correspondiente) y el tooltip muestra la solución
alternativa con su evento local, analista, Δt y distancia. En la fila no
preferente se indica **Preferente: analista · fuente · fecha/hora** cuando la
solución preferente proviene de otra fuente.

Un evento **Sin cruce** sin una solución local similar en tiempo y espacio no
muestra advertencia de publicación desactualizada. Si existe una posible
relación con un evento publicado dentro de las ventanas de **Posible relación**,
la celda agrega un símbolo de alerta `⚠` y el tooltip explica la posible
relación: fecha del evento publicado, Δt, distancia, si es un candidato cercano
o una relación ampliada y, cuando corresponde, si el candidato local ya está
atribuido a otra referencia. El mismo aviso se usa en Paneles.

Sobre la tabla hay un interruptor **Mostrar miniaturas de perfil y planta**.
Cada fila también permite abrir solo sus miniaturas con **Ver miniaturas**.
Se cargan al activarlas, no al abrir la página. Es el mismo componente que usan
las tablas de Resultados.

La **cobertura** es `fuerte` o `débil` y describe la geometría de las
estaciones, no el contexto sismotectónico:

- **Fuerte:** al menos 5 estaciones disponibles y usadas (8 usadas si no hay
  inventario), azimutal gap ≤ 180° y perfil asignado.
- **Débil:** falla alguna de esas condiciones.

El listado muestra dos conteos distintos:

- **Estaciones:** estaciones disponibles, sumando las usadas en la solución y
  las del inventario que no tienen arribos.
- **Usadas:** estaciones que influyeron en la solución.

La columna **Analista** muestra siempre el nombre de la fuente. Si ese nombre no
coincide con un usuario activo de la aplicación, agrega ` · sin usuario` en texto
pequeño; el evento se sigue viendo con normalidad, pero no se puede asignar a una
solicitud. El filtro **Analista** incluye tanto los usuarios asignables como los
nombres de la fuente que no tienen usuario.

Cuando la solución es sospechosa y el evento tiene perfil asignado, la celda
**Solución** agrega `slab X km` en la misma línea. Es la diferencia vertical
entre la profundidad del evento y el slab de subducción; no es un residual de
tiempos de fase.

Un residual alto en una zona con pocas estaciones o con un azimutal gap grande
puede deberse al modelo o a la cobertura, no solo a la asociación. La app
entrega la evidencia y el patrón; no sentencia la causa. La cobertura no cambia
la prioridad: es una advertencia sobre cuán concluyente es la evidencia.

El nombre del evento en el listado abre el detalle del catálogo en la sección
de revisión. No hay un botón **Mapa** separado: el detalle del catálogo es el
único destino y ahí están la evidencia, las estaciones, el mapa y los tiempos.

La sección **Revisión del evento** del detalle muestra patrón, cobertura,
cruce Eventquery y solución, sin badges de estado. Debajo aparece la **evidencia
principal**, es decir, el arribo con mayor residual:

```text
Evidencia principal: C1 AP01 P — residual +7.27 s · peso 1
```

La tabla completa queda plegada en **Ver evidencia del indicio**: estación,
fase, pick, `t (s)`, residual, peso, distancia y tipo de indicio. Si el evento
no tiene anomalía de fases, la sección muestra **Sin inconsistencia de fases** y
la explicación de la solución, por ejemplo el residuo al slab.

En el listado, una solución con cruce Eventquery y solución sospechosa se marca
como **Revisión prioritaria**. Una solución sin cruce se muestra igual, como
calidad de catálogo.

El listado incluye una columna **Solución** con la clasificación de localización
que ya calculan los paneles y el detalle del catálogo. Es una dimensión distinta
de las fases: `Sospechosa`, `Normal` o `No evaluable`. El listado reutiliza esa
clasificación en lugar de recalcularla.

El mapa, el perfil y los controles de **Tiempos de llegada** están en la sección
siguiente del mismo detalle. La sección de indicios ya no tiene botones propios:
la navegación queda en el mapa. El **Listado comparativo de llegadas** aparece
debajo del mapa y solo cuando **Propagación** está activa. Los analistas pueden
abrir el detalle del catálogo de sus propios eventos para usar estas vistas.

Los analistas ven los eventos de revisión de sus propios trabajos.
Administradores y supervisores ven todos. La revisión se solicita desde
**Ver revisión**, no desde el detalle de un evento suelto:

1. Filtre por **Analista**. La selección solo admite eventos de un mismo
   analista con usuario activo; **Todos**, **Sin usuario asignable** y los
   analistas de la fuente sin usuario deshabilitan las casillas.
2. Marque los eventos con las casillas y pulse **Agregar a la bandeja**. Los
   eventos se acumulan; se pueden sumar más desde Paneles. El máximo por
   solicitud se configura con `RCS_INFORME_MAX_EVENTOS` (50 por defecto). Al
   cerrar la ventana de la bandeja, el listado se actualiza y muestra el evento
   como **En bandeja**; su casilla queda deshabilitada para no volver a
   solicitarlo.
3. Abra **Ver bandeja**, revise los eventos y escriba una nota por evento.
   Al pulsar **Generar borradores** se crea **un borrador con PDF por
   responsable**, con todos sus eventos. La nota de cada evento se incluye
   solo en la solicitud que contiene ese evento, identificada con su ID. El
   correo, las copias y el adjunto se eligen después, al enviar cada borrador.
4. Abra cada borrador en **Revisiones**, revise el PDF y marque
   **He revisado el PDF**. Elija si desea notificar por correo, las copias y
   el adjunto, y pulse **Enviar solicitud**. La app pide confirmación y avisa
   cuando el envío terminó. Quien envía recibe automáticamente una copia oculta
   del correo como respaldo del envío. El analista asignado no ve el borrador
   hasta que se envía. En producción la notificación es obligatoria y la opción **No**
   no aparece; se controla con `RCS_NOTIFICACION_OBLIGATORIA=1`. Si necesita
   corregir la nota, el formato o el responsable, use **Editar borrador** antes
   de enviar.
5. La app genera un informe A4 horizontal con un bloque por evento:
   identificadores, fecha y hora, coordenadas, profundidad, magnitud y tipo,
   analista, cruce Eventquery, solución (sospechosa o normal), una línea
   **Wadati** cuando hay al menos 3 pares P/S, una línea **Formas de onda**
   cuando el evento tiene consulta de disponibilidad y el mapa de planta y
   perfil. El informe **no incluye la prioridad ni su motivo**; esos datos
   siguen visibles en la app para el análisis interno. La línea Wadati es descriptiva
   (`N`, `Vp/Vs`, `R²`, dispersión y calidad) y no cambia la prioridad. La línea
   de formas de onda resume las estaciones consultadas que estaban grabando y
   no se usaron, y queda fijada en la solicitud aunque después se vuelva a
   consultar. La evidencia de fases y el enlace al detalle quedan disponibles
   solo en la app.
6. Mientras se construye, el evento queda como **En proceso** en la bandeja.
   El PDF es el formato principal; si falla, se genera un DOCX de respaldo.

El borrador se crea cuando el informe está listo y usa la hora de elaboración
en el PDF. La columna **Solicitud** (título completo **Estado revisión**) aparece
en Revisión, Paneles, No publicados, No actualizados, Repetidos y Catálogos.
Muestra **En bandeja**, **Enviando**, **Borrador**, **Notificada**, **En
proceso** o **Cerrada**, con una segunda línea que indica quién la creó, a quién
está asignada o en qué bandeja está. Cuando el evento está en una bandeja ajena se muestra
**Bandeja de &lt;usuario&gt;**. Si un evento publicado de la fuente de
referencia y su solución local están relacionados por atribución o cruce,
ambos comparten el mismo estado: si uno ya está en bandeja o en una solicitud,
el otro también lo muestra y no se puede volver a agregar por separado.
Mientras la revisión está activa, el evento no se puede volver a seleccionar ni
solicitar. Si está cerrada, se puede volver a incluir en una solicitud nueva.

La búsqueda de la columna **Solicitud** incluye también solicitudes de otros
trabajos cuando contienen el mismo evento sísmico: por `source_event_id` en
fuentes locales o por hora y coordenadas cuando el identificador secuencial
puede cambiar entre extracciones. Si la solicitud pertenece a otro trabajo, la
segunda línea indica `Trabajo <id>` y se conservan tanto las notificadas como
las cerradas; cuando hay más de una solicitud relacionada se muestra
`+N solicitud(es) relacionada(s)` con el detalle en el tooltip. Si los datos
actuales del evento (hora, ubicación, profundidad, magnitud o tipo) difieren
del snapshot usado al crear la solicitud, aparece la marca **Datos
actualizados** y, aunque la solicitud siga activa, se permite solicitar una
nueva revisión con los antecedentes actualizados. Si los datos no cambiaron y
la solicitud activa es de otro trabajo, el evento se sigue considerando ya en
revisión y no se duplica.

La columna **Prioridad** es distinta de **Solicitud**: en Paneles muestra la
prioridad local del evento y, en **No actualizados**, la prioridad de la
comparación (`Alta`/`Baja`). En Resultados, la columna `revision` de **No
actualizados** también se muestra como **Prioridad**. **Solicitud** es siempre
el estado del flujo de revisión.

Si eligió **No** notificar, la solicitud se envía igual y el detalle muestra
**No enviada: se creó la solicitud sin notificar por correo**. En el listado de
**Revisiones** aparece un distintivo **Pendiente** y, si tiene permiso, un
enlace **Notificar**. También puede abrir el detalle y usar **Enviar
notificación** mientras la solicitud no esté cerrada. Si la solicitud ya está
**En proceso**, el correo llegará como aviso tardío.

### Editar un borrador y regenerar el PDF

Mientras la solicitud está en estado **Borrador**, el detalle ofrece **Editar
borrador** con:

- **Nota**: se incluye en el informe y en el correo.
- **Formato**: PDF o DOCX.
- **Responsable**: analista o supervisor que pueda responder revisiones.

Al pulsar **Guardar y regenerar**:

1. Se actualiza el borrador.
2. Se regenera el informe con la nota y el responsable nuevos.
3. Se reemplaza el archivo anterior.
4. La solicitud sigue en **Borrador**.
5. Debe marcar nuevamente **He revisado el PDF** antes de enviarla.

La regeneración es síncrona: la pantalla espera unos segundos y muestra el
informe actualizado. Si falla, se conserva el informe anterior.

No se pueden editar los datos sísmicos del evento, el cruce ni los antecedentes.
Si el evento o sus antecedentes están mal, descarte el borrador y vuelva a
generarlo desde el origen.

La edición no está disponible para solicitudes ya enviadas, en proceso o
cerradas.

Esto es útil en desarrollo y pruebas. En producción configure
`RCS_NOTIFICACION_OBLIGATORIA=1` para que toda solicitud se notifique al
enviarse.

El menú **Revisiones** agrupa las solicitudes por trabajo en tarjetas
colapsables, todas cerradas al entrar para que el usuario elija cuál abrir.
Cada tarjeta muestra el total de solicitudes y sus conteos por estado, y se
marca como **Activas: N** (borde y fondo ámbar) si conserva borradores,
notificadas o solicitudes en proceso, o como **Solo cerradas** (borde y fondo
gris) si todas están cerradas. Los trabajos se ordenan por su solicitud más
reciente. Administradores y supervisores ven todas las solicitudes; los
analistas ven solo las asignadas. Al abrir una tarjeta se ve una tabla compacta
de sus solicitudes: fecha creada, eventos, responsables (`creador → asignado`),
estado con etiquetas de tipo, correo, aceptación, cierre y **Ver**. El analista
asignado pulsa **Aceptar solicitud** y el estado pasa a **En proceso**. Al
terminar, escribe los antecedentes de lo realizado y pulsa
**Cerrar solicitud**; el texto es obligatorio.

![Revisiones agrupadas por trabajo](img/revisiones_listado.png "Revisiones agrupadas por trabajo con marcas Activas y Solo cerradas")

![Detalle de una solicitud de revisión](img/revisiones_detalle.png "Detalle de una solicitud: datos, PDF, eventos y acciones")

Si una solicitud se cerró por error, un administrador o supervisor puede pulsar
**Reabrir solicitud**, indicar el motivo y devolverla a **En proceso**. Se
limpian los antecedentes, cambios por evento, URLs, observaciones y evidencia
del cierre; el cierre anterior permanece en el historial junto con la
reapertura. Esta función solo se muestra y está operativa cuando
`RCS_REABRIR_REVISIONES_ACTIVO=1`; con `0` (valor por defecto) queda oculta y
deshabilitada.

En cada solicitud pueden aparecer etiquetas de tipo junto al estado:

- **Publicación**: revisa un evento publicado en Eventquery, con la solución
  local más cercana como antecedente.
- **Mixta**: reúne eventos de solución local y de publicación para el mismo
  responsable.
- **Solución local**: revisa un evento de una fuente local, sin publicación
  como objeto principal.

El panel **¿Qué significan los estados y las etiquetas?** explica la agrupación
por trabajo, las etiquetas de tipo junto con los estados **Borrador**,
**Notificada**, **En proceso** y **Cerrada**, las marcas **Activas: N**
(borrador, notificada o en proceso) y **Solo cerradas**, y el estado del correo
**Enviado** o **Pendiente**. Los conteos del encabezado consideran las
solicitudes visibles según los filtros aplicados.

### Estadísticas de revisión

Los usuarios con rol **Supervisor** ven el botón **Estadísticas** en el
encabezado de Revisiones. También accede quien tenga un rol compuesto que
incluya Supervisor, por ejemplo **Supervisor + Analista**. El rol Administrador
por sí solo no tiene acceso a esta sección; se mantiene enfocado en la gestión
de usuarios y la administración general.

El panel muestra:

- solicitudes y eventos por estado, tipo, fuente, trabajo, analista asignado y
  creador;
- tiempos de aceptación, resolución y ciclo total: promedio, mediana y P90,
  indicando la cantidad de muestras;
- motivos de los eventos y prioridades;
- eventos actualizados, despublicados, con URL o con observación;
- tendencia por mes o semana.

El panel usa un mismo estilo visual adaptado al volumen de datos:

- las distribuciones por estado y tipo, los motivos frecuentes y la carga por
  analista se muestran con barras horizontales compactas y valores visibles;
- la evolución temporal usa un gráfico de barras cuando hay al menos 3
  períodos; con menos, muestra un resumen compacto por período;
- los tiempos de aceptación y resolución muestran un histograma solo desde 6
  muestras; con menos, presentan `n`, mediana y P90 en una tarjeta compacta.

Se puede filtrar por rango de fechas, trabajo, analista, creador, fuente, tipo y
estado. Los borradores sin enviar no participan en los tiempos de respuesta.

Los supervisores también ven el botón **Historial** en Revisiones y en el
detalle de cada solicitud. Muestra la trazabilidad de las acciones del ciclo de
vida y conserva los registros aunque la solicitud haya sido eliminada. Este
historial es visible solo para usuarios con rol Supervisor, incluso en roles
compuestos como Supervisor + Analista; un administrador sin rol Supervisor no
accede a él. La auditoría técnica y el historial de usuarios, en cambio, quedan
reservados para administradores.

Junto a **Estadísticas** e **Historial**, el supervisor dispone del botón
**Seguimiento**. Ese panel resume el resultado posterior de las solicitudes:
casos y episodios, confirmados, discrepancias, pendientes, tasa de
confirmación, tiempo hasta la verificación y reincidencia por fuente, analista
original, revisor y motivo del evento. Las distribuciones de estado y
verificación se presentan con barras segmentadas compactas, y la evolución
temporal y el tiempo hasta verificación usan el mismo criterio adaptativo que
**Estadísticas**: resumen compacto con pocos datos y gráfico con datos
suficientes. También lista los casos reincidentes y la tendencia por mes o
semana, con filtros de fecha, fuente, analista, revisor, estado y agrupación.

En el detalle de un trabajo, los supervisores ven **Trazabilidad de revisiones
anteriores**: solicitudes cerradas cuyos eventos caen dentro del período del
trabajo y cuya fuente está disponible en él. El bloque muestra solo el
**resumen**: total de eventos, verificados por este trabajo, verificaciones
previas en otro trabajo y conteos por resultado. No despliega la lista de
eventos para que la ficha no crezca con nuevos trabajos. Incluye el botón
**Ver todos los eventos y filtros** hacia `/jobs/<job_id>/seguimiento` y
accesos directos a los eventos con discrepancia o pendientes.

La vista dedicada `/jobs/<job_id>/seguimiento` lista todos los eventos
paginados de a 20. Cada tarjeta muestra primero un **resumen del evento**:
resultado más reciente, cantidad de solicitudes y trabajos, y última
comprobación. La **historia completa entre trabajos** se abre con **Ver
historia entre trabajos** y ordena los pasos: solicitud creada y trabajo
origen, respuesta del analista, trabajo que comprobó el evento y cualquier
nueva solicitud o comprobación posterior sobre el mismo evento. El trabajo
actual se resalta dentro de la historia. Si la solicitud ya fue respondida y
cerrada, pero todavía no hay un trabajo posterior que compruebe el evento, la
tarjeta se muestra como **Pendiente de comprobación posterior**. Cada
comprobación tiene un detalle desplegable con evidencia y cambios detectados;
la tabla técnica se conserva en **Ver tabla técnica detallada**. La vista
permite filtrar por **fecha del evento** (Desde/Hasta), resultado más reciente,
fuente, analista original, revisor y texto, y prioriza discrepancias y
pendientes; también permite buscar por cualquier trabajo o solicitud de la
historia.

Además, en **Revisiones → Seguimiento → Trazabilidad de eventos** existe una
vista global, también solo para supervisores, que reúne los eventos de todos
los trabajos. Sus filtros **Desde/Hasta** usan la fecha del evento, no la fecha
de la solicitud: al elegir, por ejemplo, del 1 al 31 de diciembre de 2026 se
ven los eventos de ese período con toda su historia, aunque tengan solicitudes
o comprobaciones de enero de 2027 o posteriores. También permite filtrar por
fuente, analista original, revisor, resultado más reciente y texto, y pagina de
a 20 eventos. Solo aparecen eventos con alguna solicitud de revisión
registrada; si un evento de diciembre recibe su primera solicitud en enero,
aparecerá al filtrar el rango que incluya diciembre. En el detalle de cada
solicitud, **Seguimiento posterior** muestra la misma historia completa por
evento, incluidos trabajos posteriores que hayan revisado o comprobado
nuevamente ese evento.

Solo un administrador ve **Eliminar solicitud** en el detalle. El botón pide
confirmación, advierte si la solicitud sigue activa y elimina la solicitud, sus
eventos, el informe PDF/DOCX y la evidencia adjunta. Es una acción definitiva:
el analista pierde el acceso y la tarea. Supervisores y analistas no pueden
eliminar solicitudes.

Al crear la solicitud se envía un correo al analista asignado, si tiene un
correo configurado en **Usuarios**. En el modo actual el correo saluda con
**Estimado(a):**, pide revisar el **archivo PDF o DOCX adjunto**, incluye los
comentarios escritos al enviar y no menciona el trabajo ni la fuente; no pide
entrar a la plataforma. Quien envía la solicitud puede marcar
**Agregar destinatarios en copia** y elegir hasta dos direcciones entre los
usuarios con correo. Las copias son optativas; sin ellas el correo va solo al
analista asignado. También debe marcar **Adjuntar informe**; sin ese adjunto
no se envía la notificación. Si el analista asignado coincide con una copia,
no se repite como destinatario. El remitente recibe una copia oculta (`Bcc`)
del correo como evidencia del envío; si su cuenta no tiene correo configurado o
coincide con `To`/`Cc`, no se agrega. El detalle
muestra el destinatario, las copias, si se adjuntó el informe y, si falló, el
motivo.

En el cierre, por cada evento de la solicitud:

- **¿Cambió?**: marque la casilla solo si el evento cambió sus parámetros
  (magnitud, posición, profundidad, etc.).
- **¿Se despublicó?**: marque la casilla si el evento dejó de estar publicado.
  Puede ocurrir después de un cambio de parámetros o de forma independiente.
- **URL actualizada**: puede escribirla directamente como evidencia del
  evento actualizado. Si ingresa una URL, el evento se marca automáticamente
  como actualizado. Es obligatoria si el evento sigue publicado; si se
  despublicó, no se exige. Debe comenzar con `http://` o `https://`.
- **Observación del evento**: opcional, hasta 1000 caracteres. Sirve para
  explicar la despublicación o el cambio.
- **Evidencia**: archivo opcional. Formatos permitidos: PDF, PNG, JPG/JPEG,
  WEBP, DOC/DOCX, XLS/XLSX, TXT, CSV y ZIP. Tamaño máximo: 20 MB. La ayuda
  desplegable del formulario repite estos límites.
- **Antecedentes**: texto obligatorio con lo revisado y corregido.

El formulario muestra una fila por cada evento de la solicitud, hasta el máximo
configurado. Las URLs y observaciones quedan asociadas al evento, no a la
solicitud completa.

La evidencia se guarda en el workspace del trabajo y se puede descargar desde
el detalle de la solicitud cerrada. Si no se adjuntó, el detalle indica **Sin
evidencia adjunta**.

La selección se conserva por trabajo, fuente y analista al entrar al detalle de
un evento y volver al listado. La app es de revisión posterior: no alerta antes
de publicar ni modifica la solución.

Si el análisis usa residuales completados temporalmente desde otra fuente local,
aparece un aviso. Esos residuales no provienen de la base de la fuente
analizada; se usan solo para poder evaluar las fases en este trabajo.

### Soluciones alternativas de SeisComp

SeisComp puede guardar varias soluciones del mismo evento. La aplicación sigue
usando como solución del evento la que el analista dejó como **preferida**.
Además, extrae y conserva las otras soluciones para poder avisar si alguna usó
más datos.

El criterio de alerta es:

- una alternativa es relevante si tiene **estrictamente más fases usadas** que
  la preferida;
- si hay varias, se elige la de más estaciones usadas y, en empate, la de menor
  RMS;
- la aplicación **no reemplaza** la solución preferida ni cambia la publicación.

La **alternativa de referencia** es la primera alternativa según ese orden y
existe aunque no tenga más fases que la preferida. Es la que se dibuja en los
mapas y por eso su fila se resalta siempre en **Soluciones del evento** y en el
modal de comparación. La misma alternativa usa el mismo color suave en la fila
del listado, la leyenda y el relleno del punto del mapa: `#eef4fa` azul claro
para la preferida, `#fff1e6` naranja claro para la alternativa normal y
`#fff8e1` amarillo claro para la alternativa con más fases. Los puntos del mapa
y los bordes de los badges añaden un contorno más intenso del mismo tono para
mantener la visibilidad; en el caso con más fases se conserva además el aviso.

El detalle del evento muestra **Soluciones del evento**, con una fila por
origen: fases usadas, estaciones usadas, fases asociadas, RMS, azimutal gap,
magnitud, tipo, estaciones de la magnitud, estado, modo de evaluación, agencia y
operador. La magnitud de cada origen es la reportada por SeisComp; el analista
asignado debe evaluar si es confiable.

El catálogo agrega la columna **Solución alternativa**, con `Sí (+N fases)` o
`—`. En **Revisión de eventos** hay una pestaña **Soluciones alternativas** con
los eventos que tienen una alternativa con más fases. En la columna
**Inconsist. fase** aparece **Alt. +N fases**; al pulsarlo se abre un
modal con la comparación completa, organizada en un resumen superior de
preferida/mejor alternativa y una tabla compacta por grupos: solución (origen,
preferida y modo), localización (fecha y hora, coordenadas y profundidad),
fases y estaciones, ajuste (RMS y azgap), magnitud y procedencia (estado,
agencia y operador). La misma localización numérica aparece en
**Soluciones del evento** y en el resumen del informe de revisión.
La leyenda de **Revisión** y la ayuda distinguen **Solución preferida** —el
origen que se mantiene como solución del evento— de **Solución alternativa**
—otro origen del mismo evento que se compara con la preferida y no la
reemplaza—. La solución preferente del cruce con Eventquery es un concepto
distinto: es la atribución que cuenta como publicada para la prioridad.
El color del botón **Alt. +N fases** distingue tres casos, explicados en la
leyenda **Colores del botón Alt. +N fases** sobre el listado: **rojo** si la
alternativa aporta más fases manuales; **celeste** si la solución alternativa
es manual pero las fases adicionales son automáticas; y **ámbar** si la
solución alternativa es automática. Si el trabajo no tiene detalle de modos por fase, se usa el modo
global del origen como respaldo. Si el evento tiene soluciones alternativas
pero ninguna supera a la preferida en fases, en su lugar aparece el botón
neutro **Comparar soluciones**,
que abre el mismo modal comparativo sin marcarlo como alerta ni cambiar la
prioridad. Cuando el evento solo tiene la solución preferida, la misma celda
muestra **Sin alternativas** con la explicación de que no hay otras soluciones
para comparar. Si el trabajo o la fuente no tiene orígenes extraídos para el
evento, muestra **Sin datos de orígenes**. El botón **Marcar para revisión**
deja el evento seleccionado en el listado y cierra el modal. El revisor puede seleccionarlos y solicitar revisión
con el motivo **Solución disponible con más datos**; el informe incluye la
comparación entre la solución preferida y la alternativa.

![Comparación de soluciones alternativas](img/solucion_alternativa.png "Modal de soluciones del evento con la solución preferida y la alternativa comparada")

El modal también muestra dos mapas interactivos, **Planta** y **Perfil**, con
la solución preferida y la alternativa de referencia (la de más fases o, si
ninguna supera a la preferida, la mejor según el orden anterior), o la
alternativa elegida en el selector. El listado del modal resalta siempre la
alternativa que se compara y usa su mismo color suave en la fila, la leyenda y
el relleno de los mapas: azul claro para la preferida, naranja claro para la
alternativa normal y amarillo claro para la alternativa con más fases. Si el
selector cambia, el resaltado, el color y los mapas siguen la misma alternativa. El mapa de planta parte con un encuadre regional amplio (al menos
5° de latitud por 8° de longitud) para ubicar las soluciones aunque estén muy
cercanas, y ajusta el margen cuando están más separadas. Se puede hacer zoom con
la rueda del mouse o los controles de Plotly, arrastrar para mover y doble clic
para restablecer. Los mismos mapas aparecen en la tarjeta **Soluciones del
evento** del detalle del evento.
Cuando el trabajo tiene el detalle de fases, se muestra además la comparación
por estación de las fases usadas **P** y **S**, indicando si cada pick es
**manual** o **automático** y resaltando las fases manuales que solo están en
la alternativa. Si el archivo de fases existe pero el evento no tiene filas
P/S registradas, se muestra **Sin fases P/S registradas para este evento.** en
lugar de tarjetas en cero o una tabla vacía; los mapas siguen disponibles. La
información está disponible aunque se apliquen filtros en
Revisión, incluido **Con cruce** para la fuente local, porque la comparación
depende del evento y no del filtro activo.

La prioridad es **Informativa** por defecto. Pasa a **Media** si la alternativa
tiene **4 o más fases usadas más** que la preferida.

## Paneles sismotectónicos

Los paneles agrupan los eventos por perfil de subducción y, cuando no tienen
perfil, por territorio.

![Paneles sismotectónicos](img/paneles.png "Paneles: grupos, columna Solicitudes, planta y perfil")

- **Fuente** y **Tipo** filtran los grupos, la planta, el perfil y el listado.
  En la pestaña **Resultados**, **Tipo** clasifica las observaciones como
  **No actualizado** o **Repetido**; los eventos sin cruce no tienen un tipo de
  observación propio: su estado se muestra en la columna **Cruce / pub.**.
  Una pestaña con cero eventos se puede abrir y muestra el aviso
  correspondiente.
- Los eventos del panel y las series de topografía/slab del perfil se cargan
  bajo demanda: la página aparece primero y el listado y los mapas se completan
  al recibir los datos.
- **Grupos**: seleccione un perfil o territorio. Las flechas **↑/↓** recorren
  la lista. Cuando hay muchos perfiles, la lista tiene su propio scroll para
  que la planta y el perfil sigan visibles; la cabecera de la tabla queda fija.
- **Solicitudes**: si el usuario tiene permiso para ver revisiones, las tablas
  de **Grupos** agregan la columna **Solicitudes** con chips compactos por
  estado (`Borr.`, `Notif.`, `Proc.`, `Cerr.`) y su cantidad; solo se muestran
  los estados con solicitudes y un guion indica que el grupo no tiene ninguna.
  La misma franja aparece bajo los títulos **Planta del grupo** y **Perfil**,
  con los nombres completos de los estados. Se cuentan solicitudes distintas
  con al menos un evento visible en el grupo, no eventos, y se actualizan al
  cambiar de grupo o aplicar los filtros. Los conteos incluyen solicitudes de
  otros trabajos relacionadas con los mismos eventos, estén notificadas o
  cerradas, para conservar la trazabilidad entre trabajos solapados.
- **Percibidos**: si la fuente informa percepción, la tabla de **Grupos** agrega
  la columna **Perc.** por perfil/territorio y el total en el encabezado. El
  listado del grupo agrega **Percibido** por evento. Si la fuente no trae el
  dato, no se muestran la columna ni el total. Los eventos percibidos se dibujan
  al final de la planta y del perfil para que queden por encima de los no
  percibidos.
- **Ver** abre el detalle del grupo con el mismo mapa interactivo de Resultados
  y Catálogos: planta, perfil, selector online/offline, listado de eventos y
  botones para abrir o descargar el PNG. La comprobación de conexión y el cambio
  automático al mapa local funcionan igual que en el detalle.
- Al volver desde el detalle, se conserva seleccionado el mismo perfil o
  territorio que estaba viendo.
- Al pasar el cursor por un evento de la planta o del perfil, el detalle se
  previsualiza en el cuadro ubicado justo debajo de ambos mini mapas. Al hacer
  clic, la selección queda fija. El cuadro no tapa la interfaz ni los eventos
  vecinos.
- **Planta del grupo**: muestra los eventos y las divisiones regionales de
  Chile. Use **Centrar** para volver al encuadre del grupo después de hacer
  zoom o desplazar.
- **Perfil**: topografía, slab y eventos. La casilla de sismicidad histórica
  carga la serie del perfil seleccionado.
- **Solo sospechosos** limita la vista a los eventos marcados.
- **Mina** (título completo **Mina cercana**) aparece en el listado del grupo para eventos de hasta 40 km
  de profundidad con una mina a 30 km o menos del epicentro. Muestra el nombre,
  la distancia y la dirección; el tooltip agrega tipo, estado, región y fuente.
  Al seleccionar un evento, su mina se dibuja como un **diamante violeta** en
  la planta y en el perfil; al pasar el mouse por el diamante se ve el detalle.
  Si no hay evento seleccionado o el evento no tiene mina cercana, no se dibuja.
- **Ir al listado** lleva a la tabla de eventos del grupo.
- **Descargar** permite bajar todo, lo filtrado o lo seleccionado.
- **PNG del grupo**: identifica el perfil o territorio, la fuente y los filtros
  aplicados, y muestra los conteos de No actualizados y Repetidos cuando
  corresponde. No incluye el listado de eventos dentro de la imagen.

![Detalle de un grupo de Paneles](img/paneles_grupo.png "Detalle de un grupo de Paneles con mapa, perfil y listado")

### Mapa y listado sincronizados

En el detalle de un grupo, el mapa y el listado de eventos están enlazados:

- al hacer clic en un punto del mapa (planta o perfil), la fila del evento se
  resalta y se desplaza a la vista;
- al hacer clic en una fila del listado, el mapa selecciona ese evento y
  actualiza el panel **Evento seleccionado**;
- en **Repetidos**, lo mismo aplica al grupo de duplicados.

Así no hay que memorizar parámetros: el evento queda seleccionado en el listado
y **Revisión** (con tooltip **Solicitar revisión**) está en esa misma fila. El
botón de la fila no dispara la selección del mapa.

Al abrir **Ver**, el detalle ofrece **Volver al listado**, que regresa al grupo
de Paneles con sus filtros y deja seleccionado el mismo evento, además de
**Volver al trabajo**.

En el **índice de Paneles**, al seleccionar un evento en el mapa liviano o en el
perfil, también se resalta su fila en el listado de eventos y se desplaza a la
vista. Funciona en ambos sentidos: al hacer clic en una fila, el mapa y el panel
muestran ese evento.

### Cruce y prioridad en el listado

El listado del grupo agrega una columna **Cruce / prioridad** con los
antecedentes de revisión cuando existen:

- prioridad del evento,
- **Con cruce** o **Sin cruce** con Eventquery,
- calidad de Wadati.

La columna **Evento** muestra el ID de fuente y, debajo, el ID interno. En
Eventquery, que no trae ID nativo, se muestra el ID interno. El CSV de Paneles
incluye **ID de fuente** e **ID interno**.

La columna **Sin aportar** del listado del grupo es compacta: muestra la fuente y
el evento local, el badge `sin picar + no usadas`, la distancia y el estado de
señal en una sola línea. Si un evento de referencia tiene varias soluciones
locales, se muestra la principal y un botón `+N`; al pulsarlo se abre un modal
con todas las soluciones, sus conteos, distancia, estado de señal y acciones
**Analizar** o **Reanalizar**. Los botones **Ver** y **Revisión** de la fila
quedan en la misma línea.

Los eventos que no tienen indicios muestran solo sus datos.

### Solicitar revisión de una publicación

Los eventos del catálogo **Eventquery** —lo que está publicado en la web—
muestran **Revisión** (con tooltip **Solicitar revisión**). Al abrirlo se ve:

- el evento publicado: fecha, coordenadas, profundidad, magnitud y región;
- la solución local más cercana, si existe, con `Δt`, distancia,
  `Δprofundidad`, `Δmagnitud` y el criterio de cruce;
- **Sin contraparte local comparable** cuando no hay candidato.

La solicitud se asigna así:

| Caso | Responsable |
|---|---|
| Hay candidato local con usuario activo | Se sugiere el analista del candidato; el revisor puede elegir otro usuario capacitado |
| No hay candidato | El revisor elige entre los usuarios activos con rol de analista o supervisor |
| El analista del candidato no está activo | El revisor elige entre los usuarios activos con rol de analista o supervisor |

Pueden recibir la revisión los usuarios activos con permiso para responder y
rol de **analista** o **supervisor**. Un administrador que además tenga uno de
esos roles también puede recibirla. Un administrador que solo tiene rol `admin`
no aparece en la lista, porque el permiso administrativo no implica estar
calificado para revisar sismos.

El PDF incluye el evento publicado, el antecedente local y una **acción
solicitada**: revisar la publicación y, si corresponde, actualizarla con la
solución local. La solicitud aparece en **Revisiones** con la etiqueta
**Publicación**.

Los eventos locales del grupo también muestran **Revisión** (tooltip
**Solicitar revisión**). El formulario resume prioridad, cruce Eventquery,
fuerza y patrón de fases, Wadati y formas de onda. La solicitud se asigna al analista del evento; si no tiene
usuario activo, no se puede crear hasta asignarlo. El PDF incluye el evento,
el cruce y el antecedente, pero omite la prioridad y su motivo. Si el evento local tiene una fila en
`atribucion_<fuente>.csv`, el informe muestra la **Referencia Eventquery**
como antecedente, con `Δt`, distancia y diferencias de profundidad y magnitud,
aunque el evento no aparezca en el listado de indicios.

Si el evento tiene hasta 40 km de profundidad y una mina a 30 km o menos, el
informe y la tabla de eventos de la solicitud agregan **Mina cercana** con el
nombre, la distancia, la dirección, el tipo, el estado y la fuente. Es el mismo
dato que se ve en Paneles y Revisión, para que el analista que recibe la
solicitud conserve el contexto geográfico. El PNG del informe también muestra
la mina como un **diamante violeta** con su nombre en la planta y en el perfil.

### Revisión desde el índice de Paneles y otras tablas

El botón de revisión está disponible en:

- el listado de eventos del índice de Paneles, como **Revisión**;
- las tablas **No publicados**, **No actualizados** y **Repetidos**, como
  **Revisión**;
- el panel **Evento seleccionado**, la lista **Sin cruce** del detalle del
  trabajo y el detalle de cualquier evento, con el texto completo
  **Solicitar revisión**.

La app elige el formulario según el origen:

- **Eventquery** abre una revisión de publicación;
- una fuente local abre una revisión de solución local;
- **No actualizados** y **Repetidos publicados** intentan abrir la revisión de
  publicación de la fila Eventquery;
- si esa fila no se puede resolver, **No actualizados** usa la revisión local.

Para **No actualizados** y **Repetidos publicados**, el formulario muestra el
candidato local de la atribución aunque el par esté fuera de los umbrales
automáticos. Así se puede revisar manualmente un evento publicado que no entró
en la lista de No actualizados por sus diferencias.

### Posible relación en Sin cruce

Si un evento publicado no tiene candidato local dentro de 120 s y 50 km, la
lista **Sin cruce** puede mostrar una **Posible relación** con el evento local
más cercano dentro de 600 s y 300 km.

Esa relación:

- no es un cruce automático;
- no cambia la clasificación de No actualizado;
- se muestra como sugerencia para revisión manual;
- indica Δt, distancia y si el evento local ya está atribuido a otra referencia.

En el listado de **Revisión de eventos** y en **Paneles**, la columna
**Cruce / pub.** reutiliza esta relación: solo los eventos locales que aparecen
como candidato o posible relación muestran el símbolo `⚠` y el tooltip con el
aviso; el resto de los **Sin cruce** queda sin esa sugerencia.

Al pulsar **Solicitar revisión**, el formulario de publicación muestra el
antecedente y advierte que la fuente local puede tener orígenes alternativos no
preferidos. La nota viene prellenada con la relación objetiva y la atribución,
si existe, y puede editarse o dejarse vacía.

El responsable no queda preseleccionado: el revisor debe elegir explícitamente
a un analista o supervisor disponible. Si el administrador tiene además rol de
analista o supervisor, también aparece como opción.

Si el evento ya está en una solicitud activa, el detalle muestra su estado y
el enlace **Ver solicitud**. Si la revisión está cerrada, permite solicitar una
nueva. Si la solicitud activa pertenece a otro trabajo y los datos del evento
cambiaron respecto de su snapshot, la columna **Solicitud** muestra **Datos
actualizados** y también permite solicitar una nueva revisión con los
antecedentes actuales.

### Bandeja de revisión

En los formularios de revisión puede elegir **Agregar a la bandeja** en vez de
enviar de inmediato. La bandeja:

- acumula eventos de Paneles;
- los agrupa por responsable;
- al pulsar **Generar borradores**, crea **un borrador con PDF por
  responsable**, con todos sus eventos;
- conserva una nota por evento. La nota se incluye solo en la solicitud del
  evento correspondiente y se muestra con su ID;
- deja cada borrador en **Revisiones** para revisar el PDF y enviarlo. El
  correo, las copias y el adjunto se eligen en ese paso final;
- permite quitar eventos o vaciarla;
- dura 12 horas y luego se descarta sola.

La separación por responsable se decide al agregar cada evento:

- un evento local usa el analista del evento;
- un evento de **Eventquery** usa el analista del candidato local más cercano,
  si ese analista tiene usuario activo;
- si no hay candidato o el analista no está activo, el revisor elige el
  responsable entre los analistas y supervisores disponibles.

Por eso dos eventos de analistas distintos generan dos borradores separados.
Si un evento local y uno de Eventquery quedan con el mismo responsable, van
juntos en un borrador mixto. La bandeja no vuelve a atribuir los eventos al
enviar: usa el responsable guardado al agregarlos.

El enlace **Bandeja (N)** está en el encabezado del índice de Paneles y de cada
grupo, y **Ver bandeja** en el listado de Revisión. La bandeja se abre en una ventana
modal amplia que se puede cerrar con la **X**, con `Esc` o haciendo clic fuera;
así no se pierde el contexto del listado. Si el navegador no ejecuta
JavaScript, el enlace abre la página completa de respaldo. El botón de regreso
indica el origen: **Volver al listado** si se abrió desde Paneles o
**Volver a revisión** si se abrió desde el listado de revisión. Los eventos que
ya están en una solicitud activa se excluyen al enviar y se avisa.
Si hay eventos locales y de publicación del mismo responsable, van en la misma
solicitud y el PDF los distingue.

La bandeja no depende de la sesión del navegador: si cierra sesión o el
navegador, sigue asociada a su usuario y trabajo. Al volver, la encuentra igual.
El tiempo de vida se renueva cada vez que abre la bandeja; se muestra como
**vence en X h Y min**. Tras **Generar borradores**, los eventos quedan como
**En proceso** hasta que el borrador se crea. Si la generación falla, vuelven
a **pendientes** para reintentar.

## Catálogos

Desde el detalle del trabajo puede abrir los catálogos procesados. Los nombres
visibles provienen del manifiesto de fuentes y pueden cambiar sin modificar la
aplicación.

![Catálogos procesados](img/catalogos.png "Catálogos procesados: filtros, tabla de eventos y exportación")

- Las columnas y filtros funcionan como en los resultados.
- Cuando la fuente es **Central**, el catálogo agrega **Publicado** (`Sí`/`No`)
  y **Revisión** (`Revisado`, `Final`, `Confirmado`, etc.). Así se distingue un
  evento local de uno que no está publicado, sin ocultar los publicados.
- **Administrador y supervisor** mantienen el acceso completo: columnas de
  analista, **Ver**, **Ver miniaturas**, descargas completas y **Abrir
  catálogo**.
- **Analista** ve todas las fuentes y usa los filtros, pero no ve las columnas
  **Analista** ni **Analista probable**, y no puede abrir **Ver** ni
  **Ver miniaturas**. Tampoco puede usar las descargas completas. Su única vía
  es **Explorar catálogo**, que abre la vista del catálogo; no accede a las
  descargas de resultados.
- **Observador y Catálogos** ven el catálogo completo, con **Ver** y
  **Ver miniaturas**, y pueden usar **Explorar catálogo**. No acceden a las
  descargas de resultados.
- El enlace **Web** al catálogo público ya no está en las tablas: aparece en el
  detalle del evento cuando corresponde, usando la fecha del evento de
  referencia Eventquery.
- **Exportar tabla** agrupa dos CSV de la tabla de Catálogos: **Filtrada (N)**
  respeta los filtros y **Completa** incluye todas las filas. Ninguno incluye
  arribos. Solo está disponible para administrador y supervisor.
- **Explorar catálogo** incluye un panel de **Filtros** con búsqueda general,
  **Cuadrante geográfico** (latitud y longitud mínima/máxima), rango de fechas,
  profundidad y magnitud mínima/máxima, tipo de magnitud, referencia y analista
  si la fuente lo tiene. **Tipo de magnitud** y **Analista** son desplegables
  con **Todos** como valor por defecto; la lista de analistas se toma de la
  fuente completa. Los campos vacíos equivalen a **todos** o **sin límite**.
  Las fechas usan el formato **AAAA-MM-DD HH:MM:SS**; **Fecha hasta** incluye
  todo ese día si no se indica hora. Por defecto se cargan las fechas del
  trabajo. Se pueden editar para acotar la generación, pero **Fecha desde** no
  puede ser anterior al inicio del trabajo y **Fecha hasta** no puede ser
  posterior al fin; el servidor acota cualquier valor fuera de ese período.
  **Aplicar filtros** actualiza el total, los mapas y las descargas, y muestra
  la confirmación **Se aplicaron los filtros** con el número de eventos que
  coinciden. **Limpiar filtros** vuelve al catálogo completo y confirma
  **Se limpiaron los filtros**. El panel muestra el resumen de los filtros
  activos.
- **Explorar catálogo** abre además una vista previa con mapas de planta por
  territorio y dos variantes por perfil. **Ningún mapa se genera al abrir la
  página**: use **Ver** para abrirlo en un modal con indicador de actividad, o
  **Descargar** para obtener solo ese PNG. El selector **Zoom de mapas**
  permite elegir 50 %, 75 %, 100 %, 150 % o 200 %. Menos de 100 % muestra más
  contexto y más de 100 % acerca la vista. El zoom es real: el PNG se regenera
  y la descarga y el ZIP usan la misma imagen. En el visor, **Acercar**,
  **Alejar** y **Restablecer** ajustan el mismo valor, y **Descargar PNG** baja
  la versión visible. En **planta/perfil**, el panel de planta usa un contexto
  regional mínimo de 2° de longitud y 1.5° de latitud alrededor de los eventos,
  para que el cuadrante no quede demasiado cerca. En los mapas de planta, si
  los eventos están agrupados en una zona de hasta 6°, se ofrecen dos vistas:
  **Regional** y **Local**. La local ajusta el encuadre a la caja de los
  eventos con 0.5° de margen. El visor permite alternar entre ambas y
  **Descargar PNG** baja la elegida. El ZIP incluye las dos variantes cuando
  existen (`planta_<territorio>.png` y `planta_<territorio>_local.png`). El
  panel **Generar todos los mapas** permite incluir o no las plantas y elegir
  las variantes de perfil antes de descargar el ZIP. La interfaz indica cuántos PNG se incluirán y ofrece
  **Seleccionar todo**, que marca las plantas y las dos variantes de perfil.
  **Descargar CSV** y **Descargar TXT** obtienen solo ese archivo desde
  **Descargas de datos**; **Ver** abre una ventana modal de pantalla completa,
  sin pestañas nuevas, con una vista previa de solo lectura de las primeras
  100 filas o líneas antes de descargar. El ZIP con mapas se descarga desde el
  **Resumen** de **Generar todos los mapas**, donde **Ver contenido** muestra
  en la misma modal los archivos que incluirá y el LEEME. La descarga siempre
  incluye todos los eventos filtrados.
  **Descargar ZIP** incluye CSV, TXT, el LEEME y los mapas. Permite obtener:
  - `catalogo.csv`, con fecha y hora, latitud, longitud, profundidad, magnitud,
    tipo de magnitud y referencia geográfica si la fuente la tiene;
  - `catalogo.txt`, con una línea por evento y ocho campos separados por
    tabulación: fecha y hora, latitud, longitud, profundidad, magnitud, tipo,
    percibido y referencia. No lleva encabezado. Usa `--` cuando el dato no
    está en la fuente; el percibido no se estima. Si falta la referencia, se
    calcula con la localidad más cercana;
  - `LEEME.txt`, con el detalle del formato, los filtros y los datos
    calculados;
  - `planta_nacional.png`, `planta_insular.png`, `planta_antartico.png` y
    `planta_otros.png`, cada uno solo si tiene eventos;
  - `perfil_<id>.png` (solo perfil) y `perfil_<id>_planta.png` (perfil + planta)
    por cada perfil, agrupados en **Ver** y **Descargar** con las dos variantes
    **Planta/perfil** y **Perfil**;
  - un ZIP con `catalogo.csv`, `catalogo.txt`, `LEEME.txt` y los mapas
    seleccionados.
  El CSV no incluye el nombre del analista. Los mapas de esta vista llevan una
  leyenda mínima: amarillo para no percibidos y rojo solo si hay percibidos.
  En el mapa de solo perfil, la leyenda queda debajo del gráfico para no tapar
  los eventos.
  Los eventos percibidos se dibujan sobre los no percibidos. El encabezado del
  PNG muestra los filtros aplicados, incluida la búsqueda de texto.
  El interruptor **Mapas sin leyenda** genera los PNG solo con los puntos en
  planta y perfil: quita la leyenda de colores y el encabezado del PNG. Afecta
  a **Ver**, **Descargar PNG** y al ZIP. Sin el interruptor, los mapas se
  generan con leyenda y encabezado como antes.
- La planta se separa en **Chile continental**, **territorio insular**,
  **territorio antártico** y **Otros**. Los eventos fuera de Chile pasan a
  Otros cuando superan el radio de influencia según la magnitud: 200 km para
  M<4, 300 km para M4, 400 km para M5 y 500 km para M6 o más. El mapa de Otros
  incluye la costa o islas chilenas más cercanas para orientar la vista y
  muestra solo el nombre y el punto de la localidad más cercana a los sismos.
- Cada perfil se asigna por cercanía individual del evento. Los eventos sin
  perfil aparecen solo en las plantas. Si el catálogo no tiene perfiles, solo
  se generan las plantas.
- **Eventquery** incluye **Percibido** y **Analista probable**, calculado
  cruzando la solución publicada con las fuentes locales del manifiesto. Si más de una fuente
  aporta una solución, se muestran todos los autores, por ejemplo
  `SeisComp: cris; Seisan: beto`. El dato es una deducción, no un campo del
  catálogo original de Eventquery.

## Usuarios y perfil

Cada usuario puede cambiar su contraseña desde **Mi perfil**. Si tiene
solicitudes de revisión activas que fueron notificadas a su correo como
analista asignado, o que él mismo envió como revisor, al entrar a **Mi perfil**
verá el bloque **Solicitudes de revisión notificadas** con el número, la
cantidad de eventos, el estado actual (**Notificada** o **En proceso**) y el
enlace **Ver solicitud**. Cuando la solicitud pasa a **Cerrada** deja de
mostrarse automáticamente. Los borradores y las solicitudes sin correo enviado
no aparecen para el analista.

Mientras existan alertas activas, la barra superior muestra además un botón
amarillo de notificación con un contador. Al pulsarlo se ve el listado de
solicitudes activas con su estado (**Notificada** o **En proceso**), la cantidad
de eventos y enlaces para **Ver solicitud** o abrir la alerta en **Mi perfil**.
El contador también aparece junto a **Mi perfil** en el menú de usuario y
desaparece cuando todas las solicitudes están cerradas.

Si un trabajo posterior contiene alguno de los eventos con datos distintos a
los que se enviaron en la solicitud, la alerta se refuerza: el botón de
notificación pasa a rojo, el menú indica cuántas solicitudes tienen datos
actualizados y cada solicitud afectada muestra el badge **⚠ Datos
actualizados**, el trabajo donde se detectó el cambio y el detalle de los
campos modificados (hora, ubicación, profundidad, magnitud o tipo de
magnitud). La misma advertencia aparece en **Mi perfil** y en el detalle de la
solicitud activa, con un aviso **Los datos del evento cambiaron en un trabajo
posterior**. Si el trabajo más reciente vuelve a coincidir con los datos
enviados, la advertencia desaparece.

![Alertas de revisión en Mi perfil](img/perfil_alertas.png "Mi perfil con solicitudes de revisión notificadas y contador en la barra superior")

![Mi perfil](img/perfil.png "Mi perfil y cambio de contraseña")

El **administrador** además dispone de la pantalla **Usuarios**.

![Usuarios](img/usuarios.png "Administración de usuarios")

- Crear usuarios.
- Cambiar el rol.
- Activar o desactivar cuentas.
- Restablecer contraseñas.
- Consultar el **Historial** de cambios de cada cuenta. La auditoría técnica del
  sistema también es visible solo para administradores.
- Configurar el **correo electrónico** del usuario. Ese correo se usa para
  notificar las solicitudes de revisión asignadas. Si un analista no tiene
  correo, la solicitud se crea igual, pero el detalle muestra que no se pudo
  enviar la notificación.

El sistema no permite dejar sin administradores activos. Si una cuenta se
desactiva, su sesión se cierra en la siguiente petición.

## Ayuda y glosario

La barra superior incluye **Ayuda**, que abre un glosario con los términos de
publicación, fases, cobertura, prioridad, resultados y solicitudes.

![Glosario de términos de revisión](img/ayuda_glosario.png "Glosario: agrupación por trabajo, estados y etiquetas de revisión")

Además, las pantallas principales tienen un bloque desplegable:

```text
¿Qué significan estos términos?
```

Está cerrado por defecto. Al abrirlo explica los conceptos de esa pantalla y
enlaza al glosario completo. Está disponible en Revisión de eventos, detalle del
evento, No publicados, No actualizados, Repetidos, Paneles, Revisiones,
Usuarios y resumen del trabajo.

El glosario completo muestra un botón **Volver** que regresa a la pantalla
desde la que se abrió, conservando sus filtros. Si se abrió directamente o
desde un enlace sin origen, el botón dice **Volver a trabajos**.

## Preguntas frecuentes

**No veo un trabajo que otro usuario creó.**
Es normal: los analistas y el rol Catálogos solo ven los trabajos que crearon o
que provienen de sus solicitudes. El observador, el administrador y el
supervisor pueden verlo.

**No aparece la fuente Eventquery.**
Puede tener cero eventos. La pestaña se puede abrir y muestra el aviso de
filtro sin eventos.

**El mapa se ve demasiado cerca.**
La planta usa una vista regional; puede alejar con la rueda del mouse. En los
paneles, use **Centrar** para volver al encuadre del grupo.

**La página tarda y no sé si está trabajando.**
Después de una navegación lenta aparece un aviso con un spinner y
«Cargando…». Las descargas de PDF, DOCX, CSV y artefactos no activan ese aviso.

**Olvidé mi contraseña.**
Use **«¿Olvidó su contraseña?»** en el ingreso. La clave solo puede
restablecerse desde **Usuarios** por un administrador.

**¿Dónde quedan mis trabajos?**
Los metadatos y la lista quedan en la base de datos de la aplicación; los
archivos de cada trabajo se guardan en el espacio de trabajo del servidor. El
manual técnico detalla las rutas.

**¿Puedo descargar los resultados?**
Sí, si su rol lo permite. Analistas, supervisores y administradores pueden
exportar; el observador es solo lectura. El rol Catálogos puede descargar el
catálogo desde la sección Catálogos, pero no exportar resultados.
