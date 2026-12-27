# Projekt: Plánovač služeb lékařů
# Autor:   Filip Čermák
# Soubor:  main.py - ovládání aplikace příkazy z konzole (spouští se tento soubor)

import multiprocessing
import os
import time
from pathlib import Path

from hledani import kdo_zaskoci
from konfigurace import ChybaPlanovani, nacti_konfiguraci, nazev_dne, rozeber_rezim
from paralelismus import LOGY, spust, ukonci

# Číslo v menu: (příkaz, co dělá)
MENU = {
    "1": ("nacti", "vybrat zadání"),
    "2": ("start", "spustit výpočet"),
    "3": ("vysledky", "ukázat nalezené rozpisy"),
    "4": ("nemoc", "lékař onemocněl, kdo zaskočí?"),
    "5": ("stav", "jak daleko je výpočet"),
    "6": ("pauza", "pozastavit výpočet"),
    "7": ("resume", "pokračovat po pauze"),
    "8": ("restart", "spustit výpočet znovu"),
    "9": ("rezim", "kolik rozpisů hledat"),
    "10": ("procesy", "kolik procesů počítá"),
    "11": ("zaznam", "co workery dělaly (log)"),
    "0": ("konec", "ukončit program"),
}
# Na co se zeptat, když za příkazem nic není
OTAZKY = {
    "nacti": "VO1 = 2 lékaři na 2 dny, VT2 = 5 lékařů na týden, VU3 = kvalifikace a vztahy,\n"
             "O4V = 10 lékařů na 4 týdny, R5X = nemá řešení, vzor = na vlastní zadání\n"
             "Napiš název ze složky zadani nebo cestu k souboru: ",
    "nemoc": "Kdo onemocněl a který den? Napiš třeba Adam 1: ",
    "rezim": "Napiš bez (všechny), limit 10 (nejvýš 10 rozpisů) nebo timeout 5 (nejvýš 5 sekund): ",
    "procesy": "Napiš počet procesů, 1 až 32: ",
}


def vypis_menu():
    """Vypíše číslované menu."""
    print("\nNapiš číslo nebo příkaz a stiskni Enter:")
    for cislo, (prikaz, popis) in MENU.items():
        print(f"{cislo:>4} = {popis:32}{prikaz}")


def vypis_stav(beh):
    """Vypíše postup výpočtu a stav workerů."""
    sdilene = beh["sdilene"]
    if sdilene["bezi"].is_set():
        popis_behu = "BĚŽÍ"
    else:
        popis_behu = "POZASTAVENO"
    if beh["zprava"]:
        print(beh["zprava"])
    else:
        cas = time.time() - beh["zacatek"]
        print(f"{popis_behu}, režim {beh['rezim']}, čas {cas:.1f} s")
    print(f"Nalezeno rozpisů: {sdilene['pocet'].value}, "
          f"hotové větve: {sum(sdilene['hotove'])} z {beh['vetvi']}")
    for i, proces in enumerate(beh["procesy"]):
        popis = popis_behu if proces.is_alive() else "SKONČIL"
        print(f"  Worker {i + 1} (PID {proces.pid}): {popis}, poslední větev "
              f"{sdilene['stavy'][i]}, hotových větví {sdilene['hotove'][i]}")


def vypis_vysledky(beh, kolik):
    """Vypíše nalezené rozpisy den po dni."""
    cfg = beh["cfg"]
    print(f"Nalezeno rozpisů: {beh['sdilene']['pocet'].value}, v paměti {len(beh['rozpisy'])}, "
          f"vypisuji nejvýš {kolik} (jiný počet: vysledky N)")
    for poradi, (body, rozpis) in enumerate(beh["rozpisy"][:kolik], 1):
        smeny = []
        for skupina in rozpis:
            smeny.append(", ".join(skupina) or "-")
        sirka = max(len(text) for text in smeny + ["Denní směna"]) + 3  # šířka sloupce
        print(f"\nRozpis {poradi} (směn proti preferenci lékařů: {body})")
        print("  Den      " + "Denní směna".ljust(sirka) + "Noční směna")
        for den in range(1, cfg["dny"] + 1):
            denni = smeny[2 * den - 2]
            nocni = smeny[2 * den - 1]
            print(f"  {den:3}. {nazev_dne(cfg, den)}  " + denni.ljust(sirka) + nocni)


def vypis_nemoc(beh, jmeno, den):
    """Vypíše, komu zavolat, když lékař onemocní."""
    lekari = beh["cfg"]["lekari"]
    den_existuje = den.isdecimal() and 1 <= int(den) <= beh["cfg"]["dny"]
    if not beh["rozpisy"] or jmeno not in lekari or not den_existuje:
        raise ChybaPlanovani("Musí být nalezený rozpis. Pak napiš jméno a den, třeba Adam 1. "
                             f"Lékaři: {', '.join(lekari)}")
    body, rozpis = beh["rozpisy"][0]  # nejlepší rozpis
    if jmeno not in rozpis[2 * int(den) - 2] + rozpis[2 * int(den) - 1]:
        print(f"{jmeno} v den {den} neslouží, záskok není potřeba.")
    for typ, smena in (("denní", 2 * int(den) - 2), ("noční", 2 * int(den) - 1)):
        print(f"Den {den} {typ}: {', '.join(rozpis[smena])}")
        if jmeno not in rozpis[smena]:
            continue
        nahradnici = kdo_zaskoci(beh["sdilene"]["plan"], rozpis, jmeno, smena)
        if nahradnici:
            print(f"  {jmeno} chybí, zavolej:")
        else:
            print(f"  {jmeno} chybí, nikdo zaskočit nesmí.")
        for poradi, (hodin, kdo) in enumerate(nahradnici, 1):
            if hodin > 0:
                print(f"    {poradi}. {kdo} (od nejbližší služby {hodin} h)")
            else:
                print(f"    {poradi}. {kdo} (POZOR, bez odpočinku)")


def vypis_zaznam(beh):
    """Vypíše konec logu. Po novém zapnutí programu ukáže poslední starý log."""
    logy = sorted(LOGY.glob("*.log"))
    if beh:
        soubor = Path(beh["sdilene"]["log"])
    elif logy:
        soubor = logy[-1]  # v názvu je čas, takže poslední je nejnovější
    else:
        raise ChybaPlanovani("Zatím žádný log není.")
    print(soubor)
    for radek in soubor.read_text(encoding="utf-8").splitlines()[-40:]:
        print(radek)


def proved(app, prikaz, argument):
    """Provede jeden příkaz."""
    beh = app["beh"]
    pocita = beh is not None and beh["zprava"] is None
    if prikaz in ("start", "restart") and app["cfg"] is None:
        raise ChybaPlanovani("Nejdřív vyber zadání, napiš 1.")
    if prikaz in ("stav", "vysledky", "nemoc") and beh is None:
        raise ChybaPlanovani("Nejdřív spusť výpočet, napiš 2.")
    if prikaz in ("pauza", "resume") and not pocita:
        raise ChybaPlanovani("Žádný výpočet neběží.")
    if prikaz in OTAZKY and not argument:
        argument = input(OTAZKY[prikaz]).strip()

    if prikaz == "nacti":
        app["cfg"] = nacti_konfiguraci(argument.strip('"'))
        app["rezim"] = app["cfg"].get("rezim", app["rezim"])
        if not app["cfg"].get("po_nocni_ne_denni"):
            print("Pozor: po noční smí jít lékař hned na denní, to je 24 hodin v kuse.")
    elif prikaz == "rezim":
        rozeber_rezim(argument)  # kontrola
        app["rezim"] = argument
    elif prikaz == "procesy":
        if not argument.isdecimal() or not 1 <= int(argument) <= 32:
            raise ChybaPlanovani("Počet procesů musí být číslo 1 až 32.")
        app["procesy"] = int(argument)
    elif prikaz in ("start", "restart"):
        if pocita and prikaz == "start":
            raise ChybaPlanovani("Výpočet už běží. Znovu ho spustíš číslem 8.")
        if beh:
            ukonci(beh)
        app["beh"] = spust(app["cfg"], app["rezim"], app["procesy"])
        print(f"Spuštěno: {app['procesy']} procesů, režim {app['rezim']}, "
              f"větví {app['beh']['vetvi']}, log {Path(app['beh']['sdilene']['log']).name}")
    elif prikaz == "pauza":
        beh["sdilene"]["bezi"].clear()
    elif prikaz == "resume":
        beh["sdilene"]["bezi"].set()
    elif prikaz == "vysledky":
        if argument.isdecimal():
            vypis_vysledky(beh, int(argument))
        else:
            vypis_vysledky(beh, 10)
    elif prikaz == "zaznam":
        vypis_zaznam(beh)
    elif prikaz == "nemoc":
        jmeno, _, den = argument.partition(" ")
        vypis_nemoc(beh, jmeno, den)
    elif prikaz != "stav":
        vypis_menu()
    if prikaz in ("stav", "pauza", "resume"):
        vypis_stav(beh)
    if prikaz in ("nacti", "rezim", "procesy"):
        nazev = "žádné"
        dal = "1 = vybrat zadání"
        if app["cfg"]:
            nazev = app["cfg"].get("nazev", "bez názvu")
            dal = "8 = spustit znovu s touhle změnou" if pocita else "2 = spustit výpočet"
        print(f"Zadání: {nazev}, režim {app['rezim']}, procesy {app['procesy']}\nDál: {dal}")


def main():
    app = {"cfg": None, "rezim": "bez", "procesy": min(4, os.cpu_count()), "beh": None}
    print("PLÁNOVAČ SLUŽEB LÉKAŘŮ")
    vypis_menu()
    print("Začni číslem 1. Samotný Enter ukáže menu znovu.")
    while True:
        try:
            prikaz, _, argument = input("> ").strip().partition(" ")
            if prikaz in MENU:
                prikaz = MENU[prikaz][0]  # z čísla udělá příkaz
            if prikaz == "konec":
                break
            proved(app, prikaz, argument.strip())
        except (ChybaPlanovani, OSError) as chyba:
            print(f"Chyba: {chyba}")
        except (EOFError, KeyboardInterrupt):  # Ctrl+C
            break
    if app["beh"]:
        ukonci(app["beh"])
    print("Konec.")


if __name__ == "__main__":
    multiprocessing.set_start_method("spawn")
    main()
