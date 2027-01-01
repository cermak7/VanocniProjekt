# Projekt: Planovac sluzeb lekaru, autor: Filip Cermak
# Soubor:  vypocet.py - procesy, ktere hledaji najednou

import os
import time
from multiprocessing import Array, Event, Lock, Process, Queue, Value

from pravidla import SLOZKA, hledej, moznosti, priprav

MAX_VZORKU = 100  # kolik rozpisu si pamatuje, zbytek jen pocita
NEKONECNO = 10 ** 18


def zapis(sdilene, kdo, text):
    """Pripise radek do logu."""
    with sdilene["zamek"]:
        with open(sdilene["log"], "a", encoding="utf-8") as soubor:
            soubor.write(f"{time.strftime('%H:%M:%S')} | PID {os.getpid()} | {kdo} | {text}\n")
            soubor.flush()  # Python preda radek systemu
            os.fsync(soubor.fileno())  # system ho hned ulozi na disk


def odevzdej(sdilene, nalezene):
    """Pricte nalezene rozpisy a prvnich 100 posle do main."""
    with sdilene["zamek"]:  # k pocitadlu smi vzdy jen jeden
        predtim = sdilene["pocet"].value
        nalezene = nalezene[:sdilene["limit"] - predtim]  # co je nad limit, zahodi
        sdilene["pocet"].value = predtim + len(nalezene)
        if sdilene["pocet"].value == sdilene["limit"]:
            sdilene["stop"].set()
    for rozpis in nalezene[:max(0, MAX_VZORKU - predtim)]:
        sdilene["vzorky"].put(rozpis)


def pracuj(cislo, sdilene):
    """Jeden worker: bere z fronty vetve a prohledava je."""
    kdo = f"worker {cislo + 1}"
    while True:
        vetev = sdilene["vetve"].get()
        if vetev is None:  # prace dosla
            break
        zapis(sdilene, kdo, f"zacina {vetev}")
        nalezene = []
        for krok, rozpis in enumerate(hledej(sdilene["plan"], vetev), 1):
            if rozpis:
                nalezene.append(rozpis)
            if krok % 1000 == 0:  # obcas odevzda a zkontroluje pauzu a konec
                odevzdej(sdilene, nalezene)
                nalezene = []
                sdilene["bezi"].wait()  # pri pauze tady stoji
                if sdilene["stop"].is_set() or time.time() > sdilene["konec"]:
                    break
        odevzdej(sdilene, nalezene)
        sdilene["bezi"].wait()
        if sdilene["stop"].is_set() or time.time() > sdilene["konec"]:
            break
        sdilene["hotove"][cislo] += 1
    zapis(sdilene, kdo, f"konec, hotovych vetvi {sdilene['hotove'][cislo]}")


def spust(cfg, rezim, procesu):
    """Rozdeli praci na vetve a spusti workery."""
    druh, cislo = (rezim + " 0").split()[:2]  # "limit 10" da "limit", "10"
    if druh not in ("bez", "limit", "timeout") or (druh != "bez" and int(cislo) < 1):
        raise ValueError("rezim je bez, limit 10 nebo timeout 5")
    plan = priprav(cfg)
    vetve = [[]]  # vetev = zacatek rozpisu, kazda je jina
    while 0 < len(vetve) < 8 * procesu and len(vetve[0]) < len(plan["skupiny"]):
        vetve = [v + [skupina] for v in vetve for skupina in moznosti(plan, v)]

    (SLOZKA / "logs").mkdir(exist_ok=True)
    sdilene = {
        "plan": plan,
        "limit": int(cislo) if druh == "limit" else NEKONECNO,
        "konec": time.time() + int(cislo) if druh == "timeout" else NEKONECNO,
        "log": str(SLOZKA / "logs" / f"{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.log"),
        "vetve": Queue(),  # prace pro workery
        "vzorky": Queue(),  # nalezene rozpisy zpatky do main
        "bezi": Event(),  # vypnuto = pauza
        "stop": Event(),  # zapnuto = limit je splneny
        "zamek": Lock(),
        "pocet": Value("q", 0),  # kolik rozpisu se naslo
        "hotove": Array("i", procesu),  # kolik vetvi dokoncil ktery worker
    }
    sdilene["bezi"].set()
    sdilene["vetve"].cancel_join_thread()  # konec programu neceka na nevybranou praci
    for vetev in vetve + [None] * procesu:  # None = prace dosla, pro kazdeho jedno
        sdilene["vetve"].put(vetev)
    zapis(sdilene, "main", f"start, {cfg.get('nazev')}, rezim {rezim}, vetvi {len(vetve)}")
    procesy = [Process(target=pracuj, args=(i, sdilene), daemon=True) for i in range(procesu)]
    for proces in procesy:
        proces.start()
    return {"sdilene": sdilene, "procesy": procesy, "vetvi": len(vetve), "rozpisy": []}


def ukonci(beh):
    """Hned vypne vsechny workery."""
    zapis(beh["sdilene"], "main", "ukonceno")
    for proces in beh["procesy"]:
        proces.terminate()
        proces.join()
