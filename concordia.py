"""
Concordia en Datos - alertas del SMN y parte diario (Etapa 1)

Etapa 1: todo se envía SOLO al Telegram de Jorge. Todavía no publica nada en
Instagram ni en Facebook.

Uso:
    python concordia.py alertas   -> revisa el SMN (cada 15 minutos)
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
NIVEL = {"Moderate": ("amarilla", "🟡"), "Severe": ("naranja", "🟠"), "Extreme": ("roja", "🔴")}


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


def dentro(poligono, lat=LAT, lon=LON):
    """¿El punto cae dentro del polígono CAP ("lat,lon lat,lon ...")?"""
    p = [tuple(map(float, par.split(",")[:2])) for par in poligono.split()]
    adentro = False
    for (la1, lo1), (la2, lo2) in zip(p, p[1:] + p[:1]):
        if (lo1 > lon) != (lo2 > lon) and lat < (la2 - la1) * (lon - lo1) / (lo2 - lo1) + la1:
            adentro = not adentro
    return adentro


def contorno(poligono):
    """Contorno del SMN para el mapa del video, solo si toca la zona de Entre Ríos."""
    try:
        q = [[round(float(v), 3) for v in par.split(",")[:2]] for par in poligono.split()]
    except ValueError:
        return None
    la, lo = [v[0] for v in q], [v[1] for v in q]
    toca = q and max(la) > -34.2 and min(la) < -30.0 and max(lo) > -60.9 and min(lo) < -57.7
    return q if toca else None


def hora_utc(iso):
    """Los avisos a corto plazo del SMN dicen "-03:00", pero la hora viene en UTC (verificado el 22/12/2026)."""
    return datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).astimezone(AR).isoformat() if iso else iso


def leer_cap(xml_bytes, link):
    raiz = ET.fromstring(xml_bytes)
    g = lambda nodo, tag: (nodo.findtext(f"c:{tag}", default="", namespaces=CAP_NS) or "").strip()
    info = raiz.find("c:info", CAP_NS)
    if info is None:
        return None
    # las alertas comunes vienen sin nombre de zona: ahí se mira si Concordia cae dentro del mapa
    concordia = False
    for a in info.findall("c:area", CAP_NS):
        nombre = g(a, "areaDesc")
        if nombre:
            concordia = concordia or afecta_concordia(nombre)
        else:
            concordia = concordia or any(dentro(p.text or "") for p in a.findall("c:polygon", CAP_NS))
    titulo = g(info, "headline") or g(info, "event")
    t = sin_tildes(titulo)
    color = next((e for k, e in COLOR.items() if k in t), "⚠️")
    corto_plazo = "avisocortoplazo" in link or t.startswith("AVISO")
    nivel = NIVEL.get(g(info, "severity"))
    if not corto_plazo and nivel:
        titulo, color = f"Alerta {nivel[0]} por {g(info, 'event').lower()}", nivel[1]
    desde = g(info, "onset") or g(info, "effective") or g(raiz, "sent")
    hasta = g(info, "expires")
    if corto_plazo:  # las alertas comunes sí traen bien la hora local: esas no se tocan
        desde, hasta = hora_utc(desde), hora_utc(hasta)
    return {
        "id": g(raiz, "identifier"), "tipo": g(raiz, "msgType"), "titulo": titulo,
        "evento": g(info, "event"), "desde": desde,
        "hasta": hasta, "descripcion": g(info, "description"), "consejos": g(info, "instruction"), "severidad": g(info, "severity"),
        "emitida": g(raiz, "sent"),
        "poligonos": [q for q in (contorno(p.text or "") for p in info.findall("c:area/c:polygon", CAP_NS)) if q],
        "concordia": concordia, "color": color,
        "corto_plazo": corto_plazo, "link": link,
    }


def bajar_varias(links, segundos=240):
    """Baja de a 8 a la vez y corta a los 4 minutos: lo leído se guarda y el resto queda para la próxima."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    links = sorted(links, key=lambda l: "avisocortoplazo" not in l)  # primero lo más urgente
    listas = {}
    ex = ThreadPoolExecutor(8)
    futuros = {ex.submit(bajar, l, 20): l for l in links}
    try:
        for f in as_completed(futuros, timeout=segundos):
            try:
                listas[futuros[f]] = f.result()
            except Exception as e:
                print("No se pudo bajar", futuros[f], e)
    except TimeoutError:
        print(f"Se acabó el tiempo: {len(listas)} de {len(links)} leídas")
    ex.shutdown(wait=False, cancel_futures=True)
    return listas


def guardar_texto(textos, a):
    """Guarda el texto oficial (sin repetir) para preparar el formato de los videos con casos reales."""
    previo = next((t for t in textos if t["titulo"] == a["titulo"] and t["descripcion"] == a["descripcion"]), None)
    if previo:
        previo["concordia"] = previo["concordia"] or a["concordia"]
        return
    textos.append({k: a[k] for k in ("titulo", "evento", "severidad", "desde", "hasta", "descripcion", "consejos",
                                     "corto_plazo", "concordia", "link")})


def pedir_video(a, leidas):
    """Anota la alerta para hacerle un video. Hace otro solo si sube de nivel o si cambia 3 horas o más el horario."""
    v = leer("videos.json", {"cola": [], "hechos": [], "preguntas": [], "gasto": {}})
    orden = {"Moderate": 1, "Severe": 2, "Extreme": 3}
    h = lambda x: datetime.fromisoformat(x)
    ahora = datetime.now(AR)
    v["hechos"] = [x for x in v["hechos"] if h(x["hasta"]) > ahora]
    for x in v["hechos"]:
        cambio = max(abs((h(x[k]) - h(a[k])).total_seconds()) for k in ("desde", "hasta"))
        if x["evento"] == a["evento"] and cambio < 3 * 3600 and orden.get(a["severidad"], 0) <= orden.get(x["severidad"], 0):
            return
    # el SMN reparte una misma alerta en varios archivos, uno por zona: se juntan todos los contornos
    iguales = [b for b in leidas if all(b[k] == a[k] for k in ("titulo", "desde", "hasta"))]
    zonas = [q for b in iguales for q in b["poligonos"]]
    d = {k: a[k] for k in ("titulo", "evento", "severidad", "desde", "hasta", "emitida", "descripcion", "consejos")}
    v["cola"].append({**d, "poligonos": [q for i, q in enumerate(zonas) if q not in zonas[:i]]})
    v["hechos"].append({k: a[k] for k in ("evento", "severidad", "desde", "hasta")})
    guardar("videos.json", v)


def video_de_prueba():
    """Pone en la cola un video marcado PRUEBA, con datos de ejemplo, para revisar la voz y el tiempo que tarda."""
    v = leer("videos.json", {"cola": [], "hechos": [], "preguntas": [], "gasto": {}})
    d = (datetime.now(AR) + timedelta(days=1)).replace(hour=15, minute=0, second=0, microsecond=0)
    v["cola"].append({
        "titulo": "PRUEBA", "prueba": True, "evento": "Tormentas", "severidad": "Moderate",
        "emitida": datetime.now(AR).isoformat(), "desde": d.isoformat(), "hasta": (d + timedelta(hours=9)).isoformat(),
        "descripcion": "Ocasional caída de granizo, ráfagas que pueden superar los 70 km/h. Se esperan valores de "
                       "precipitación acumulada entre 30 y 60 mm, que pueden ser superados en forma puntual.",
        "consejos": "Evitá salir. Retirá o asegurá objetos que puedan ser arrastrados por el viento.",
        "poligonos": [[[-30.9, -58.6], [-30.9, -57.6], [-31.9, -57.6], [-31.9, -58.6]]]})
    guardar("videos.json", v)


def familia(link):
    """('20261229214111', 'Viento_Patagonia') a partir del nombre del archivo del SMN."""
    m = re.search(r"CAP_(\d+)_(.+?)_alertas", link)
    return (m.group(1), m.group(2)) if m else ("", "")


def reemplazada(link, links):
    """¿El archivo ya no figura en la lista del SMN, o hay una emisión más nueva del mismo fenómeno y región?"""
    if link not in links:
        return True
    emision, fam = familia(link)
    return bool(fam) and any(f == fam and e > emision for e, f in map(familia, links))


def revisar_alertas():
    vistas = set(leer("vistas.json", []))
    activas = leer("activas.json", {})
    salud = leer("smn.json", {"fallos": 0, "avisado": False})
    try:
        rss = ET.fromstring(bajar(FEED_SMN))
    except Exception as e:
        # el SMN a veces devuelve una página de error: no cortamos, probamos en 15 minutos
        salud["fallos"] = salud.get("fallos", 0) + 1
        salud.setdefault("desde", datetime.now(AR).isoformat(timespec="minutes"))
        print(f"El SMN no respondió bien ({salud['fallos']} seguidas): {e}")
        if salud["fallos"] >= 4 and not salud.get("avisado"):
            avisar_a_jorge(f"⚠️ Caudal 7: no puedo leer las alertas del SMN desde el {hora(salud['desde'])}. "
                           "Mientras tanto, miralas en smn.gob.ar. Sigo probando y te aviso cuando vuelva.")
            salud["avisado"] = True
        guardar("smn.json", salud)
        return
    if salud.get("avisado"):
        avisar_a_jorge("✅ Caudal 7: volví a leer las alertas del SMN con normalidad.")
    if salud.get("fallos") or salud.get("avisado"):
        guardar("smn.json", {"fallos": 0, "avisado": False})
    links = list(dict.fromkeys(l for l in ((i.findtext("link") or "").strip() for i in rss.iter("item")) if l))
    pendientes = [l for l in links if l not in vistas]
    leidas = bajar_varias(pendientes)
    completo = len(leidas) == len(pendientes)
    ahora = datetime.now(AR)
    nuevas, vigentes = 0, {}
    textos = leer("textos.json", [])
    comunes, para_video = [], []
    for link in pendientes:
        if link not in leidas:
            continue  # se reintenta en la próxima vuelta
        try:
            a = leer_cap(leidas[link], link)
        except Exception as e:  # un archivo roto no frena al resto
            print("No se pudo leer", link, e)
            completo = False
            continue
        vistas.add(link)
        if not a:
            continue
        guardar_texto(textos, a)
        if not a["corto_plazo"] and a["tipo"] != "Cancel":
            comunes.append(a)
        if not a["concordia"]:
            continue
        # el SMN repite la misma alerta común en varios archivos y la reemite varias veces por día
        clave = a["id"] if a["corto_plazo"] else f"{a['titulo']}|{a['hasta']}"
        if a["tipo"] == "Cancel":
            if activas.pop(clave, None) or a["corto_plazo"]:
                avisar_a_jorge(f"✅ El SMN levantó: {a['titulo']} (Concordia).\nFuente: SMN")
            continue
        if a["hasta"] and datetime.fromisoformat(a["hasta"]) < ahora:
            continue
        if not a["corto_plazo"]:
            vigentes[clave] = a["titulo"]
        if clave in activas:
            activas[clave].update(link=link, ausente=0)  # la misma alerta, emitida de nuevo: no se repite el aviso
            continue
        nuevas += 1
        if not a["corto_plazo"]:
            para_video.append(a)
        if a["corto_plazo"]:
            encabezado = f"{a['color']} AVISO A CORTO PLAZO · Concordia\n(Este tipo NO se publicaría solo: necesita tu aprobación)"
        else:
            encabezado = f"{a['color']} ALERTA PARA CONCORDIA\n(Si corresponde un video nuevo, te lo mando en unos minutos)"
        avisar_a_jorge(
            f"{encabezado}\n\n{a['titulo']}\n"
            f"Desde: {hora(a['desde'])}\nHasta: {hora(a['hasta'])}\n\n"
            f"Fuente: Servicio Meteorológico Nacional\n{a['link']}"
        )
        activas[clave] = {"titulo": a["titulo"], "hasta": a["hasta"], "color": a["color"], "comun": not a["corto_plazo"],
                          "link": link, "ausente": 0}
    for a in para_video:
        pedir_video(a, comunes)
    # Una alerta común se da por levantada solo si el SMN la reemplazó y Concordia falta en DOS lecturas
    # completas seguidas: a veces sube los archivos de a partes y con una sola lectura sería un falso aviso.
    if completo:
        for k, v in list(activas.items()):
            if not v.get("comun") or k in vigentes or datetime.fromisoformat(v["hasta"]) < ahora:
                continue
            if not reemplazada(v.get("link", ""), links):
                v["ausente"] = 0
                continue
            v["ausente"] = v.get("ausente", 0) + 1
            if v["ausente"] >= 2:
                activas.pop(k)
                if v["titulo"] not in [x["titulo"] for x in activas.values()]:
                    siguen = [f"{x['color']} {x['titulo']}" for x in activas.values()]
                    avisar_a_jorge((f"🔄 El SMN cambió la situación: ya no figura {v['titulo']}, pero OJO, sigue vigente:\n" + "\n".join(siguen)
                                    if siguen else f"✅ El SMN ya no incluye a Concordia en: {v['titulo']}.") + "\nFuente: SMN")
    # alertas que vencieron
    for k, v in list(activas.items()):
        if v.get("hasta") and datetime.fromisoformat(v["hasta"]) < ahora:
            avisar_a_jorge(f"✅ Terminó: {v['titulo']} (Concordia).\nFuente: SMN")
            activas.pop(k)
    guardar("vistas.json", sorted(vistas & set(links)))
    # las de Concordia se conservan más; del resto del país alcanza con los últimos ejemplos
    guardar("textos.json", [t for t in textos if t["concordia"]][-100:] + [t for t in textos if not t["concordia"]][-60:])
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
                cm = round(r["variacion"] * 100)
                var = f" · {'subió' if cm > 0 else 'bajó'} {abs(cm)} cm" if cm else " · sin cambios"
            falta = ALERTA_RIO - r["altura"]
            if r["altura"] >= EVACUACION_RIO:
                nivel = f"🔴 está en nivel de evacuación ({EVACUACION_RIO:.2f} m)"
            elif falta <= 0:
                nivel = f"🟠 está en nivel de alerta ({ALERTA_RIO:.2f} m)" + (f", {-falta:.2f} m por encima" if falta < 0 else "")
            else:
                nivel = f"a {falta:.2f} m de la alerta ({ALERTA_RIO:.2f} m)"
            lineas += [f"🌊 Río Uruguay en Concordia: {r['altura']:.2f} m{var}".replace(".", ","),
                       f"Lectura: {r['fecha'] or 'sin fecha'} · {nivel}".replace(".", ",")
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
# ---------------------------------------------------------------------------
# Trámix 6: vencimientos de impuestos provinciales (ATER)
# ---------------------------------------------------------------------------
ATER_URL = "https://entrerios.gov.ar/vencimientos/"
ATER_PANELES = {"panel-inmobiliario": "Inmobiliario Urbano", "panel-automotor": "Automotor",
                "panel-rural": "Inmobiliario Rural"}
AVISO_DIAS = 5   # cuántos días antes del vencimiento te llega el borrador


def leer_ater(html):
    """Devuelve (año, lista de vencimientos) leyendo la página de ATER."""
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(s):
            super().__init__(); s.pila = []; s.panel = None; s.prof_panel = None
            s.items = []; s.cur = None; s.campo = None; s.chip = None
        def handle_starttag(s, tag, attrs):
            a = dict(attrs); cls = (a.get("class") or "").split()
            s.pila.append(tag)
            if a.get("id") in ATER_PANELES:
                s.panel = ATER_PANELES[a["id"]]; s.prof_panel = len(s.pila)
            if not s.panel:
                return
            if "due-card" in cls or "installment-item" in cls:
                s.cur = {"impuesto": s.panel, "concepto": "", "mes": "", "fechas": []}; s.items.append(s.cur)
            for k, campo in [("due-card-label", "concepto"), ("installment-name", "concepto"),
                             ("installment-month", "mes")]:
                if k in cls: s.campo = campo
            if "due-row" in cls or "installment-date-chip" in cls:
                s.chip = {"grupo": "", "dia": ""}
                if s.cur is not None: s.cur["fechas"].append(s.chip)
            if "due-digit-badge" in cls or (tag == "small" and s.chip is not None): s.campo = "grupo"
            if "due-date-highlight" in cls: s.campo = "dia"
            if "installment-date-chip" in cls: s.campo = "dia"
        def handle_endtag(s, tag):
            if s.pila: s.pila.pop()
            if s.prof_panel and len(s.pila) < s.prof_panel:
                s.panel = None; s.prof_panel = None
            # en las cuotas, la fecha viene después del <small> con la terminación
            s.campo = "dia" if (tag == "small" and s.chip is not None and not s.chip["dia"]) else None
        def handle_data(s, d):
            d = d.strip()
            if not d or not s.campo: return
            if s.campo in ("grupo", "dia"):
                if s.chip is not None and not s.chip[s.campo]: s.chip[s.campo] = d
            elif s.cur is not None and not s.cur[s.campo]:
                s.cur[s.campo] = d

    p = P(); p.feed(html)
    m = re.search(r"calendario\s+(\d{4})", html, re.I)
    anio = int(m.group(1)) if m else datetime.now(AR).year
    venc = []
    for it in p.items:
        for f in it["fechas"]:
            d = a_fecha(f["dia"], anio)
            if not d: continue
            grupo = re.sub(r"\s+al\s+", " a ", f["grupo"]).strip()
            concepto = it["concepto"] + (f" ({it['mes']})" if it["mes"] else "")
            venc.append({"impuesto": it["impuesto"], "concepto": concepto, "grupo": grupo,
                         "fecha": d.isoformat()})
    return anio, venc


def a_fecha(texto, anio):
    texto = texto.strip().lower()
    m = re.match(r"(\d{1,2})/(\d{1,2})", texto)
    if m:
        dia, mes = int(m.group(1)), int(m.group(2))
    else:
        m = re.match(r"(\d{1,2}) de (\w+)", texto)
        if not m or m.group(2) not in MESES: return None
        dia, mes = int(m.group(1)), MESES.index(m.group(2)) + 1
    try:
        return datetime(anio, mes, dia).date()
    except ValueError:
        return None


def clave(v):
    return f"{v['impuesto']}|{v['concepto']}|{v['grupo']}"


def revisar_vencimientos():
    estado = leer("tramix.json", {"anio": None, "venc": {}, "avisados": [], "error": False})
    try:
        html = bajar(ATER_URL, timeout=40).decode("utf-8", "replace")
        anio, venc = leer_ater(html)
    except Exception as e:
        if not estado.get("error"):
            avisar_a_jorge(f"🟠 Trámix 6: no pude leer la página de vencimientos de ATER ({e}). Vuelvo a probar mañana.")
            estado["error"] = True; guardar("tramix.json", estado)
        print("Error leyendo ATER:", e); return
    if not venc:
        if not estado.get("error"):
            avisar_a_jorge("🟠 Trámix 6: la página de vencimientos de ATER cambió de formato y no encuentro las fechas. Hay que revisar el programa.\n" + ATER_URL)
            estado["error"] = True; guardar("tramix.json", estado)
        print("Sin vencimientos leídos."); return
    estado["error"] = False
    actuales = {clave(v): v for v in venc}
    previos = estado.get("venc", {})

    if estado.get("anio") and anio != estado["anio"]:
        lineas = [f"🟠 Trámix 6: ATER publicó el calendario {anio}.", ""]
        for v in sorted(venc, key=lambda x: x["fecha"]):
            d = datetime.fromisoformat(v["fecha"])
            lineas.append(f"• {v['impuesto']} – {v['concepto']} – terminación {v['grupo']}: {d.day}/{d.month}")
        lineas += ["", f"Fuente: ATER – {ATER_URL}", "Antes de cada vencimiento te mando la noticia con el guion."]
        avisar_a_jorge("\n".join(lineas))
    elif previos:
        cambios = []
        for k, v in actuales.items():
            if k in previos and previos[k]["fecha"] != v["fecha"]:
                a = datetime.fromisoformat(previos[k]["fecha"]); b = datetime.fromisoformat(v["fecha"])
                cambios.append(f"• {v['impuesto']} – {v['concepto']} – terminación {v['grupo']}: "
                               f"antes {a.day}/{a.month}, ahora {b.day}/{b.month}")
        if cambios:
            avisar_a_jorge("🟠 Trámix 6: ATER cambió fechas de vencimiento (posible prórroga).\n\n"
                           + "\n".join(cambios) + f"\n\nFuente: ATER – {ATER_URL}\nConviene confirmar con la resolución oficial antes de publicar.")

    hoy = datetime.now(AR).date()
    if not estado.get("anio"):
        futuras = sorted(datetime.fromisoformat(v["fecha"]).date() for v in venc
                         if datetime.fromisoformat(v["fecha"]).date() >= hoy)
        prox = f"el próximo es el {futuras[0].day}/{futuras[0].month}" if futuras else \
            f"ya pasaron todos los de {anio}; aviso apenas ATER publique el calendario {anio + 1}"
        avisar_a_jorge(f"🟠 Trámix 6 activo. Leí {len(venc)} fechas del calendario {anio} de ATER: {prox}. "
                       f"Reviso todos los días a las 10:07 y te aviso {AVISO_DIAS} días antes de cada vencimiento, "
                       "si hay prórrogas o si sale el calendario nuevo.")
    estado.update({"anio": anio, "venc": actuales})
    guardar("tramix.json", estado)
    print(f"ATER {anio}: {len(venc)} fechas leídas.")


# ---------- noticia y guion para que Jorge autorice (río y vencimientos) ----------
# Hay un solo guion esperando respuesta por vez, así el SI nunca es confuso. El río tiene prioridad.
VACIO_VIDEOS = {"cola": [], "hechos": [], "preguntas": [], "gasto": {}}


AQUI = os.path.dirname(os.path.abspath(__file__))


def guion_rio():
    sys.path.insert(0, os.path.join(AQUI, "video"))
    import guion_rio as g
    return g


def guion_tramite():
    sys.path.insert(0, os.path.join(AQUI, "video"))
    import guion_tramite as g
    return g


def esperando():
    """El guion que todavía espera respuesta, o None si no hay o ya es viejo."""
    p = leer("pendiente.json", {})
    return p if p and datetime.now(AR).timestamp() - p["creada"] < 23 * 3600 else None


def dejar_pendiente(P, clase, prueba, marca=""):
    guardar("pendiente.json", {"clase": clase, "marca": marca, "plan": P, "prueba": prueba,
                               "creada": int(datetime.now(AR).timestamp())})


def proponer_vencimiento(hoy=None):
    """Hasta 5 días antes de cada vencimiento de ATER o de la Municipalidad, manda la noticia con el guion. Uno por día."""
    g = guion_tramite()
    hoy = hoy or datetime.now(AR).date()
    with open(os.path.join(AQUI, "vencimientos_municipales.json"), encoding="utf-8") as f:
        muni = json.load(f)
    est = leer("vencimientos.json", {"avisados": []})
    ultima = max(v["primero"] for v in muni["inmobiliaria"])
    if (datetime.fromisoformat(ultima).date() - hoy).days < 20 and est.get("falta") != ultima:
        avisar_a_jorge("🟠 Trámix 6: se terminan las fechas municipales que tengo cargadas. Hay que pedirle a Claude que sume el calendario nuevo.")
        est["falta"] = ultima; guardar("vencimientos.json", est)
    v = g.proximo(g.juntar(leer("tramix.json", {}).get("venc", {}).values(), muni), hoy, est["avisados"], AVISO_DIAS)
    if not v:
        print("Vencimientos: ninguno en los próximos días."); return
    if esperando():
        print("Vencimientos: hay otro guion esperando respuesta, se prueba mañana."); return
    P = g.armar(v, leer("videos.json", VACIO_VIDEOS).get("preguntas", []))
    avisar_a_jorge(g.mensaje(P, ATER_URL if v["clase"] == "ater" else v.get("fuente", muni["fuente"])))
    dejar_pendiente(P, "tramite", False, g.marca(v))
    est["avisados"] = (est["avisados"] + [g.marca(v)])[-60:]
    guardar("vencimientos.json", est)
    print("Vencimientos: propuesta enviada,", g.marca(v))


def prueba_vencimiento():
    g = guion_tramite()
    P = g.armar({"clase": "ater", "impuesto": "Automotor", "cuota": "cuota 2", "anual": False, "primero": "2026-05-15",
                 "grupos": [("2026-05-15", "0 a 4"), ("2026-05-18", "5 a 9")]})
    avisar_a_jorge(g.mensaje(P, ATER_URL, True))
    dejar_pendiente(P, "tramite", True)


def medir_rio():
    try:
        r = rio_ina()
    except Exception as e:
        print("INA no disponible:", e); r = None
    if not r:
        r = rio_concordia()
        if r: r["fuente"] = "Prefectura Naval"
    return r if r and r["altura"] is not None else None


def proponer_rio(r, caso, prueba=False):
    """Le manda a Jorge la noticia con el guion. El video queda esperando su respuesta."""
    g = guion_rio()
    P = g.armar(r, caso, leer("videos.json", VACIO_VIDEOS).get("preguntas", []))
    avisar_a_jorge(g.mensaje(P, prueba))
    otro = esperando()
    if otro and otro.get("marca"):  # el río es más urgente: el vencimiento se vuelve a mandar otro día
        v = leer("vencimientos.json", {"avisados": []})
        v["avisados"] = [x for x in v["avisados"] if x != otro["marca"]]
        guardar("vencimientos.json", v)
        avisar_a_jorge("☝️ El guion del vencimiento queda para después: ahora contestá solo por el río.")
    dejar_pendiente(P, "rio", prueba)


def revisar_rio(r=None):
    """Una vez por día, después del parte. Solo escribe si el río cambia de nivel (o 50 cm estando en alerta)."""
    r = r or medir_rio()
    if not r:
        print("Río: sin medición, no se propone nada."); return
    if r.get("fuente") == "INA" and (datetime.now(AR).date() - datetime.strptime(r["fecha"], "%d/%m/%Y").date()).days > 1:
        print("Río: la medición es vieja, no se propone nada."); return
    est = leer("rio.json", {})
    if not 0 < r["altura"] < 19 or abs(r.get("variacion") or 0) > 3:
        avisar_a_jorge(f"🌊 La medición del río parece un error ({r['altura']} m). No armé la noticia: conviene mirarla a mano."); return
    caso, nivel = guion_rio().decidir(r["altura"], est.get("nivel", 0), est.get("avisada"))
    if caso:
        proponer_rio(r, caso)
        est = leer("rio.json", {})
        est["avisada"] = r["altura"]
    est["nivel"] = nivel
    guardar("rio.json", est)
    print(f"Río: {r['altura']} m, nivel {nivel}, {'propuesta enviada' if caso else 'sin novedad'}.")


def atender_respuestas():
    """Lee el SI o el NO de Jorge. Solo cuenta su chat, y solo si hay un guion esperando."""
    pen = leer("pendiente.json", {})
    if not pen:
        return
    chat = re.sub(r"[^0-9-]", "", os.environ.get("TELEGRAM_CHAT_ID", ""))
    dijo, ultimo = None, None
    for u in telegram("getUpdates", timeout=0).get("result", []):
        ultimo = u["update_id"]
        m = u.get("message") or {}
        if not chat or str((m.get("chat") or {}).get("id")) != chat or m.get("date", 0) < pen["creada"]:
            continue
        t = re.match(r"(SI|NO)\W*$", sin_tildes(m.get("text") or "").strip())
        if t: dijo = t.group(1)
    if not dijo and datetime.now(AR).timestamp() - pen["creada"] > 24 * 3600:
        dijo = "VENCIDO"
    if dijo:
        guardar("pendiente.json", {})
        rio = pen["clase"] == "rio"; que = "del río" if rio else "del vencimiento"
        if dijo == "SI":
            v = leer("videos.json", VACIO_VIDEOS)
            v["cola"].append({"titulo": "Río Uruguay" if rio else "Vencimiento", "tipo": pen["clase"], "plan": pen["plan"], "prueba": pen["prueba"]})
            guardar("videos.json", v)
        avisar_a_jorge({"SI": f"✅ Autorizado. Estoy armando el video {que}: te llega en unos minutos.",
                        "NO": "👌 Descartado. No se hace el video.",
                        "VENCIDO": f"⌛ Pasaron 24 horas sin respuesta: descarté el guion {que}."}[dijo])
        print("Respuesta sobre el guion:", dijo)
    if ultimo is not None:
        telegram("getUpdates", offset=ultimo + 1, timeout=0)


def sin_frenar(f):
    """Lo demás nunca puede frenar las alertas ni el parte."""
    try:
        f()
    except (Exception, SystemExit) as e:
        print(f"Falló {f.__name__}: {type(e).__name__}")


def prueba_rio():
    proponer_rio({"altura": 11.04, "variacion": .18, "perspectiva": "", "fuente": "INA",
                  "fecha": datetime.now(AR).strftime("%d/%m/%Y")}, "alerta", prueba=True)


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
        sin_frenar(atender_respuestas)
        revisar_alertas()
    elif tarea == "parte":
        texto = armar_parte()
        avisar_a_jorge(texto)
        print("Parte enviado.")
        sin_frenar(revisar_rio)
    elif tarea == "tramix":
        sin_frenar(revisar_vencimientos)
        proponer_vencimiento()
    elif tarea == "prueba_vencimiento":
        prueba_vencimiento()
    elif tarea == "prueba_video":
        video_de_prueba()
    elif tarea == "prueba_rio":
        prueba_rio()
    elif tarea == "chatid":
        responder_chat_id()
    else:
        sys.exit(f"Tarea desconocida: {tarea}")
