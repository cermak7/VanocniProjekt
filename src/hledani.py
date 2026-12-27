# Projekt: Plánovač služeb lékařů
# Autor:   Filip Čermák
# Soubor:  hledani.py - prohledávání do hloubky a záskok za nemocného

from konfigurace import TYPY, proti_preferenci


def dni_v_rade(rozpis, jmeno, den):
    """Kolik dní těsně před tímhle dnem lékař sloužil bez přestávky."""
    pocet = 0
    while den > 0 and (jmeno in rozpis[2 * den - 2] or jmeno in rozpis[2 * den - 1]):
        pocet += 1
        den -= 1
    return pocet


def moznosti(plan, rozpis):
    """Vrátí skupiny lékařů, které smějí na další směnu."""
    smena = len(rozpis)  # číslo směny, kterou obsazuji (od nuly)
    den = smena // 2
    je_nocni = smena % 2 == 1
    nesmi = set()
    musi = set()

    # Kdo potřebuje volno po předchozí směně
    if smena > 0:
        slouzili = set(rozpis[-1])
        if je_nocni:
            nesmi.update(slouzili & plan["jedna_denne"])
        else:
            nesmi.update(slouzili & plan["po_nocni_volno"])
    if je_nocni and den > 0:
        slouzili = set(rozpis[-2])  # minulá noční
        nesmi.update(slouzili & plan["ne_dve_nocni"])

    # Kdo už slouží moc dní v řadě
    for jmeno, limit in plan["max_v_rade"].items():
        if dni_v_rade(rozpis, jmeno, den) >= limit:
            nesmi.add(jmeno)

    # Kdo má splněné maximum, nebo naopak musí dohnat minimum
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
            musi.add(jmeno)  # musí vzít všechno, co zbývá
        if slouzil >= maximum:
            nesmi.add(jmeno)

    vysledek = []
    for skupina in plan["skupiny"][smena]:
        if nesmi.isdisjoint(skupina) and musi.issubset(skupina):
            vysledek.append(skupina)
    return vysledek


def hledej(plan, rozpis):
    """Skládá rozpis směnu po směně a vrací hotové rozpisy."""
    if len(rozpis) == len(plan["skupiny"]):
        yield rozpis
        return
    yield None  # zatím nic, ale worker může zkontrolovat pauzu
    for skupina in moznosti(plan, rozpis):
        rozpis.append(skupina)
        yield from hledej(plan, rozpis)
        rozpis.pop()


def vytvor_vetve(plan, kolik):
    """Vytvoří začátky rozpisů, které si rozdělí workery."""
    vetve = [[]]
    for _ in plan["skupiny"]:
        if len(vetve) >= kolik:
            break
        delsi = []  # každý začátek prodlouží o jednu směnu
        for vetev in vetve:
            for skupina in moznosti(plan, vetev):
                delsi.append(vetev + [skupina])
        vetve = delsi
    return vetve


def trestne_body(plan, rozpis):
    """Kolik směn je proti preferencím, 0 = nejlepší."""
    body = 0
    for smena, skupina in enumerate(rozpis):
        body += proti_preferenci(plan["preference"], skupina, TYPY[smena % 2])
    return body


def den_jde_obsadit(plan, den):
    """Zjistí, jestli jde na den vybrat denní i noční skupinu."""
    for denni in plan["skupiny"][2 * den - 2]:
        for nocni in plan["skupiny"][2 * den - 1]:
            na_obou = set(denni) & set(nocni)
            if not na_obou & plan["jedna_denne"]:
                return True
    return False


def dodrzuje_pravidla(plan, rozpis):
    """Projde hotový rozpis od začátku a zkontroluje každou směnu."""
    for smena in range(len(rozpis)):
        if rozpis[smena] not in moznosti(plan, rozpis[:smena]):
            return False
    return True


def hodin_volna(rozpis, jmeno, smena):
    """Kolik hodin je mezi směnou a nejbližší jinou službou lékaře."""
    nejmene = len(rozpis)
    for cislo, skupina in enumerate(rozpis):
        if jmeno in skupina:
            mezera = abs(cislo - smena) - 1  # kolik směn je mezi nimi
            nejmene = min(nejmene, mezera)
    return 12 * nejmene


def kdo_zaskoci(plan, rozpis, nemocny, smena):
    """Najde, kdo může zaskočit, nejodpočatější první."""
    plan = dict(plan)  # kopie, ve které se nemocnému nehlídá počet směn
    plan["pocty"] = [p for p in plan["pocty"] if p[0] != nemocny]
    ostatni = set(rozpis[smena]) - {nemocny}
    nahradnici = []
    for skupina in plan["skupiny"][smena]:
        if nemocny in skupina or not ostatni.issubset(skupina):
            continue
        novy = list(rozpis)
        novy[smena] = skupina
        if dodrzuje_pravidla(plan, novy):
            jmeno = (set(skupina) - ostatni).pop()  # kdo ve skupině přibyl
            nahradnici.append((hodin_volna(rozpis, jmeno, smena), jmeno))
    return sorted(nahradnici, reverse=True)
