# Plánovač služeb lékařů

Konzolová aplikace, která paralelně hledá rozpisy 12hodinových denních a nočních služeb podle
pravidel v JSON souboru. Potřebuje jen Python 3.9 nebo novější, nic se neinstaluje.

## Spuštění bez IDE

- **Windows:** dvojklik na `bin\spustit.bat`, nebo v příkazové řádce `python src\main.py`
- **Linux / macOS:** `sh bin/spustit.sh`, nebo `python3 src/main.py`

Nezáleží na tom, ze které složky se program spouští. V PyCharmu stačí spustit `src/main.py`.

## Ovládání

Po spuštění program nic nepočítá a čeká na příkazy. Všechny fungují i během výpočtu.

| Příkaz | Význam |
|---|---|
| `nacti <soubor>` | načte konfiguraci: `nacti VO1` ze složky `test/scenare`, nebo celá cesta k souboru |
| `rezim bez` / `rezim limit N` / `rezim timeout X` | všechna řešení / nejvýš N / nejvýš X sekund |
| `procesy <počet>` | počet worker procesů (1 až 32) |
| `start`, `pauza`, `resume`, `restart` | ovládání výpočtu |
| `stav` | postup a stav jednotlivých workerů |
| `vysledky [N]` | prvních N uložených rozpisů (bez čísla 10) |
| `zaznam` | posledních 40 řádků logu |
| `proc` | proč to nejde? Vysvětlí, co blokuje rozpis bez řešení |
| `nemoc <lékař> <den>` | lékař onemocněl: kdo smí zaskočit v rozpisu 1, nejodpočatější první |
| `konec` | ukončí všechny procesy i aplikaci |

Příklad: `nacti VU3`, `start`, `vysledky 2`, `konec`

Změna konfigurace, režimu a počtu procesů platí od příštího `start` nebo `restart`.

## Testy

```
python -m unittest discover -s test -b
```

Popis konfigurace, architektura a řešení chyb jsou v [doc/dokumentace.md](doc/dokumentace.md).
