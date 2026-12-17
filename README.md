# Concordia en Datos · alertas y parte diario

Programa automático de **Concordia en Datos**, un medio local hecho con IA y supervisado por personas (Concordia, Entre Ríos).

## Qué hace

- **Cada 10 minutos** revisa el canal oficial de alertas del Servicio Meteorológico Nacional (SMN) y detecta las que incluyen al departamento Concordia.
- **Todos los días a las 8:07** arma el parte del tiempo y del río Uruguay en Concordia.

**Etapa 1 (actual):** todo se envía solo al responsable del medio por Telegram. Todavía no publica nada en redes.

## Fuentes

- Alertas: Servicio Meteorológico Nacional — https://ssl.smn.gob.ar/CAP/AR.php
- Río Uruguay: Prefectura Naval Argentina — tabla de alturas de ríos
- Pronóstico (de prueba): Open-Meteo

## Reglas

- Solo se usan fuentes oficiales para alertas y altura del río.
- El texto de las alertas copia lo que dice el SMN; no lo escribe una IA.
- Las claves (Telegram y Meta) se guardan como secretos de GitHub y no figuran en este código.
