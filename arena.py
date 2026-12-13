# -*- coding: utf-8 -*-
"""
ARENA DE BOTS QUE EVOLUCIONAN  (dinero SIMULADO, precios REALES)
-----------------------------------------------------------------
- Precios reales (velas de 1 hora) de 30 activos: 12 ETFs y 12 empresas de EE.UU. (Yahoo Finance, solo en
  horario de bolsa) y 6 criptos (Binance, 24/7). No se conecta a ninguna cuenta ni usa claves.
- Los bots pueden comprar y/o APOSTAR A LA BAJA (venta en corto, pagando 0.01% cada 8 h de financiamiento).
- Cada bot empieza con $10,000 simulados. Comisión 0.10% + deslizamiento 0.05% por operación. Sin apalancamiento.

Dos tipos de bots:
  * FIJOS (controles): siempre operan igual. Sirven de vara de medir.
  * EVOLUTIVOS: tienen una "skill" (su ADN: señal de entrada/salida, filtro, stop, toma de ganancia,
    tamaño y monedas). Cada día PRACTICAN variaciones de su skill sobre la última semana de datos y
    solo adoptan una si mejora en la práctica Y en una validación con los 2 días más recientes.

Calidad de vida:
  * Nivel según su dinero vs. $10,000: Magnate (+10%), Acomodado, Clase media, Apretado, En crisis.
  * Más nivel = más intentos de práctica al día (aprende más rápido).
  * Si cae a -80% MUERE: vende todo y deja de operar (aguanta mucho para poder ser agresivo).
  * 24 h después nace en su lugar un HIJO del mejor bot evolutivo vivo (copia + mutación) con $10,000.

Uso:
  python arena.py              -> actualiza la arena en vivo y regenera tablero.html
  python arena.py --prueba 21  -> corre la arena sobre los últimos 21 días (archivos prueba_*)
  python arena.py --reiniciar  -> empieza la arena en vivo de cero
"""
import copy, json, math, os, random, sys, time, urllib.request
from datetime import datetime, timezone, timedelta

# ---------------------------- CONFIGURACIÓN ----------------------------
CARPETA   = os.path.dirname(os.path.abspath(__file__))
# Universo: mayoría empresas y ETFs de EE.UU. (horario de bolsa) + 6 criptos (24/7)
ETFS      = ["SPY", "QQQ", "IWM", "DIA", "EWW", "GLD", "TLT", "XLE", "XLF", "XLK", "XLV", "IBIT"]
EMPRESAS  = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "JPM", "XOM", "WMT", "AMD", "NFLX"]
CRIPTO    = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT"]
MONEDAS   = ETFS + EMPRESAS + CRIPTO          # (se llama MONEDAS por historia; son todos los activos)
COSTO_CORTO_ANUAL = {"cripto": 0.1095, "bolsa": 0.03}   # apostar a la baja: ~0.01% c/8 h en cripto, 3% anual en bolsa
YAHOO     = "https://query1.finance.yahoo.com/v8/finance/chart/"
HORA_MS   = 3600 * 1000
CAPITAL   = 10000.0
# Costos por operación. La cuenta de Patrick no cobra comisión en bolsa (desde 13-dic-2026); queda el diferencial de precio.
COMISION_M = {"bolsa": 0.0,    "cripto": 0.0010}
DESLIZ_M   = {"bolsa": 0.0002, "cripto": 0.0005}
def costos(s):
    m = "cripto" if s in CRIPTO else "bolsa"
    return COMISION_M[m], DESLIZ_M[m]
MULTA     = 0.0005               # multa por flojo: 0.05% de su dinero...
MULTA_H   = 3                    # ...cada 3 horas seguidas sin operar (solo cuentan horas con su mercado abierto)
# Hambre y ambición (solo bots evolutivos del juego; el examen y la práctica no las usan)
AMBICION_META = {1: 0.03, 2: 0.06, 3: 0.10, 4: 0.15, 5: 0.20}   # meta personal del mes según sus estrellas
HAMBRE_SUBE = {"bolsa": 2.5, "cripto": 0.8}   # puntos por hora con su mercado abierto (la bolsa abre menos horas)
HAMBRE_DESESPERA = 70                          # desde aquí apuesta 30% más fuerte
HAMBRE_EMERGENCIA_H = 48                       # horas en 100 antes de pagar comida de emergencia
COMIDA = 0.002                                 # 0.2% de su dinero por día de comida de emergencia
MULTAS_ACTIVAS = True            # el examen las apaga: la multa es regla del juego, no un costo real
# Carrera de premios: cada medalla es para el PRIMER bot evolutivo que llegue a la meta (no son dinero)
PREMIOS   = [{"id": "bronce", "nombre": "bronce", "meta": 1.05, "sin_multa_d": 3, "doble_d": 0, "hijo": False, "estatua": False},
             {"id": "plata", "nombre": "plata", "meta": 1.10, "sin_multa_d": 5, "doble_d": 7, "hijo": False, "estatua": False},
             {"id": "oro", "nombre": "oro", "meta": 1.20, "sin_multa_d": 7, "doble_d": 7, "hijo": True, "estatua": True},
             {"id": "diamante", "nombre": "diamante", "meta": 1.50, "sin_multa_d": 14, "doble_d": 14, "hijo": True, "estatua": True}]
MIN_PARA_EXPULSAR = 6            # la expulsión semanal solo ocurre si quedan al menos 6 evolutivos vivos
PROTEGIDO_H = 72                 # los recién nacidos no pueden ser expulsados en sus primeras 72 h
COPIAS    = 3                    # intentos diarios de copiarle algo a un bot que va mejor
MUERTE    = 0.20                 # muere al llegar a -80% (le queda 20% de su capital)
LUTO_H    = 24                   # horas entre una muerte y el nacimiento del reemplazo
PRACTICA_H = 168                 # la práctica usa la última semana...
VALIDA_H   = 48                  # ...de la cual los últimos 2 días son validación
INTENTOS  = {"Magnate": 16, "Acomodado": 12, "Clase media": 8, "Apretado": 5, "En crisis": 3, "En la calle": 2, "Terapia intensiva": 2}
MERIDA    = timezone(timedelta(hours=-6))
FIN_MS    = int(datetime(2027, 1, 2, 23, 59, tzinfo=MERIDA).timestamp() * 1000)
API       = "https://data-api.binance.vision/api/v3/klines"

NIVELES = [(1.10, "Magnate"), (1.03, "Acomodado"), (0.97, "Clase media"), (0.90, "Apretado"),
           (0.70, "En crisis"), (0.45, "En la calle"), (0.0, "Terapia intensiva")]

# ---------------------------- DATOS DE MERCADO ----------------------------
# Cripto: Binance (24/7). Acciones y ETFs: Yahoo Finance (solo horario de bolsa de EE.UU.).
# El "reloj" de la arena es de 24 horas (el de cripto). Cada activo guarda SUS propias velas; en cada hora del
# reloj se sabe cuál fue su última vela cerrada (idx) y si acaba de cerrar una nueva (nuevo = se puede operar).
def _get(url, encabezados=None):
    for intento in range(3):
        try:
            req = urllib.request.Request(url, headers=encabezados or {"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode())
        except Exception:
            if intento == 2: raise
            time.sleep(3)

def bajar_velas(simbolo, total=2000):
    """Cripto: ~2000 velas de 1h de Binance. Solo velas ya cerradas."""
    filas, fin = [], None
    while len(filas) < total:
        url = "%s?symbol=%s&interval=1h&limit=1000" % (API, simbolo) + ("&endTime=%d" % fin if fin else "")
        pagina = _get(url)
        if not pagina: break
        filas = pagina + filas
        fin = int(pagina[0][0]) - 1
        if len(pagina) < 1000: break
    ahora = int(time.time() * 1000)
    vistas, velas = set(), []
    for f in filas:
        t = int(f[0])
        if t in vistas or int(f[6]) >= ahora: continue
        vistas.add(t); velas.append((t, float(f[2]), float(f[3]), float(f[4])))
    return sorted(velas)

def bajar_rango_binance(simbolo, ini, fin):
    velas, desde = [], ini
    while desde <= fin:
        pagina = _get("%s?symbol=%s&interval=1h&limit=1000&startTime=%d&endTime=%d" % (API, simbolo, desde, fin))
        if not pagina: break
        velas += [(int(f[0]), float(f[2]), float(f[3]), float(f[4])) for f in pagina]
        desde = int(pagina[-1][0]) + HORA_MS
        if len(pagina) < 1000: break
    return velas

def bajar_yahoo(simbolo, ini_ms, fin_ms):
    """Acciones/ETFs: velas de 1h de Yahoo Finance. La vela de 9:30-10:30 (hora de NY) se acomoda en la hora
    del reloj que empieza a las 10:00, que cierra a las 11:00: así nunca se usa un precio antes de tiempo."""
    url = "%s%s?interval=1h&period1=%d&period2=%d&includePrePost=false" % (YAHOO, simbolo, ini_ms // 1000, fin_ms // 1000)
    r = _get(url)["chart"]["result"][0]
    q = r["indicators"]["quote"][0]; velas = []
    for t, h, l, c in zip(r.get("timestamp", []), q["high"], q["low"], q["close"]):
        if c is None or h is None or l is None or (t - 1800) % 3600 != 0: continue   # descarta el "tick" de cierre
        velas.append(((t + 1800) * 1000, float(h), float(l), float(c)))
    time.sleep(0.2)
    return velas

def construir_D(series, reloj):
    D = {"t": reloj}
    for s in MONEDAS:
        v = sorted(series.get(s, []))
        tt = [x[0] for x in v]
        d = {"t": tt, "h": [x[1] for x in v], "l": [x[2] for x in v], "c": [x[3] for x in v],
             "idx": [], "nuevo": [], "bpd": 24 if s in CRIPTO else 7, "bpa": 8760 if s in CRIPTO else 1764}
        j, pos = -1, set(tt)
        for t in reloj:
            while j + 1 < len(tt) and tt[j + 1] <= t: j += 1
            d["idx"].append(j); d["nuevo"].append(t in pos)
        D[s] = d
    return D

def preparar_datos():
    series = {s: bajar_velas(s) for s in MONEDAS if s in CRIPTO}
    reloj = [v[0] for v in series["BTCUSDT"]]
    ini = reloj[0] - 120 * 24 * HORA_MS               # historia extra para indicadores de acciones
    for s in MONEDAS:
        if s not in CRIPTO:
            series[s] = [v for v in bajar_yahoo(s, ini, reloj[-1] + 2 * HORA_MS) if v[0] <= reloj[-1]]
    return construir_D(series, reloj)

def precios_en(D, i):
    """Último precio conocido de cada activo en la hora i del reloj (0 si aún no tiene historia)."""
    return {s: (D[s]["c"][D[s]["idx"][i]] if D[s]["idx"][i] >= 0 else 0.0) for s in MONEDAS}

def abierto(D, s, i):
    return D[s]["nuevo"][i]

def nombre_activo(s):
    return s.replace("USDT", "")

# ---------------------------- INDICADORES (sobre el índice i) ----------------------------
def sma(c, i, n):
    return sum(c[i - n + 1:i + 1]) / n if i >= n - 1 else None

def ema_serie(v, n):
    k, e, out = 2.0 / (n + 1), v[0], []
    for x in v:
        e = x * k + e * (1 - k); out.append(e)
    return out

def rsi(c, i, n):
    if i < n: return None
    sube = baja = 0.0
    for a, b in zip(c[i - n:i], c[i - n + 1:i + 1]):
        d = b - a; sube += max(d, 0); baja += max(-d, 0)
    return 100.0 if baja == 0 else 100 - 100 / (1 + sube / baja)

def volatilidad(c, i, n, anual=8760):
    if i < n + 1: return None
    r = [c[k] / c[k - 1] - 1 for k in range(i - n + 1, i + 1)]
    m = sum(r) / n
    return math.sqrt(sum((x - m) ** 2 for x in r) / (n - 1)) * math.sqrt(anual)

# ---------------------------- EL ADN (SKILL) DE UN BOT EVOLUTIVO ----------------------------
# Rangos permitidos para cada parámetro (enteros = horas)
RANGOS = {
    "cruce_sma":   {"rapida": (4, 60), "lenta": (20, 240)},
    "rsi":         {"n": (5, 30), "bajo": (10, 45), "alto": (50, 85)},
    "bollinger":   {"n": (10, 60), "k": (1.0, 3.5)},
    "rompimiento": {"n_in": (12, 168), "n_out": (6, 96)},
    "macd":        {"rapida": (5, 20), "lenta": (18, 60), "senal": (4, 18)},
    "impulso":     {"n": (4, 96), "umbral": (0.005, 0.10)},
}
FILTROS = ["ninguno", "btc_tendencia", "tendencia_propia"]
VENTANAS_FILTRO = [24, 48, 72, 168, 336, 480]
DIRECCIONES = ["largo", "corto", "ambos"]     # solo compra / solo apuesta a la baja / las dos

def genoma(tipo, **p):
    return {"entrada": dict(tipo=tipo, **p), "filtro": {"tipo": "ninguno", "n": 168}, "direccion": "largo",
            "stop": None, "toma": None, "tamano": 0.10, "freno": False, "monedas": list(MONEDAS)}

def arreglar(g):
    e = g["entrada"]
    if e["tipo"] in ("cruce_sma", "macd"): e["lenta"] = max(e["lenta"], e["rapida"] + 5)
    if e["tipo"] == "rsi": e["alto"] = max(e["alto"], e["bajo"] + 10)
    g.setdefault("direccion", "largo")
    g["monedas"] = [s for s in MONEDAS if s in g["monedas"]] or [MONEDAS[0]]
    return g

def entrada_aleatoria(tipo, rng):
    e = {"tipo": tipo}
    for k, (lo, hi) in RANGOS[tipo].items():
        e[k] = rng.randint(lo, hi) if isinstance(lo, int) else round(rng.uniform(lo, hi), 3)
    return e

def genoma_aleatorio(rng):
    g = genoma("rsi", n=14, bajo=30, alto=55)
    g["entrada"] = entrada_aleatoria(rng.choice(list(RANGOS)), rng)
    g["direccion"] = rng.choice(DIRECCIONES)
    g["monedas"] = rng.sample(MONEDAS, rng.randint(2, len(MONEDAS)))
    for _ in range(3): g = mutar(g, rng, 1, permitir_cambio_tipo=False)
    return arreglar(g)

def mutar(g, rng, cambios=None, permitir_cambio_tipo=True):
    """Prueba y error: copia la skill y le cambia 1 o 2 cosas al azar."""
    g = copy.deepcopy(g); g.setdefault("direccion", "largo")
    for _ in range(cambios or rng.choice([1, 1, 2])):
        r = rng.random(); e = g["entrada"]
        if r < 0.40:                                   # ajustar un parámetro de la señal
            k = rng.choice(list(RANGOS[e["tipo"]])); lo, hi = RANGOS[e["tipo"]][k]
            v = e[k] * rng.uniform(0.7, 1.3)
            if isinstance(lo, int):
                v = int(round(v)); v = v if v != e[k] else e[k] + rng.choice([-1, 1])
                e[k] = max(lo, min(hi, v))
            else:
                e[k] = round(max(lo, min(hi, v)), 3)
        elif r < 0.49:
            g["filtro"] = {"tipo": rng.choice(FILTROS), "n": rng.choice(VENTANAS_FILTRO)}
        elif r < 0.57:
            g["direccion"] = rng.choice([d for d in DIRECCIONES if d != g["direccion"]])
        elif r < 0.65:
            g["stop"] = None if rng.random() < 0.25 else round(rng.uniform(0.02, 0.30), 3)
        elif r < 0.72:
            g["toma"] = None if rng.random() < 0.30 else round(rng.uniform(0.03, 0.30), 3)
        elif r < 0.81:
            g["tamano"] = round(max(0.05, min(1.00, g["tamano"] * rng.uniform(0.7, 1.4))), 3)   # hasta 100%: puede ir con todo
        elif r < 0.85:
            g["freno"] = not g["freno"]
        elif r < 0.95 or not permitir_cambio_tipo:
            s = rng.choice(MONEDAS)
            g["monedas"] = [m for m in g["monedas"] if m != s] if s in g["monedas"] else g["monedas"] + [s]
        else:                                           # a veces cambia de estrategia por completo
            g["entrada"] = entrada_aleatoria(rng.choice(list(RANGOS)), rng)
    return arreglar(g)

def describir(g):
    e = g["entrada"]; tp = e["tipo"]
    txt = {"cruce_sma": "Cruce de promedios %dh/%dh" % (e.get("rapida", 0), e.get("lenta", 0)),
           "rsi": "RSI %dh (niveles %d/%d)" % (e.get("n", 0), e.get("bajo", 0), e.get("alto", 0)),
           "bollinger": "Bollinger %dh x%.1f: busca extremos y sale al centro" % (e.get("n", 0), e.get("k", 0)),
           "rompimiento": "Rompimientos de %dh, sale con %dh" % (e.get("n_in", 0), e.get("n_out", 0)),
           "macd": "MACD %d/%d/%d" % (e.get("rapida", 0), e.get("lenta", 0), e.get("senal", 0)),
           "impulso": "Impulso: movimientos de %.1f%% en %dh" % (e.get("umbral", 0) * 100, e.get("n", 0))}[tp]
    txt += {"largo": " · solo compra", "corto": " · solo apuesta a la baja", "ambos": " · compra o apuesta a la baja"}[g.get("direccion", "largo")]
    f = g["filtro"]
    if f["tipo"] == "btc_tendencia": txt += " · a favor del mercado: SPY en bolsa, BTC en cripto (prom. %d velas)" % f["n"]
    if f["tipo"] == "tendencia_propia": txt += " · a favor de la tendencia del activo (prom. %d velas)" % f["n"]
    if g["stop"]: txt += " · stop %.1f%%" % (g["stop"] * 100)
    if g["toma"]: txt += " · toma ganancia %.1f%%" % (g["toma"] * 100)
    if g["freno"]: txt += " · se frena tras 2 pérdidas"
    txt += " · %.0f%% por posición" % (g["tamano"] * 100)
    txt += " · " + (", ".join(nombre_activo(s) for s in g["monedas"]) if len(g["monedas"]) < 9 else
                    "%d activos (%d de bolsa, %d cripto)" % (len(g["monedas"]), sum(1 for s in g["monedas"] if s not in CRIPTO),
                                                             sum(1 for s in g["monedas"] if s in CRIPTO)))
    return txt

def senal(g, D, i, s):
    """Señal para COMPRAR: 'entrar', 'salir' o None. (i = hora del reloj -> se usa la última vela del activo)"""
    i = D[s]["idx"][i]
    if i < 0: return None
    c, h, l = D[s]["c"], D[s]["h"], D[s]["l"]; e = g["entrada"]; tp = e["tipo"]
    if tp == "cruce_sma":
        a, b = sma(c, i, e["rapida"]), sma(c, i, e["lenta"])
        return None if b is None else ("entrar" if a > b else "salir")
    if tp == "rsi":
        x = rsi(c, i, e["n"])
        if x is None: return None
        return "entrar" if x < e["bajo"] else "salir" if x > e["alto"] else None
    if tp == "bollinger":
        n = e["n"]
        if i < n: return None
        w = c[i - n + 1:i + 1]; m = sum(w) / n; sd = math.sqrt(sum((x - m) ** 2 for x in w) / n)
        return "entrar" if c[i] < m - e["k"] * sd else "salir" if c[i] >= m else None
    if tp == "rompimiento":
        if i < max(e["n_in"], e["n_out"]) + 1: return None
        if c[i] > max(h[i - e["n_in"]:i]): return "entrar"
        if c[i] < min(l[i - e["n_out"]:i]): return "salir"
        return None
    if tp == "macd":
        seg = c[max(0, i - 4 * e["lenta"] - 3 * e["senal"]):i + 1]
        if len(seg) < e["lenta"] + e["senal"] + 5: return None
        linea = [a - b for a, b in zip(ema_serie(seg, e["rapida"]), ema_serie(seg, e["lenta"]))]
        return "entrar" if linea[-1] > ema_serie(linea, e["senal"])[-1] else "salir"
    if tp == "impulso":
        if i < e["n"]: return None
        roc = c[i] / c[i - e["n"]] - 1
        return "entrar" if roc > e["umbral"] else "salir" if roc < 0 else None

def tp_macd(g):
    return g["entrada"]["tipo"] == "macd"

def senal_corto(g, D, i, s):
    """Señal para APOSTAR A LA BAJA: la misma estrategia, en espejo."""
    if tp_macd(g):
        x = senal(g, D, i, s)
        return None if x is None else ("salir" if x == "entrar" else "entrar")
    i = D[s]["idx"][i]
    if i < 0: return None
    c, h, l = D[s]["c"], D[s]["h"], D[s]["l"]; e = g["entrada"]; tp = e["tipo"]
    if tp == "cruce_sma":
        a, b = sma(c, i, e["rapida"]), sma(c, i, e["lenta"])
        return None if b is None else ("entrar" if a < b else "salir")
    if tp == "rsi":
        x = rsi(c, i, e["n"])
        if x is None: return None
        return "entrar" if x > 100 - e["bajo"] else "salir" if x < 100 - e["alto"] else None
    if tp == "bollinger":
        n = e["n"]
        if i < n: return None
        w = c[i - n + 1:i + 1]; m = sum(w) / n; sd = math.sqrt(sum((x - m) ** 2 for x in w) / n)
        return "entrar" if c[i] > m + e["k"] * sd else "salir" if c[i] <= m else None
    if tp == "rompimiento":
        if i < max(e["n_in"], e["n_out"]) + 1: return None
        if c[i] < min(l[i - e["n_in"]:i]): return "entrar"
        if c[i] > max(h[i - e["n_out"]:i]): return "salir"
        return None
    if tp == "impulso":
        if i < e["n"]: return None
        roc = c[i] / c[i - e["n"]] - 1
        return "entrar" if roc < -e["umbral"] else "salir" if roc > 0 else None

def filtro_ok(g, D, i, s, corto=False):
    """El filtro pide ir A FAVOR de la tendencia: para comprar, que suba; para apostar a la baja, que baje."""
    f = g["filtro"]
    if f["tipo"] == "ninguno": return True
    # "tendencia del mercado": SPY para acciones y ETFs, BTC para cripto
    ref = s if f["tipo"] == "tendencia_propia" else ("BTCUSDT" if s in CRIPTO else "SPY")
    c = D[ref]["c"]; j = D[ref]["idx"][i]
    if j < 0: return False
    m = sma(c, j, f["n"])
    if m is None: return False
    return c[j] < m if corto else c[j] > m

# ---------------------------- CARTERA (operaciones simuladas) ----------------------------
# pos > 0 = la tiene comprada. pos < 0 = apuesta a la baja (venta en corto, como en futuros sin apalancamiento).
def bot_nuevo(nombre, tipo, asiento, t, genoma_=None, desc="", familia=None, padre=None, generacion=1):
    return {"nombre": nombre, "tipo": tipo, "asiento": asiento, "nacio": t, "genoma": genoma_, "desc": desc,
            "familia": familia or nombre, "padre": padre, "generacion": generacion,
            "efectivo": CAPITAL, "pos": {s: 0.0 for s in MONEDAS}, "costo": {s: 0.0 for s in MONEDAS},
            "operaciones": [], "curva": [], "muerto": False, "murio": None, "reemplazado": False,
            "comisiones": 0.0, "financiamiento": 0.0, "mem": {}, "aprendizajes": 0, "practicas": 0}

def valor(bot, precios):
    return bot["efectivo"] + sum(q * precios[s] for s, q in bot["pos"].items())

def exposicion(bot, precios):
    return sum(abs(q) * precios[s] for s, q in bot["pos"].items())

def vender(bot, s, precio, t, motivo="", q=None):
    tiene = bot["pos"][s]
    if tiene <= 0: return None
    q = tiene if q is None else min(q, tiene)
    COMISION, DESLIZ = costos(s)
    frac = q / tiene; p = precio * (1 - DESLIZ); bruto = q * p; com = bruto * COMISION; neto = bruto - com
    costo_parte = bot["costo"][s] * frac; ganancia = neto - costo_parte
    bot["efectivo"] += neto; bot["comisiones"] += com
    if frac > 0.9999: bot["pos"][s] = 0.0; bot["costo"][s] = 0.0
    else: bot["pos"][s] -= q; bot["costo"][s] -= costo_parte
    op = {"t": t, "lado": "VENTA", "moneda": s, "precio": p, "monto": neto, "resultado": ganancia, "motivo": motivo}
    bot["operaciones"].append(op)
    return op

def comprar(bot, s, precio, t, monto):
    monto = min(monto, bot["efectivo"])
    if monto < 10: return
    COMISION, DESLIZ = costos(s)
    p = precio * (1 + DESLIZ); com = monto * COMISION
    bot["efectivo"] -= monto; bot["comisiones"] += com
    bot["pos"][s] += (monto - com) / p; bot["costo"][s] += monto
    bot["operaciones"].append({"t": t, "lado": "COMPRA", "moneda": s, "precio": p, "monto": monto})

def abrir_corto(bot, s, precio, t, monto):
    """Apuesta a la baja: 'vende prestado' y luego tendrá que recomprar. Gana si el precio baja."""
    if monto < 10: return
    COMISION, DESLIZ = costos(s)
    p = precio * (1 - DESLIZ); com = monto * COMISION; q = monto / p
    bot["efectivo"] += monto - com; bot["comisiones"] += com
    bot["pos"][s] -= q; bot["costo"][s] += monto - com          # costo = lo que recibió al abrir
    bot["operaciones"].append({"t": t, "lado": "CORTO", "moneda": s, "precio": p, "monto": monto})

def cerrar_corto(bot, s, precio, t, motivo=""):
    q = -bot["pos"][s]
    if q <= 0: return None
    COMISION, DESLIZ = costos(s)
    p = precio * (1 + DESLIZ); recompra = q * p; com = recompra * COMISION
    ganancia = bot["costo"][s] - recompra - com
    bot["efectivo"] -= recompra + com; bot["comisiones"] += com
    bot["pos"][s] = 0.0; bot["costo"][s] = 0.0
    op = {"t": t, "lado": "CIERRA CORTO", "moneda": s, "precio": p, "monto": recompra, "resultado": ganancia, "motivo": motivo}
    bot["operaciones"].append(op)
    return op

def cerrar(bot, s, precio, t, motivo=""):
    return vender(bot, s, precio, t, motivo) if bot["pos"][s] > 0 else cerrar_corto(bot, s, precio, t, motivo)

def cobrar_financiamiento(bot, precios):
    """Las apuestas a la baja pagan cada hora: ~0.01% c/8 h en cripto, 3% anual en acciones/ETFs."""
    costo = sum(-q * precios[s] * COSTO_CORTO_ANUAL["cripto" if s in CRIPTO else "bolsa"] / 8760
                for s, q in bot["pos"].items() if q < 0)
    if costo > 0:
        bot["efectivo"] -= costo; bot["financiamiento"] = bot.get("financiamiento", 0.0) + costo

def es_cierre(o):
    return o["lado"] in ("VENTA", "CIERRA CORTO")

def paso_evolutivo(bot, D, i, t, precios):
    """Una hora de vida + la regla anti-flojera: si pasa 3 horas (con su mercado abierto) sin operar, paga multa."""
    antes = len(bot["operaciones"])
    _paso_evolutivo(bot, D, i, t, precios)
    mem = bot["mem"]
    if not MULTAS_ACTIVAS: return
    if len(bot["operaciones"]) > antes or t < mem.get("sin_multa_hasta", 0): mem["sin_operar"] = 0; return
    if not any(abierto(D, s, i) for s in bot["genoma"]["monedas"]): return   # su mercado está cerrado: no cuenta
    mem["sin_operar"] = mem.get("sin_operar", 0) + 1
    if mem["sin_operar"] >= MULTA_H:
        m = valor(bot, precios) * MULTA
        bot["efectivo"] -= m; bot["multas"] = bot.get("multas", 0.0) + m
        bot.setdefault("multas_log", []).append([t, round(m, 2)]); mem["sin_operar"] = 0

def _paso_evolutivo(bot, D, i, t, precios):
    """Una hora de vida de un bot evolutivo: cobra financiamiento, revisa salidas y luego entradas."""
    g, mem = bot["genoma"], bot["mem"]; dirc = g.get("direccion", "largo")
    espera = mem.setdefault("espera", {})
    juego = bot.get("juego") and MULTAS_ACTIVAS
    amb = bot.get("ambicion", 3) if juego else 3
    k_amb = 1 + 0.15 * (amb - 3)                    # ambiciosos aguantan más pérdida y esperan más ganancia
    stop = g["stop"] * k_amb if g["stop"] else None
    toma = g["toma"] * k_amb if g["toma"] else None
    tam = g["tamano"] * (1 + 0.08 * (amb - 3))     # ...y apuestan más fuerte
    if juego and mem.get("hambre", 0) >= HAMBRE_DESESPERA: tam *= 1.3   # con hambre se desespera
    cobrar_financiamiento(bot, precios)
    for s in MONEDAS:
        q = bot["pos"][s]
        if q == 0 or not abierto(D, s, i): continue     # solo se opera cuando su mercado está abierto
        p = precios[s]; motivo = None
        if q > 0:
            entrada = bot["costo"][s] / q
            if s not in g["monedas"] or dirc == "corto": motivo = "ya no la opera"
            elif stop and p <= entrada * (1 - stop): motivo = "stop"
            elif toma and p >= entrada * (1 + toma): motivo = "toma de ganancia"
            elif senal(g, D, i, s) == "salir": motivo = "señal"
        else:
            entrada = bot["costo"][s] / -q
            if s not in g["monedas"] or dirc == "largo": motivo = "ya no la opera"
            elif stop and p >= entrada * (1 + stop): motivo = "stop"
            elif toma and p <= entrada * (1 - toma): motivo = "toma de ganancia"
            elif senal_corto(g, D, i, s) == "salir": motivo = "señal"
        if motivo:
            cerrar(bot, s, p, t, motivo)
            if motivo in ("stop", "toma de ganancia"): espera[s] = t + 12 * HORA_MS   # no vuelve a entrar de inmediato
            cierres = [o for o in bot["operaciones"] if es_cierre(o)]
            if g["freno"] and len(cierres) >= 2 and cierres[-1]["resultado"] < 0 and cierres[-2]["resultado"] < 0:
                mem["pausa_hasta"] = t + 24 * HORA_MS
    if g["freno"] and t < mem.get("pausa_hasta", 0): return
    total = valor(bot, precios)
    for s in g["monedas"]:
        if bot["pos"][s] != 0 or t < espera.get(s, 0) or not abierto(D, s, i): continue
        libre = total - exposicion(bot, precios)          # sin apalancamiento: nunca más de lo que tiene
        monto = min(total * tam, libre)
        if monto < 10: break
        if dirc in ("largo", "ambos") and senal(g, D, i, s) == "entrar" and filtro_ok(g, D, i, s):
            comprar(bot, s, precios[s], t, monto)
        elif dirc in ("corto", "ambos") and senal_corto(g, D, i, s) == "entrar" and filtro_ok(g, D, i, s, corto=True):
            abrir_corto(bot, s, precios[s], t, monto)

# ---------------------------- PRÁCTICA: PRUEBA Y ERROR ----------------------------
def practicar(g, D, i_fin):
    """Simula la skill con $10,000 virtuales durante la última semana. Devuelve (nota práctica, nota validación)."""
    b = bot_nuevo("práctica", "evolutivo", 0, 0, g)
    curva = [CAPITAL]
    for k in range(i_fin - PRACTICA_H + 1, i_fin + 1):
        precios = precios_en(D, k)
        paso_evolutivo(b, D, k, D["t"][k], precios)
        curva.append(valor(b, precios))
    def nota(seg):
        pico, caida = seg[0], 0.0
        for x in seg: pico = max(pico, x); caida = max(caida, 1 - x / pico)
        return seg[-1] / seg[0] - 1 - 0.5 * caida      # gana puntos por rendimiento, pierde por caídas
    corte = len(curva) - VALIDA_H - 1
    return nota(curva[:corte + 1]), nota(curva[corte:])

# Partes de la skill que un bot le puede copiar a otro
PARTES = {"entrada": (["entrada"], "su señal de entrada y salida"), "filtro": (["filtro"], "su filtro de tendencia"),
          "direccion": (["direccion"], "su dirección (comprar o apostar a la baja)"),
          "salidas": (["stop", "toma"], "su stop y su toma de ganancia"), "tamano": (["tamano"], "el tamaño de sus apuestas"),
          "monedas": (["monedas"], "su lista de activos"), "freno": (["freno"], "su freno tras pérdidas")}

def aprender(estado, bot, D, i, t):
    if i < PRACTICA_H + 600: return
    nivel_ = nivel(valor(bot, precios_en(D, i)) / CAPITAL, False)
    rng = random.Random("%s-%d" % (bot["nombre"], t))
    base_p, base_v = practicar(bot["genoma"], D, i)
    mejor = None
    doble = 2 if t < bot["mem"].get("doble_hasta", 0) else 1          # premio: practica el doble
    candidatos = [(mutar(bot["genoma"], rng), None) for _ in range(INTENTOS[nivel_] * doble)]
    # Aprender de otros: probar copiarle UNA parte de su skill a alguno de los 3 bots activos que van mejor que él
    precios = precios_en(D, i); mio = valor(bot, precios)
    maestros = sorted([b for b in estado["bots"].values() if b["tipo"] == "evolutivo" and not b["muerto"] and b is not bot
                       and len(b["operaciones"]) >= 4 and valor(b, precios) > mio], key=lambda b: -valor(b, precios))[:3]
    for _ in range(COPIAS if maestros else 0):
        m = rng.choice(maestros); parte = rng.choice(list(PARTES))
        cand = copy.deepcopy(bot["genoma"])
        for clave in PARTES[parte][0]: cand[clave] = copy.deepcopy(m["genoma"].get(clave))
        cand = arreglar(cand)
        if cand != bot["genoma"]: candidatos.append((cand, (m["nombre"], parte)))
    for cand, origen in candidatos:
        p, v = practicar(cand, D, i)
        if p > base_p + 0.002 and v >= base_v - 0.001 and (mejor is None or p > mejor[1]):
            mejor = (cand, p, v, origen)
    bot["practicas"] += 1
    if mejor and mejor[3]:
        antes = describir(bot["genoma"]); maestro, parte = mejor[3]
        bot["genoma"] = mejor[0]; bot["aprendizajes"] += 1; bot["copias"] = bot.get("copias", 0) + 1
        estado["bitacora"].append({"t": t, "evento": "copió", "bot": bot["nombre"], "maestro": maestro,
            "texto": "Le copió a %s %s. Antes: %s. Ahora: %s. Mejora en práctica: %+.1f pts, validación: %+.1f pts"
                     % (maestro, PARTES[parte][1], antes, describir(mejor[0]), (mejor[1] - base_p) * 100, (mejor[2] - base_v) * 100)})
    elif mejor:
        antes = describir(bot["genoma"])
        bot["genoma"] = mejor[0]; bot["aprendizajes"] += 1
        estado["bitacora"].append({"t": t, "evento": "aprendió", "bot": bot["nombre"],
            "texto": "Probó %d variaciones y adoptó una. Antes: %s. Ahora: %s. Mejora en práctica: %+.1f pts, validación: %+.1f pts"
                     % (INTENTOS[nivel_], antes, describir(mejor[0]), (mejor[1] - base_p) * 100, (mejor[2] - base_v) * 100)})

# ---------------------------- BOTS FIJOS (CONTROLES) ----------------------------
FIJOS = [
    ("Holder", "Compra un poco de cada uno de los %d activos en cuanto abre su mercado y aguanta (la vara de medir)" % len(MONEDAS)),
    ("Azar", "Lanza una moneda cada 6 horas por cada activo (¿alguien le gana a la suerte?)"),
    ("Rotador", "Cada día se queda con los 3 activos que más subieron en 7 días"),
    ("Régimen", "Solo invierte si el 'clima' del mercado es sano: tendencia del SPY + amplitud [skill crypto-regime adaptada]"),
    ("Equilibrista", "Reparte según la volatilidad de cada activo, una vez al día [skill volatility-target]"),
    ("Solo S&P", "Compra el S&P 500 (SPY) con todo su dinero en cuanto abre la bolsa y no hace nada más: el inversionista pasivo"),
]

def paso_fijo(bot, D, i, t, precios):
    """Los controles deciden una vez al día (18:00 Mérida) y ejecutan cuando el mercado de cada activo está abierto."""
    n = bot["nombre"]; mem = bot["mem"]
    nuevo_dia = (t // HORA_MS) % 24 == 0 or "decidio" not in mem
    total = valor(bot, precios)
    if n == "Solo S&P":
        if not mem.get("compro") and abierto(D, "SPY", i):
            comprar(bot, "SPY", precios["SPY"], t, bot["efectivo"]); mem["compro"] = True
        mem["decidio"] = True
        return
    if n == "Holder":
        hechos = set(mem.setdefault("comprados", []))
        for s in MONEDAS:
            if s not in hechos and abierto(D, s, i):
                comprar(bot, s, precios[s], t, CAPITAL / len(MONEDAS)); hechos.add(s)
        mem["comprados"] = sorted(hechos); mem["decidio"] = True
        return
    if n == "Azar":
        if (t // HORA_MS) % 6 == 0 or "quiere" not in mem:
            rng = random.Random(t); mem["quiere"] = [s for s in MONEDAS if rng.random() > 0.5]
        ranuras = len(MONEDAS)
    elif n == "Rotador":
        if nuevo_dia:
            rend = {}
            for s in MONEDAS:
                c, j, k = D[s]["c"], D[s]["idx"][i], 7 * D[s]["bpd"]
                if j - k >= 0: rend[s] = c[j] / c[j - k] - 1
            mem["quiere"] = [s for s in sorted(rend, key=rend.get, reverse=True)[:3] if rend[s] > 0]
        ranuras = 3
    elif n == "Régimen":
        if nuevo_dia:
            c, j = D["SPY"]["c"], D["SPY"]["idx"][i]; quiere = mem.get("quiere", [])
            if j >= 150:
                tend = 0.5 * (c[j] > sma(c, j, 140)) + 0.5 * (sma(c, j, 35) > sma(c, j - 7, 35))
                arriba, sube = [], 0
                for s in MONEDAS:
                    cs, js, k = D[s]["c"], D[s]["idx"][i], 7 * D[s]["bpd"]
                    if js - k < 0: continue
                    if cs[js] > sma(cs, js, k): arriba.append(s)
                    if cs[js] > cs[js - k]: sube += 1
                score = 100 * (0.40 * tend + 0.35 * len(arriba) / len(MONEDAS) + 0.25 * sube / len(MONEDAS))
                mem["score"] = round(score)
                quiere = arriba if score >= 60 else [] if score < 40 else [s for s in quiere if s in arriba]
            mem["quiere"] = quiere
        ranuras = len(MONEDAS)
    elif n == "Equilibrista":
        if nuevo_dia:
            pesos, base = {}, 1.0 / len(MONEDAS)
            for s in MONEDAS:
                c, j, k = D[s]["c"], D[s]["idx"][i], 7 * D[s]["bpd"]
                vol = volatilidad(c, j, k, D[s]["bpa"]) if j > k + 1 else None
                pesos[s] = min(base, base * 0.30 / vol) if vol and c[j] > sma(c, j, k) else 0.0
            mem["pesos"] = pesos
        pesos, banda = mem["pesos"], 0.005 * total
        for s in MONEDAS:
            if not abierto(D, s, i): continue
            dif = pesos.get(s, 0) * total - bot["pos"][s] * precios[s]
            if bot["pos"][s] > 0 and (pesos.get(s, 0) == 0 or dif < -banda):
                vender(bot, s, precios[s], t, "rebalanceo", None if pesos.get(s, 0) == 0 else -dif / precios[s])
            elif dif > banda:
                comprar(bot, s, precios[s], t, dif)
        mem["decidio"] = True
        return
    mem["decidio"] = True
    quiere = set(mem.get("quiere", []))
    for s in MONEDAS:
        if not abierto(D, s, i): continue
        if bot["pos"][s] > 0 and s not in quiere: vender(bot, s, precios[s], t, "señal")
        elif s in quiere and bot["pos"][s] == 0: comprar(bot, s, precios[s], t, total / ranuras)

# ---------------------------- LOS FUNDADORES EVOLUTIVOS ----------------------------
def fundadores():
    rng = random.Random(2026)
    return [("Cruce", genoma("cruce_sma", rapida=20, lenta=50)),
            ("Rebote", genoma("rsi", n=14, bajo=30, alto=55)),
            ("Bandas", genoma("bollinger", n=20, k=2.0)),
            ("Tortuga", genoma("rompimiento", n_in=55, n_out=20)),
            ("MACD", genoma("macd", rapida=12, lenta=26, senal=9)),
            ("Cohete", genoma("impulso", n=24, umbral=0.03)),
            ("Novato A", genoma_aleatorio(rng)),
            ("Novato B", genoma_aleatorio(rng)),
            ("Novato C", genoma_aleatorio(rng)),
            ("Novato D", genoma_aleatorio(rng)),
            ("Novato E", genoma_aleatorio(rng)),
            ("Novato F", genoma_aleatorio(rng))]

# ---------------------------- REPRODUCCIÓN ENTRE DOS PADRES ----------------------------
MAX_EVOLUTIVOS = 24           # el pueblo crece hasta 24 bots evolutivos vivos
NIVEL_PARA_HIJOS = 1.03       # solo tienen hijos los que van en +3% o más (Acomodado o Magnate)
ESPERA_HIJOS_H = 72           # máximo un hijo cada 3 días por bot

def cruzar(g1, g2, n1, n2, rng):
    """El hijo hereda cada parte de la skill de uno u otro padre, y luego una pequeña mutación."""
    h, de = {}, []
    for parte, nombre in [("entrada", "la señal"), ("filtro", "el filtro"), ("stop", "el stop"),
                          ("toma", "la toma de ganancia"), ("tamano", "el tamaño"), ("freno", "el freno")]:
        quien = rng.random() < 0.5
        h[parte] = copy.deepcopy((g1 if quien else g2)[parte])
        de.append("%s de %s" % (nombre, n1 if quien else n2))
    h["monedas"] = [s for s in MONEDAS if s in (g1 if rng.random() < 0.5 else g2)["monedas"]] or list(g1["monedas"])
    h = mutar(arreglar(h), rng, 1)
    return h, "Heredó " + ", ".join(de) + " (más una pequeña mutación)"

def candidatos_padres(estado, precios):
    vivos = [x for x in estado["bots"].values() if x["tipo"] == "evolutivo" and not x["muerto"]]
    activos = [x for x in vivos if len(x["operaciones"]) >= 4]     # el que nunca opera no puede ser padre
    return sorted(activos or vivos, key=lambda x: valor(x, precios), reverse=True)

def pareja_para(padre, lista):
    otros = [x for x in lista if x is not padre]
    distinta = [x for x in otros if x["familia"] != padre["familia"]]   # mejor de otra familia
    return (distinta or otros or [None])[0]

def nacer(estado, t, padre, madre, rng, asiento, motivo):
    if padre and madre:
        g, como = cruzar(padre["genoma"], madre["genoma"], padre["nombre"], madre["nombre"], rng)
        gen = max(padre["generacion"], madre["generacion"]) + 1
    elif padre:
        g, como = mutar(padre["genoma"], rng, 2), "Copia de %s con mutaciones" % padre["nombre"]; gen = padre["generacion"] + 1
    else:
        g, como, gen = genoma_aleatorio(rng), "Skill al azar", 1
    familia = padre["familia"] if padre else "Novato"
    nuevo = "%s G%d" % (familia, gen); k = 2
    while nuevo in estado["bots"]: nuevo = "%s G%d-%d" % (familia, gen, k); k += 1
    b = bot_nuevo(nuevo, "evolutivo", asiento, t, g, familia=familia,
                  padre=padre["nombre"] if padre else None, generacion=gen)
    b["madre"] = madre["nombre"] if madre else None
    papas = [ambicion(x) for x in (padre, madre) if x]
    base = round(sum(papas) / len(papas)) if papas else rng.randint(1, 5)
    b["ambicion"] = max(1, min(5, base + rng.choice([-1, 0, 0, 0, 1])))     # se hereda con pequeñas mutaciones
    estado["bots"][nuevo] = b; estado["orden"].append(nuevo)
    for p in (padre, madre):
        if p: p["hijos"] = p.get("hijos", 0) + 1; p["ultimo_hijo"] = t
    padres_txt = " y ".join(x["nombre"] for x in (padre, madre) if x) or "nadie"
    estado["bitacora"].append({"t": t, "evento": "nació", "bot": nuevo,
        "texto": "%s Hijo de %s. %s. Skill: %s" % (motivo, padres_txt, como, describir(g))})
    return b

# ---------------------------- MOTOR ----------------------------
def nivel(proporcion, muerto):
    if muerto: return "Muerto"
    for minimo, nom in NIVELES:
        if proporcion >= minimo: return nom
    return "En crisis"

def nacimientos(estado, D, i, t):
    precios = precios_en(D, i)
    # 1) Reemplazo de los muertos: 24 h después nace un hijo de los dos más ricos
    for nombre in list(estado["orden"]):
        b = estado["bots"][nombre]
        if b["tipo"] != "evolutivo" or not b["muerto"] or b["reemplazado"] or t < b["murio"] + LUTO_H * HORA_MS:
            continue
        lista = candidatos_padres(estado, precios)
        padre = lista[0] if lista else None
        madre = pareja_para(padre, lista) if padre else None
        nacer(estado, t, padre, madre, random.Random("nace-%d-%s" % (t, nombre)), b["asiento"],
              "Ocupa el lugar de %s." % nombre)
        b["reemplazado"] = True
    # 2) Los ricos tienen hijos: una vez al día (18:00 Mérida)
    if (t // HORA_MS) % 24 != 0:
        return
    lista = candidatos_padres(estado, precios)
    for padre in list(lista):
        vivos = sum(1 for x in estado["bots"].values() if x["tipo"] == "evolutivo" and not x["muerto"])
        if vivos >= MAX_EVOLUTIVOS: break
        if valor(padre, precios) < CAPITAL * NIVEL_PARA_HIJOS: break        # la lista va de más rico a menos
        if t - padre["nacio"] < ESPERA_HIJOS_H * HORA_MS: continue
        if t - padre.get("ultimo_hijo", 0) < ESPERA_HIJOS_H * HORA_MS: continue
        madre = pareja_para(padre, lista)
        asiento = 1 + max(x["asiento"] for x in estado["bots"].values() if x["tipo"] == "evolutivo")
        nacer(estado, t, padre, madre, random.Random("hijo-%d-%s" % (t, padre["nombre"])), asiento,
              "Sus padres van bien (%s va en %+.1f%%)." % (padre["nombre"], (valor(padre, precios) / CAPITAL - 1) * 100))

def premiar(estado, bot, eq, t, precios):
    ganados = estado.setdefault("premios", {})
    for p in PREMIOS:
        if p["id"] in ganados or eq < CAPITAL * p["meta"]: continue
        ganados[p["id"]] = {"bot": bot["nombre"], "t": t, "rend": eq / CAPITAL - 1}
        bot.setdefault("medallas", []).append({"id": p["id"], "t": t})
        mem = bot["mem"]
        mem["sin_multa_hasta"] = max(mem.get("sin_multa_hasta", 0), t + p["sin_multa_d"] * 24 * HORA_MS)
        if p["doble_d"]: mem["doble_hasta"] = max(mem.get("doble_hasta", 0), t + p["doble_d"] * 24 * HORA_MS)
        regalo = ["%d días sin multas" % p["sin_multa_d"]]
        if p["doble_d"]: regalo.append("practica el doble %d días" % p["doble_d"])
        if p["estatua"]: regalo.append("su estatua dorada en la plaza" if p["id"] == "diamante" else "su estatua en la plaza")
        estado["bitacora"].append({"t": t, "evento": "premio", "bot": bot["nombre"], "medalla": p["nombre"],
            "texto": "¡Primero en llegar a %+.0f%%! Gana la medalla de %s: %s." % ((p["meta"] - 1) * 100, p["nombre"], ", ".join(regalo))})
        vivos = sum(1 for x in estado["bots"].values() if x["tipo"] == "evolutivo" and not x["muerto"])
        if p["hijo"] and vivos < MAX_EVOLUTIVOS:
            lista = candidatos_padres(estado, precios)
            asiento = 1 + max(x["asiento"] for x in estado["bots"].values() if x["tipo"] == "evolutivo")
            nacer(estado, t, bot, pareja_para(bot, lista), random.Random("premio-%d-%s" % (t, bot["nombre"])), asiento,
                  "Regalo por la medalla de %s." % p["nombre"])

def ambicion(bot):
    """Estrellas de ambición (1 a 5). Los bots que ya existían reciben las suyas al azar, siempre las mismas."""
    if "ambicion" not in bot: bot["ambicion"] = random.Random(bot["nombre"] + "-ambicion").randint(1, 5)
    return bot["ambicion"]

def hambre_hora(estado, bot, D, i, t, precios, antes):
    """El hambre sube cada hora con su mercado abierto y baja cuando cierra una operación con ganancia."""
    mem = bot["mem"]; h = mem.get("hambre", 0.0); eq = max(valor(bot, precios), 1)
    for o in bot["operaciones"][antes:]:
        if es_cierre(o) and o["resultado"] > 0: h -= max(15, 5000 * o["resultado"] / eq)    # comió
    mon = bot["genoma"]["monedas"]
    if any(s in CRIPTO for s in mon): sube = HAMBRE_SUBE["cripto"]
    elif any(abierto(D, s, i) for s in mon): sube = HAMBRE_SUBE["bolsa"]
    else: sube = 0
    if mem.get("frustrado"): sube *= 1.5
    h = max(0.0, min(100.0, h + sube)); mem["hambre"] = h
    mem["h100"] = mem.get("h100", 0) + 1 if h >= 100 else 0
    if h >= HAMBRE_DESESPERA and not mem.get("desesperado"):
        mem["desesperado"] = True
        estado["bitacora"].append({"t": t, "evento": "hambre", "bot": bot["nombre"],
            "texto": "Tiene mucha hambre (%d de 100): lleva rato sin ganar y ahora apuesta 30%% más fuerte." % h})
    elif h < HAMBRE_DESESPERA - 20: mem["desesperado"] = False
    if (t // HORA_MS) % 24 == 0 and mem["h100"] >= HAMBRE_EMERGENCIA_H:
        m = eq * COMIDA; bot["efectivo"] -= m; bot["comida"] = bot.get("comida", 0.0) + m
        bot.setdefault("comida_log", []).append([t, round(m, 2)])

def ambicion_dia(estado, bot, t, eq):
    """Una vez al día revisa su meta del mes: si la cumple se pone eufórico y sube la vara; si falla, se frustra."""
    mem = bot["mem"]; base = AMBICION_META[ambicion(bot)]
    def nueva(meta):
        mem.update(meta=meta, meta_ini=eq, meta_t=t); bot.setdefault("metas", []).append([t, round(meta, 4), round(eq, 2)])
    if "meta" not in mem: nueva(base); return
    prog = eq / mem["meta_ini"] - 1
    if prog >= mem["meta"]:
        mem["subidas"] = mem.get("subidas", 0) + 1; mem["frustrado"] = False
        mem["hambre"] = max(0.0, mem.get("hambre", 0) - 30); mem["euforia_hasta"] = t + 24 * HORA_MS
        estado["bitacora"].append({"t": t, "evento": "meta cumplida", "bot": bot["nombre"],
            "texto": "¡Cumplió su meta de %+.0f%%! Está eufórico y se pone una más alta: %+.0f%%." % (mem["meta"] * 100, min(base * (1 + 0.5 * mem["subidas"]), 0.5) * 100)})
        nueva(min(base * (1 + 0.5 * mem["subidas"]), 0.5))
    elif t - mem["meta_t"] >= 30 * 24 * HORA_MS:
        mem["subidas"] = 0; mem["frustrado"] = prog < mem["meta"] / 2
        if mem["frustrado"]:
            estado["bitacora"].append({"t": t, "evento": "frustrado", "bot": bot["nombre"],
                "texto": "Se le acabó el mes lejos de su meta (%+.1f%% de %+.0f%%). Está frustrado: le da hambre más rápido." % (prog * 100, mem["meta"] * 100)})
        nueva(base)

def evolutivos_vivos(estado):
    return [b for b in estado["bots"].values() if b["tipo"] == "evolutivo" and not b["muerto"]]

def expulsion(estado, t, precios):
    """Cada domingo a las 18:00 el bot evolutivo más pobre es expulsado del pueblo (muere)."""
    vivos = evolutivos_vivos(estado)
    if len(vivos) < MIN_PARA_EXPULSAR: return
    elegibles = [b for b in vivos if t - b["nacio"] >= PROTEGIDO_H * HORA_MS]
    if not elegibles: return
    b = min(elegibles, key=lambda x: valor(x, precios))
    for s in MONEDAS: cerrar(b, s, precios[s], t, "EXPULSIÓN")
    eq = valor(b, precios); b["muerto"] = True; b["murio"] = t; b["expulsado"] = True
    if b["curva"] and b["curva"][-1][0] == t: b["curva"][-1][1] = round(eq, 2)
    estado["bitacora"].append({"t": t, "evento": "expulsado", "bot": b["nombre"],
        "texto": "Fue el más pobre de la semana (%s, %+.1f%%) y lo expulsaron del pueblo. Mañana nace en su lugar un hijo de los dos mejores."
                 % (fmt_dinero(eq), (eq / CAPITAL - 1) * 100)})

def rivalidades(estado, t, precios):
    """Una vez al día: cada bot tiene de rival al que va justo arriba. Si ya lo rebasó, gana 1 día sin multas."""
    vivos = sorted(evolutivos_vivos(estado), key=lambda b: -valor(b, precios))
    for k, b in enumerate(vivos):
        rival = b["mem"].get("rival")
        r = estado["bots"].get(rival) if rival else None
        if r and not r["muerto"] and valor(b, precios) > valor(r, precios):
            b["mem"]["sin_multa_hasta"] = max(b["mem"].get("sin_multa_hasta", 0), t + 24 * HORA_MS)
            b["rebases"] = b.get("rebases", 0) + 1
            estado["bitacora"].append({"t": t, "evento": "rebasó", "bot": b["nombre"], "rival": rival,
                "texto": "Rebasó a su rival %s (%s contra %s). Premio: 1 día sin multas."
                         % (rival, fmt_dinero(valor(b, precios)), fmt_dinero(valor(r, precios)))})
        nuevo = vivos[k - 1]["nombre"] if k > 0 else None             # el líder no tiene a quién perseguir
        b["mem"]["rival"] = nuevo
        hist = b.setdefault("rivales", [])
        if not hist or hist[-1][1] != nuevo: hist.append([t, nuevo])

def avanzar(estado, D):
    nuevas = [k for k, t in enumerate(D["t"]) if estado["ultima"] < t <= estado["fin"]]
    for i in nuevas:
        t = D["t"][i]; precios = precios_en(D, i)
        nacimientos(estado, D, i, t)
        for nombre in estado["orden"]:
            bot = estado["bots"][nombre]
            if bot["muerto"]: continue
            if bot["tipo"] == "evolutivo":
                if (t // HORA_MS) % 24 == 0: aprender(estado, bot, D, i, t)     # práctica diaria (18:00 Mérida)
                bot["juego"] = True; ambicion(bot); antes = len(bot["operaciones"])
                paso_evolutivo(bot, D, i, t, precios)
                hambre_hora(estado, bot, D, i, t, precios, antes)
            else:
                paso_fijo(bot, D, i, t, precios)
            eq = valor(bot, precios)
            if eq <= CAPITAL * MUERTE:
                for s in MONEDAS: cerrar(bot, s, precios[s], t, "MUERTE")
                eq = valor(bot, precios); bot["muerto"] = True; bot["murio"] = t
                estado["bitacora"].append({"t": t, "evento": "murió", "bot": nombre,
                    "texto": "Llegó a %s (%.1f%%). Vivió %d horas." % (fmt_dinero(eq), (eq / CAPITAL - 1) * 100, len(bot["curva"]) + 1)})
            bot["curva"].append([t, round(eq, 2)])
            if bot["tipo"] == "evolutivo": bot.setdefault("hambre", []).append(int(round(bot["mem"].get("hambre", 0))))
            if bot["tipo"] == "evolutivo" and not bot["muerto"] and (t // HORA_MS) % 24 == 0: ambicion_dia(estado, bot, t, eq)
            if bot["tipo"] == "evolutivo" and not bot["muerto"]: premiar(estado, bot, eq, t, precios)
        if (t // HORA_MS) % 24 == 0:                                   # 18:00 Mérida
            rivalidades(estado, t, precios)
            if datetime.fromtimestamp(t / 1000, timezone.utc).weekday() == 0: expulsion(estado, t, precios)   # domingo
        if D["SPY"]["nuevo"][i]: estado.setdefault("bolsa_horas", []).append(t)
        estado["ultima"] = t; estado["precios"] = precios
    return len(nuevas)

def completar_fijos(estado, D):
    """Si se agregó un control fijo nuevo, lo mete a la arena desde el primer día y le reconstruye su historia."""
    hechos = []
    for k, (nombre, desc) in enumerate(FIJOS, 1):
        if nombre in estado["bots"]: continue
        bot = bot_nuevo(nombre, "fijo", k, estado["inicio"], desc=desc)
        for i, t in enumerate(D["t"]):
            if estado["inicio"] <= t <= estado["ultima"]:
                p = precios_en(D, i); paso_fijo(bot, D, i, t, p); bot["curva"].append([t, round(valor(bot, p), 2)])
        estado["bots"][nombre] = bot
        pos = max(j for j, n in enumerate(estado["orden"]) if estado["bots"][n]["tipo"] == "fijo") + 1
        estado["orden"].insert(pos, nombre); hechos.append(nombre)
    if "bolsa_horas" not in estado:
        estado["bolsa_horas"] = [t for i, t in enumerate(D["t"]) if estado["inicio"] <= t <= estado["ultima"] and D["SPY"]["nuevo"][i]]
    return hechos

def fmt_dinero(x): return "${:,.2f}".format(x)

# ---------------------------- MÉTRICAS Y TABLERO ----------------------------
def metricas(bot):
    curva = [CAPITAL] + [e for _, e in bot["curva"]]
    eq = curva[-1]; pico, caida = curva[0], 0.0
    for x in curva: pico = max(pico, x); caida = max(caida, 1 - x / pico)
    rets = [b / a - 1 for a, b in zip(curva[:-1], curva[1:])]
    sharpe = None
    if len(rets) > 24:
        m = sum(rets) / len(rets); sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (len(rets) - 1))
        sharpe = (m / sd) * math.sqrt(8760) if sd > 0 else None
    ventas = [o for o in bot["operaciones"] if es_cierre(o)]
    gan = [o["resultado"] for o in ventas if o["resultado"] > 0]; per = [-o["resultado"] for o in ventas if o["resultado"] <= 0]
    multas = bot.get("multas", 0.0) + bot.get("comida", 0.0)          # cargos del juego, no de trading
    return {"dinero": eq, "rend": eq / CAPITAL - 1, "rend_trading": (eq + multas) / CAPITAL - 1, "caida": caida, "sharpe": sharpe, "ops": len(bot["operaciones"]),
            "aciertos": len(gan) / len(ventas) if ventas else None,
            "factor": sum(gan) / sum(per) if per and sum(per) > 0 else None,
            "comisiones": bot["comisiones"] + bot.get("financiamiento", 0.0), "multas": bot.get("multas", 0.0),
            "copias": bot.get("copias", 0), "medallas": [m["id"] for m in bot.get("medallas", [])], "nivel": nivel(eq / CAPITAL, bot["muerto"]), "muerto": bot["muerto"],
            "horas": len(bot["curva"])}

def generar_tablero(estado, archivo, titulo):
    filas = []
    for n in estado["orden"]:
        b = estado["bots"][n]; m = metricas(b)
        m.update(nombre=n, tipo=b["tipo"], generacion=b["generacion"], padre=b["padre"], madre=b.get("madre"),
                 hijos=b.get("hijos", 0), asiento=b["asiento"],
                 skill=describir(b["genoma"]) if b["genoma"] else b["desc"], aprendizajes=b["aprendizajes"],
                 practicas=b["practicas"], familia=b["familia"])
        filas.append(m)
    ref = metricas(estado["bots"]["Holder"])["rend_trading"]
    spy = metricas(estado["bots"]["Solo S&P"])["rend_trading"] if "Solo S&P" in estado["bots"] else None
    for f in filas:
        # Solo se compara si vivió el mismo periodo (los hijos nacen después)
        mismo = estado["bots"][f["nombre"]]["nacio"] == estado["inicio"]
        f["vsref"] = f["rend_trading"] - ref if mismo else None
        f["vsspy"] = f["rend_trading"] - spy if mismo and spy is not None else None
    ops = sorted([dict(o, bot=n) for n in estado["orden"] for o in estado["bots"][n]["operaciones"]],
                 key=lambda o: o["t"], reverse=True)[:40]
    series = {n: estado["bots"][n]["curva"] for n in estado["orden"]}
    info = {"titulo": titulo, "inicio": estado["inicio"], "fin": estado["fin"], "ultima": estado["ultima"],
            "precios": estado.get("precios", {}), "capital": CAPITAL, "muerte": MUERTE, "prueba": estado.get("prueba", False)}
    datos = {"info": info, "filas": filas, "series": series, "ops": ops, "bitacora": estado["bitacora"][-60:][::-1]}
    plantilla = open(os.path.join(CARPETA, "plantilla_tablero.html"), encoding="utf-8").read()
    with open(os.path.join(CARPETA, archivo), "w", encoding="utf-8") as f:
        f.write(plantilla.replace("__DATOS__", json.dumps(datos, ensure_ascii=False)))

def generar_vida(estado, archivo):
    """Página 'Ciudad Arena': cada bot vive en un barrio según su dinero, con su historia hora por hora."""
    bots, eventos = [], []
    for n in estado["orden"]:
        b = estado["bots"][n]
        mercados = b["genoma"]["monedas"] if b["genoma"] else MONEDAS
        bots.append({"nombre": n, "tipo": b["tipo"], "asiento": b["asiento"], "nacio": b["nacio"], "murio": b["murio"],
                     "reemplazado": b["reemplazado"], "generacion": b["generacion"], "padre": b["padre"],
                     "madre": b.get("madre"), "hijos": b.get("hijos", 0),
                     "skill": describir(b["genoma"]) if b["genoma"] else b["desc"], "aprendizajes": b["aprendizajes"],
                     "practicas": b["practicas"], "curva": b["curva"],
                     "bolsa": sum(1 for x in mercados if x not in CRIPTO) / max(len(mercados), 1),
                     "medallas": b.get("medallas", []), "rivales": b.get("rivales", []),
                     "multas": b.get("multas_log", []) + b.get("comida_log", []), "expulsado": b.get("expulsado", False),
                     "ambicion": b.get("ambicion") if b["tipo"] == "evolutivo" else None, "hambre": b.get("hambre", []),
                     "metas": b.get("metas", [])})
        for o in b["operaciones"]:
            m = o["moneda"].replace("USDT", "")
            if o["lado"] == "COMPRA":
                corto = "Compré %s" % m
                largo = "Compró %s por %s a %s." % (m, fmt_dinero(o["monto"]), fmt_dinero(o["precio"]))
            elif o["lado"] == "CORTO":
                corto = "Aposté a que baja %s" % m
                largo = "Apostó %s a que %s baja (precio %s)." % (fmt_dinero(o["monto"]), m, fmt_dinero(o["precio"]))
            else:
                r = o["resultado"]; apuesta = o["lado"] == "CIERRA CORTO"
                corto = "%s %s %s%s" % ("Cerré apuesta en" if apuesta else "Vendí", m, "+" if r >= 0 else "-", fmt_dinero(abs(r)))
                largo = "%s %s (%s) y %s %s." % ("Cerró su apuesta a la baja en" if apuesta else "Vendió", m,
                                                  o.get("motivo") or "señal", "ganó" if r >= 0 else "perdió", fmt_dinero(abs(r)))
            eventos.append({"t": o["t"], "bot": n, "corto": corto, "largo": largo, "k": o["lado"],
                            "bolsa": o["moneda"] not in CRIPTO, "r": o.get("resultado")})
        for tm, m in b.get("comida_log", []):
            eventos.append({"t": tm, "bot": n, "k": "comida", "corto": "Comida de emergencia -%s 🍽️" % fmt_dinero(m),
                            "largo": "Llevaba 2 días con el hambre al máximo y pagó %s de comida de emergencia." % fmt_dinero(m)})
        for tm, m in b.get("multas_log", []):
            eventos.append({"t": tm, "bot": n, "k": "multa", "corto": "Multa por flojo -%s" % fmt_dinero(m),
                            "largo": "Pagó una multa de %s por pasar 3 horas sin operar." % fmt_dinero(m)})
    cortos = {"aprendió": "¡Aprendí algo nuevo!", "murió": "Me quedé sin dinero", "nació": "¡Acabo de nacer!"}
    for e in estado["bitacora"]:
        if e["evento"] == "copió": cortos["copió"] = "¡Le copié algo a %s!" % e.get("maestro", "otro")
        if e["evento"] == "premio": cortos["premio"] = "¡Gané la medalla de %s!" % e.get("medalla", "")
        if e["evento"] == "expulsado": cortos["expulsado"] = "Me expulsaron del pueblo"
        cortos.update({"hambre": "¡Tengo mucha hambre! 🍽️", "meta cumplida": "¡Cumplí mi meta! 🤩", "frustrado": "No llegué a mi meta 😞"})
        if e["evento"] == "rebasó":
            cortos["rebasó"] = "¡Rebasé a %s!" % e.get("rival", "")
            eventos.append({"t": e["t"], "bot": e.get("rival"), "k": "rebasado", "corto": "Me rebasó %s 😤" % e["bot"],
                            "largo": "Su perseguidor %s lo rebasó." % e["bot"]})
        eventos.append({"t": e["t"], "bot": e["bot"], "k": e["evento"], "corto": cortos.get(e["evento"], e["evento"]),
                        "largo": "<b>%s.</b> %s" % (e["evento"].capitalize(), e["texto"])})
    eventos.sort(key=lambda e: e["t"])
    info = {"capital": CAPITAL, "prueba": estado.get("prueba", False), "bolsa_horas": estado.get("bolsa_horas"),
            "premios": estado.get("premios", {}), "metas": PREMIOS}
    plantilla = open(os.path.join(CARPETA, "plantilla_vida.html"), encoding="utf-8").read()
    with open(os.path.join(CARPETA, archivo), "w", encoding="utf-8") as f:
        f.write(plantilla.replace("__DATOS__", json.dumps({"info": info, "bots": bots, "eventos": eventos}, ensure_ascii=False)))

# ---------------------------- PROGRAMA PRINCIPAL ----------------------------
def estado_nuevo(inicio, fin, prueba):
    e = {"inicio": inicio, "fin": fin, "ultima": inicio - HORA_MS, "prueba": prueba, "bots": {}, "orden": [], "bitacora": []}
    for k, (nombre, desc) in enumerate(FIJOS, 1):
        e["bots"][nombre] = bot_nuevo(nombre, "fijo", k, inicio, desc=desc); e["orden"].append(nombre)
    for k, (nombre, g) in enumerate(fundadores(), 1):
        e["bots"][nombre] = bot_nuevo(nombre, "evolutivo", k, inicio, g); e["orden"].append(nombre)
    return e

def main():
    if sys.stdout is None:   # corriendo en segundo plano (pythonw): el reporte va a arena_log.txt
        sys.stdout = sys.stderr = open(os.path.join(CARPETA, "arena_log.txt"), "a", encoding="utf-8")
        print("\n=== %s ===" % datetime.now(MERIDA).strftime("%d-%b %H:%M"))
    try: sys.stdout.reconfigure(encoding="utf-8")
    except Exception: pass
    args = sys.argv[1:]; prueba = "--prueba" in args
    dias = int(args[args.index("--prueba") + 1]) if prueba and len(args) > args.index("--prueba") + 1 else 21
    arch_estado, arch_html = ("prueba_estado.json", "prueba_tablero.html") if prueba else ("arena_estado.json", "tablero.html")
    ruta = os.path.join(CARPETA, arch_estado)
    if "--reiniciar" in args and os.path.exists(ruta): os.remove(ruta)

    D = preparar_datos(); ultima = D["t"][-1]
    estado = None
    if not prueba and os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f: estado = json.load(f)
        if "orden" not in estado: estado = None           # archivo de la versión anterior: se reinicia
    if estado is None:
        estado = estado_nuevo(ultima - dias * 24 * HORA_MS, ultima, True) if prueba else estado_nuevo(ultima, FIN_MS, False)

    for nombre in completar_fijos(estado, D): print("Nuevo control fijo agregado desde el inicio: %s" % nombre)
    n = avanzar(estado, D)
    with open(ruta, "w", encoding="utf-8") as f: json.dump(estado, f)
    generar_tablero(estado, arch_html, ("Prueba de %d días" % dias) if prueba else "Arena en vivo")
    generar_vida(estado, "prueba_vida.html" if prueba else "vida.html")
    # Examen de graduación: se recalcula una vez al día (después de la práctica de las 18:00) o si no existe
    if not prueba:
        # (la hora del último examen se guarda en el estado, no en la fecha del archivo: así funciona igual en GitHub)
        ruta_ex = os.path.join(CARPETA, "examen.html")
        hora_utc = (estado["ultima"] // HORA_MS) % 24
        edad = time.time() - estado.get("examen_t", 0)
        if not os.path.exists(ruta_ex) or edad > 20 * 3600 or (n and hora_utc in (0, 1) and edad > 3 * 3600):
            try:
                import examen
                _, seg = examen.examinar(estado, D, "examen.html")
                estado["examen_t"] = time.time()
                with open(ruta, "w", encoding="utf-8") as f: json.dump(estado, f)
                print("Examen de graduación actualizado (%.0f s)" % seg)
            except Exception as ex:
                print("No se pudo actualizar el examen: %s" % ex)

    print("Horas procesadas: %d | última vela: %s (Mérida)" % (n, datetime.fromtimestamp(estado["ultima"] / 1000, MERIDA).strftime("%d-%b %H:%M")))
    for nombre in estado["orden"]:
        b = estado["bots"][nombre]; m = metricas(b)
        print("  %-14s %-9s %-11s %+7.2f%%  caída %5.2f%%  ops %3d  aprendió %d/%d"
              % (nombre, b["tipo"], m["nivel"], m["rend"] * 100, m["caida"] * 100, m["ops"], b["aprendizajes"], b["practicas"]))

if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        with open(os.path.join(CARPETA, "arena_log.txt"), "a", encoding="utf-8") as f:
            f.write("ERROR %s\n%s\n" % (datetime.now(MERIDA).strftime("%d-%b %H:%M"), traceback.format_exc()))
        raise
