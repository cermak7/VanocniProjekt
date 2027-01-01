# Projekt: Planovac sluzeb lekaru, autor: Filip Cermak
# Soubor:  pravidla.py - nacteni zadani, pravidla a hledani rozpisu
# Smeny jdou za sebou a cisluji se od 0: den 1 denni, den 1 nocni, den 2 denni, ...

import json
import random
from itertools import combinations
from pathlib import Path

SLOZKA = Path(__file__).resolve().parent.parent
DNY = ["Po", "Ut", "St", "Ct", "Pa", "So", "Ne"]
POCTY = ["smen", "dennich", "nocnich", "vikendovych", "tyden", "dennich_tyden", "nocnich_tyden"]
ZNAME = {"nazev", "rezim", "dny", "prvni_den", "denni", "nocni", "denni_vikend", "nocni_vikend", "lekari",
         "max_smen_za_den", "po_nocni_ne_denni", "zakaz_dvou_nocnich", "max_dni_v_rade", "min_kvalifikace",
         "kvalifikace", "dovolena", "konference", "nemuze", "vyjimky", "jen_denni", "jen_nocni", "preferuje",
         "nikdy_s", "jen_s", "jen_vikend_s"}


def nacti(nazev):
    """Nacte JSON ze slozky zadani a najde v nem preklepy."""
    cfg = json.loads((SLOZKA / "zadani" / f"{nazev}.json").read_text(encoding="utf-8-sig"))
    zname = ZNAME | {"min_" + p for p in POCTY} | {"max_" + p for p in POCTY}
    nezname = set(cfg) - zname
    for lekar in cfg["lekari"].values():
        nezname |= set(lekar) - zname
        for klic in ("nikdy_s", "jen_s", "jen_vikend_s", "nemuze"):
            nezname |= set(lekar.get(klic, [])) - set(cfg["lekari"]) - set(DNY)
    if nezname:
        raise ValueError(f"tohle v zadani neznam: {nezname}")
    return cfg


def pravidlo(cfg, jmeno, klic, vychozi):
    """Vezme pravidlo lekare, jinak spolecne, jinak vychozi hodnotu."""
    return cfg["lekari"][jmeno].get(klic, cfg.get(klic, vychozi))


def nazev_dne(cfg, den):
    return DNY[(DNY.index(cfg.get("prvni_den", "Po")) + den - 1) % 7]


def plati(dny, den):
    """Je den v seznamu? Seznam je treba [3, "8-14"], nebo true = porad."""
    if dny is True:
        return True
    for polozka in dny or []:
        casti = str(polozka).split("-")  # "8-14" da ["8", "14"], 3 da ["3"]
        if int(casti[0]) <= den <= int(casti[-1]):
            return True
    return False


def muze_slouzit(cfg, jmeno, den, typ):
    """Smi lekar v tenhle den na tenhle typ smeny?"""
    opacny = "jen_nocni" if typ == "denni" else "jen_denni"
    for klic in ("dovolena", "konference", opacny):
        if plati(pravidlo(cfg, jmeno, klic, []), den):
            return False
    vyjimka = plati(pravidlo(cfg, jmeno, "vyjimky", []), den)
    return vyjimka or nazev_dne(cfg, den) not in pravidlo(cfg, jmeno, "nemuze", [])


def skupina_smi(cfg, skupina, vikend):
    """Ma skupina potrebne kvalifikace a smi jeji lekari slouzit spolu?"""
    lekari = cfg["lekari"]
    for kvalifikace, minimum in cfg.get("min_kvalifikace", {}).items():
        if len([j for j in skupina if kvalifikace in lekari[j].get("kvalifikace", [])]) < minimum:
            return False
    for jmeno in skupina:
        lekar = lekari[jmeno]
        zakazani = lekar.get("nikdy_s", []) + ([] if vikend else lekar.get("jen_vikend_s", []))
        if set(zakazani) & set(skupina):
            return False
        if "jen_s" in lekar and not set(lekar["jen_s"]) & set(skupina):
            return False
    return True


def priprav(cfg):
    """Predem spocita skupiny pro kazdou smenu a pravidla na pocet smen."""
    random.seed(1)  # pokazde stejne zamichani
    skupiny = []
    for den in range(1, cfg["dny"] + 1):
        vikend = nazev_dne(cfg, den) in ("So", "Ne")
        for typ in ("denni", "nocni"):
            mohou = [j for j in cfg["lekari"] if muze_slouzit(cfg, j, den, typ)]
            kolik = cfg.get(typ + "_vikend", cfg[typ]) if vikend else cfg[typ]
            dobre = [s for s in combinations(mohou, kolik) if skupina_smi(cfg, s, vikend)]
            random.shuffle(dobre)  # at neslouzi porad ti sami
            # dopredu skupiny, kde je nejmin lekaru proti sve preferenci
            dobre.sort(key=lambda s: len([j for j in s if pravidlo(cfg, j, "preferuje", typ) != typ]))
            skupiny.append(dobre)
        if cfg.get("max_smen_za_den") == 1:
            if not any(set(d).isdisjoint(n) for d in skupiny[-2] for n in skupiny[-1]):
                raise ValueError(f"den {den} ({nazev_dne(cfg, den)}) nejde obsadit, rozpis neexistuje")

    smen = len(skupiny)
    vikendy = [s for s in range(smen) if nazev_dne(cfg, s // 2 + 1) in ("So", "Ne")]
    useky = [("smen", range(smen)), ("dennich", range(0, smen, 2)), ("nocnich", range(1, smen, 2)),
             ("vikendovych", vikendy)]
    for od in range(0, smen, 14):  # tyden ma 14 smen
        do = min(od + 14, smen)
        useky += [("tyden", range(od, do)), ("dennich_tyden", range(od, do, 2)),
                  ("nocnich_tyden", range(od + 1, do, 2))]
    pocty = []
    for jmeno in cfg["lekari"]:
        for nazev, usek in useky:
            minimum = pravidlo(cfg, jmeno, "min_" + nazev, 0)
            maximum = pravidlo(cfg, jmeno, "max_" + nazev, smen)
            if minimum > len(usek):
                raise ValueError(f"{jmeno}: min_{nazev} je vic, nez kolik je takovych smen")
            if minimum > 0 or maximum < smen:
                pocty.append((jmeno, usek, minimum, maximum))
    return {"cfg": cfg, "skupiny": skupiny, "pocty": pocty}


def moznosti(plan, rozpis):
    """Ktere skupiny smeji na dalsi smenu, kdyz uz je hotovy zacatek rozpisu?"""
    cfg = plan["cfg"]
    smena = len(rozpis)
    nocni = smena % 2 == 1
    nesmi = set()
    musi = set()

    if smena > 0:
        for jmeno in rozpis[-1]:  # kdo slouzil tesne predtim
            if nocni and pravidlo(cfg, jmeno, "max_smen_za_den", 2) == 1:
                nesmi.add(jmeno)
            if not nocni and pravidlo(cfg, jmeno, "po_nocni_ne_denni", False):
                nesmi.add(jmeno)
    if nocni and smena > 1:
        for jmeno in rozpis[-2]:  # kdo mel minulou nocni
            if pravidlo(cfg, jmeno, "zakaz_dvou_nocnich", False):
                nesmi.add(jmeno)

    for jmeno in cfg["lekari"]:
        limit = pravidlo(cfg, jmeno, "max_dni_v_rade", 0)
        dny = rozpis[:smena - smena % 2][-2 * limit:]  # poslednich "limit" celych dnu
        if limit and len(dny) == 2 * limit:
            if all(jmeno in dny[i] + dny[i + 1] for i in range(0, len(dny), 2)):
                nesmi.add(jmeno)

    for jmeno, usek, minimum, maximum in plan["pocty"]:
        if smena in usek:
            slouzil = len([s for s in usek if s < smena and jmeno in rozpis[s]])
            zbyva = len([s for s in usek if s >= smena])
            if slouzil + zbyva < minimum:
                return []  # minimum uz nejde splnit
            if slouzil + zbyva == minimum:
                musi.add(jmeno)
            if slouzil >= maximum:
                nesmi.add(jmeno)
    return [s for s in plan["skupiny"][smena] if nesmi.isdisjoint(s) and musi.issubset(s)]


def hledej(plan, rozpis):
    """Pridava smenu po smene. Kdyz to dal nejde, vrati se o krok zpet."""
    if len(rozpis) == len(plan["skupiny"]):
        yield rozpis
        return
    yield None  # nic hotoveho, ale worker muze zkontrolovat pauzu
    for skupina in moznosti(plan, rozpis):
        yield from hledej(plan, rozpis + [skupina])


def kdo_zaskoci(plan, rozpis, nemocny, smena):
    """Kdo muze vzit smenu za nemocneho? Nejodpocatejsi je prvni."""
    plan = {**plan, "pocty": [p for p in plan["pocty"] if p[0] != nemocny]}
    nahradnici = []
    for skupina in plan["skupiny"][smena]:
        novi = set(skupina) - set(rozpis[smena])
        if nemocny in skupina or len(novi) != 1:
            continue
        jmeno = novi.pop()
        novy = rozpis[:smena] + [skupina] + rozpis[smena + 1:]
        if all(novy[s] in moznosti(plan, novy[:s]) for s in range(len(novy))):
            mezery = [abs(s - smena) - 1 for s in range(len(rozpis)) if jmeno in rozpis[s]]
            nahradnici.append((12 * min(mezery, default=len(rozpis)), jmeno))
    return sorted(nahradnici, reverse=True)
