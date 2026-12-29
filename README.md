# Planovac sluzeb lekaru

Konzolova aplikace, ktera paralelne hleda rozpisy 12hodinovych dennich a nocnich sluzeb podle
pravidel v JSON souboru. Potrebuje jen Python 3.9 nebo novejsi, nic se neinstaluje.

## Spusteni bez IDE

- **Windows:** dvojklik na `bin\spustit.bat`, nebo v prikazove radce `python src\main.py`
- **Linux / macOS:** `sh bin/spustit.sh`, nebo `python3 src/main.py`

Nezalezi na tom, ze ktere slozky se program spousti. V PyCharmu staci spustit `src/main.py`.

## Ovladani

Po spusteni program nic nepocita a ukaze menu. Staci napsat cislo a stisknout Enter, na zbytek se
program zepta. Samotny Enter ukaze menu znovu. Vsechno funguje i behem vypoctu.

| Cislo | Prikaz | Vyznam | Na co se zepta |
|---|---|---|---|
| 1 | nacti | vybere zadani ze slozky `zadani` | nazev souboru bez pripony, treba `VO1` |
| 2 | start | spusti vypocet | |
| 3 | vysledky | vypise ulozene rozpisy | kolik jich ukazat |
| 4 | nemoc | lekar onemocnel: kdo smi zaskocit v rozpisu 1, nejodpocatejsi prvni | jmeno a den |
| 5 | stav | postup a stav jednotlivych workeru | |
| 6 | pauza | pozastavi vypocet | |
| 7 | resume | pokracuje po pauze | |
| 8 | restart | ukonci vypocet a spusti ho znovu | |
| 9 | rezim | vsechna reseni / nejvys N / nejvys X sekund | `bez`, `limit N` nebo `timeout X` |
| 10 | procesy | pocet worker procesu | cislo 1 az 32 |
| 11 | zaznam | poslednich 40 radku logu | |
| 0 | konec | ukonci vsechny procesy i aplikaci | |

Priklad: `1`, `VO1`, `2`, `3`, `4`, `0`. Po kazdem udaji se macka Enter.

Zmena konfigurace, rezimu a poctu procesu plati od pristiho spusteni (cislo 2 nebo 8).

## Vlastni zadani

1. Zkopirovat `zadani/vzor.json` pod novym jmenem, treba `zadani/moje.json`.
2. Upravit ho v textovem editoru. Vsechna pravidla popisuje kapitola 5 v [dokumentaci](doc/dokumentace.md).
3. V programu napsat `1`, `moje`, `2`. Po dalsi uprave souboru `1`, `moje`, `8` (restart), a to i behem vypoctu.

## Testy

```
python -m unittest discover -s test -b
```

Popis konfigurace, architektura a reseni chyb jsou v [doc/dokumentace.md](doc/dokumentace.md).

**Autor vsech casti projektu** (kod, testy, skripty, zadani v JSON i dokumentace): Filip Cermak
