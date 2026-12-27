# Projekt: Plánovač služeb lékařů
# Autor:   Filip Čermák
# Soubor:  main.py - ovládání aplikace příkazy z konzole (spouští se tento soubor)

import multiprocessing
import os
import time
from pathlib import Path

from hledani import kdo_zaskoci, proc_to_nejde
from konfigurace import ChybaPlanovani, nacti_konfiguraci, nazev_dne, rozeber_rezim
from paralelismus import spust, ukonci

NAPOVEDA = """Příkazy:
  nacti <soubor> | rezim <bez|limit N|timeout X> | procesy <počet>   nastavení
  start | pauza | resume | restart | konec                           ovládání výpočtu
  stav | vysledky | zaznam     postup workerů | nalezené rozpisy | log výpočtu
  proc                         proč to nejde? (když neexistuje žádné řešení)
  nemoc <lékař> <den>          kdo může zaskočit v rozpisu 1, nejodpočatější první"""


def vypis_stav(beh):
    """Vypíše celkový postup a pod ním řádek za každého workera."""
    sdilene = beh["sdilene"]
    popis_behu = "BĚŽÍ" if sdilene["bezi"].is_set() else "POZASTAVENO"
    print(beh["zprava"] or f"{popis_behu}, režim {beh['rezim']}, "
                           f"čas {time.time() - beh['zacatek']:.1f} s")
    print(f"Nalezeno rozpisů: {sdilene['pocet'].value}, "
          f"hotové větve: {sum(sdilene['hotove'])} z {beh['vetvi']}")
    for i, proces in enumerate(beh["procesy"]):
        popis = popis_behu if proces.is_alive() else "SKONČIL"
        print(f"  Worker {i + 1} (PID {proces.pid}): {popis}, poslední větev "
              f"{sdilene['stavy'][i]}, hotových větví {sdilene['hotove'][i]}")


def vypis_vysledky(beh, kolik):
    """Vypíše uložené rozpisy den po dni, nejlepší podle preferencí jsou první."""
    print(f"Nalezeno rozpisů: {beh['sdilene']['pocet'].value}, v paměti {len(beh['rozpisy'])}, "
          f"vypisuji nejvýš {kolik} (jiný počet: vysledky N)")
    for poradi, (body, rozpis) in enumerate(beh["rozpisy"][:kolik], 1):
        smeny = [", ".join(skupina) or "-" for skupina in rozpis]
        sirka = max(map(len, smeny + ["Denní směna"])) + 3  # šířka sloupce denních směn
        print(f"\nRozpis {poradi} (směn proti preferenci lékařů: {body})\n"
              f"  Den      {'Denní směna':{sirka}}Noční směna")
        for den in range(1, beh["cfg"]["dny"] + 1):
            print(f"  {den:3}. {nazev_dne(beh['cfg'], den)}  "
                  f"{smeny[2 * den - 2]:{sirka}}{smeny[2 * den - 1]}")


def vypis_nemoc(beh, jmeno, den):
    """Vypíše, komu zavolat, když lékař v daný den onemocní (počítá s rozpisem 1)."""
    dny = map(str, range(1, beh["cfg"]["dny"] + 1))
    if not beh["rozpisy"] or jmeno not in beh["cfg"]["lekari"] or den not in dny:
        raise ChybaPlanovani("Zadej nemoc <lékař> <den>, až bude nalezený nějaký rozpis.")
    rozpis = beh["rozpisy"][0][1]
    for smena, typ in ((2 * int(den) - 2, "denní"), (2 * int(den) - 1, "noční")):
        print(f"Den {den} {typ}: {', '.join(rozpis[smena])}")
        if jmeno in rozpis[smena]:
            nahradnici = kdo_zaskoci(beh["sdilene"]["plan"], rozpis, jmeno, smena)
            print(f"  {jmeno} chybí,", "zavolej:" if nahradnici else "nikdo zaskočit nesmí.")
            for poradi, (hodin, kdo) in enumerate(nahradnici, 1):
                volno = f"od nejbližší služby {hodin} h" if hodin else "POZOR, bez odpočinku"
                print(f"    {poradi}. {kdo} ({volno})")


def proved(app, prikaz, argument):
    """Provede jeden příkaz. Slovník 'app' drží nastavení a poslední spuštěný výpočet."""
    beh = app["beh"]
    pocita = beh and beh["zprava"] is None
    if prikaz in ("start", "restart", "proc") and app["cfg"] is None:
        raise ChybaPlanovani("Nejdřív načti konfiguraci: nacti <soubor>")
    if prikaz in ("stav", "vysledky", "zaznam", "nemoc") and beh is None:
        raise ChybaPlanovani("Zatím nic nebylo spuštěno, použij start.")
    if prikaz in ("pauza", "resume") and not pocita:
        raise ChybaPlanovani("Žádný výpočet neběží.")

    if prikaz == "nacti":
        app["cfg"] = nacti_konfiguraci(argument.strip('"'))
        app["rezim"] = app["cfg"].get("rezim", app["rezim"])
    elif prikaz == "rezim":
        rozeber_rezim(argument)  # neplatný režim vyvolá ChybaPlanovani
        app["rezim"] = argument
    elif prikaz == "procesy":
        if not argument.isdecimal() or not 1 <= int(argument) <= 32:
            raise ChybaPlanovani("Počet procesů musí být číslo 1 až 32.")
        app["procesy"] = int(argument)
    elif prikaz in ("start", "restart"):
        if pocita and prikaz == "start":
            raise ChybaPlanovani("Výpočet už běží, použij restart.")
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
        vypis_vysledky(beh, int(argument) if argument.isdecimal() else 10)
    elif prikaz == "zaznam":
        radky = Path(beh["sdilene"]["log"]).read_text(encoding="utf-8").splitlines()
        print(beh["sdilene"]["log"], *radky[-40:], sep="\n")  # cesta a posledních 40 řádků
    elif prikaz == "nemoc":
        jmeno, _, den = argument.partition(" ")
        vypis_nemoc(beh, jmeno, den)
    elif prikaz == "proc":
        print("Zkoumám kapacity a zkouším vypínat pravidla...")
        print("\n".join(proc_to_nejde(app["cfg"])))
    elif prikaz != "stav":
        print(NAPOVEDA)
    if prikaz in ("stav", "pauza", "resume"):
        vypis_stav(beh)
    if prikaz in ("nacti", "rezim", "procesy"):
        print(f"Pro příští start/restart: {app['cfg'] and app['cfg'].get('nazev')}, "
              f"režim {app['rezim']}, procesy {app['procesy']}")


def main():
    app = {"cfg": None, "rezim": "bez", "procesy": min(4, os.cpu_count()), "beh": None}
    print("PLÁNOVAČ SLUŽEB LÉKAŘŮ\n" + NAPOVEDA)
    while True:
        try:
            prikaz, _, argument = input("> ").strip().partition(" ")
            if prikaz == "konec":
                break
            proved(app, prikaz, argument.strip())
        except ChybaPlanovani as chyba:
            print(f"Chyba: {chyba}")
        except (EOFError, KeyboardInterrupt):  # konec vstupu nebo Ctrl+C
            break
    if app["beh"]:
        ukonci(app["beh"])
    print("Konec.")


if __name__ == "__main__":
    multiprocessing.set_start_method("spawn")  # na všech systémech stejné chování jako Windows
    main()
