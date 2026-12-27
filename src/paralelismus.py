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
MAX_VZORKU = 100         # kolik rozpisů se nejvýš drží v paměti
VETVI_NA_PROCES = 8      # víc větví než procesů, aby rychlejší worker nezahálel
KROK = 1000              # po kolika krocích worker odevzdá rozpisy a zkontroluje pauzu a stop


def zapis(sdilene, kdo, text):
    """Připíše řádek do logu. Zámek brání tomu, aby se řádky dvou procesů promíchaly."""
    cas = time.strftime("%Y-%m-%d %H:%M:%S")
    with sdilene["zamek"], open(sdilene["log"], "a", encoding="utf-8") as soubor:
        soubor.write(f"{cas} | PID {os.getpid()} | {kdo} | {text}\n")
        soubor.flush()              # z paměti Pythonu do operačního systému
        os.fsync(soubor.fileno())   # z operačního systému na disk (přežije i jeho pád)


def odevzdej(sdilene, nalezene):
    """Pod zámkem přičte rozpisy do počítadla (nejvýš do limitu) a první pošle jako vzorek."""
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
    """Při pauze čeká na resume. False = přišel stop nebo proces main už neběží."""
    if not sdilene["bezi"].is_set():
        zapis(sdilene, kdo, "pauza")
        while not sdilene["bezi"].wait(1) and parent_process().is_alive():
            pass  # čeká na resume a každou sekundu ověří, že proces main ještě žije
        zapis(sdilene, kdo, "resume")
    return not sdilene["stop"].is_set() and parent_process().is_alive()


def pracuj(cislo, sdilene):
    """Tělo worker procesu: bere větve z fronty, dokud nenarazí na None nebo na stop."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C obslouží jen proces main
    kdo = f"worker {cislo + 1}"
    zapis(sdilene, kdo, "start")
    for cislo_vetve, vetev in iter(sdilene["vetve"].get, None):
        if not smim_pokracovat(sdilene, kdo):
            break
        sdilene["stavy"][cislo] = cislo_vetve  # každý worker píše jen do svého políčka
        zapis(sdilene, kdo, f"větev {cislo_vetve}")
        nalezene, celkem = [], 0
        for krok, rozpis in enumerate(hledej(sdilene["plan"], vetev), 1):
            if rozpis is not None:
                nalezene.append(list(rozpis))  # kopie, hledej svůj seznam dál mění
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
    """Vlákno procesu main: přebírá vzorky rozpisů a čeká na konec všech workerů."""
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
    """Řekne workerům, ať skončí. Pozastavené workery musí nejdřív probudit."""
    sdilene["stop"].set()
    sdilene["bezi"].set()


def spust(cfg, rezim, pocet_procesu):
    """Rozdělí práci na větve, spustí workery a vrátí slovník popisující běh."""
    plan = priprav(cfg)
    druh, hodnota = rozeber_rezim(rezim)
    LOGY.mkdir(exist_ok=True)
    sdilene = {  # tento slovník dostane každý worker
        "plan": plan, "limit": hodnota if druh == "limit" else 0,
        "log": str(LOGY / f"beh_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.log"),
        "vetve": Queue(), "vzorky": Queue(), "bezi": Event(), "stop": Event(), "zamek": Lock(),
        "pocet": Value("q", 0, lock=False),  # chrání ho společný 'zamek'
        "stavy": Array("i", pocet_procesu), "hotove": Array("i", pocet_procesu),
    }
    sdilene["bezi"].set()
    # když některý den nejde obsadit, nemá smysl nic prohledávat
    vetve = [] if nedostatky(cfg, plan) else vytvor_vetve(plan, pocet_procesu * VETVI_NA_PROCES)
    sdilene["vetve"].cancel_join_thread()  # při ukončení nečekat na nevyzvednuté větve
    for polozka in list(enumerate(vetve, 1)) + [None] * pocet_procesu:
        sdilene["vetve"].put(polozka)
    zapis(sdilene, "main", f"{cfg.get('nazev')}, režim {rezim}, větví {len(vetve)}")
    beh = {  # tento slovník zůstává jen v procesu main
        "sdilene": sdilene, "cfg": cfg, "rezim": rezim, "vetvi": len(vetve), "rozpisy": [],
        "zacatek": time.time(), "zprava": None,  # zpráva se vyplní na konci výpočtu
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
    """Zastaví výpočet; worker, který do 2 s nereaguje, je ukončen násilím."""
    zastav(beh["sdilene"])
    for proces in beh["procesy"]:
        proces.join(2)
        if proces.is_alive():
            proces.terminate()
    beh["sberac"].join(2)
