# Planovac sluzeb lekaru (zkracena verze)

Skolni projekt, autor Filip Cermak. Staci Python 3.9 a novejsi, nic se neinstaluje.

Spusteni: Windows `bin\spustit.bat`, Mac `sh bin/spustit.sh`. Testy: `python3 test/test_zadani.py`

| Soubor | Co dela |
|---|---|
| `src/main.py` | menu a vypisy |
| `src/pravidla.py` | nacteni JSON, pravidla, hledani rozpisu, nemoc |
| `src/vypocet.py` | procesy, fronta prace, pauza, limit, log |
| `zadani/` | zadani v JSON, vlastni udelas kopii `vzor.json` |

Postup: `1` a nazev zadani, `2` spustit, `5` stav, `3` rozpisy, `4` nemoc, `0` konec.

Vsechna pravidla pro JSON a popis programu: [doc/dokumentace.md](doc/dokumentace.md)
