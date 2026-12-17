"""
Concordia en Datos - alertas del SMN y parte diario (Etapa 1)

Etapa 1: todo se envía SOLO al Telegram de Jorge. Todavía no publica nada en
Instagram ni en Facebook.

Uso:
    python concordia.py alertas   -> revisa el SMN (cada 10 minutos)
    python concordia.py parte     -> parte del tiempo y del río (8:07)
    python concordia.py chatid    -> responde a quien escribió /id al bot con su número de chat

Secretos que usa (GitHub -> Settings -> Secrets and variables -> Actions):
    TELEGRAM_TOKEN    token del bot (@concordiaendatos_bot)
    TELEGRAM_CHAT_ID  número de chat de Jorge (el bot solo le escribe a él)
"""
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

AR = timezone(timedelta(hours=-3))
ESTADO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "estado")
FEED_SMN = "https://ssl.smn.gob.ar/CAP/AR.php"
CAP_NS = {"c": "urn:oasis:names:tc:emergency:cap:1.2"}
LAT, LON = -31.3929, -58.0209
PREFECTURA = "https://contenidosweb.prefecturanaval.gob.ar/alturas/"
ALERTA_RIO, EVACUACION_RIO = 11.00, 12.50
UA = {"User-Agent": "ConcordiaEnDatos/1.0 (+https://github.com/concordiaendatos)"}

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
# El pronóstico nunca afirma: todo va como "posible" y nunca se menciona granizo.
CIELO = {0: "despejado", 1: "mayormente despejado", 2: "parcialmente nublado", 3: "nublado",
         45: "posible niebla", 48: "posible niebla", 51: "posibles lloviznas", 53: "posibles lloviznas",
         55: "posibles lloviznas", 61: "posibles lluvias débiles", 63: "posibles lluvias", 65: "posibles lluvias fuertes",
         80: "posibles chaparrones", 81: "posibles chaparrones", 82: "posibles chaparrones fuertes",
         95: "posibles tormentas", 96: "posibles tormentas", 99: "posibles tormentas"}
COLOR = {"AMARILL": "🟡", "NARANJA": "🟠", "ROJ": "🔴"}


# ---------- utilidades ----------
def sin_tildes(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").upper()


def bajar(url, timeout=30, intentos=2):
    import time
    for n in range(intentos):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:
            if n == intentos - 1:
                raise
            time.sleep(8)


def leer(nombre, defecto):
    try:
        with open(os.path.join(ESTADO, nombre), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return defecto


def guardar(nombre, datos):
    os.makedirs(ESTADO, exist_ok=True)
    with open(os.path.join(ESTADO, nombre), "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)


def telegram(metodo, **params):
    token = os.environ["TELEGRAM_TOKEN"]
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{metodo}", data=data)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detalle = json.loads(e.read() or b"{}").get("description", "")
        raise SystemExit(f"Telegram rechazó '{metodo}': {e.code} {detalle}")


def avisar_a_jorge(texto):
    chat = re.sub(r"[^0-9-]", "", os.environ.get("TELEGRAM_CHAT_ID", ""))
    if not chat:
        print("Falta TELEGRAM_CHAT_ID: no se envía nada.")
        return
    telegram("sendMessage", chat_id=chat, text=texto, disable_web_page_preview="true")


def fecha_larga(d):
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}"


def hora(iso):
    if not iso:
        return "sin dato"
    d = datetime.fromisoformat(iso).astimezone(AR)
    return f"{fecha_larga(d)}, {d:%H:%M} h"


# ---------- alertas del SMN ----------
def afecta_concordia(area_desc):
    """area_desc: 'ENTRE RIOS: COLON - CONCORDIA - FEDERACION.' (puede tener varias provincias)"""
    texto = sin_tildes(area_desc)
    for bloque in re.split(r"\.\s*|;\s*", texto):
        if ":" not in bloque:
            continue
        prov, deptos = bloque.split(":", 1)
        if "ENTRE RIOS" in prov and re.search(r"\bCONCORDIA\b", deptos):
            return True
    return False


def leer_cap(xml_bytes, link):
    raiz = ET.fromstring(xml_bytes)
    g = lambda nodo, tag: (nodo.findtext(f"c:{tag}", default="", namespaces=CAP_NS) or "").strip()
    info = raiz.find("c:info", CAP_NS)
    if info is None:
        return None
    areas = [g(a, "areaDesc") for a in info.findall("c:area", CAP_NS)]
    titulo = g(info, "headline") or g(info, "event")
    t = sin_tildes(titulo)
    color = next((e for k, e in COLOR.items() if k in t), "⚠️")
    corto_plazo = "avisocortoplazo" in link or t.startswith("AVISO")
    return {
        "id": g(raiz, "identifier"), "tipo": g(raiz, "msgType"), "titulo": titulo,
        "evento": g(info, "event"), "desde": g(info, "onset") or g(info, "effective") or g(raiz, "sent"),
        "hasta": g(info, "expires"), "descripcion": g(info, "description"),
        "concordia": any(afecta_concordia(a) for a in areas), "color": color,
        "corto_plazo": corto_plazo, "link": link,
    }


def revisar_alertas():
    vistas = set(leer("vistas.json", []))
    activas = leer("activas.json", {})
    rss = ET.fromstring(bajar(FEED_SMN))
    links = [i.findtext("link", "").strip() for i in rss.iter("item")]
    nuevas = 0
    for link in links:
        if not link or link in vistas:
            continue
        vistas.add(link)
        try:
            a = leer_cap(bajar(link), link)
        except Exception as e:  # un archivo roto no frena al resto
            print("No se pudo leer", link, e)
            continue
        if not a or not a["concordia"]:
            continue
        nuevas += 1
        if a["tipo"] == "Cancel":
            avisar_a_jorge(f"✅ El SMN levantó: {a['titulo']} (Concordia).\nFuente: SMN")
            activas.pop(a["id"], None)
            continue
        if a["corto_plazo"]:
            encabezado = f"{a['color']} AVISO A CORTO PLAZO · Concordia\n(Este tipo NO se publicaría solo: necesita tu aprobación)"
        else:
            encabezado = f"{a['color']} ALERTA PARA CONCORDIA\n(Esta se publicaría sola como historia en la Etapa 2)"
        avisar_a_jorge(
            f"{encabezado}\n\n{a['titulo']}\n"
            f"Desde: {hora(a['desde'])}\nHasta: {hora(a['hasta'])}\n\n"
            f"Fuente: Servicio Meteorológico Nacional\n{a['link']}"
        )
        activas[a["id"]] = {"titulo": a["titulo"], "hasta": a["hasta"], "color": a["color"]}
    # alertas que vencieron
    ahora = datetime.now(AR)
    for k, v in list(activas.items()):
        if v.get("hasta") and datetime.fromisoformat(v["hasta"]) < ahora:
            avisar_a_jorge(f"✅ Terminó: {v['titulo']} (Concordia).\nFuente: SMN")
            activas.pop(k)
    guardar("vistas.json", sorted(vistas)[-800:])
    guardar("activas.json", activas)
    print(f"Revisadas {len(links)} entradas del SMN; {nuevas} para Concordia; activas: {len(activas)}")


# ---------- parte diario ----------
def pronostico():
    q = urllib.parse.urlencode({
        "latitude": LAT, "longitude": LON, "timezone": "America/Argentina/Buenos_Aires", "forecast_days": 2,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                 "wind_gusts_10m_max,uv_index_max",
    })
    d = json.loads(bajar(f"https://api.open-meteo.com/v1/forecast?{q}"))["daily"]
    return [{k: d[k][i] for k in d} for i in range(2)]


SIMBOLO = [("thunder", "posibles tormentas"), ("heavyrain", "posibles lluvias fuertes"), ("lightrain", "posibles lluvias débiles"),
           ("rainshowers", "posibles chaparrones"), ("rain", "posibles lluvias"), ("fog", "posible niebla"), ("partlycloudy", "parcialmente nublado"),
           ("cloudy", "nublado"), ("fair", "mayormente despejado"), ("clearsky", "despejado")]


def pronostico_met():
    """Respaldo: MET Norway (api.met.no), gratuito y con cobertura mundial."""
    d = json.loads(bajar(f"https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={LAT:.4f}&lon={LON:.4f}"))
    dias = {}
    for p in d["properties"]["timeseries"]:
        t = datetime.fromisoformat(p["time"].replace("Z", "+00:00")).astimezone(AR)
        x = dias.setdefault(t.date(), {"temps": [], "gust": [], "prob": [], "uv": [], "sym": []})
        det = p["data"]["instant"]["details"]
        x["temps"].append(det.get("air_temperature"))
        if det.get("wind_speed_of_gust") is not None: x["gust"].append(det["wind_speed_of_gust"] * 3.6)
        if det.get("ultraviolet_index_clear_sky") is not None: x["uv"].append(det["ultraviolet_index_clear_sky"])
        for k in ("next_1_hours", "next_6_hours"):
            blk = p["data"].get(k)
            if blk:
                pr = blk.get("details", {}).get("probability_of_precipitation")
                if pr is not None: x["prob"].append(pr)
                sc = blk.get("summary", {}).get("symbol_code", "")
                if sc and 9 <= t.hour <= 18: x["sym"].append(sc)
                break
    out = []
    for fecha in sorted(dias)[:2]:
        x = dias[fecha]; temps = [v for v in x["temps"] if v is not None]
        sym = max(set(x["sym"]), key=x["sym"].count) if x["sym"] else ""
        cielo = next((txt for k, txt in SIMBOLO if k in sym), "variable")
        out.append({"cielo": cielo, "temperature_2m_max": max(temps), "temperature_2m_min": min(temps),
                    "precipitation_probability_max": round(max(x["prob"] or [0])),
                    "wind_gusts_10m_max": max(x["gust"] or [0]), "uv_index_max": max(x["uv"] or [0])})
    return out


def numero(s):
    m = re.search(r"-?\d+(?:[.,]\d+)?", s or "")
    return float(m.group().replace(",", ".")) if m else None


def rio_concordia():
    """Lee la fila de CONCORDIA (río Uruguay) en la tabla de alturas de Prefectura."""
    html = bajar(PREFECTURA, timeout=45).decode("utf-8", "ignore")
    for fila in re.findall(r"<tr[^>]*>(.*?)</tr>", html, flags=re.S | re.I):
        celdas = [re.sub(r"<[^>]+>|&nbsp;", " ", c).strip()
                  for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", fila, flags=re.S | re.I)]
        celdas = [re.sub(r"\s+", " ", c) for c in celdas]
        if not celdas or "CONCORDIA" not in sin_tildes(celdas[0]):
            continue
        texto = " | ".join(celdas)
        nums = [numero(c) for c in celdas[2:] if numero(c) is not None]
        fecha = re.search(r"\d{1,2}/\d{1,2}(?:/\d{2,4})?(?:\s+\d{1,2}:\d{2})?", texto)
        return {"altura": nums[0] if nums else None, "variacion": nums[1] if len(nums) > 1 else None,
                "fecha": fecha.group() if fecha else "", "fila": texto}
    return None


INA_PDF = "https://alerta.ina.gob.ar/ina/06-INFORMES/diario/pdf/reporte_diario_{}.pdf"


def ina_altura(fecha):
    """Altura de Concordia en el informe diario del INA de esa fecha (None si no hay informe)."""
    import io
    from pypdf import PdfReader
    try:
        pdf = bajar(INA_PDF.format(fecha.isoformat()), timeout=40, intentos=1)
    except Exception:
        return None
    texto = " ".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(pdf)).pages)
    m = re.search(r"Concordia\s+Uruguay\s+(\d+[.,]\d+)", texto)
    if not m:
        return None
    pers = re.search(r"Concordia\s+Uruguay\s+\d+[.,]\d+\D{0,6}11[.,]00\s+12[.,]50\s+([a-záéíóú/ ]+)", texto)
    return {"altura": float(m.group(1).replace(",", ".")),
            "perspectiva": re.sub(r"\s+", " ", pers.group(1)).strip() if pers else ""}


def rio_ina():
    hoy = datetime.now(AR).date()
    for atras in range(0, 4):  # el informe del día puede no estar publicado todavía a las 8:07
        f = hoy - timedelta(days=atras)
        a = ina_altura(f)
        if a:
            prev = None
            for extra in range(1, 4):
                prev = ina_altura(f - timedelta(days=extra))
                if prev:
                    break
            a["variacion"] = round(a["altura"] - prev["altura"], 2) if prev else None
            a["fecha"] = f.strftime("%d/%m/%Y")
            a["fuente"] = "INA"
            return a
    return None


def frases(hoy):
    out = []
    if hoy["temperature_2m_max"] >= 35:
        out.append("🥵 Día de calor: tomá agua y evitá el sol del mediodía.")
    if (hoy["precipitation_probability_max"] or 0) >= 60:
        out.append("☔ Hay probabilidad de lluvia: conviene llevar paraguas.")
    if (hoy["uv_index_max"] or 0) >= 8:
        out.append("🧴 Índice UV muy alto: protector solar y sombra entre las 11 y las 16.")
    return out


def armar_parte():
    hoy_d = datetime.now(AR)
    lineas = [f"🌤 PARTE DIARIO · {fecha_larga(hoy_d).capitalize()}", "(Etapa 1: solo para vos, no se publica)", ""]
    fuente_pron = "Open-Meteo"
    try:
        try:
            hoy, man = pronostico()
        except Exception:
            hoy, man = pronostico_met(); fuente_pron = "MET Norway"
        lineas += [
            f"Máxima {round(hoy['temperature_2m_max'])}° · mínima {round(hoy['temperature_2m_min'])}°",
            f"Pronóstico: {hoy.get('cielo') or CIELO.get(hoy.get('weather_code'), 'variable')}",
            f"Probabilidad de lluvia: {hoy['precipitation_probability_max']}% · ráfagas hasta {round(hoy['wind_gusts_10m_max'])} km/h",
            f"Índice UV: {round(hoy['uv_index_max'] or 0)}",
        ] + frases(hoy) + [
            "", f"Mañana (pronóstico): {man.get('cielo') or CIELO.get(man.get('weather_code'), 'variable')}, "
                f"{round(man['temperature_2m_max'])}°/{round(man['temperature_2m_min'])}°, "
                f"probabilidad de lluvia {man['precipitation_probability_max']}%",
        ]
    except Exception as e:
        lineas.append(f"⚠️ No se pudo obtener el pronóstico ({e}).")
    lineas.append("")
    try:
        r = None
        try:
            r = rio_ina()
        except Exception as e:
            print("INA no disponible:", e)
        if not r:
            r = rio_concordia()
            if r: r["fuente"] = "Prefectura Naval"
        if r and r["altura"] is not None:
            var = ""
            if r["variacion"] is not None:
                var = f" · {'subió' if r['variacion'] > 0 else 'bajó'} {abs(round(r['variacion'] * 100))} cm"
            falta = ALERTA_RIO - r["altura"]
            lineas += [f"🌊 Río Uruguay en Concordia: {r['altura']:.2f} m{var}".replace(".", ","),
                       f"Lectura: {r['fecha'] or 'sin fecha'} · a {falta:.2f} m de la alerta ({ALERTA_RIO:.2f} m)".replace(".", ",")
                       + (f" · perspectiva: {r['perspectiva']}" if r.get("perspectiva") else "")
                       + f" · fuente: {r.get('fuente', '')}"]
        else:
            lineas.append("🌊 Río: no encontré la altura de Concordia ni en el INA ni en Prefectura.")
    except Exception as e:
        lineas.append(f"🌊 Río: no se pudo leer Prefectura ({e}).")
    activas = leer("activas.json", {})
    lineas.append("")
    if activas:
        lineas.append("⚠️ Alertas vigentes:")
        lineas += [f"{v['color']} {v['titulo']} (hasta {hora(v['hasta'])})" for v in activas.values()]
    else:
        lineas.append("✅ Sin alertas del SMN para Concordia.")
    lineas += ["", f"Fuentes: pronóstico {fuente_pron} (de prueba; el objetivo es usar el SMN) · alertas SMN · río INA / Prefectura Naval"]
    return "\n".join(lineas)


# ---------- número de chat ----------
def responder_chat_id():
    """Responde a cada persona que le escribió /id al bot con su número de chat.
    El número va solo por Telegram a esa persona; no se imprime en los registros públicos."""
    ups = telegram("getUpdates", timeout=0).get("result", [])
    for u in ups:
        m = u.get("message") or {}
        if (m.get("text") or "").strip().lower() in ("/id", "/start"):
            telegram("sendMessage", chat_id=m["chat"]["id"],
                     text=f"Tu número de chat es: {m['chat']['id']}\n\nCopialo en GitHub → Settings → "
                          f"Secrets and variables → Actions → New repository secret, con el nombre TELEGRAM_CHAT_ID.")
    if ups:
        telegram("getUpdates", offset=ups[-1]["update_id"] + 1, timeout=0)
    print(f"Mensajes procesados: {len(ups)}")


if __name__ == "__main__":
    tarea = sys.argv[1] if len(sys.argv) > 1 else "alertas"
    if tarea == "alertas":
        revisar_alertas()
    elif tarea == "parte":
        texto = armar_parte()
        avisar_a_jorge(texto)
        print("Parte enviado.")
    elif tarea == "chatid":
        responder_chat_id()
    else:
        sys.exit(f"Tarea desconocida: {tarea}")
