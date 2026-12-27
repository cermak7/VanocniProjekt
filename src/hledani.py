# Projekt: Plánovač služeb lékařů
# Autor:   Filip Čermák
# Soubor:  hledani.py - prohledávání do hloubky, vysvětlení neúspěchu a záskok za nemocného

import copy
import time

from konfigurace import PRAVIDLA, TYPY, nazev_dne, potreba, prekazka, priprav, proti_preferenci


def moznosti(plan, rozpis):
    """Vrátí skupiny lékařů, které smějí na další směnu."""
    smena = len(rozpis)
    den = smena // 2
    nocni = smena % 2 == 1
    nesmi, musi = set(), set()
    if smena > 0:
        hlidani = plan["jedna_denne"] if nocni else plan["po_nocni_volno"]
        nesmi |= hlidani.intersection(rozpis[-1])
    if nocni and den > 0:
        nesmi |= plan["ne_dve_nocni"].intersection(rozpis[-2])  # minulá noční
    for jmeno, limit in plan["max_v_rade"].items():
        if den >= limit and all(jmeno in rozpis[2 * d] or jmeno in rozpis[2 * d + 1]
                                for d in range(den - limit, den)):
            nesmi.add(jmeno)
    for jmeno, usek, minimum, maximum in plan["pocty"]:
        if smena in usek:
            slouzil = sum(jmeno in skupina for skupina in rozpis[usek.start::usek.step])
            zbyva = len(range(smena, usek.stop, usek.step))
            if slouzil + zbyva < minimum:
                return []  # minimum nejde splnit
            if slouzil + zbyva == minimum:
                musi.add(jmeno)
            if slouzil >= maximum:
                nesmi.add(jmeno)
    return [s for s in plan["skupiny"][smena] if nesmi.isdisjoint(s) and musi.issubset(s)]


def hledej(plan, rozpis):
    """Skládá rozpis směnu po směně a vrací hotové rozpisy."""
    if len(rozpis) == len(plan["skupiny"]):
        yield rozpis
        return
    yield None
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
        vetve = [vetev + [skupina] for vetev in vetve for skupina in moznosti(plan, vetev)]
    return vetve


def trestne_body(plan, rozpis):
    """Kolik směn je proti preferencím, 0 = nejlepší."""
    return sum(proti_preferenci(plan["preference"], skupina, TYPY[smena % 2])
               for smena, skupina in enumerate(rozpis))


def nedostatky(cfg, plan):
    """Najde dny, na které není dost lidí."""
    zpravy = []
    for den in range(1, cfg["dny"] + 1):
        denni, nocni = plan["skupiny"][2 * den - 2], plan["skupiny"][2 * den - 1]
        if any(plan["jedna_denne"].isdisjoint(set(d) & set(n)) for d in denni for n in nocni):
            continue  # den jde obsadit
        duvody = {j: [prekazka(cfg, j, den, typ) for typ in TYPY] for j in cfg["lekari"]}
        volni = [j for j in duvody if not all(duvody[j])]
        omezeni = [f"{j} ({d or n})" for j, (d, n) in duvody.items() if d or n]
        zpravy.append(f"Den {den} ({nazev_dne(cfg, den)}) nejde obsadit: potřeba "
                      f"{potreba(cfg, den, 'denni')} denní + {potreba(cfg, den, 'nocni')} noční, "
                      f"k dispozici {len(volni)} ({', '.join(volni) or 'nikdo'}). Omezení: "
                      f"{', '.join(omezeni) or 'žádné, vadí kvalifikace nebo vztahy'}.")
    return zpravy


def existuje_rozpis(cfg, sekund=1):
    """True = ano, False = ne, None = nestihlo se zjistit."""
    plan = priprav(cfg)
    if nedostatky(cfg, plan):
        return False
    konec = time.time() + sekund
    for rozpis in hledej(plan, []):
        if rozpis is not None:
            return True
        if time.time() > konec:
            return None
    return False


def proc_to_nejde(cfg):
    """Zjistí, jestli chybí lidi, nebo vadí některé pravidlo."""
    vysledek = existuje_rozpis(cfg)
    if vysledek:
        return ["Rozpis existuje, žádné pravidlo ho neblokuje."]
    zpravy = ["Rozpis neexistuje." if vysledek is False else "Rozpis se za 1 s nenašel."]
    zpravy += nedostatky(cfg, priprav(cfg))
    pravidla = [(None, klic) for klic in PRAVIDLA if klic in cfg]
    pravidla += [(j, klic) for j in cfg["lekari"] for klic in PRAVIDLA if klic in cfg["lekari"][j]]
    pomohlo = []
    for jmeno, klic in pravidla:
        zkusebni = copy.deepcopy(cfg)
        del (zkusebni["lekari"][jmeno] if jmeno else zkusebni)[klic]
        if existuje_rozpis(zkusebni):
            pomohlo.append(f"Pomůže vypnout pravidlo {klic} ({jmeno or 'všichni'}).")
    return zpravy + (pomohlo or ["Vypnout jediné pravidlo nestačí, je potřeba víc lidí."])


def kdo_zaskoci(plan, rozpis, nemocny, smena):
    """Najde, kdo může zaskočit, nejodpočatější první."""
    # nemocnému se nehlídá minimum směn
    plan = {**plan, "pocty": [p for p in plan["pocty"] if p[0] != nemocny]}
    zbytek = set(rozpis[smena]) - {nemocny}
    nahradnici = []
    for skupina in plan["skupiny"][smena]:
        novy = rozpis[:smena] + [skupina] + rozpis[smena + 1:]
        if nemocny not in skupina and zbytek.issubset(skupina) and all(
                novy[i] in moznosti(plan, novy[:i]) for i in range(len(novy))):
            jmeno = (set(skupina) - zbytek).pop()
            # kolik směn volna má kolem záskoku, jedna směna = 12 hodin
            mezery = [abs(i - smena) - 1 for i, s in enumerate(rozpis) if jmeno in s]
            nahradnici.append((12 * min(mezery, default=len(rozpis)), jmeno))
    return sorted(nahradnici, reverse=True)
