"""PM2,5 por município do Amazonas para a plataforma BioSustentável AM. Grava ar.json.

Cidades com campus da UFAM (Manaus, Itacoatiara, Parintins, Humaitá, Coari e Benjamin Constant):
valor publicado pelo QUALIAR-UFAM (CCA/PCU, https://ufamcca.github.io/qualiar_BETA/).
Demais municípios: sensores PurpleAir, com o mesmo critério:
- canais A e B (cf_1); descarta o sensor quando eles diferem mais de 5 µg/m³ e de 70%;
- correção da EPA para umidade e fumaça (Barkjohn et al., 2022, Sensors 22:9669);
- mediana dos sensores válidos do município;
- classes da Resolução Conama nº 506/2024.
Para poupar a cota da PurpleAir, só consulta a cada 2 horas, apenas os sensores do Amazonas que
o QUALIAR não cobre, e refaz a lista de sensores uma vez por semana."""
import json, os, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from statistics import median

AQUI = os.path.dirname(os.path.abspath(__file__))
MANAUS = timezone(timedelta(hours=-4))
INTERVALO_MIN = 110
CLASSES = [(15, "Boa"), (50, "Moderada"), (75, "Ruim"), (125, "Muito Ruim"), (float("inf"), "Péssima")]
QUALIAR = "https://ufamcca.github.io/qualiar_BETA/data/"
CIDADES = {"Manaus": "", "Itacoatiara": "regioes/itacoatiara/", "Parintins": "regioes/parintins/",
           "Humaitá": "regioes/humaita/", "Coari": "regioes/coari/", "Benjamin Constant": "regioes/benjamin/"}


def ler(nome, padrao=None):
    try:
        with open(os.path.join(AQUI, nome), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return padrao


def gravar(nome, dado):
    with open(os.path.join(AQUI, nome), "w", encoding="utf-8") as f:
        json.dump(dado, f, ensure_ascii=False, indent=1)


def baixar(url, **cab):
    with urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=60) as r:
        return json.load(r)


def nivel(pm):
    return next(n for lim, n in CLASSES if pm <= lim)


def dentro_anel(x, y, anel):
    dentro, j = False, len(anel) - 1
    for i in range(len(anel)):
        xi, yi = anel[i]; xj, yj = anel[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            dentro = not dentro
        j = i
    return dentro


def municipio(lon, lat, mun, sedes):
    for f in mun["features"]:
        g = f["geometry"]
        for p in [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]:
            if dentro_anel(lon, lat, p[0]) and not any(dentro_anel(lon, lat, h) for h in p[1:]):
                return sedes[f["properties"]["codarea"]][0]
    return None


def corrigir(cf1, ur):
    """Equações de Barkjohn et al. (2022): nacional até 570, transição até 611 e fumaça extrema acima."""
    ur = 50 if ur is None else min(100, max(0, ur))
    comum = 0.524 * cf1 - 0.0862 * ur + 5.75
    extrema = 4.21e-4 * cf1 ** 2 + 0.392 * cf1 + 3.44
    if cf1 < 570:
        v = comum
    elif cf1 < 611:
        peso = 0.0244 * cf1 - 13.9
        v = peso * extrema + (1 - peso) * comum
    else:
        v = extrema
    return max(0.0, v)


def leitura(a, b, ur):
    v = [x for x in (a, b) if x is not None]
    if not v:
        return None
    media = sum(v) / len(v)
    if len(v) == 2 and abs(a - b) > 5 and abs(a - b) / max(media, 1e-6) > 0.7:
        return None
    return corrigir(max(0.0, media), ur)


def do_qualiar(agora):
    saida = {}
    for cidade, pasta in CIDADES.items():
        try:
            d = baixar(QUALIAR + pasta + "qualiar.json")
            t = datetime.fromisoformat(d["gerado_em"].replace("Z", "+00:00"))
            pm = d["atual"]["mediana"]
            if pm is not None and agora - t < timedelta(hours=3):
                saida[cidade] = {"pm": pm, "n": d["atual"]["n_sensores"], "nivel": nivel(pm),
                                 "fonte": "QUALIAR-UFAM", "quando": t.astimezone(MANAUS).strftime("%Y-%m-%dT%H:%M")}
        except Exception as e:
            print("QUALIAR indisponível em", cidade, type(e).__name__)
    return saida


def purpleair(**q):
    q = {"location_type": "0", "max_age": "3600", **q}
    d = baixar("https://api.purpleair.com/v1/sensors?" + urllib.parse.urlencode(q),
               **{"X-API-Key": os.environ["PURPLEAIR_KEY"]})
    return [dict(zip(d["fields"], linha)) for linha in d["data"]]


def main():
    agora = datetime.now(timezone.utc)
    antes = ler("ar.json", {})
    if antes.get("metodo") and os.environ.get("FORCAR") != "true":
        idade = agora - datetime.strptime(antes["quando"], "%Y-%m-%dT%H:%M").replace(tzinfo=MANAUS)
        if idade < timedelta(minutes=INTERVALO_MIN):
            print("ar.json tem", int(idade.total_seconds() // 60), "min; nada a fazer")
            return
    M = do_qualiar(agora)
    campos = "pm2.5_cf_1_a,pm2.5_cf_1_b,humidity"
    lista = ler("sensores.json", {})
    if not lista.get("em") or agora - datetime.fromisoformat(lista["em"]) > timedelta(days=7):
        mun, sedes = ler("mun.json"), ler("sedes.json")
        dados = purpleair(fields="latitude,longitude," + campos, max_age="604800",
                          nwlng="-73.9", nwlat="2.3", selng="-56.0", selat="-9.9")
        S = {}
        for s in dados:
            m = municipio(s["longitude"], s["latitude"], mun, sedes)
            if m:
                S[str(s["sensor_index"])] = m
        lista = {"em": agora.isoformat(timespec="seconds"), "S": S}
        gravar("sensores.json", lista)
    ids = [i for i, m in lista["S"].items() if m not in M]
    por_mun = {}
    for s in purpleair(fields=campos, show_only=",".join(ids)) if ids else []:
        v = leitura(s["pm2.5_cf_1_a"], s["pm2.5_cf_1_b"], s["humidity"])
        if v is not None:
            por_mun.setdefault(lista["S"][str(s["sensor_index"])], []).append(v)
    for m, v in por_mun.items():
        pm = round(median(v), 1)
        M[m] = {"pm": pm, "n": len(v), "nivel": nivel(pm), "fonte": "PurpleAir"}
    quando = agora.astimezone(MANAUS).strftime("%Y-%m-%dT%H:%M")
    gravar("ar.json", {"quando": quando, "fonte": "QUALIAR-UFAM e PurpleAir",
                       "metodo": "correção EPA (Barkjohn et al., 2022), mediana dos sensores, Conama 506/2024",
                       "M": dict(sorted(M.items()))})
    print(quando, len(M), "municípios;", len(ids), "sensores consultados; Manaus:", M.get("Manaus"))


if __name__ == "__main__":
    main()
