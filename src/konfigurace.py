# Projekt: Plánovač služeb lékařů
# Autor:   Filip Čermák
# Soubor:  konfigurace.py - načtení JSON souboru a příprava dat pro hledání

import json
import random
from itertools import combinations
from pathlib import Path

DNY_TYDNE = ["Po", "Út", "St", "Čt", "Pá", "So", "Ne"]
TYPY = ["denni", "nocni"]
SCENARE = Path(__file__).resolve().parent.parent / "test" / "scenare"

# Co smí být v JSON
OBECNE = {"nazev", "rezim", "dny", "prvni_den", "lekari", "denni", "nocni",
          "denni_vikend", "nocni_vikend", "denni_dny", "nocni_dny"}
OSOBNI = {"kvalifikace", "vyjimky", "preferuje"}
# Pravidla, která zkouší vypnout příkaz proc
PRAVIDLA = ["min_kvalifikace", "max_smen_za_den", "po_nocni_ne_denni", "zakaz_dvou_nocnich",
            "max_dni_v_rade", "min_smen", "max_smen", "min_tyden", "max_tyden",
            "min_dennich_tyden", "max_dennich_tyden", "dovolena", "konference", "nemuze",
            "jen_denni", "jen_nocni", "nikdy_s", "jen_s", "jen_vikend_s"]


class ChybaPlanovani(Exception):
    pass


def nacti_konfiguraci(soubor):
    """Načte a zkontroluje JSON. Stačí i jméno scénáře, třeba VO1."""
    cesta = Path(soubor)
    if not cesta.is_file():
        cesta = (SCENARE / soubor).with_suffix(".json")
    try:
        cfg = json.loads(cesta.read_text(encoding="utf-8-sig"))
        zkontroluj(cfg)
        priprav(cfg)  # zkusí, jestli jsou hodnoty v pořádku
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as chyba:
        raise ChybaPlanovani(f"Konfiguraci {cesta.name} nejde použít: {chyba}")
    return cfg


def zkontroluj(cfg):
    """Najde chybějící údaje a překlepy."""
    chybi = {"dny", "denni", "nocni", "lekari"} - set(cfg)
    if chybi:
        raise ChybaPlanovani("V konfiguraci chybí: " + ", ".join(sorted(chybi)))
    rozeber_rezim(cfg.get("rezim", "bez"))
    nezname = set(cfg) - OBECNE - set(PRAVIDLA)
    for lekar in cfg["lekari"].values():
        nezname |= set(lekar) - OSOBNI - set(PRAVIDLA)
        nezname |= set(lekar.get("nemuze", [])) - set(DNY_TYDNE)
        nezname |= {lekar.get("preferuje", "denni")} - set(TYPY)
        for vztah in ("nikdy_s", "jen_s", "jen_vikend_s"):
            nezname |= set(lekar.get(vztah, [])) - set(cfg["lekari"])
    if nezname:
        raise ChybaPlanovani("Neznámé hodnoty v konfiguraci: " + ", ".join(sorted(nezname)))


def rozeber_rezim(text):
    """Převede třeba 'limit 10' na dvojici ('limit', 10)."""
    druh, _, cislo = text.partition(" ")
    if text == "bez":
        return "bez", 0
    if druh in ("limit", "timeout") and cislo.isdecimal() and int(cislo) > 0:
        return druh, int(cislo)
    raise ChybaPlanovani("Režim zadej jako: bez | limit N | timeout X")


def rozbal_dny(polozky):
    """Převede třeba [3, "8-10"] na dny 3, 8, 9, 10."""
    dny = set()
    for polozka in polozky:
        od, _, do = str(polozka).partition("-")
        dny.update(range(int(od), int(do or od) + 1))
    return dny


def nazev_dne(cfg, den):
    """Zjistí, který den v týdnu to je, třeba den 8 = Po."""
    return DNY_TYDNE[(DNY_TYDNE.index(cfg.get("prvni_den", "Po")) + den - 1) % 7]


def pravidlo(cfg, jmeno, klic, vychozi=None):
    """Najde pravidlo u lékaře, a když tam není, vezme společné."""
    return cfg["lekari"][jmeno].get(klic, cfg.get(klic, vychozi))


def potreba(cfg, den, typ):
    """Kolik lékařů je potřeba na směnu."""
    if str(den) in cfg.get(typ + "_dny", {}):
        return cfg[typ + "_dny"][str(den)]
    if nazev_dne(cfg, den) in ("So", "Ne"):
        return cfg.get(typ + "_vikend", cfg[typ])
    return cfg[typ]


def prekazka(cfg, jmeno, den, typ):
    """Vrátí důvod, proč lékař nemůže, nebo None, když může."""
    for klic in ("dovolena", "konference"):
        if den in rozbal_dny(pravidlo(cfg, jmeno, klic, [])):
            return klic
    vyjimky = rozbal_dny(cfg["lekari"][jmeno].get("vyjimky", []))
    if nazev_dne(cfg, den) in pravidlo(cfg, jmeno, "nemuze", []) and den not in vyjimky:
        return "nemůže v " + nazev_dne(cfg, den)
    for klic, zakazany_typ in (("jen_denni", "nocni"), ("jen_nocni", "denni")):
        omezeni = pravidlo(cfg, jmeno, klic, [])  # true = pořád, seznam = jen v tyto dny
        if typ == zakazany_typ and (omezeni is True or den in rozbal_dny(omezeni)):
            return klic
    return None


def skupina_vyhovuje(cfg, skupina, den):
    """Zkontroluje kvalifikace a kdo s kým smí sloužit."""
    if not skupina:
        return True
    for kvalifikace, minimum in cfg.get("min_kvalifikace", {}).items():
        if sum(kvalifikace in cfg["lekari"][j].get("kvalifikace", []) for j in skupina) < minimum:
            return False
    vsedni = nazev_dne(cfg, den) not in ("So", "Ne")
    for jmeno in skupina:
        lekar = cfg["lekari"][jmeno]
        zakazani = lekar.get("nikdy_s", []) + (lekar.get("jen_vikend_s", []) if vsedni else [])
        if not set(skupina).isdisjoint(zakazani):
            return False
        if "jen_s" in lekar and set(skupina).isdisjoint(lekar["jen_s"]):
            return False
    return True


def proti_preferenci(preference, skupina, typ):
    """Kolik lékařů by chtělo radši opačnou směnu."""
    return sum(preference.get(jmeno, typ) != typ for jmeno in skupina)


def priprav(cfg):
    """Připraví z konfigurace data pro hledání."""
    lekari = cfg["lekari"]
    preference = {j: lekari[j]["preferuje"] for j in lekari if "preferuje" in lekari[j]}
    # Směny: 0 = den 1 denní, 1 = den 1 noční, 2 = den 2 denní, ...
    skupiny = []
    nahoda = random.Random(1)  # pokaždé stejné pořadí
    for den in range(1, cfg["dny"] + 1):
        for typ in TYPY:
            mohou = [j for j in lekari if not prekazka(cfg, j, den, typ)]
            vyber = [s for s in combinations(mohou, potreba(cfg, den, typ))
                     if skupina_vyhovuje(cfg, s, den)]
            nahoda.shuffle(vyber)  # ať neslouží pořád ti samí
            vyber.sort(key=lambda s: proti_preferenci(preference, s, typ))
            skupiny.append(vyber)
    # Pravidla na počet směn: (jméno, úsek, minimum, maximum)
    smen = 2 * cfg["dny"]
    useky = [(range(smen), "min_smen", "max_smen")]
    for od in range(0, smen, 14):  # týden = 14 směn
        useky.append((range(smen)[od:od + 14], "min_tyden", "max_tyden"))
        useky.append((range(smen)[od:od + 14:2], "min_dennich_tyden", "max_dennich_tyden"))
    pocty = [(jmeno, usek, pravidlo(cfg, jmeno, klic_min, 0), pravidlo(cfg, jmeno, klic_max, smen))
             for jmeno in lekari for usek, klic_min, klic_max in useky]
    return {
        "skupiny": skupiny,
        "pocty": [p for p in pocty if p[2] > 0 or p[3] < smen],
        "preference": preference,
        "jedna_denne": {j for j in lekari if pravidlo(cfg, j, "max_smen_za_den") == 1},
        "po_nocni_volno": {j for j in lekari if pravidlo(cfg, j, "po_nocni_ne_denni")},
        "ne_dve_nocni": {j for j in lekari if pravidlo(cfg, j, "zakaz_dvou_nocnich")},
        "max_v_rade": {j: pravidlo(cfg, j, "max_dni_v_rade", cfg["dny"]) for j in lekari},
    }
