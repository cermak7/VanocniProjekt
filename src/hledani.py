# Projekt: Planovac sluzeb lekaru
# Autor:   Filip Cermak
# Soubor:  hledani.py - prohledavani do hloubky a zaskok za nemocneho

from konfigurace import TYPY, proti_preferenci


def dni_v_rade(rozpis, jmeno, den):
    """Kolik dni tesne pred timhle dnem lekar slouzil bez prestavky."""
    pocet = 0
    while den > 0 and (jmeno in rozpis[2 * den - 2] or jmeno in rozpis[2 * den - 1]):
        pocet += 1
        den -= 1
    return pocet


def moznosti(plan, rozpis):
    """Vrati skupiny lekaru, ktere smeji na dalsi smenu."""
    smena = len(rozpis)  # cislo smeny, kterou obsazuji (od nuly)
    den = smena // 2
    je_nocni = smena % 2 == 1
    nesmi = set()
    musi = set()

    # Kdo potrebuje volno po predchozi smene
    if smena > 0:
        slouzili = set(rozpis[-1])
        if je_nocni:
            nesmi.update(slouzili & plan["jedna_denne"])
        else:
            nesmi.update(slouzili & plan["po_nocni_volno"])
    if je_nocni and den > 0:
        slouzili = set(rozpis[-2])  # minula nocni
        nesmi.update(slouzili & plan["ne_dve_nocni"])

    # Kdo uz slouzi moc dni v rade
    for jmeno, limit in plan["max_v_rade"].items():
        if dni_v_rade(rozpis, jmeno, den) >= limit:
            nesmi.add(jmeno)

    # Kdo ma splnene maximum, nebo naopak musi dohnat minimum
    for jmeno, usek, minimum, maximum in plan["pocty"]:
        if smena not in usek:
            continue
        slouzil = 0
        zbyva = 0
        for cislo in usek:
            if cislo >= smena:
                zbyva += 1
            elif jmeno in rozpis[cislo]:
                slouzil += 1
        if slouzil + zbyva == minimum:
            musi.add(jmeno)  # musi vzit vsechno, co zbyva
        if slouzil >= maximum:
            nesmi.add(jmeno)

    vysledek = []
    for skupina in plan["skupiny"][smena]:
        if nesmi.isdisjoint(skupina) and musi.issubset(skupina):
            vysledek.append(skupina)
    return vysledek


def hledej(plan, rozpis):
    """Sklada rozpis smenu po smene a vraci hotove rozpisy."""
    if len(rozpis) == len(plan["skupiny"]):
        yield rozpis
        return
    yield None  # zatim nic, ale worker muze zkontrolovat pauzu
    for skupina in moznosti(plan, rozpis):
        rozpis.append(skupina)
        yield from hledej(plan, rozpis)
        rozpis.pop()


def vytvor_vetve(plan, kolik):
    """Vytvori zacatky rozpisu, ktere si rozdeli workery."""
    vetve = [[]]
    for _ in plan["skupiny"]:
        if len(vetve) >= kolik:
            break
        delsi = []  # kazdy zacatek prodlouzi o jednu smenu
        for vetev in vetve:
            for skupina in moznosti(plan, vetev):
                delsi.append(vetev + [skupina])
        vetve = delsi
    return vetve


def trestne_body(plan, rozpis):
    """Kolik smen je proti preferencim, 0 = nejlepsi."""
    body = 0
    for smena, skupina in enumerate(rozpis):
        body += proti_preferenci(plan["preference"], skupina, TYPY[smena % 2])
    return body


def den_jde_obsadit(plan, den):
    """Zjisti, jestli jde na den vybrat denni i nocni skupinu."""
    for denni in plan["skupiny"][2 * den - 2]:
        for nocni in plan["skupiny"][2 * den - 1]:
            na_obou = set(denni) & set(nocni)
            if not na_obou & plan["jedna_denne"]:
                return True
    return False


def dodrzuje_pravidla(plan, rozpis):
    """Projde hotovy rozpis od zacatku a zkontroluje kazdou smenu."""
    for smena in range(len(rozpis)):
        if rozpis[smena] not in moznosti(plan, rozpis[:smena]):
            return False
    return True


def hodin_volna(rozpis, jmeno, smena):
    """Kolik hodin je mezi smenou a nejblizsi jinou sluzbou lekare."""
    nejmene = len(rozpis)
    for cislo, skupina in enumerate(rozpis):
        if jmeno in skupina:
            mezera = abs(cislo - smena) - 1  # kolik smen je mezi nimi
            nejmene = min(nejmene, mezera)
    return 12 * nejmene


def kdo_zaskoci(plan, rozpis, nemocny, smena):
    """Najde, kdo muze zaskocit, nejodpocatejsi prvni."""
    plan = dict(plan)  # kopie, ve ktere se nemocnemu nehlida pocet smen
    plan["pocty"] = [p for p in plan["pocty"] if p[0] != nemocny]
    ostatni = set(rozpis[smena]) - {nemocny}
    nahradnici = []
    for skupina in plan["skupiny"][smena]:
        if nemocny in skupina or not ostatni.issubset(skupina):
            continue
        novy = list(rozpis)
        novy[smena] = skupina
        if dodrzuje_pravidla(plan, novy):
            jmeno = (set(skupina) - ostatni).pop()  # kdo ve skupine pribyl
            nahradnici.append((hodin_volna(rozpis, jmeno, smena), jmeno))
    return sorted(nahradnici, reverse=True)
