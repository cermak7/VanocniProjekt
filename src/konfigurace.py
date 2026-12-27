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

# Klíče, které popisují zadání a nejdou "vypnout"
OBECNE = {"nazev", "rezim", "dny", "prvni_den", "lekari", "denni", "nocni",
          "denni_vikend", "nocni_vikend", "denni_dny", "nocni_dny"}
OSOBNI = {"kvalifikace", "vyjimky", "preferuje"}
# Pravidla, která příkaz proc umí jedno po druhém vypnout
PRAVIDLA = ["min_kvalifikace", "max_smen_za_den", "po_nocni_ne_denni", "zakaz_dvou_nocnich",
            "max_dni_v_rade", "min_smen", "max_smen", "min_tyden", "max_tyden",
            "min_dennich_tyden", "max_dennich_tyden", "dovolena", "konference", "nemuze",
            "jen_denni", "jen_nocni", "nikdy_s", "jen_s", "jen_vikend_s"]


class ChybaPlanovani(Exception):
    pass


def nacti_konfiguraci(soubor):
    """Načte a zkontroluje JSON; samotné jméno (VO1) hledá ve složce test/scenare."""
    cesta = Path(soubor)
    if not cesta.is_file():
        cesta = (SCENARE / soubor).with_suffix(".json")
    try:
        cfg = json.loads(cesta.read_text(encoding="utf-8-sig"))  # -sig: zvládne i BOM z Windows
        zkontroluj(cfg)
        priprav(cfg)  # zkušební příprava odhalí hodnoty špatného typu
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as chyba:
        raise ChybaPlanovani(f"Konfiguraci {cesta.name} nejde použít: {chyba}")
    return cfg


def zkontroluj(cfg):
    """Odhalí chybějící klíče a překlepy v názvech pravidel, dnech a jménech lékařů."""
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
    """Převede 'bez', 'limit 10' nebo 'timeout 5' na dvojici (druh, číslo)."""
    druh, _, cislo = text.partition(" ")
    if text == "bez":
        return "bez", 0
    if druh in ("limit", "timeout") and cislo.isdecimal() and int(cislo) > 0:
        return druh, int(cislo)
    raise ChybaPlanovani("Režim zadej jako: bez | limit N | timeout X")


def rozbal_dny(polozky):
    """Převede například [3, "8-14"] na množinu dnů {3, 8, 9, 10, 11, 12, 13, 14}."""
    dny = set()
    for polozka in polozky:
        od, _, do = str(polozka).partition("-")
        dny.update(range(int(od), int(do or od) + 1))
    return dny


def nazev_dne(cfg, den):
    """Den číslo 1 je 'prvni_den' z konfigurace, další dny se opakují po sedmi."""
    return DNY_TYDNE[(DNY_TYDNE.index(cfg.get("prvni_den", "Po")) + den - 1) % 7]


def pravidlo(cfg, jmeno, klic, vychozi=None):
    """Hodnota pravidla: přednost má nastavení u lékaře, pak společné pro všechny."""
    return cfg["lekari"][jmeno].get(klic, cfg.get(klic, vychozi))


def potreba(cfg, den, typ):
    """Počet lékařů na směně: přednost má konkrétní den, pak víkend, pak běžná hodnota."""
    if str(den) in cfg.get(typ + "_dny", {}):
        return cfg[typ + "_dny"][str(den)]
    if nazev_dne(cfg, den) in ("So", "Ne"):
        return cfg.get(typ + "_vikend", cfg[typ])
    return cfg[typ]


def prekazka(cfg, jmeno, den, typ):
    """Vrátí důvod, proč lékař na danou směnu nemůže, nebo None, když může."""
    for klic in ("dovolena", "konference"):
        if den in rozbal_dny(pravidlo(cfg, jmeno, klic, [])):
            return klic
    vyjimky = rozbal_dny(cfg["lekari"][jmeno].get("vyjimky", []))
    if nazev_dne(cfg, den) in pravidlo(cfg, jmeno, "nemuze", []) and den not in vyjimky:
        return "nemůže v " + nazev_dne(cfg, den)
    for klic, zakazany_typ in (("jen_denni", "nocni"), ("jen_nocni", "denni")):
        omezeni = pravidlo(cfg, jmeno, klic, [])  # true = celé období, seznam = jen tyto dny
        if typ == zakazany_typ and (omezeni is True or den in rozbal_dny(omezeni)):
            return klic
    return None


def skupina_vyhovuje(cfg, skupina, den):
    """Ověří kvalifikace a vztahy uvnitř jedné skupiny lékařů na společné směně."""
    if not skupina:  # na směně nemá být nikdo, není co kontrolovat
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
    """Počet lékařů, kteří by raději sloužili opačný typ směny."""
    return sum(preference.get(jmeno, typ) != typ for jmeno in skupina)


def priprav(cfg):
    """Předpočítá z konfigurace slovník 'plan', se kterým pracuje hledání."""
    lekari = cfg["lekari"]
    preference = {j: lekari[j]["preferuje"] for j in lekari if "preferuje" in lekari[j]}
    # Pro každou směnu všechny skupiny lékařů, které na ni samy o sobě smějí nastoupit.
    # Směny jsou číslované 0 = den 1 denní, 1 = den 1 noční, 2 = den 2 denní, ...
    skupiny = []
    nahoda = random.Random(1)  # pevné semínko = při každém spuštění stejné pořadí
    for den in range(1, cfg["dny"] + 1):
        for typ in TYPY:
            mohou = [j for j in lekari if not prekazka(cfg, j, den, typ)]
            vyber = [s for s in combinations(mohou, potreba(cfg, den, typ))
                     if skupina_vyhovuje(cfg, s, den)]
            nahoda.shuffle(vyber)  # aby první rozpisy nevytěžovaly pořád stejné lékaře
            vyber.sort(key=lambda s: proti_preferenci(preference, s, typ))
            skupiny.append(vyber)
    # Počtová pravidla jako čtveřice (jméno, úsek směn, minimum, maximum)
    smen = 2 * cfg["dny"]
    useky = [(range(smen), "min_smen", "max_smen")]
    for od in range(0, smen, 14):  # týden = 14 směn, krok 2 = jen denní směny
        useky.append((range(smen)[od:od + 14], "min_tyden", "max_tyden"))
        useky.append((range(smen)[od:od + 14:2], "min_dennich_tyden", "max_dennich_tyden"))
    pocty = [(jmeno, usek, pravidlo(cfg, jmeno, klic_min, 0), pravidlo(cfg, jmeno, klic_max, smen))
             for jmeno in lekari for usek, klic_min, klic_max in useky]
    return {
        "skupiny": skupiny,
        "pocty": [p for p in pocty if p[2] > 0 or p[3] < smen],  # jen skutečná omezení
        "preference": preference,
        "jedna_denne": {j for j in lekari if pravidlo(cfg, j, "max_smen_za_den") == 1},
        "po_nocni_volno": {j for j in lekari if pravidlo(cfg, j, "po_nocni_ne_denni")},
        "ne_dve_nocni": {j for j in lekari if pravidlo(cfg, j, "zakaz_dvou_nocnich")},
        "max_v_rade": {j: pravidlo(cfg, j, "max_dni_v_rade", cfg["dny"]) for j in lekari},
    }
