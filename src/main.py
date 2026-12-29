# Projekt: Planovac sluzeb lekaru
# Autor:   Filip Cermak
# Soubor:  main.py - menu a ovladani aplikace z konzole (spousti se tento soubor)

import multiprocessing
import os
import time
from pathlib import Path

from hledani import kdo_zaskoci
from konfigurace import ChybaPlanovani, nacti_konfiguraci, nazev_dne, rozeber_rezim
from paralelismus import LOGY, spust, ukonci

# Cislo v menu: (prikaz, co dela)
MENU = {
    "1": ("nacti", "vybrat zadani"),
    "2": ("start", "spustit vypocet"),
    "3": ("vysledky", "ukazat nalezene rozpisy"),
    "4": ("nemoc", "lekar onemocnel, kdo zaskoci?"),
    "5": ("stav", "jak daleko je vypocet"),
    "6": ("pauza", "pozastavit vypocet"),
    "7": ("resume", "pokracovat po pauze"),
    "8": ("restart", "spustit vypocet znovu"),
    "9": ("rezim", "kolik rozpisu hledat"),
    "10": ("procesy", "kolik procesu pocita"),
    "11": ("zaznam", "co workery delaly (log)"),
    "0": ("konec", "ukoncit program"),
}


def vypis_menu():
    """Vypise cislovane menu."""
    print("\nNapis cislo a stiskni Enter:")
    for cislo in MENU:
        print(f"{cislo:>4} = {MENU[cislo][1]}")


def zadej_cislo(otazka, nejvys):
    """Zepta se na cislo od 1 do nejvys."""
    text = input(f"{otazka} (1 az {nejvys}): ").strip()
    if not text.isdecimal() or not 1 <= int(text) <= nejvys:
        raise ChybaPlanovani(f"Tady musi byt cislo 1 az {nejvys}.")
    return int(text)


def vypis_stav(beh):
    """Vypise postup vypoctu a stav workeru."""
    sdilene = beh["sdilene"]
    if sdilene["bezi"].is_set():
        popis_behu = "BEZI"
    else:
        popis_behu = "POZASTAVENO"
    if beh["zprava"]:
        print(beh["zprava"])
    else:
        cas = time.time() - beh["zacatek"]
        print(f"{popis_behu}, rezim {beh['rezim']}, cas {cas:.1f} s")
    print(f"Nalezeno rozpisu: {sdilene['pocet'].value}, "
          f"hotove vetve: {sum(sdilene['hotove'])} z {beh['vetvi']}")
    for i, proces in enumerate(beh["procesy"]):
        popis = popis_behu if proces.is_alive() else "SKONCIL"
        print(f"  Worker {i + 1} (PID {proces.pid}): {popis}, posledni vetev "
              f"{sdilene['stavy'][i]}, hotovych vetvi {sdilene['hotove'][i]}")


def vypis_vysledky(beh, kolik):
    """Vypise nalezene rozpisy den po dni."""
    cfg = beh["cfg"]
    for poradi, (body, rozpis) in enumerate(beh["rozpisy"][:kolik], 1):
        smeny = []
        for skupina in rozpis:
            smeny.append(", ".join(skupina) or "-")
        sirka = max(len(text) for text in smeny + ["Denni smena"]) + 3  # sirka sloupce
        print(f"\nRozpis {poradi} (smen proti preferenci lekaru: {body})")
        print("  Den      " + "Denni smena".ljust(sirka) + "Nocni smena")
        for den in range(1, cfg["dny"] + 1):
            denni = smeny[2 * den - 2]
            nocni = smeny[2 * den - 1]
            print(f"  {den:3}. {nazev_dne(cfg, den)}  " + denni.ljust(sirka) + nocni)


def vypis_nemoc(beh, jmeno, den):
    """Vypise, komu zavolat, kdyz lekar onemocni."""
    lekari = beh["cfg"]["lekari"]
    if jmeno not in lekari:
        raise ChybaPlanovani(f"Lekar {jmeno} v zadani neni. Lekari: {', '.join(lekari)}")
    body, rozpis = beh["rozpisy"][0]  # nejlepsi rozpis
    for typ, smena in (("denni", 2 * den - 2), ("nocni", 2 * den - 1)):
        print(f"Den {den} {typ}: {', '.join(rozpis[smena])}")
        if jmeno not in rozpis[smena]:
            print(f"  {jmeno} tu neslouzi.")
            continue
        nahradnici = kdo_zaskoci(beh["sdilene"]["plan"], rozpis, jmeno, smena)
        if nahradnici:
            print(f"  {jmeno} chybi, zavolej:")
        else:
            print(f"  {jmeno} chybi, nikdo zaskocit nesmi.")
        for poradi, (hodin, kdo) in enumerate(nahradnici, 1):
            if hodin > 0:
                print(f"    {poradi}. {kdo} (od nejblizsi sluzby {hodin} h)")
            else:
                print(f"    {poradi}. {kdo} (POZOR, bez odpocinku)")


def vypis_zaznam(beh):
    """Vypise konec logu. Po novem zapnuti programu ukaze posledni stary log."""
    logy = sorted(LOGY.glob("*.log"))
    if beh:
        soubor = Path(beh["sdilene"]["log"])
    elif logy:
        soubor = logy[-1]  # v nazvu je cas, takze posledni je nejnovejsi
    else:
        raise ChybaPlanovani("Zatim zadny log neni.")
    print(soubor)
    for radek in soubor.read_text(encoding="utf-8").splitlines()[-40:]:
        print(radek)


def proved(app, prikaz):
    """Provede jeden prikaz. Na chybejici udaje se zepta."""
    beh = app["beh"]
    pocita = beh is not None and beh["zprava"] is None
    if prikaz in ("start", "restart") and app["cfg"] is None:
        raise ChybaPlanovani("Nejdriv vyber zadani, napis 1.")
    if prikaz in ("stav", "vysledky", "nemoc") and beh is None:
        raise ChybaPlanovani("Nejdriv spust vypocet, napis 2.")
    if prikaz in ("vysledky", "nemoc") and not beh["rozpisy"]:
        raise ChybaPlanovani("Zadny rozpis neni nalezeny.")
    if prikaz in ("pauza", "resume") and not pocita:
        raise ChybaPlanovani("Zadny vypocet nebezi.")

    if prikaz == "nacti":
        nazev = input("Nazev zadani (VO1, VT2, VU3, O4V, R5X, vzor nebo vlastni): ").strip()
        app["cfg"] = nacti_konfiguraci(nazev)
        app["rezim"] = app["cfg"].get("rezim", app["rezim"])
        if not app["cfg"].get("po_nocni_ne_denni"):
            print("Pozor: po nocni smi jit lekar hned na denni, to je 24 hodin v kuse.")
    elif prikaz == "rezim":
        rezim = input("Napis bez (vsechny), limit 10 (rozpisu) nebo timeout 5 (sekund): ").strip()
        rozeber_rezim(rezim)  # kontrola
        app["rezim"] = rezim
    elif prikaz == "procesy":
        app["procesy"] = zadej_cislo("Kolik procesu", 32)
    elif prikaz in ("start", "restart"):
        if pocita and prikaz == "start":
            raise ChybaPlanovani("Vypocet uz bezi. Znovu ho spustis cislem 8.")
        if beh:
            ukonci(beh)
        app["beh"] = spust(app["cfg"], app["rezim"], app["procesy"])
        print(f"Spusteno: {app['procesy']} procesu, rezim {app['rezim']}, "
              f"vetvi {app['beh']['vetvi']}, log {Path(app['beh']['sdilene']['log']).name}")
    elif prikaz == "pauza":
        beh["sdilene"]["bezi"].clear()
    elif prikaz == "resume":
        beh["sdilene"]["bezi"].set()
    elif prikaz == "vysledky":
        vypis_vysledky(beh, zadej_cislo("Kolik rozpisu ukazat", len(beh["rozpisy"])))
    elif prikaz == "nemoc":
        jmeno = input("Kdo onemocnel: ").strip()
        den = zadej_cislo("Ktery den", beh["cfg"]["dny"])
        vypis_nemoc(beh, jmeno, den)
    elif prikaz == "zaznam":
        vypis_zaznam(beh)
    if prikaz in ("stav", "pauza", "resume"):
        vypis_stav(beh)
    if prikaz in ("nacti", "rezim", "procesy"):
        print(f"Nastaveno: rezim {app['rezim']}, procesy {app['procesy']}")
        print("Dal: 2 = spustit vypocet, 8 = spustit znovu, kdyz uz bezi")


def main():
    app = {"cfg": None, "rezim": "bez", "procesy": min(4, os.cpu_count()), "beh": None}
    print("PLANOVAC SLUZEB LEKARU")
    vypis_menu()
    print("Zacni cislem 1. Samotny Enter ukaze menu znovu.")
    while True:
        try:
            cislo = input("> ").strip()
            if cislo == "0":
                break
            if cislo in MENU:
                proved(app, MENU[cislo][0])  # z cisla udela prikaz
            else:
                vypis_menu()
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
