# Plánovač služeb lékařů

| |                        |
|---|------------------------|
| **Název** | Plánovač služeb lékařů |
| **Autor** | Filip Čermák           |
| **Kontakt** | cermak7@spsejecna.cz   |
| **Datum** | 27. 12. 2026           |
| **Škola** | **SPŠE Ječná**         |
| **Druh práce** | školní projekt         |

## 1. Požadavky

Aplikace hledá rozpisy 12hodinových denních a nočních služeb, které splní všechna pravidla z JSON
konfigurace. Uživatelem je lékař nebo vedoucí oddělení, který služby plánuje.

**Funkční požadavky**

- načíst konfiguraci a po úpravě souboru ji načíst znovu
- najít všechna řešení, nejvýš N řešení, nebo hledat nejvýš X sekund
- výpočet spustit, pozastavit, obnovit, restartovat a okamžitě ukončit
- za běhu zobrazit stav workerů, nalezené rozpisy a záznam činnosti
- vysvětlit, proč rozpis neexistuje (příkaz `proc`)
- najít záskok za nemocného lékaře (příkaz `nemoc`, unikátní funkce)

**Ostatní požadavky:** skutečný paralelismus v několika procesech, žádná duplicitní práce, stálá
spotřeba paměti, log odolný proti pádu systému, více instancí najednou, Windows i Linux.

```mermaid
flowchart LR
    U((Lékař))
    U --> A[Načíst konfiguraci]
    U --> B[Nastavit režim a počet procesů]
    U --> C[Spustit nebo restartovat výpočet]
    U --> D[Pozastavit a obnovit výpočet]
    U --> E[Sledovat stav a záznam]
    U --> F[Zobrazit rozpisy]
    U --> G[Zjistit, proč rozpis neexistuje]
    U --> I[Najít záskok za nemocného]
    U --> H[Ukončit aplikaci]
```

## 2. Architektura

| Soubor | Úloha |
|---|---|
| `src/main.py` | číslované menu, čte příkazy z konzole a vypisuje výsledky |
| `src/konfigurace.py` | načte a zkontroluje JSON, předpočítá možné skupiny lékařů pro každou směnu |
| `src/hledani.py` | prohledává rozpisy do hloubky, vysvětluje neúspěch, hledá záskok za nemocného |
| `src/paralelismus.py` | worker procesy, fronty, zámek, pauza, stop a log |

```mermaid
flowchart TB
    JSON[(JSON konfigurace)] --> K[konfigurace.py]
    H[main.py] --> K
    H --> P[paralelismus.py]
    H --> S[hledani.py]
    P --> S
    P --> K
    S --> K
    P -->|spouští| W1[worker 1]
    P -->|spouští| W2[worker N]
    P -->|fronta větví| W1
    P -->|fronta větví| W2
    W1 -->|fronta vzorků, počítadlo| P
    W2 -->|fronta vzorků, počítadlo| P
    W1 --> L[(logs/beh_čas_PID.log)]
    W2 --> L
```

**Hledání.** Rozpis je seznam skupin lékařů v pořadí směn: den 1 denní, den 1 noční, den 2 denní atd.
Funkce `priprav` předem vybere pro každou směnu skupiny, které na ni samy o sobě smějí (dostupnost,
kvalifikace, vztahy). Funkce `hledej` pak přidává směnu po směně. Funkce `moznosti` přitom vyřadí
skupiny s lékařem, který kvůli předchozím směnám nesmí, a vyžaduje lékaře, který už musí, aby
splnil své minimum. Když není co přidat, hledání se vrátí o krok zpět.

**Unikátní funkce `nemoc`.** Když lékař onemocní, vedoucí potřebuje hned vědět, komu zavolat. Funkce
`kdo_zaskoci` zkusí na jeho místo dosadit každého kolegu a novým rozpisem projde všechna pravidla
znovu od prvního dne. Kdo některé poruší, vypadne. Ostatní seřadí podle toho, jak daleko mají
nejbližší jinou službu: směna trvá 12 hodin, takže odstup je 12 × počet směn mezi nimi. Nejodpočatější
lékař je první, záskok bez odpočinku je označený slovem POZOR.

**Rozdělení práce.** Proces main vytvoří začátky rozpisů (větve), pokud možno aspoň 8 na jeden
proces, a vloží je do fronty. Každý worker si vezme další větev, až když dokončí předchozí. Dvě větve
se liší už v začátku, proto dva workery nikdy nenajdou stejný rozpis.

**Synchronizace**

| Prostředek | K čemu slouží |
|---|---|
| `Queue vetve` | rozdělení práce, `None` na konci znamená, že už žádná není |
| `Queue vzorky` | předání nejvýš 100 rozpisů procesu main |
| `Event bezi` | `clear()` = pauza, `set()` = běží |
| `Event stop` | ukončení po dosažení limitu, vypršení času nebo příkazu |
| `Value pocet` + `Lock zamek` | společné počítadlo; limit se díky zámku nikdy nepřekročí |
| `threading.Timer` | po X sekundách zavolá `zastav` |

Worker odevzdává nalezené rozpisy po 1000 krocích hledání. Zamykat počítadlo pro každý rozpis zvlášť
by bylo mnohem pomalejší: 4 miliony zamčení ve 4 procesech trvaly 14,6 s, po tisících 0,05 s.

**Log.** `flush()` předá řádek operačnímu systému, `os.fsync()` ho zapíše na disk. Teprve díky
druhému kroku záznam přežije i pád systému.

## 3. Běh aplikace

```mermaid
sequenceDiagram
    actor U as Uživatel
    participant H as Proces main
    participant F as Fronta větví
    participant W as Workery
    U->>H: nacti VT2
    U->>H: start
    H->>F: větve a None pro každého workera
    H->>W: spuštění procesů
    loop dokud nepřijde None nebo stop
        W->>F: další větev
        W->>W: hledání do hloubky
        W->>H: počítadlo a vzorky rozpisů
    end
    W-->>H: konec procesů
    H-->>U: Výpočet skončil, počet rozpisů
    U->>H: vysledky
    H-->>U: rozpisy den po dni
```

```mermaid
stateDiagram-v2
    [*] --> Ceka
    Ceka --> Bezi: start
    Bezi --> Pozastaveno: pauza
    Pozastaveno --> Bezi: resume
    Bezi --> Bezi: restart
    Bezi --> Hotovo: vše prohledáno, limit nebo čas
    Pozastaveno --> Hotovo: vypršel čas
    Hotovo --> Bezi: start nebo restart
    Ceka --> [*]: konec
    Bezi --> [*]: konec
    Pozastaveno --> [*]: konec
    Hotovo --> [*]: konec
```

## 4. Závislosti a licence

- Python 3.9 nebo novější, pouze standardní knihovna (licence PSF), žádné externí balíčky
- vlastní kód: školní projekt pod licencí MIT

## 5. Konfigurace

Soubor JSON v kódování UTF-8. Dny se číslují od 1. Seznam dnů může obsahovat čísla i rozsahy, například
`[3, "8-14"]`. Dny v týdnu se píší `Po Út St Čt Pá So Ne`. Neznámý klíč, den nebo jméno program ohlásí.

**Zadání**

| Klíč | Význam |
|---|---|
| `dny`, `denni`, `nocni`, `lekari` | povinné: počet dní, lékařů na denní a na noční směně, seznam lékařů |
| `denni_vikend`, `nocni_vikend` | jiný počet lékařů o víkendu |
| `denni_dny`, `nocni_dny` | jiný počet v konkrétní den, např. `{"24": 1}` |
| `prvni_den` | den v týdnu, kterým období začíná (výchozí `Po`) |
| `nazev`, `rezim` | popis a režim, např. `"limit 10"` |
| `min_kvalifikace` | nejmenší počet lékařů s kvalifikací na každé směně, např. `{"chirurgie": 1}` |

**Pravidla, která jdou zapsat společně pro všechny i u jednoho lékaře (to má přednost)**

| Klíč | Význam |
|---|---|
| `max_smen_za_den` | `1` = nejvýš jedna směna za den |
| `po_nocni_ne_denni` | `true` = po noční nesmí následovat denní |
| `zakaz_dvou_nocnich` | `true` = zákaz dvou nočních po sobě |
| `max_dni_v_rade` | nejvyšší počet pracovních dnů v řadě |
| `min_smen`, `max_smen` | počet směn za celé období |
| `min_tyden`, `max_tyden` | počet směn za každý týden (dny 1–7, 8–14 atd.) |
| `min_dennich_tyden`, `max_dennich_tyden` | počet denních směn za každý týden |
| `dovolena`, `konference` | seznam dnů, kdy lékař chybí |
| `nemuze` | zakázané dny v týdnu |
| `jen_denni`, `jen_nocni` | `true` pro celé období, nebo seznam dnů |

**Pouze u lékaře**

| Klíč | Význam |
|---|---|
| `kvalifikace` | seznam kvalifikací |
| `vyjimky` | dny, na které se `nemuze` nevztahuje |
| `nikdy_s` | s kým nesmí být na stejné směně |
| `jen_s` | slouží jen s někým z uvedených |
| `jen_vikend_s` | s kým smí být na stejné směně jen o víkendu |
| `preferuje` | `denni` nebo `nocni`; nic nezakazuje, jen řadí rozpisy |

```json
{
  "dny": 7, "denni": 1, "nocni": 1, "max_smen_za_den": 1,
  "lekari": {
    "Adam": {"nemuze": ["Po"], "vyjimky": [1]},
    "Barbora": {"jen_nocni": true},
    "Cyril": {"max_tyden": 3, "dovolena": ["5-6"]}
  }
}
```

**Formát logu:** `datum a čas | PID | kdo | událost`, jeden soubor `logs/beh_<čas>_<PID>.log` na výpočet.

## 6. Instalace a spuštění

1. Nainstalovat Python 3.9 nebo novější (na Windows zaškrtnout *Add Python to PATH*).
2. Zkopírovat složku projektu. Nic dalšího se neinstaluje.
3. Windows: `bin\spustit.bat`. Linux: `sh bin/spustit.sh`. Menu a příkazy popisuje `README.md`.

## 7. Chybové stavy a řešení

| Hlášení nebo stav | Řešení |
|---|---|
| `Konfiguraci … nejde použít` | soubor neexistuje, není platný JSON, nebo má hodnotu špatného typu |
| `Neznámé hodnoty v konfiguraci` | překlep v názvu pravidla, dne nebo ve jménu lékaře |
| `V konfiguraci chybí` | doplnit povinný klíč |
| `Režim zadej jako` | napsat `bez`, `limit N` nebo `timeout X` |
| `Výpočet už běží` | použít `restart` (číslo 9) |
| `POZOR, worker byl násilně ukončen` | počet není úplný, spustit `restart` |
| `Musí být nalezený rozpis` | počkat na první nalezený rozpis, zkontrolovat jméno a den |
| Nalezeno 0 rozpisů | příkaz `proc` vypíše příčinu |
| Výpočet trvá příliš dlouho | použít `limit` nebo `timeout`, případně zpřísnit pravidla |

## 8. Výsledky testů

Spuštění: `python -m unittest discover -s test -b`. Všech 13 testů prošlo na Pythonu 3.9.6 a 3.12 (macOS,
procesy v režimu `spawn` stejně jako na Windows).

| Scénář | Režim | Výsledek |
|---|---|---|
| VO1 | bez omezení | 4 rozpisy, porovnáno s ručním výčtem |
| VT2 | bez omezení | 4 066 278 rozpisů, stejně vyšel druhý nezávislý výpočet v testu |
| VU3 | limit 10 | 10 různých rozpisů, v každém ověřena všechna pravidla |
| O4V | limit 1 | 1 rozpis na 28 dní, ověřena všechna pravidla |
| R5X | bez omezení | 0 rozpisů, `proc` ukáže nedostatek lidí v pátek |

Další testy: 1 a 4 procesy dají stejná řešení bez duplicit, limit se nepřekročí, pauza zastaví
počítadlo, timeout ukončí i pozastavený výpočet, dvě instance běží najednou s vlastními logy,
`nemoc` vrátí správné náhradníky ve správném pořadí.

| Procesů (VT2, 10 jader) | 1 | 2 | 4 | 8 |
|---|---|---|---|---|
| Čas | 4,8 s | 2,5 s | 1,3 s | 1,0 s |

## 9. Verze a známá omezení

**Verze 1.0** (27. 12. 2026): první odevzdaná verze.

- Program nepozná předem každou neřešitelnou konfiguraci, výpočet pak může trvat velmi dlouho.
  Pomůže `timeout` nebo `proc`.
- `proc` zkouší vypnout vždy jen jedno pravidlo a každému pokusu dává nejvýš 1 sekundu.
- `nemoc` hledá záskok na jeden den a vždy v rozpisu 1, rozpis sám nemění.
- Čas `timeout` běží i během pauzy.
- V paměti zůstává prvních 100 nalezených rozpisů, ostatní se jen počítají.
- Preference neovlivňují počet řešení, jen pořadí hledání a výpisu.
- Týden se počítá po sedmi dnech od začátku období; minimum platí i pro neúplný poslední týden.
