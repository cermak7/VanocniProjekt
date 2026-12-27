# Projekt: Plánovač služeb lékařů
# Autor:   Filip Čermák
# Soubor:  paralelismus.py - worker procesy, synchronizace a zápis do logu

import os
import signal
import time
from multiprocessing import Array, Event, Lock, Process, Queue, Value, parent_process
from pathlib import Path
from threading import Thread, Timer

from hledani import hledej, nedostatky, trestne_body, vytvor_vetve
from konfigurace import priprav, rozeber_rezim

LOGY = Path(__file__).resolve().parent.parent / "logs"
MAX_VZORKU = 100  # kolik rozpisů si pamatuje
VETVI_NA_PROCES = 8  # kolik větví připadá na proces
KROK = 1000  # jak často worker kontroluje pauzu a stop


def zapis(sdilene, kdo, text):
    """Zapíše řádek do logu."""
    cas = time.strftime("%Y-%m-%d %H:%M:%S")
    with sdilene["zamek"], open(sdilene["log"], "a", encoding="utf-8") as soubor:
        soubor.write(f"{cas} | PID {os.getpid()} | {kdo} | {text}\n")
        soubor.flush()
        os.fsync(soubor.fileno())  # uloží hned na disk


def odevzdej(sdilene, nalezene):
    """Přičte nalezené rozpisy do počítadla, nejvýš do limitu."""
    with sdilene["zamek"]:
        predtim = sdilene["pocet"].value
        if sdilene["limit"]:
            nalezene = nalezene[:sdilene["limit"] - predtim]
        sdilene["pocet"].value = predtim + len(nalezene)
        if sdilene["limit"] and sdilene["pocet"].value == sdilene["limit"]:
            sdilene["stop"].set()
    for rozpis in nalezene[:max(0, MAX_VZORKU - predtim)]:
        sdilene["vzorky"].put((trestne_body(sdilene["plan"], rozpis), rozpis))
    return len(nalezene)


def smim_pokracovat(sdilene, kdo):
    """Při pauze čeká. Vrátí False, když se má skončit."""
    if not sdilene["bezi"].is_set():
        zapis(sdilene, kdo, "pauza")
        while not sdilene["bezi"].wait(1) and parent_process().is_alive():
            pass  # čeká na resume
        zapis(sdilene, kdo, "resume")
    return not sdilene["stop"].is_set() and parent_process().is_alive()


def pracuj(cislo, sdilene):
    """Práce jednoho workera: bere větve z fronty a hledá."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C řeší jen main
    kdo = f"worker {cislo + 1}"
    zapis(sdilene, kdo, "start")
    for cislo_vetve, vetev in iter(sdilene["vetve"].get, None):
        if not smim_pokracovat(sdilene, kdo):
            break
        sdilene["stavy"][cislo] = cislo_vetve
        zapis(sdilene, kdo, f"větev {cislo_vetve}")
        nalezene, celkem = [], 0
        for krok, rozpis in enumerate(hledej(sdilene["plan"], vetev), 1):
            if rozpis is not None:
                nalezene.append(list(rozpis))  # uloží kopii
            if krok % KROK == 0:
                celkem += odevzdej(sdilene, nalezene)
                nalezene = []
                if not smim_pokracovat(sdilene, kdo):
                    break
        celkem += odevzdej(sdilene, nalezene)
        zapis(sdilene, kdo, f"větev {cislo_vetve}: nalezeno {celkem}")
        if not sdilene["stop"].is_set():
            sdilene["hotove"][cislo] += 1
    zapis(sdilene, kdo, "konec")


def sbirej(beh):
    """Sbírá nalezené rozpisy a čeká, až workery skončí."""
    sdilene = beh["sdilene"]
    while any(p.is_alive() for p in beh["procesy"]) or not sdilene["vzorky"].empty():
        if sdilene["vzorky"].empty():
            time.sleep(0.05)
        else:
            beh["rozpisy"] = sorted(beh["rozpisy"] + [sdilene["vzorky"].get()])[:MAX_VZORKU]
    beh["casovac"].cancel()
    duvod = "prohledány všechny možnosti"
    if sdilene["stop"].is_set():
        duvod = "zastaveno předčasně (limit, čas nebo uživatel)"
    if any(p.exitcode != 0 for p in beh["procesy"]):
        duvod = "POZOR, worker byl násilně ukončen a výsledek není úplný"
    beh["zprava"] = (f"Výpočet skončil: {duvod}. Nalezeno rozpisů: {sdilene['pocet'].value}, "
                     f"čas {time.time() - beh['zacatek']:.1f} s.")
    print(f"\n{beh['zprava']}\n> ", end="", flush=True)
    zapis(sdilene, "main", beh["zprava"])


def zastav(sdilene):
    """Řekne workerům, ať skončí, i těm pozastaveným."""
    sdilene["stop"].set()
    sdilene["bezi"].set()


def spust(cfg, rezim, pocet_procesu):
    """Rozdělí práci a spustí workery."""
    plan = priprav(cfg)
    druh, hodnota = rozeber_rezim(rezim)
    LOGY.mkdir(exist_ok=True)
    sdilene = {  # dostane každý worker
        "plan": plan, "limit": hodnota if druh == "limit" else 0,
        "log": str(LOGY / f"beh_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.log"),
        "vetve": Queue(), "vzorky": Queue(), "bezi": Event(), "stop": Event(), "zamek": Lock(),
        "pocet": Value("q", 0, lock=False),
        "stavy": Array("i", pocet_procesu), "hotove": Array("i", pocet_procesu),
    }
    sdilene["bezi"].set()
    vetve = [] if nedostatky(cfg, plan) else vytvor_vetve(plan, pocet_procesu * VETVI_NA_PROCES)
    sdilene["vetve"].cancel_join_thread()
    for polozka in list(enumerate(vetve, 1)) + [None] * pocet_procesu:
        sdilene["vetve"].put(polozka)
    zapis(sdilene, "main", f"{cfg.get('nazev')}, režim {rezim}, větví {len(vetve)}")
    beh = {  # zůstává jen v main
        "sdilene": sdilene, "cfg": cfg, "rezim": rezim, "vetvi": len(vetve), "rozpisy": [],
        "zacatek": time.time(), "zprava": None,
        "procesy": [Process(target=pracuj, args=(i, sdilene), daemon=True)
                    for i in range(pocet_procesu)],
        "casovac": Timer(hodnota, zastav, [sdilene]),
    }
    if druh == "timeout":
        beh["casovac"].daemon = True
        beh["casovac"].start()
    for proces in beh["procesy"]:
        proces.start()
    beh["sberac"] = Thread(target=sbirej, args=(beh,), daemon=True)
    beh["sberac"].start()
    return beh


def ukonci(beh):
    """Ukončí výpočet. Kdo neskončí do 2 s, toho ukončí násilím."""
    zastav(beh["sdilene"])
    for proces in beh["procesy"]:
        proces.join(2)
        if proces.is_alive():
            proces.terminate()
    beh["sberac"].join(2)
