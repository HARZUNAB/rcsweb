# Fuentes del catálogo de minas

`minas.csv` es una referencia geográfica para eventos someros. No es un
catálogo oficial actualizado ni reemplaza los registros de SERNAGEOMIN.

## Chile

- Fuente: catastro público de faenas del Servicio Nacional de Geología y
  Minería (SERNAGEOMIN) / Ministerio de Minería.
- URL: <https://datos.gob.cl/dataset/413064b2-aa5c-4ace-b429-323c40161fa5>
- Archivo usado: `faenas-en-chile.csv`.
- Fecha de los datos: 2020.
- Licencia: Open Data Commons Open Database License (ODbL).
- Filtro: solo `MINA SUBTERRANEA`, `MINA RAJO ABIERTO`, `CANTERA`,
  `MINA - LAVADERO` y `BOCA MINA`.
- Cobertura: regiones 01 a 07, 13 y 15. El sur de Chile se completa con MRDS.

## Sur de Chile y países vecinos

- Fuente: USGS Mineral Resources Data System (MRDS).
- URL: <https://mrdata.usgs.gov/mrds/>
- Archivo usado: `mrds-csv.zip`, versión 2022.
- Licencia: datos públicos del Gobierno de Estados Unidos.
- Sur de Chile: productores o productores pasados al sur de -36°.
- Países vecinos: Argentina, Bolivia y Perú; productores o productores pasados;
  minas nombradas; sin “Unnamed”, “Occurrence” ni canteras; dentro de 40 km de
  la frontera chilena.
- La columna `dist_frontera_km` documenta la distancia usada para incluir una
  mina vecina.

## Regeneración

```bash
.venv/bin/python scripts/generar_minas.py
```

El script descarga las fuentes si no se indican archivos locales. También acepta:

```bash
.venv/bin/python scripts/generar_minas.py \
  --faenas /ruta/faenas-en-chile.csv \
  --mrds /ruta/mrds.csv \
  --salida app/data/minas.csv \
  --buffer-km 40
```

## Limitaciones

- El catastro público de SERNAGEOMIN no cubre todo el territorio nacional.
- MRDS puede tener coordenadas aproximadas y registros históricos.
- La referencia se muestra solo como contexto; no demuestra relación entre un
  sismo y una mina.
- Si aparece una mina mal ubicada o irrelevante, se corrige el CSV y se
  regenera.
