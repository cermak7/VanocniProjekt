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

Specifikace vychází ze zadání předmětu PV „Plánování směn v malé nemocnici“ (2026/2027).

Aplikace hledá rozpisy 12hodinových denních a nočních služeb, které splní všechna pravidla z JSON
konfigurace. Uživatelem je lékař nebo vedoucí oddělení, který služby plánuje.

**Funkční požadavky**

- načíst konfiguraci a po úpravě souboru ji načíst znovu
- najít všechna řešení, nejvýš N řešení, nebo hledat nejvýš X sekund
- výpočet spustit, pozastavit, obnovit, restartovat a okamžitě ukončit
- za běhu zobrazit stav workerů, nalezené rozpisy a záznam činnosti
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
    U --> I[Najít záskok za nemocného]
    U --> H[Ukončit aplikaci]
```

## 2. Architektura

| Soubor | Úloha |
|---|---|
| `src/main.py` | číslované menu, čte příkazy z konzole a vypisuje výsledky |
| `src/konfigurace.py` | načte a zkontroluje JSON, předpočítá možné skupiny lékařů pro každou směnu |
| `src/hledani.py` | prohledává rozpisy do hloubky, hledá záskok za nemocného |
| `src/paralelismus.py` | worker procesy, fronty, zámek, pauza, stop a log |
| `zadani/*.json` | zadání: ukázky VO1 až R5X a `vzor.json` na vlastní zadání |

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

**Návrhové vzory**

| Vzor | Kde je |
|---|---|
| Producent–konzument | main vkládá větve do fronty, workery si je z ní berou |
| Worker pool | pevný počet procesů zpracuje libovolný počet větví |
| Poison pill | `None` ve frontě řekne workerovi, že práce už není |
| Iterátor (generátor) | `hledej` vydává rozpisy po jednom, takže se neukládají všechny |

Vlastní třídy kromě výjimky `ChybaPlanovani` aplikace nemá. Data jsou slovníky a seznamy, protože
odpovídají formátu JSON a snadno se posílají mezi procesy.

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

Zadání je soubor JSON v kódování UTF-8 ve složce `zadani`, případně kdekoli jinde (pak se píše celá cesta).
Nové zadání je nejrychlejší udělat z kopie `vzor.json`. Dny se číslují od 1. Seznam dnů může obsahovat čísla i rozsahy, například
`[3, "8-14"]`. Dny v týdnu se píší `Po Út St Čt Pá So Ne`. Neznámý klíč, den nebo jméno program ohlásí.

**Zadání**

| Klíč | Význam |
|---|---|
| `dny`, `denni`, `nocni`, `lekari` | povinné: počet dní, lékařů na denní a na noční směně, seznam lékařů |
| `denni_vikend`, `nocni_vikend` | jiný počet lékařů o víkendu |
| `denni_dny`, `nocni_dny` | jiný počet v konkrétní dny, např. `{"24": 1, "26-28": 3}` |
| `prvni_den` | den v týdnu, kterým období začíná (výchozí `Po`) |
| `nazev`, `rezim` | popis a režim, např. `"limit 10"` |
| `min_kvalifikace` | nejmenší počet lékařů s kvalifikací na každé směně, např. `{"chirurgie": 1}` |
| `min_kvalifikace_denni`, `min_kvalifikace_nocni` | totéž jen pro denní nebo noční; má přednost před `min_kvalifikace` |

**Pravidla, která jdou zapsat společně pro všechny i u jednoho lékaře (to má přednost)**

| Klíč | Význam |
|---|---|
| `max_smen_za_den` | `1` = nejvýš jedna směna za den |
| `po_nocni_ne_denni` | `true` = po noční nesmí následovat denní |
| `zakaz_dvou_nocnich` | `true` = zákaz dvou nočních po sobě |
| `max_dni_v_rade` | nejvyšší počet pracovních dnů v řadě |
| `min_smen`, `max_smen` | počet směn za celé období |
| `min_dennich`, `max_dennich`, `min_nocnich`, `max_nocnich` | počet denních nebo nočních za celé období |
| `min_vikendovych`, `max_vikendovych` | počet směn v sobotu a v neděli za celé období |
| `min_tyden`, `max_tyden` | počet směn za každý týden (dny 1–7, 8–14 atd.) |
| `min_dennich_tyden`, `max_dennich_tyden` | počet denních směn za každý týden |
| `min_nocnich_tyden`, `max_nocnich_tyden` | počet nočních směn za každý týden |
| `dovolena`, `konference` | seznam dnů, kdy lékař chybí |
| `nemuze` | zakázané dny v týdnu |
| `jen_denni`, `jen_nocni` | `true` pro celé období, nebo seznam dnů |

**Pouze u lékaře**

| Klíč | Význam |
|---|---|
| `kvalifikace` | seznam kvalifikací |
| `vyjimky` | dny, na které se `nemuze` nevztahuje |
| `musi_denni`, `musi_nocni` | dny, kdy denní nebo noční směnu mít musí, např. `[5]` |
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

**Etika pravidel.** Aplikace spočítá i zadání, které by bylo v praxi nebezpečné. Bez `max_smen_za_den` může lékař
sloužit denní i noční a bez `po_nocni_ne_denni` jít po noční hned na denní, v obou případech 24 hodin v kuse.
Na chybějící `po_nocni_ne_denni` proto po načtení upozorní, rozhodnutí ale nechává na uživateli.

**Formát logu:** `datum a čas | PID | kdo | událost`, jeden soubor `logs/beh_<čas>_<PID>.log` na výpočet.

## 6. Instalace a spuštění

1. Nainstalovat Python 3.9 nebo novější (na Windows zaškrtnout *Add Python to PATH*).
2. Zkopírovat složku projektu. Nic dalšího se neinstaluje.
3. Windows: `bin\spustit.bat`. Linux: `sh bin/spustit.sh`. Menu a příkazy popisuje `README.md`.

## 7. Chybové stavy a řešení

| Hlášení nebo stav | Řešení |
|---|---|
| `Soubor … neexistuje` | zkontrolovat název a jestli je soubor ve složce `zadani` |
| `Překlep v JSON na řádku …` | chybí čárka, uvozovka nebo závorka na tom řádku nebo těsně nad ním |
| `Neznámé hodnoty v zadání` | překlep v názvu pravidla, dne nebo ve jménu lékaře |
| `V zadání chybí` | doplnit povinný klíč |
| `… musí být celé číslo bez uvozovek` | napsat `3`, ne `"3"` |
| `… je víc, než kolik je takových směn` | minimum nejde splnit, snížit ho |
| `Zadání … nejde použít` | hodnota má špatný typ, třeba číslo místo seznamu v `[ ]` |
| `Režim zadej jako` | napsat `bez`, `limit N` nebo `timeout X` |
| `Výpočet už běží` | použít `restart` (číslo 8) |
| `POZOR, worker byl násilně ukončen` | počet není úplný, spustit `restart` |
| `Musí být nalezený rozpis` | počkat na první nalezený rozpis, zkontrolovat jméno a den |
| Nalezeno 0 rozpisů | pravidla nejde splnit nebo chybí lidé: upravit JSON a načíst ho znovu |
| Výpočet trvá příliš dlouho | použít `limit` nebo `timeout`, případně zpřísnit pravidla |

## 8. Výsledky testů

Spuštění: `python -m unittest discover -s test -b`. Všech 14 testů prošlo na Pythonu 3.9.6 a 3.12 (macOS,
procesy v režimu `spawn` stejně jako na Windows).

| Scénář | Režim | Výsledek |
|---|---|---|
| VO1 | bez omezení | 4 rozpisy, porovnáno s ručním výčtem |
| VT2 | bez omezení | 4 066 278 rozpisů, stejně vyšel druhý nezávislý výpočet v testu |
| VU3 | limit 10 | 10 různých rozpisů, v každém ověřena všechna pravidla |
| O4V | limit 1 | 1 rozpis na 28 dní, ověřena všechna pravidla |
| R5X | bez omezení | 0 rozpisů, test ověří, že chybí lidé jen v pátek |

Další testy: 1 a 4 procesy dají stejná řešení bez duplicit, limit se nepřekročí, pauza zastaví
počítadlo, timeout ukončí i pozastavený výpočet, dvě instance běží najednou s vlastními logy,
`nemoc` vrátí správné náhradníky ve správném pořadí, špatné zadání skončí srozumitelnou chybou.
Test `test_pravidla_proti_hrube_sile` vyzkouší všech 729 kombinací a ověří, že program našel přesně ty správné.

| Procesů (VT2, 10 jader) | 1 | 2 | 4 | 8 |
|---|---|---|---|---|
| Čas | 4,8 s | 2,5 s | 1,3 s | 1,0 s |

**Zhodnocení splnění požadavků**

| Požadavek | Splněno | Jak |
|---|---|---|
| skutečný paralelismus | ano | samostatné procesy, zrychlení viz tabulka výše |
| režimy bez omezení, limit N, timeout X | ano | příkaz `rezim` nebo klíč `rezim` v zadání |
| nic se nespustí samo, ovládání i během výpočtu | ano | počítají workery, main jen čte příkazy |
| start, stav, pauza, resume, restart, konec | ano | čísla 2, 5, 6, 7, 8 a 0 v menu |
| něco navíc | ano | `nemoc` najde náhradníka za nemocného lékaře |
| záznam činnosti i po pádu systému | ano | log zapsaný hned na disk, `zaznam` ukáže i log z minulého spuštění |
| žádná práce dvakrát | ano | každou větev dostane jen jeden worker, test hlídá duplicity |
| dva programy najednou | ano | vlastní procesy i log, ověřeno testem |
| použití pro různé nemocnice | ano | všechna pravidla jsou v JSON, kód se nemění |

**Problémy při návrhu a jejich řešení**

| Problém | Řešení |
|---|---|
| Počítadlo zamykané pro každý rozpis bylo pomalejší než samotné hledání. | Worker odevzdává nálezy po 1000 krocích. |
| Miliony rozpisů by se nevešly do paměti. | Ukládá se nejvýš 100, ostatní se jen počítají. |
| Pozastavené workery by se o konci nedozvěděly. | `zastav` zároveň zruší pauzu. |
| Po násilném ukončení programu zůstávaly workery běžet. | Worker pravidelně kontroluje, jestli main ještě žije. |
| Program se při ukončení zasekl na nevyzvednuté práci ve frontě. | `cancel_join_thread` |

## 9. Verze a známá omezení

| Verze | Datum | Změny |
|---|---|---|
| 1.0 | 27. 12. 2026 | první verze |
| 1.1 | 27. 12. 2026 | číslované menu, jednodušší kód |
| 1.2 | 27. 12. 2026 | povinné směny, počty nočních a víkendových, kvalifikace zvlášť pro denní a noční, složka `zadani`, srozumitelnější chyby |

Známé chyby: žádné. Omezení:

- Směna má vždy 12 hodin a den má právě dvě.
- Program nepozná předem každou neřešitelnou konfiguraci, výpočet pak může trvat velmi dlouho.
  Pomůže `timeout`.
- `nemoc` hledá záskok na jeden den a vždy v rozpisu 1, rozpis sám nemění.
- Čas `timeout` běží i během pauzy.
- V paměti zůstává prvních 100 nalezených rozpisů, ostatní se jen počítají.
- Preference neovlivňují počet řešení, jen pořadí hledání a výpisu.
- Týden se počítá po sedmi dnech od začátku období; minimum platí i pro neúplný poslední týden.
- Když se worker násilím ukončí přesně ve chvíli, kdy drží zámek, ostatní se zastaví. Pomůže `restart`.
