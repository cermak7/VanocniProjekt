# Planovac sluzeb lekaru

| |                        |
|---|------------------------|
| **Nazev** | Planovac sluzeb lekaru |
| **Autor** | Filip Cermak           |
| **Kontakt** | cermak7@spsejecna.cz   |
| **Datum** | 27. 12. 2026           |
| **Skola** | **SPSE Jecna**         |
| **Druh prace** | skolni projekt         |

## 1. Pozadavky

Specifikace vychazi ze zadani predmetu PV "Planovani smen v male nemocnici" (2026/2027).

Aplikace hleda rozpisy 12hodinovych dennich a nocnich sluzeb, ktere splni vsechna pravidla z JSON
konfigurace. Uzivatelem je lekar nebo vedouci oddeleni, ktery sluzby planuje.

**Funkcni pozadavky**

- nacist konfiguraci a po uprave souboru ji nacist znovu
- najit vsechna reseni, nejvys N reseni, nebo hledat nejvys X sekund
- vypocet spustit, pozastavit, obnovit, restartovat a okamzite ukoncit
- za behu zobrazit stav workeru, nalezene rozpisy a zaznam cinnosti
- najit zaskok za nemocneho lekare (prikaz `nemoc`, unikatni funkce)

**Ostatni pozadavky:** skutecny paralelismus v nekolika procesech, zadna duplicitni prace, stala
spotreba pameti, log odolny proti padu systemu, vice instanci najednou, Windows i Linux.

```mermaid
flowchart LR
    U((Lekar))
    U --> A[Nacist konfiguraci]
    U --> B[Nastavit rezim a pocet procesu]
    U --> C[Spustit nebo restartovat vypocet]
    U --> D[Pozastavit a obnovit vypocet]
    U --> E[Sledovat stav a zaznam]
    U --> F[Zobrazit rozpisy]
    U --> I[Najit zaskok za nemocneho]
    U --> H[Ukoncit aplikaci]
```

## 2. Architektura

| Soubor | Uloha |
|---|---|
| `src/main.py` | cislovane menu, pta se na udaje a vypisuje vysledky |
| `src/konfigurace.py` | nacte a zkontroluje JSON, predpocita mozne skupiny lekaru pro kazdou smenu |
| `src/hledani.py` | prohledava rozpisy do hloubky, hleda zaskok za nemocneho |
| `src/paralelismus.py` | worker procesy, fronty, zamek, pauza, stop a log |
| `zadani/*.json` | zadani: ukazky VO1 az R5X a `vzor.json` na vlastni zadani |

```mermaid
flowchart TB
    JSON[(JSON konfigurace)] --> K[konfigurace.py]
    H[main.py] --> K
    H --> P[paralelismus.py]
    H --> S[hledani.py]
    P --> S
    P --> K
    P -->|spousti| W1[worker 1]
    P -->|spousti| W2[worker N]
    P -->|fronta vetvi| W1
    P -->|fronta vetvi| W2
    W1 -->|fronta vzorku, pocitadlo| P
    W2 -->|fronta vzorku, pocitadlo| P
    W1 --> L[(logs/beh_cas_PID.log)]
    W2 --> L
```

**Navrhove vzory**

| Vzor | Kde je |
|---|---|
| Producent-konzument | main vklada vetve do fronty, workery si je z ni berou |
| Worker pool | pevny pocet procesu zpracuje libovolny pocet vetvi |
| Poison pill | `None` ve fronte rekne workerovi, ze prace uz neni |
| Iterator (generator) | `hledej` vydava rozpisy po jednom, takze se neukladaji vsechny |

Vlastni tridy krome vyjimky `ChybaPlanovani` aplikace nema. Data jsou slovniky a seznamy, protoze
odpovidaji formatu JSON a snadno se posilaji mezi procesy.

**Hledani.** Rozpis je seznam skupin lekaru v poradi smen: den 1 denni, den 1 nocni, den 2 denni atd.
Funkce `priprav` predem vybere pro kazdou smenu skupiny, ktere na ni samy o sobe smeji (dostupnost,
kvalifikace, vztahy). Funkce `hledej` pak pridava smenu po smene. Funkce `moznosti` pritom vyradi
skupiny s lekarem, ktery kvuli predchozim smenam nesmi, a vyzaduje lekare, ktery uz musi, aby
splnil sve minimum. Kdyz neni co pridat, hledani se vrati o krok zpet.

**Unikatni funkce `nemoc`.** Kdyz lekar onemocni, vedouci potrebuje hned vedet, komu zavolat. Funkce
`kdo_zaskoci` zkusi na jeho misto dosadit kazdeho kolegu a novym rozpisem projde vsechna pravidla
znovu od prvniho dne. Kdo nektere porusi, vypadne. Ostatni seradi podle toho, jak daleko maji
nejblizsi jinou sluzbu: smena trva 12 hodin, takze odstup je 12 x pocet smen mezi nimi. Nejodpocatejsi
lekar je prvni, zaskok bez odpocinku je oznaceny slovem POZOR.

**Rozdeleni prace.** Proces main vytvori zacatky rozpisu (vetve), pokud mozno aspon 8 na jeden
proces, a vlozi je do fronty. Kazdy worker si vezme dalsi vetev, az kdyz dokonci predchozi. Dve vetve
se lisi uz v zacatku, proto dva workery nikdy nenajdou stejny rozpis.

**Synchronizace**

| Prostredek | K cemu slouzi |
|---|---|
| `Queue vetve` | rozdeleni prace, `None` na konci znamena, ze uz zadna neni |
| `Queue vzorky` | predani nejvys 100 rozpisu procesu main |
| `Event bezi` | `clear()` = pauza, `set()` = bezi |
| `Event stop` | ukonceni po dosazeni limitu, vyprseni casu nebo prikazu |
| `Value pocet` + `Lock zamek` | spolecne pocitadlo; limit se diky zamku nikdy neprekroci |
| `threading.Timer` | po X sekundach zavola `zastav` |

Worker odevzdava nalezene rozpisy po 1000 krocich hledani. Zamykat pocitadlo pro kazdy rozpis zvlast
by bylo mnohem pomalejsi: 4 miliony zamceni ve 4 procesech trvaly 14,6 s, po tisicich 0,05 s.

**Log.** `flush()` preda radek operacnimu systemu, `os.fsync()` ho zapise na disk. Teprve diky
druhemu kroku zaznam prezije i pad systemu.

## 3. Beh aplikace

```mermaid
sequenceDiagram
    actor U as Uzivatel
    participant H as Proces main
    participant F as Fronta vetvi
    participant W as Workery
    U->>H: 1 (nacti), VT2
    U->>H: 2 (start)
    H->>F: vetve a None pro kazdeho workera
    H->>W: spusteni procesu
    loop dokud neprijde None nebo stop
        W->>F: dalsi vetev
        W->>W: hledani do hloubky
        W->>H: pocitadlo a vzorky rozpisu
    end
    W-->>H: konec procesu
    H-->>U: Vypocet skoncil, pocet rozpisu
    U->>H: 3 (vysledky)
    H-->>U: rozpisy den po dni
```

```mermaid
stateDiagram-v2
    [*] --> Ceka
    Ceka --> Bezi: start
    Bezi --> Pozastaveno: pauza
    Pozastaveno --> Bezi: resume
    Bezi --> Bezi: restart
    Bezi --> Hotovo: vse prohledano, limit nebo cas
    Pozastaveno --> Hotovo: vyprsel cas
    Hotovo --> Bezi: start nebo restart
    Ceka --> [*]: konec
    Bezi --> [*]: konec
    Pozastaveno --> [*]: konec
    Hotovo --> [*]: konec
```

## 4. Zavislosti a licence

- Python 3.9 nebo novejsi, pouze standardni knihovna (licence PSF), zadne externi balicky
- vlastni kod: skolni projekt pod licenci MIT

## 5. Konfigurace

Zadani je soubor JSON v kodovani UTF-8 ve slozce `zadani`.
Nove zadani je nejrychlejsi udelat z kopie `vzor.json`. Dny se cisluji od 1. Seznam dnu muze obsahovat cisla i rozsahy, napriklad
`[3, "8-14"]`. Dny v tydnu se pisi `Po Ut St Ct Pa So Ne`, vzdy bez diakritiky. Neznamy klic, den nebo jmeno program ohlasi.

**Zadani**

| Klic | Vyznam |
|---|---|
| `dny`, `denni`, `nocni`, `lekari` | povinne: pocet dni, lekaru na denni a na nocni smene, seznam lekaru |
| `denni_vikend`, `nocni_vikend` | jiny pocet lekaru o vikendu |
| `denni_dny`, `nocni_dny` | jiny pocet v konkretni dny, napr. `{"24": 1, "26-28": 3}` |
| `prvni_den` | den v tydnu, kterym obdobi zacina (vychozi `Po`) |
| `nazev`, `rezim` | popis a rezim, napr. `"limit 10"` |
| `min_kvalifikace` | nejmensi pocet lekaru s kvalifikaci na kazde smene, napr. `{"chirurgie": 1}` |
| `min_kvalifikace_denni`, `min_kvalifikace_nocni` | totez jen pro denni nebo nocni; ma prednost pred `min_kvalifikace` |

**Pravidla, ktera jdou zapsat spolecne pro vsechny i u jednoho lekare (to ma prednost)**

| Klic | Vyznam |
|---|---|
| `max_smen_za_den` | `1` = nejvys jedna smena za den |
| `po_nocni_ne_denni` | `true` = po nocni nesmi nasledovat denni |
| `zakaz_dvou_nocnich` | `true` = zakaz dvou nocnich po sobe |
| `max_dni_v_rade` | nejvyssi pocet pracovnich dnu v rade |
| `min_smen`, `max_smen` | pocet smen za cele obdobi |
| `min_dennich`, `max_dennich`, `min_nocnich`, `max_nocnich` | pocet dennich nebo nocnich za cele obdobi |
| `min_vikendovych`, `max_vikendovych` | pocet smen v sobotu a v nedeli za cele obdobi |
| `min_tyden`, `max_tyden` | pocet smen za kazdy tyden (dny 1-7, 8-14 atd.) |
| `min_dennich_tyden`, `max_dennich_tyden` | pocet dennich smen za kazdy tyden |
| `min_nocnich_tyden`, `max_nocnich_tyden` | pocet nocnich smen za kazdy tyden |
| `dovolena`, `konference` | seznam dnu, kdy lekar chybi |
| `nemuze` | zakazane dny v tydnu |
| `jen_denni`, `jen_nocni` | `true` pro cele obdobi, nebo seznam dnu |

**Pouze u lekare**

| Klic | Vyznam |
|---|---|
| `kvalifikace` | seznam kvalifikaci |
| `vyjimky` | dny, na ktere se `nemuze` nevztahuje |
| `musi_denni`, `musi_nocni` | dny, kdy denni nebo nocni smenu mit musi, napr. `[5]` |
| `nikdy_s` | s kym nesmi byt na stejne smene |
| `jen_s` | slouzi jen s nekym z uvedenych |
| `jen_vikend_s` | s kym smi byt na stejne smene jen o vikendu |
| `preferuje` | `denni` nebo `nocni`; nic nezakazuje, jen se takove smeny zkousi prednostne |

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

**Etika pravidel.** Aplikace spocita i zadani, ktere by bylo v praxi nebezpecne. Bez `max_smen_za_den` muze lekar
slouzit denni i nocni a bez `po_nocni_ne_denni` jit po nocni hned na denni, v obou pripadech 24 hodin v kuse.
Na chybejici `po_nocni_ne_denni` proto po nacteni upozorni, rozhodnuti ale nechava na uzivateli.

**Format logu:** `datum a cas | PID | kdo | udalost`, jeden soubor `logs/beh_<cas>_<PID>.log` na vypocet.

## 6. Instalace a spusteni

1. Nainstalovat Python 3.9 nebo novejsi (na Windows zaskrtnout *Add Python to PATH*).
2. Zkopirovat slozku projektu. Nic dalsiho se neinstaluje.
3. Windows: `bin\spustit.bat`. Linux: `sh bin/spustit.sh`. Menu a prikazy popisuje `README.md`.

## 7. Chybove stavy a reseni

| Hlaseni nebo stav | Reseni |
|---|---|
| `Soubor ... neexistuje` | zkontrolovat nazev a jestli je soubor ve slozce `zadani` |
| `Preklep v JSON na radku ...` | chybi carka, uvozovka nebo zavorka na tom radku nebo tesne nad nim |
| `Nezname hodnoty v zadani` | preklep v nazvu pravidla, dne nebo ve jmenu lekare |
| `V zadani chybi` | doplnit povinny klic |
| `... musi byt cele cislo bez uvozovek` | napsat `3`, ne `"3"` |
| `... je vic, nez kolik je takovych smen` | minimum nejde splnit, snizit ho |
| `Zadani ... nejde pouzit` | hodnota ma spatny typ, treba cislo misto seznamu v `[ ]` |
| `Rezim zadej jako` | napsat `bez`, `limit N` nebo `timeout X` |
| `Vypocet uz bezi` | pouzit `restart` (cislo 8) |
| `POZOR, worker byl nasilne ukoncen` | pocet neni uplny, spustit `restart` |
| `Zadny rozpis neni nalezeny` | pockat na prvni nalezeny rozpis, nebo zadani nema reseni |
| `Lekar ... v zadani neni` | zkontrolovat jmeno, hlaska vypise vsechny lekare |
| `Tady musi byt cislo` | napsat cislo v uvedenem rozsahu |
| Nalezeno 0 rozpisu | pravidla nejde splnit nebo chybi lide: upravit JSON a nacist ho znovu |
| Vypocet trva prilis dlouho | pouzit `limit` nebo `timeout`, pripadne zprisnit pravidla |

## 8. Vysledky testu

Spusteni: `python -m unittest discover -s test -b`. Vsech 14 testu proslo na Pythonu 3.9.6 a 3.12 (macOS,
procesy v rezimu `spawn` stejne jako na Windows).

| Scenar | Rezim | Vysledek |
|---|---|---|
| VO1 | bez omezeni | 4 rozpisy, porovnano s rucnim vyctem |
| VT2 | bez omezeni | 4 066 278 rozpisu, stejne vysel druhy nezavisly vypocet v testu |
| VU3 | limit 10 | 10 ruznych rozpisu, v kazdem overena vsechna pravidla |
| O4V | limit 1 | 1 rozpis na 28 dni, overena vsechna pravidla |
| R5X | bez omezeni | 0 rozpisu, test overi, ze chybi lide jen v patek |

Dalsi testy: 1 a 4 procesy daji stejna reseni bez duplicit, limit se neprekroci, pauza zastavi
pocitadlo, timeout ukonci i pozastaveny vypocet, dve instance bezi najednou s vlastnimi logy,
`nemoc` vrati spravne nahradniky ve spravnem poradi, spatne zadani skonci srozumitelnou chybou.
Test `test_pravidla_proti_hrube_sile` vyzkousi vsech 729 kombinaci a overi, ze program nasel presne ty spravne.

| Procesu (VT2, 10 jader) | 1 | 2 | 4 | 8 |
|---|---|---|---|---|
| Cas | 4,8 s | 2,5 s | 1,3 s | 1,0 s |

**Zhodnoceni splneni pozadavku**

| Pozadavek | Splneno | Jak |
|---|---|---|
| skutecny paralelismus | ano | samostatne procesy, zrychleni viz tabulka vyse |
| rezimy bez omezeni, limit N, timeout X | ano | prikaz `rezim` nebo klic `rezim` v zadani |
| nic se nespusti samo, ovladani i behem vypoctu | ano | pocitaji workery, main jen cte prikazy |
| start, stav, pauza, resume, restart, konec | ano | cisla 2, 5, 6, 7, 8 a 0 v menu |
| neco navic | ano | `nemoc` najde nahradnika za nemocneho lekare |
| zaznam cinnosti i po padu systemu | ano | log zapsany hned na disk, `zaznam` ukaze i log z minuleho spusteni |
| zadna prace dvakrat | ano | kazdou vetev dostane jen jeden worker, test hlida duplicity |
| dva programy najednou | ano | vlastni procesy i log, overeno testem |
| pouziti pro ruzne nemocnice | ano | vsechna pravidla jsou v JSON, kod se nemeni |

**Problemy pri navrhu a jejich reseni**

| Problem | Reseni |
|---|---|
| Pocitadlo zamykane pro kazdy rozpis bylo pomalejsi nez samotne hledani. | Worker odevzdava nalezy po 1000 krocich. |
| Miliony rozpisu by se nevesly do pameti. | Uklada se nejvys 100, ostatni se jen pocitaji. |
| Pozastavene workery by se o konci nedozvedely. | `zastav` zaroven zrusi pauzu. |
| Po nasilnem ukonceni programu zustavaly workery bezet. | Worker pravidelne kontroluje, jestli main jeste zije. |
| Program se pri ukonceni zasekl na nevyzvednute praci ve fronte. | `cancel_join_thread` |

## 9. Verze a znama omezeni

| Verze | Datum | Zmeny |
|---|---|---|
| 1.0 | 27. 12. 2026 | prvni verze |
| 1.1 | 27. 12. 2026 | cislovane menu, jednodussi kod |
| 1.2 | 27. 12. 2026 | povinne smeny, pocty nocnich a vikendovych, kvalifikace zvlast pro denni a nocni, slozka `zadani`, srozumitelnejsi chyby |
| 1.3 | 29. 12. 2026 | menu se ovlada jen cisly a na udaje se pta zvlast, texty bez diakritiky |
| 1.4 | 29. 12. 2026 | jednodussi ukladani nalezenych rozpisu |

Zname chyby: zadne. Omezeni:

- Smena ma vzdy 12 hodin a den ma prave dve.
- Program nepozna predem kazdou neresitelnou konfiguraci, vypocet pak muze trvat velmi dlouho.
  Pomuze `timeout`.
- `nemoc` hleda zaskok na jeden den a vzdy v rozpisu 1, rozpis sam nemeni.
- Cas `timeout` bezi i behem pauzy.
- V pameti zustava prvnich 100 nalezenych rozpisu, ostatni se jen pocitaji.
- Preference neovlivnuji pocet reseni, jen poradi hledani.
- Tyden se pocita po sedmi dnech od zacatku obdobi; minimum plati i pro neuplny posledni tyden.
- Kdyz se worker nasilim ukonci presne ve chvili, kdy drzi zamek, ostatni se zastavi. Pomuze `restart`.
