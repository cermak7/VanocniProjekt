# Projekt: Planovac sluzeb lekaru, autor: Filip Cermak
# Soubor:  main.py - menu (spousti se tento soubor)

import multiprocessing

from pravidla import SLOZKA, kdo_zaskoci, nacti, nazev_dne
from vypocet import spust, ukonci

MENU = """
1 = vybrat zadani          6 = pauza
2 = spustit (i znovu)      7 = pokracovat
3 = ukazat rozpisy         8 = nastavit rezim a procesy
4 = lekar onemocnel        9 = log
5 = stav vypoctu           0 = konec"""


def vypis_stav(beh):
    sdilene = beh["sdilene"]
    hotovo = sum(sdilene["hotove"])
    if any(p.is_alive() for p in beh["procesy"]):
        print("POCITA SE" if sdilene["bezi"].is_set() else "PAUZA")
    else:
        print("HOTOVO, " + ("prohledano vsechno" if hotovo == beh["vetvi"] else "zastaveno driv (limit nebo cas)"))
    print(f"Nalezeno rozpisu: {sdilene['pocet'].value}, hotove vetve: {hotovo} z {beh['vetvi']}")
    for i, proces in enumerate(beh["procesy"]):
        print(f"  Worker {i + 1}: {'bezi' if proces.is_alive() else 'skoncil'}, vetvi {sdilene['hotove'][i]}")


def vypis_rozpis(cfg, rozpis):
    for den in range(1, cfg["dny"] + 1):
        denni, nocni = rozpis[2 * den - 2], rozpis[2 * den - 1]
        print(f"  {den:2}. {nazev_dne(cfg, den)}  denni: {', '.join(denni):30} nocni: {', '.join(nocni)}")


def vypis_nemoc(plan, rozpis, jmeno, den):
    for typ, smena in (("denni", 2 * den - 2), ("nocni", 2 * den - 1)):
        if jmeno in rozpis[smena]:
            print(f"Den {den} {typ}: {jmeno} chybi. Muze zaskocit:")
            for hodin, kdo in kdo_zaskoci(plan, rozpis, jmeno, smena) or [(0, "nikdo")]:
                print(f"  {kdo} (volno {hodin} h)")
        else:
            print(f"Den {den} {typ}: {jmeno} tu neslouzi.")


def main():
    cfg, beh, rezim, procesu = None, None, "bez", 4
    print("PLANOVAC SLUZEB LEKARU" + MENU)
    while True:
        volba = input("> ").strip()
        try:
            if volba in ("3", "4", "5", "6", "7") and not beh or volba == "2" and not cfg:
                raise ValueError("nejdriv dej 1 a potom 2")
            while beh and not beh["sdilene"]["vzorky"].empty():  # vyzvedne nove rozpisy
                beh["rozpisy"].append(beh["sdilene"]["vzorky"].get())

            if volba == "0":
                break
            elif volba == "1":
                cfg = nacti(input("Zadani (VO1, VT2, VU3, O4V, R5X, vzor): ").strip())
                rezim = cfg.get("rezim", "bez")
                print(f"Nacteno: {cfg.get('nazev')}, rezim {rezim}")
            elif volba == "2":
                if beh:
                    ukonci(beh)
                    beh = None
                beh = spust(cfg, rezim, procesu)
                print("Spusteno. 5 = stav, 3 = rozpisy")
            elif volba == "3":
                print(f"Ulozeno rozpisu: {len(beh['rozpisy'])}")
                for cislo, rozpis in enumerate(beh["rozpisy"][:int(input("Kolik ukazat: "))], 1):
                    print(f"Rozpis {cislo}")
                    vypis_rozpis(beh["sdilene"]["plan"]["cfg"], rozpis)
            elif volba == "4":
                vypis_nemoc(beh["sdilene"]["plan"], beh["rozpisy"][0], input("Kdo: ").strip(), int(input("Den: ")))
            elif volba == "5":
                vypis_stav(beh)
            elif volba == "6":
                beh["sdilene"]["bezi"].clear()
                print("Pauza. 7 = pokracovat")
            elif volba == "7":
                beh["sdilene"]["bezi"].set()
                print("Pokracuje se.")
            elif volba == "8":
                rezim = input("Rezim (bez, limit 10, timeout 5): ").strip()
                procesu = max(1, int(input("Kolik procesu: ")))
            elif volba == "9":
                print(max((SLOZKA / "logs").glob("*.log")).read_text(encoding="utf-8"))
            else:
                print(MENU)
        except Exception as chyba:  # jedina vyjimka pro vsechno
            print(f"Nejde to: {chyba}")
    if beh:
        ukonci(beh)


if __name__ == "__main__":
    multiprocessing.set_start_method("spawn")
    main()
