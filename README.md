# Plánovač služeb lékařů

Konzolová aplikace, která paralelně hledá rozpisy 12hodinových denních a nočních služeb podle
pravidel v JSON souboru. Potřebuje jen Python 3.9 nebo novější, nic se neinstaluje.

## Spuštění bez IDE

- **Windows:** dvojklik na `bin\spustit.bat`, nebo v příkazové řádce `python src\main.py`
- **Linux / macOS:** `sh bin/spustit.sh`, nebo `python3 src/main.py`

Nezáleží na tom, ze které složky se program spouští. V PyCharmu stačí spustit `src/main.py`.

## Ovládání

Po spuštění program nic nepočítá a ukáže menu. Stačí napsat číslo a stisknout Enter, na zbytek se
program zeptá. Místo čísla jde napsat i příkaz. Samotný Enter ukáže menu znovu. Všechno funguje
i během výpočtu.

| Číslo | Příkaz | Význam |
|---|---|---|
| 1 | `nacti <soubor>` | vybere zadání: `nacti VO1` ze složky `test/scenare`, nebo celá cesta k souboru |
| 2 | `start` | spustí výpočet |
| 3 | `vysledky [N]` | prvních N uložených rozpisů (bez čísla 10) |
| 4 | `nemoc <lékař> <den>` | lékař onemocněl: kdo smí zaskočit v rozpisu 1, nejodpočatější první |
| 5 | `proc` | proč to nejde? Vysvětlí, co blokuje rozpis bez řešení |
| 6 | `stav` | postup a stav jednotlivých workerů |
| 7 | `pauza` | pozastaví výpočet |
| 8 | `resume` | pokračuje po pauze |
| 9 | `restart` | ukončí výpočet a spustí ho znovu |
| 10 | `rezim bez` / `rezim limit N` / `rezim timeout X` | všechna řešení / nejvýš N / nejvýš X sekund |
| 11 | `procesy <počet>` | počet worker procesů (1 až 32) |
| 12 | `zaznam` | posledních 40 řádků logu |
| 0 | `konec` | ukončí všechny procesy i aplikaci |

Příklad: `1`, `VO1`, `2`, `3`, `0`. Totéž příkazy: `nacti VO1`, `start`, `vysledky`, `konec`

Změna konfigurace, režimu a počtu procesů platí od příštího `start` nebo `restart`.

## Testy

```
python -m unittest discover -s test -b
```

Popis konfigurace, architektura a řešení chyb jsou v [doc/dokumentace.md](doc/dokumentace.md).
