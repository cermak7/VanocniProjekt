# Projekt: Plánovač služeb lékařů
# Autor:   Filip Čermák
# Soubor:  konfigurace.py - načtení JSON souboru a příprava dat pro hledání

import json
import random
from itertools import combinations
from pathlib import Path

DNY_TYDNE = ["Po", "Út", "St", "Čt", "Pá", "So", "Ne"]
TYPY = ["denni", "nocni"]
ZADANI = Path(__file__).resolve().parent.parent / "zadani"

# Co smí být v JSON
POCTY = {"dny", "denni", "nocni", "denni_vikend", "nocni_vikend"}
OBECNE = {"nazev", "rezim", "prvni_den", "lekari", "denni_dny", "nocni_dny",
          "min_kvalifikace", "min_kvalifikace_denni", "min_kvalifikace_nocni"}
OSOBNI = {"kvalifikace", "vyjimky", "preferuje", "musi_denni", "musi_nocni",
          "nikdy_s", "jen_s", "jen_vikend_s"}
# Pravidla, která jdou napsat společně pro všechny i u jednoho lékaře
CISELNA = {"max_smen_za_den", "max_dni_v_rade", "min_smen", "max_smen", "min_tyden", "max_tyden",
           "min_dennich", "max_dennich", "min_dennich_tyden", "max_dennich_tyden",
           "min_nocnich", "max_nocnich", "min_nocnich_tyden", "max_nocnich_tyden",
           "min_vikendovych", "max_vikendovych"}
OSTATNI = {"po_nocni_ne_denni", "zakaz_dvou_nocnich", "dovolena", "konference", "nemuze",
           "jen_denni", "jen_nocni"}


class ChybaPlanovani(Exception):
    pass


def nacti_konfiguraci(soubor):
    """Načte a zkontroluje JSON. Stačí i název ze složky zadani, třeba VO1."""
    cesta = Path(soubor)
    if not cesta.is_file():
        cesta = (ZADANI / soubor).with_suffix(".json")
    if not cesta.is_file():
        raise ChybaPlanovani(f"Soubor {cesta} neexistuje.")
    try:
        cfg = json.loads(cesta.read_text(encoding="utf-8-sig"))
        zkontroluj(cfg)
        priprav(cfg)  # zkusí, jestli jsou hodnoty v pořádku
    except json.JSONDecodeError as chyba:
        raise ChybaPlanovani(f"Překlep v JSON na řádku {chyba.lineno} nebo těsně nad ním, "
                             "zkontroluj čárky, uvozovky a závorky.")
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as chyba:
        raise ChybaPlanovani(f"Zadání {cesta.name} nejde použít: {chyba}")
    return cfg


def zkontroluj(cfg):
    """Najde chybějící údaje a překlepy."""
    chybi = {"dny", "denni", "nocni", "lekari"} - set(cfg)
    if chybi:
        raise ChybaPlanovani("V zadání chybí: " + ", ".join(sorted(chybi)))
    rozeber_rezim(cfg.get("rezim", "bez"))
    lekari = cfg["lekari"]

    # Co v JSON je, ale program to nezná
    nezname = set(cfg) - POCTY - OBECNE - CISELNA - OSTATNI
    for lekar in lekari.values():
        nezname.update(set(lekar) - OSOBNI - CISELNA - OSTATNI)
        if "preferuje" in lekar and lekar["preferuje"] not in TYPY:
            nezname.add(lekar["preferuje"])
        for vztah in ("nikdy_s", "jen_s", "jen_vikend_s"):
            nezname.update(set(lekar.get(vztah, [])) - set(lekari))
    for cast in [cfg] + list(lekari.values()):
        nezname.update(set(cast.get("nemuze", [])) - set(DNY_TYDNE))
        for klic in cast:
            if klic in POCTY | CISELNA and type(cast[klic]) is not int:
                raise ChybaPlanovani(f"{klic} musí být celé číslo bez uvozovek.")
    if nezname:
        raise ChybaPlanovani("Neznámé hodnoty v zadání: " + ", ".join(sorted(nezname)))


def rozeber_rezim(text):
    """Převede třeba 'limit 10' na dvojici ('limit', 10)."""
    if text == "bez":
        return "bez", 0
    druh, _, cislo = text.partition(" ")
    if druh in ("limit", "timeout") and cislo.isdecimal() and int(cislo) > 0:
        return druh, int(cislo)
    raise ChybaPlanovani("Režim zadej jako: bez | limit N | timeout X")


def rozbal_dny(polozky):
    """Převede třeba [3, "8-10"] na dny 3, 8, 9, 10."""
    dny = set()
    for polozka in polozky:
        text = str(polozka)
        if "-" in text:
            od, do = text.split("-")
            dny.update(range(int(od), int(do) + 1))
        else:
            dny.add(int(text))
    return dny


def nazev_dne(cfg, den):
    """Zjistí, který den v týdnu to je, třeba den 8 = Po."""
    zacatek = DNY_TYDNE.index(cfg.get("prvni_den", "Po"))
    return DNY_TYDNE[(zacatek + den - 1) % 7]  # po neděli je zase pondělí


def je_vikend(cfg, den):
    """Zjistí, jestli je den sobota nebo neděle."""
    return nazev_dne(cfg, den) in ("So", "Ne")


def pravidlo(cfg, jmeno, klic, vychozi=None):
    """Najde pravidlo u lékaře, a když tam není, vezme společné."""
    lekar = cfg["lekari"][jmeno]
    if klic in lekar:
        return lekar[klic]
    return cfg.get(klic, vychozi)


def potreba(cfg, den, typ):
    """Kolik lékařů je potřeba na směnu."""
    for dny, pocet in cfg.get(typ + "_dny", {}).items():  # třeba {"24": 1, "25-28": 3}
        if den in rozbal_dny([dny]):
            return pocet
    if je_vikend(cfg, den) and typ + "_vikend" in cfg:
        return cfg[typ + "_vikend"]
    return cfg[typ]


def plati_v_den(omezeni, den):
    """Omezení je buď true (platí pořád), nebo seznam dnů."""
    if omezeni is True:
        return True
    return den in rozbal_dny(omezeni)


def muze_slouzit(cfg, jmeno, den, typ):
    """Zjistí, jestli lékař smí v daný den na daný typ směny."""
    if den in rozbal_dny(pravidlo(cfg, jmeno, "dovolena", [])):
        return False
    if den in rozbal_dny(pravidlo(cfg, jmeno, "konference", [])):
        return False
    vyjimky = rozbal_dny(cfg["lekari"][jmeno].get("vyjimky", []))
    if nazev_dne(cfg, den) in pravidlo(cfg, jmeno, "nemuze", []) and den not in vyjimky:
        return False
    if typ == "nocni" and plati_v_den(pravidlo(cfg, jmeno, "jen_denni", []), den):
        return False
    if typ == "denni" and plati_v_den(pravidlo(cfg, jmeno, "jen_nocni", []), den):
        return False
    return True


def skupina_vyhovuje(cfg, skupina, den, typ):
    """Zkontroluje kvalifikace a kdo s kým smí sloužit."""
    if not skupina:
        return True
    pozadavky = cfg.get("min_kvalifikace_" + typ, cfg.get("min_kvalifikace", {}))
    for kvalifikace, minimum in pozadavky.items():
        pocet = 0
        for jmeno in skupina:
            if kvalifikace in cfg["lekari"][jmeno].get("kvalifikace", []):
                pocet += 1
        if pocet < minimum:
            return False
    for jmeno in skupina:
        lekar = cfg["lekari"][jmeno]
        zakazani = set(lekar.get("nikdy_s", []))
        if not je_vikend(cfg, den):
            zakazani.update(lekar.get("jen_vikend_s", []))
        if zakazani & set(skupina):  # je ve skupině někdo zakázaný?
            return False
        if "jen_s" in lekar and not set(lekar["jen_s"]) & set(skupina):
            return False
    return True


def proti_preferenci(preference, skupina, typ):
    """Kolik lékařů by chtělo radši opačnou směnu."""
    pocet = 0
    for jmeno in skupina:
        if jmeno in preference and preference[jmeno] != typ:
            pocet += 1
    return pocet


def povolene_skupiny(cfg, den, typ):
    """Najde všechny skupiny lékařů, které smějí na jednu směnu."""
    mohou = []
    for jmeno in cfg["lekari"]:
        if muze_slouzit(cfg, jmeno, den, typ):
            mohou.append(jmeno)
    skupiny = []
    for skupina in combinations(mohou, potreba(cfg, den, typ)):
        if skupina_vyhovuje(cfg, skupina, den, typ):
            skupiny.append(skupina)
    return skupiny


def pravidla_na_pocet(cfg):
    """Sepíše pravidla na počet směn: (jméno, kterých směn se týká, minimum, maximum)."""
    smen = 2 * cfg["dny"]
    vikendy = [smena for smena in range(smen) if je_vikend(cfg, smena // 2 + 1)]
    useky = [  # sudé směny jsou denní, liché noční
        (range(smen), "min_smen", "max_smen"),
        (range(0, smen, 2), "min_dennich", "max_dennich"),
        (range(1, smen, 2), "min_nocnich", "max_nocnich"),
        (vikendy, "min_vikendovych", "max_vikendovych"),
    ]
    for od in range(0, smen, 14):  # týden = 14 směn
        do = min(od + 14, smen)
        useky.append((range(od, do), "min_tyden", "max_tyden"))
        useky.append((range(od, do, 2), "min_dennich_tyden", "max_dennich_tyden"))
        useky.append((range(od + 1, do, 2), "min_nocnich_tyden", "max_nocnich_tyden"))
    pocty = []
    for jmeno, lekar in cfg["lekari"].items():
        for usek, klic_min, klic_max in useky:
            minimum = pravidlo(cfg, jmeno, klic_min, 0)
            maximum = pravidlo(cfg, jmeno, klic_max, smen)
            if minimum > len(usek):
                raise ChybaPlanovani(f"{jmeno}: {klic_min} je víc, než kolik je takových směn.")
            if minimum > 0 or maximum < smen:
                pocty.append((jmeno, usek, minimum, maximum))
        # Povinná směna = z té jediné směny musí mít aspoň 1
        for den in rozbal_dny(lekar.get("musi_denni", [])):
            pocty.append((jmeno, [2 * den - 2], 1, smen))
        for den in rozbal_dny(lekar.get("musi_nocni", [])):
            pocty.append((jmeno, [2 * den - 1], 1, smen))
    return pocty


def priprav(cfg):
    """Připraví z konfigurace data pro hledání."""
    plan = {
        "skupiny": [],  # pro každou směnu seznam skupin, které na ni smějí
        "pocty": pravidla_na_pocet(cfg),
        "preference": {},
        "jedna_denne": set(),
        "po_nocni_volno": set(),
        "ne_dve_nocni": set(),
        "max_v_rade": {},
    }
    for jmeno, lekar in cfg["lekari"].items():
        if "preferuje" in lekar:
            plan["preference"][jmeno] = lekar["preferuje"]
        if pravidlo(cfg, jmeno, "max_smen_za_den") == 1:
            plan["jedna_denne"].add(jmeno)
        if pravidlo(cfg, jmeno, "po_nocni_ne_denni"):
            plan["po_nocni_volno"].add(jmeno)
        if pravidlo(cfg, jmeno, "zakaz_dvou_nocnich"):
            plan["ne_dve_nocni"].add(jmeno)
        if pravidlo(cfg, jmeno, "max_dni_v_rade") is not None:
            plan["max_v_rade"][jmeno] = pravidlo(cfg, jmeno, "max_dni_v_rade")

    # Směny jdou po sobě: den 1 denní, den 1 noční, den 2 denní, ...
    nahoda = random.Random(1)  # pokaždé stejné pořadí
    for den in range(1, cfg["dny"] + 1):
        for typ in TYPY:
            skupiny = povolene_skupiny(cfg, den, typ)
            nahoda.shuffle(skupiny)  # ať neslouží pořád ti samí
            # dopředu dá skupiny, kterým směna vyhovuje
            skupiny.sort(key=lambda skupina: proti_preferenci(plan["preference"], skupina, typ))
            plan["skupiny"].append(skupiny)
    return plan
