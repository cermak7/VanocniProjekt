# Projekt: Planovac sluzeb lekaru
# Autor:   Filip Cermak
# Soubor:  paralelismus.py - worker procesy, synchronizace a zapis do logu

import os
import signal
import time
from multiprocessing import Array, Event, Lock, Process, Queue, Value, parent_process
from pathlib import Path
from threading import Thread, Timer

from hledani import den_jde_obsadit, hledej, trestne_body, vytvor_vetve
from konfigurace import priprav, rozeber_rezim

LOGY = Path(__file__).resolve().parent.parent / "logs"
MAX_VZORKU = 100  # kolik rozpisu si pamatuje
VETVI_NA_PROCES = 8  # kolik vetvi pripada na proces
KROK = 1000  # jak casto worker kontroluje pauzu a stop


def zapis(sdilene, kdo, text):
    """Zapise radek do logu."""
    cas = time.strftime("%Y-%m-%d %H:%M:%S")
    with sdilene["zamek"]:
        with open(sdilene["log"], "a", encoding="utf-8") as soubor:
            soubor.write(f"{cas} | PID {os.getpid()} | {kdo} | {text}\n")
            soubor.flush()
            os.fsync(soubor.fileno())  # ulozi hned na disk


def odevzdej(sdilene, nalezene):
    """Pricte nalezene rozpisy do pocitadla, nejvys do limitu."""
    limit = sdilene["limit"]
    with sdilene["zamek"]:
        predtim = sdilene["pocet"].value
        if limit > 0:
            nalezene = nalezene[:limit - predtim]  # co je nad limit, zahodi
        celkem = predtim + len(nalezene)
        sdilene["pocet"].value = celkem
        if limit > 0 and celkem == limit:
            sdilene["stop"].set()
    volno = MAX_VZORKU - predtim  # kolik rozpisu se jeste vejde do pameti
    if volno > 0:
        for rozpis in nalezene[:volno]:
            sdilene["vzorky"].put((trestne_body(sdilene["plan"], rozpis), rozpis))
    return len(nalezene)


def smim_pokracovat(sdilene, kdo):
    """Pri pauze ceka. Vrati False, kdyz se ma skoncit."""
    if not sdilene["bezi"].is_set():
        zapis(sdilene, kdo, "pauza")
        while not sdilene["bezi"].is_set() and parent_process().is_alive():
            sdilene["bezi"].wait(1)  # ceka na resume, nejvys sekundu
        zapis(sdilene, kdo, "resume")
    return not sdilene["stop"].is_set() and parent_process().is_alive()


def prohledej_vetev(sdilene, kdo, vetev):
    """Najde vsechny rozpisy s timhle zacatkem a vrati jejich pocet."""
    nalezene = []
    celkem = 0
    krok = 0
    for rozpis in hledej(sdilene["plan"], vetev):
        if rozpis is not None:
            nalezene.append(list(rozpis))  # ulozi kopii
        krok += 1
        if krok == KROK:
            celkem += odevzdej(sdilene, nalezene)
            nalezene = []
            krok = 0
            if not smim_pokracovat(sdilene, kdo):
                break
    celkem += odevzdej(sdilene, nalezene)
    return celkem


def pracuj(cislo, sdilene):
    """Prace jednoho workera: bere vetve z fronty a hleda."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C resi jen main
    kdo = f"worker {cislo + 1}"
    zapis(sdilene, kdo, "start")
    while True:
        prace = sdilene["vetve"].get()
        if prace is None or not smim_pokracovat(sdilene, kdo):
            break
        cislo_vetve, vetev = prace
        sdilene["stavy"][cislo] = cislo_vetve
        zapis(sdilene, kdo, f"vetev {cislo_vetve}")
        celkem = prohledej_vetev(sdilene, kdo, vetev)
        zapis(sdilene, kdo, f"vetev {cislo_vetve}: nalezeno {celkem}")
        if not sdilene["stop"].is_set():
            sdilene["hotove"][cislo] += 1
    zapis(sdilene, kdo, "konec")


def sbirej(beh):
    """Sbira nalezene rozpisy a ceka, az workery skonci."""
    sdilene = beh["sdilene"]
    vzorky = sdilene["vzorky"]
    while any(p.is_alive() for p in beh["procesy"]) or not vzorky.empty():
        if vzorky.empty():
            time.sleep(0.05)
        else:
            beh["rozpisy"] = sorted(beh["rozpisy"] + [vzorky.get()])
    beh["casovac"].cancel()

    if any(p.exitcode != 0 for p in beh["procesy"]):
        duvod = "POZOR, worker byl nasilne ukoncen a vysledek neni uplny"
    elif sdilene["stop"].is_set():
        duvod = "zastaveno predcasne (limit, cas nebo uzivatel)"
    else:
        duvod = "prohledany vsechny moznosti"
    cas = time.time() - beh["zacatek"]
    beh["zprava"] = (f"Vypocet skoncil: {duvod}. "
                     f"Nalezeno rozpisu: {sdilene['pocet'].value}, cas {cas:.1f} s.")
    print(f"\n{beh['zprava']}\nDal: 3 = ukazat rozpisy, 1 = jine zadani\n> ", end="", flush=True)
    zapis(sdilene, "main", beh["zprava"])


def zastav(sdilene):
    """Rekne workerum, at skonci, i tem pozastavenym."""
    sdilene["stop"].set()
    sdilene["bezi"].set()


def spust(cfg, rezim, pocet_procesu):
    """Rozdeli praci a spusti workery."""
    plan = priprav(cfg)
    druh, hodnota = rozeber_rezim(rezim)
    LOGY.mkdir(exist_ok=True)
    cas = time.strftime("%Y%m%d_%H%M%S")
    sdilene = {  # dostane kazdy worker
        "plan": plan,
        "limit": 0,  # 0 = bez limitu
        "log": str(LOGY / f"beh_{cas}_{os.getpid()}.log"),
        "vetve": Queue(),  # prace pro workery
        "vzorky": Queue(),  # nalezene rozpisy zpatky do main
        "bezi": Event(),  # vypnuto = pauza
        "stop": Event(),
        "zamek": Lock(),
        "pocet": Value("q", 0, lock=False),
        "stavy": Array("i", pocet_procesu),  # na ktere vetvi kdo dela
        "hotove": Array("i", pocet_procesu),  # kolik vetvi kdo dokoncil
    }
    if druh == "limit":
        sdilene["limit"] = hodnota
    sdilene["bezi"].set()

    # Prace do fronty: ocislovane vetve a pro kazdeho workera jedno None = konec
    vetve = []
    if all(den_jde_obsadit(plan, den) for den in range(1, cfg["dny"] + 1)):
        vetve = vytvor_vetve(plan, pocet_procesu * VETVI_NA_PROCES)
    sdilene["vetve"].cancel_join_thread()  # pri ukonceni neceka na nevyzvednutou praci
    for cislo, vetev in enumerate(vetve, 1):
        sdilene["vetve"].put((cislo, vetev))
    for _ in range(pocet_procesu):
        sdilene["vetve"].put(None)
    zapis(sdilene, "main", f"{cfg.get('nazev')}, rezim {rezim}, vetvi {len(vetve)}")

    beh = {  # zustava jen v main
        "sdilene": sdilene,
        "cfg": cfg,
        "rezim": rezim,
        "vetvi": len(vetve),
        "rozpisy": [],
        "zacatek": time.time(),
        "zprava": None,  # vyplni se, az vypocet skonci
        "procesy": [],
        "casovac": Timer(hodnota, zastav, [sdilene]),
    }
    if druh == "timeout":
        beh["casovac"].daemon = True
        beh["casovac"].start()
    for cislo in range(pocet_procesu):
        proces = Process(target=pracuj, args=(cislo, sdilene), daemon=True)
        proces.start()
        beh["procesy"].append(proces)
    beh["sberac"] = Thread(target=sbirej, args=(beh,), daemon=True)
    beh["sberac"].start()
    return beh


def ukonci(beh):
    """Ukonci vypocet. Kdo neskonci do 2 s, toho ukonci nasilim."""
    zastav(beh["sdilene"])
    for proces in beh["procesy"]:
        proces.join(2)
        if proces.is_alive():
            proces.terminate()
    beh["sberac"].join(2)
