"""Focos de queimadas no Amazonas nos últimos 30 dias (INPE, Programa Queimadas, satélite de
referência AQUA_M-T). Grava focos.json. Usa os arquivos diários do INPE: baixa os dias que
faltam e relê os dois últimos, que ainda podem mudar. Roda no máximo a cada 6 horas."""
import csv, io, json, os, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))
ARQ = os.path.join(AQUI, "focos.json")
MANAUS = timezone(timedelta(hours=-4))
BASE = "https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/diario/Brasil/focos_diario_br_%s.csv"


def do_dia(dia):
    with urllib.request.urlopen(BASE % dia.strftime("%Y%m%d"), timeout=120) as r:
        linhas = csv.DictReader(io.StringIO(r.read().decode("utf-8")))
        return [[round(float(x["lat"]), 2), round(float(x["lon"]), 2), int(x["municipio_id"])]
                for x in linhas if x["satelite"] == "AQUA_M-T" and x["estado"].upper() == "AMAZONAS"]


def main():
    agora = datetime.now(timezone.utc)
    try:
        with open(ARQ, encoding="utf-8") as f:
            antes = json.load(f)
    except (OSError, ValueError):
        antes = {"dias": {}}
    if antes.get("atualizado") and os.environ.get("FORCAR") != "true":
        if agora - datetime.fromisoformat(antes["atualizado"]) < timedelta(hours=6):
            print("focos.json recente; nada a fazer")
            return
    hoje, dias = agora.date(), {}
    for i in range(30):
        dia = hoje - timedelta(days=i)
        k = dia.isoformat()
        if i >= 2 and k in antes["dias"]:
            dias[k] = antes["dias"][k]
            continue
        try:
            dias[k] = do_dia(dia)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            if i >= 2:
                raise RuntimeError("falta o arquivo do INPE de " + k)  # mantém o focos.json anterior
    datas = sorted(dias)
    with open(ARQ, "w", encoding="utf-8") as f:
        json.dump({"atualizado": agora.astimezone(MANAUS).isoformat(timespec="minutes"), "ini": datas[0],
                   "fim": datas[-1], "total": sum(map(len, dias.values())), "dias": {k: dias[k] for k in datas}},
                  f, ensure_ascii=False, separators=(",", ":"))
    print(datas[0], "a", datas[-1], sum(map(len, dias.values())), "focos")


if __name__ == "__main__":
    main()
