# Planovac sluzeb lekaru

| | |
|---|---|
| **Nazev** | Planovac sluzeb lekaru |
| **Autor** | Filip Cermak |
| **Kontakt** | cermak7@spsejecna.cz |
| **Datum** | 1. 1. 2027 |
| **Skola** | SPSE Jecna |
| **Druh prace** | skolni projekt |

## 1. Pozadavky

Vychazi ze zadani predmetu PV "Planovani smen v male nemocnici" (2026/2027). Aplikace hleda rozpisy
12hodinovych dennich a nocnich sluzeb, ktere splni vsechna pravidla z JSON souboru.

- nacist zadani z JSON, i znovu po uprave souboru
- najit vsechna reseni, nejvys N reseni, nebo hledat nejvys X sekund
- vypocet spustit, pozastavit, obnovit, restartovat a hned ukoncit
- behem vypoctu ukazat stav workeru, nalezene rozpisy a log
- najit zaskok za nemocneho lekare (funkce navic)

```mermaid
flowchart LR
    U((Uzivatel)) --> A[Vybrat zadani]
    U --> B[Nastavit rezim a procesy]
    U --> C[Spustit nebo restartovat]
    U --> D[Pauza a pokracovani]
    U --> E[Stav a log]
    U --> F[Ukazat rozpisy]
    U --> G[Najit zaskok za nemocneho]
```

## 2. Architektura

| Soubor | Uloha |
|---|---|
| `src/main.py` | menu a vypisy |
| `src/pravidla.py` | nacteni a kontrola JSON, pravidla, hledani rozpisu, zaskok |
| `src/vypocet.py` | worker procesy, fronty, zamek, pauza, limit, log |
| `zadani/*.json` | ukazky VO1 az R5X a `vzor.json` na vlastni zadani |

```mermaid
flowchart TB
    M[main.py] --> P[pravidla.py]
    M --> V[vypocet.py]
    V --> P
    P --> J[(zadani JSON)]
    V -->|fronta vetve| W1[worker 1]
    V -->|fronta vetve| W2[worker N]
    W1 -->|fronta vzorky, pocitadlo| V
    W2 -->|fronta vzorky, pocitadlo| V
    W1 --> L[(log)]
    W2 --> L
```

**Navrhove vzory:** producent-konzument (main dava vetve do fronty, workery je berou), worker pool
(pevny pocet procesu), poison pill (`None` ve fronte = prace dosla), generator (`hledej` vydava
rozpisy po jednom, takze se neukladaji vsechny).

**Hledani.** Rozpis je seznam skupin lekaru: den 1 denni, den 1 nocni, den 2 denni atd. `priprav`
predem vybere skupiny, ktere na smenu smeji. `hledej` pridava smenu po smene a `moznosti` pokazde
vyradi skupiny, ktere by porusily pravidlo kvuli predchozim smenam. Kdyz neni co pridat, hledani se
vrati o krok zpet (backtracking).

**Rozdeleni prace.** Main vytvori zacatky rozpisu (vetve), pokud mozno aspon 8 na proces. Kazdou vetev
vyda fronta jen jednou a kazda ma jiny zacatek, proto dva workery nenajdou stejny rozpis.

| Prostredek | K cemu slouzi |
|---|---|
| `Queue vetve` | prace pro workery |
| `Queue vzorky` | prvnich 100 rozpisu zpatky do main |
| `Event bezi` | `clear()` = pauza, `set()` = pokracovat |
| `Event stop` | limit je splneny, vsichni skonci |
| `Lock zamek` | pocitadlo a log meni vzdy jen jeden proces |
| `Value pocet`, `Array hotove` | pocet rozpisu a hotove vetve kazdeho workera |

Worker odevzdava rozpisy a kontroluje pauzu po 1000 krocich, aby se porad necekalo na zamek.

**Funkce navic `nemoc`.** Na misto nemocneho zkusi kazdeho kolegu a znovu zkontroluje cely rozpis.
Kdo nic neporusi, muze zaskocit. Prvni je ten, kdo ma od nejblizsi sve sluzby nejvic hodin volna.

## 3. Beh aplikace

```mermaid
sequenceDiagram
    actor U as Uzivatel
    participant M as main
    participant F as fronta vetvi
    participant W as workery
    U->>M: 1, VT2
    U->>M: 2
    M->>F: vetve a None pro kazdeho workera
    M->>W: spusti procesy
    loop dokud neprijde None, limit nebo cas
        W->>F: dalsi vetev
        W->>M: pocitadlo a rozpisy
    end
    U->>M: 5
    M-->>U: HOTOVO, pocet rozpisu
    U->>M: 3
    M-->>U: rozpisy den po dni
```

```mermaid
stateDiagram-v2
    [*] --> Ceka
    Ceka --> Bezi: 2
    Bezi --> Pauza: 6
    Pauza --> Bezi: 7
    Bezi --> Bezi: 2 (restart)
    Pauza --> Bezi: 2 (restart)
    Bezi --> Hotovo: prohledano, limit nebo cas
    Hotovo --> Bezi: 2
    Ceka --> [*]: 0
    Bezi --> [*]: 0
    Pauza --> [*]: 0
    Hotovo --> [*]: 0
```

## 4. Zavislosti a licence

Python 3.9 nebo novejsi, jen standardni knihovna (licence PSF). Zadne externi balicky ani sluzby.
Vlastni kod je skolni projekt pod licenci MIT.

## 5. Konfigurace

Zadani je JSON ve slozce `zadani`. Nove vznikne nejrychleji kopii `vzor.json`. Dny se cisluji od 1,
seznam dnu muze mit cisla i rozsahy, treba `[3, "8-14"]`. Dny v tydnu jsou `Po Ut St Ct Pa So Ne`.

| Klic pro cele zadani | Vyznam |
|---|---|
| `dny`, `denni`, `nocni`, `lekari` | povinne: pocet dni, lekaru na denni a nocni, lekari |
| `denni_vikend`, `nocni_vikend` | jiny pocet lekaru o vikendu |
| `prvni_den` | kterym dnem plan zacina, vychozi `Po` |
| `nazev`, `rezim` | popis a rezim: `bez`, `limit 10` nebo `timeout 5` |
| `min_kvalifikace` | kolik lekaru s kvalifikaci musi byt na smene, treba `{"chirurgie": 1}` |

| Klic pro vsechny i u jednoho lekare (ten ma prednost) | Vyznam |
|---|---|
| `max_smen_za_den` | `1` = nejvys jedna smena denne |
| `po_nocni_ne_denni` | `true` = po nocni nesmi byt hned denni |
| `zakaz_dvou_nocnich` | `true` = ne dve nocni po sobe |
| `max_dni_v_rade` | nejvic pracovnich dnu v rade |
| `min_smen`, `max_smen` | pocet smen za cely plan |
| `min_dennich`, `max_dennich`, `min_nocnich`, `max_nocnich` | pocet dennich a nocnich |
| `min_vikendovych`, `max_vikendovych` | pocet smen o vikendech |
| `min_tyden`, `max_tyden` | pocet smen za kazdy tyden |
| `min_dennich_tyden`, `max_dennich_tyden`, `min_nocnich_tyden`, `max_nocnich_tyden` | totez pro denni a nocni |
| `dovolena`, `konference` | dny, kdy lekar chybi |
| `nemuze`, `vyjimky` | zakazane dny v tydnu a dny planu, kdy zakaz neplati |
| `jen_denni`, `jen_nocni` | `true`, nebo seznam dnu |
| `preferuje` | `denni` nebo `nocni`, jen prani, nic nezakazuje |

| Klic jen u lekare | Vyznam |
|---|---|
| `kvalifikace` | seznam kvalifikaci |
| `nikdy_s`, `jen_s` | s kym slouzit nesmi, s kym naopak musi |
| `jen_vikend_s` | s kym smi slouzit jen o vikendu |

**Etika.** Bez `max_smen_za_den` a `po_nocni_ne_denni` muze lekar slouzit 24 hodin v kuse. Aplikace to
dovoli, proto jsou obe pravidla uz ve `vzor.json`.

**Log:** `cas | PID | kdo | udalost`, pro kazdy vypocet jeden soubor `logs/datum_cas_PID.log`. Kazdy
radek se diky `fsync` hned ulozi na disk, takze prezije i pad pocitace.

## 6. Instalace a spusteni

1. Nainstalovat Python 3.9 nebo novejsi (na Windows zaskrtnout *Add Python to PATH*).
2. Zkopirovat slozku projektu.
3. Windows: `bin\spustit.bat`. Mac a Linux: `sh bin/spustit.sh`. Ovladani popisuje `README.md`.

## 7. Chybove stavy

Kazda chyba se vypise jako `Nejde to: ...` a program bezi dal.

| Hlaseni | Reseni |
|---|---|
| `nejdriv dej 1 a potom 2` | vybrat zadani a spustit vypocet |
| `No such file or directory` | spatny nazev zadani |
| `Expecting ... line 5` | preklep v JSON na tom radku nebo tesne nad nim |
| `tohle v zadani neznam` | preklep v pravidle, dni nebo jmenu |
| `'dny'` (jen nazev klice) | tenhle povinny klic v zadani chybi |
| `den 5 (Pa) nejde obsadit` | ten den je malo lekaru, rozpis neexistuje |
| `je vic, nez kolik je takovych smen` | snizit minimum |
| `rezim je bez, limit 10 nebo timeout 5` | opravit rezim, cislo 8 |
| `invalid literal for int()` | napsat cislo |
| `list index out of range` u nemoci | zatim neni nalezeny rozpis, nebo den v planu neni |

## 8. Testy

Spusteni: `python test/test_zadani.py`. Vsechny 3 testy prosly na Pythonu 3.9.6 (macOS, procesy v rezimu
`spawn` jako na Windows).

| Zadani | Rezim | Vysledek |
|---|---|---|
| VO1 | bez | 4 rozpisy |
| VT2 | bez | 4 066 278 rozpisu |
| VU3 | limit 10 | 10 rozpisu |
| O4V | limit 1 | 1 rozpis na 28 dni |
| R5X | bez | rozpis neexistuje, v patek chybi lide |

Test `nemoc` overi spravne nahradniky a jejich poradi. Na 1600 nahodnych zadanich vysly stejne rozpisy
jako v predchozi, delsi verzi programu. Rucne vyzkouseno: pauza, pokracovani, restart, limit, timeout,
ukonceni behem vypoctu a dva programy najednou.

| Procesu (VT2) | 1 | 2 | 4 | 8 |
|---|---|---|---|---|
| Cas | 11,0 s | 6,1 s | 3,1 s | 2,2 s |

Zhodnoceni: vsechny pozadavky z kapitoly 1 jsou splnene.

## 9. Verze a omezeni

| Verze | Datum | Zmeny |
|---|---|---|
| 1.0 | 27. 12. 2026 | prvni verze |
| 2.0 | 1. 1. 2027 | zkracena a zjednodusena verze |

- Smena ma vzdy 12 hodin a den ma prave dve.
- Pocet lekaru nejde nastavit pro jeden konkretni den, jen zvlast pro vikend.
- Konec vypoctu program sam neohlasi, ukaze ho stav (5).
- Uklada se prvnich 100 rozpisu, ostatni se jen pocitaji.
- `nemoc` pracuje s rozpisem 1 a sama ho nemeni.
- Cas u `timeout` bezi i behem pauzy.
- Kdyz nekdo ukonci hlavni proces nasilim (treba ve Spravci uloh), workery mohou chvili bezet dal,
  pri pauze zustanou cekat. Je potreba ukoncit i je.
