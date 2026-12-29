# Projekt: Planovac sluzeb lekaru
# Autor:   Filip Cermak
# Soubor:  test_scenare.py - 5 povinnych scenaru; vysledky se overuji nezavisle na /src

import sys
import unittest
from collections import Counter
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hledani import den_jde_obsadit, hledej, kdo_zaskoci
from konfigurace import ChybaPlanovani, nacti_konfiguraci, priprav, zkontroluj
from paralelismus import spust


def spocitej(nazev, procesu=4):
    """Spusti scenar s rezimem z jeho JSON souboru a vrati (pocet reseni, ulozene rozpisy)."""
    cfg = nacti_konfiguraci(nazev)
    beh = spust(cfg, cfg["rezim"], procesu)
    beh["sberac"].join()
    return beh["sdilene"]["pocet"].value, [rozpis for _, rozpis in beh["rozpisy"]]


def pocet_vt2():
    """Druhy, nezavisly vypocet VT2: scitani po dnech misto prochazeni vsech rozpisu."""
    stavy = Counter({("", 0, 0): 1})  # (kdo slouzil vcera nocni, smen Davida, smen Evy): pocet
    for den in range(7):
        dalsi = Counter()
        for (vcera, david, eva), pocet in stavy.items():
            for denni in "ABDE":  # Cyril slouzi jen nocni
                for nocni in "ABCDE":
                    dvojice = denni + nocni
                    if (denni == nocni or denni == vcera or den in (0, 2) and "A" in dvojice
                            or den in (5, 6) and "B" in dvojice):
                        continue
                    klic = (nocni, david + dvojice.count("D"), eva + dvojice.count("E"))
                    dalsi[klic] += pocet
        stavy = dalsi
    return sum(pocet for (_, david, eva), pocet in stavy.items() if david >= 2 and eva <= 3)


class TestScenare(unittest.TestCase):
    def over_obsazeni(self, rozpis, denni, nocni):
        """Spravne pocty lekaru na smenach a nikdo nema vic nez jednu smenu za den."""
        for den in range(len(rozpis) // 2):
            d, n = rozpis[2 * den], rozpis[2 * den + 1]
            self.assertEqual((len(d), len(n)), (denni[den], nocni[den]))
            self.assertEqual(len(set(d + n)), len(d) + len(n))

    def test_1_vo1_presne_ctyri(self):
        pocet, rozpisy = spocitej("VO1")
        a, b = ("Adam",), ("Barbora",)
        self.assertEqual(pocet, 4)
        self.assertEqual(sorted(rozpisy), [[a, b, a, b], [a, b, b, a], [b, a, a, b], [b, a, b, a]])

    def test_2_vt2_presny_pocet(self):
        pocet, _ = spocitej("VT2")
        self.assertEqual(pocet, pocet_vt2())
        self.assertEqual(pocet, 4066278)

    def test_3_vu3_deset_ruznych(self):
        pocet, rozpisy = spocitej("VU3")
        self.assertEqual((pocet, len(set(map(tuple, rozpisy)))), (10, 10))
        for rozpis in rozpisy:
            self.over_obsazeni(rozpis, [2] * 7, [2] * 7)
            for smena, skupina in enumerate(rozpis):
                den, s = smena // 2, set(skupina)
                self.assertTrue(s & {"Adam", "Barbora", "Cyril", "Gabriela"})
                self.assertFalse({"Barbora", "Cyril"} <= s)
                self.assertTrue("David" not in s or s & {"Adam", "Gabriela"})
                self.assertFalse("Eva" in s and den in (1, 3))
                self.assertFalse("Filip" in s and den in (5, 6))
                self.assertFalse("Hana" in s and smena % 2 == 1)
                if smena % 2 == 1 and den > 0:
                    self.assertFalse("Gabriela" in s and "Gabriela" in rozpis[smena - 2])

    def test_4_o4v_jeden_rozpis(self):
        pocet, rozpisy = spocitej("O4V")
        self.assertEqual((pocet, len(rozpisy)), (1, 1))
        rozpis = rozpisy[0]
        self.over_obsazeni(rozpis, [3, 3, 3, 3, 3, 2, 2] * 4, [2] * 28)
        slouzi = [set(rozpis[2 * d] + rozpis[2 * d + 1]) for d in range(28)]  # den 1 = index 0
        self.assertFalse(any("Adam" in slouzi[d - 1] for d in range(8, 15)))
        self.assertFalse(any("Barbora" in slouzi[d - 1] for d in (1, 8, 15)))
        self.assertFalse(any("Cyril" in rozpis[2 * d + 1] for d in range(14)))
        self.assertLessEqual(sum("David" in s for s in slouzi), 8)
        for smena, skupina in enumerate(rozpis):
            self.assertFalse({"Eva", "Filip"} <= set(skupina) and smena // 2 % 7 < 5)
        for d in range(25):
            self.assertFalse(all("Gabriela" in s for s in slouzi[d:d + 4]))
        for tyden in range(4):
            self.assertTrue(any("Hana" in rozpis[2 * d] for d in range(7 * tyden, 7 * tyden + 7)))

    def test_5_r5x_nema_reseni(self):
        self.assertEqual(spocitej("R5X"), (0, []))
        plan = priprav(nacti_konfiguraci("R5X"))
        nejde = [den for den in range(1, 8) if not den_jde_obsadit(plan, den)]
        self.assertEqual(nejde, [5])  # chybi lide jen v patek


class TestKonfigurace(unittest.TestCase):
    def test_chybna_konfigurace(self):
        with self.assertRaises(ChybaPlanovani):
            nacti_konfiguraci("neexistuje")
        for zmena in ({"max_smeny": 1}, {"max_smen": "1"}, {"rezim": "limit"},
                      {"lekari": {"A": {"jen_s": ["X"]}}}, {"lekari": {"A": {"min_vikendovych": 1}}}):
            cfg = {"dny": 1, "denni": 1, "nocni": 1, "lekari": {}, **zmena}
            with self.assertRaises(ChybaPlanovani):
                zkontroluj(cfg)
                priprav(cfg)

    def test_pravidla_proti_hrube_sile(self):
        """Pa az Ne, 3 lekari: vyzkousi vsech 729 rozpisu a necha jen ty, ktere splnuji pravidla."""
        cfg = {"dny": 3, "prvni_den": "Pa", "denni": 1, "nocni": 1, "lekari": {
            "A": {"max_nocnich": 1}, "B": {"musi_denni": [2]}, "C": {"max_vikendovych": 2}}}
        spravne = set()
        for rozpis in product("ABC", repeat=6):
            nocni, vikend = rozpis[1::2], rozpis[2:]
            if nocni.count("A") <= 1 and rozpis[2] == "B" and vikend.count("C") <= 2:
                spravne.add(rozpis)
        nalezene = [tuple(s[0] for s in r) for r in hledej(priprav(cfg), []) if r is not None]
        self.assertEqual(len(nalezene), len(set(nalezene)))
        self.assertEqual(set(nalezene), spravne)

    def test_ruzne_pocty_a_kvalifikace(self):
        cfg = {"dny": 3, "denni": 1, "nocni": 1, "denni_dny": {"2-3": 2},
               "min_kvalifikace_denni": {"chirurg": 1},
               "lekari": {"A": {"kvalifikace": ["chirurg"]}, "B": {}, "C": {}}}
        skupiny = priprav(cfg)["skupiny"]
        self.assertEqual(skupiny[0], [("A",)])  # den 1 denni: jen chirurg
        self.assertEqual(sorted(skupiny[1]), [("A",), ("B",), ("C",)])  # v noci kdokoli
        self.assertEqual(sorted(skupiny[2]), [("A", "B"), ("A", "C")])  # den 2: uz dva lide

    def test_nemoc_seradi_nahradniky_podle_odpocinku(self):
        a, b, c, d = ("Adam",), ("Barbora",), ("Cyril",), ("David",)
        rozpis = [a, b, c, d, a, b]  # tri dny, vzdy denni a nocni
        cfg = {"dny": 3, "denni": 1, "nocni": 1, "max_smen_za_den": 1, "po_nocni_ne_denni": True,
               "lekari": {"Adam": {"min_smen": 2}, "Barbora": {}, "Cyril": {}, "David": {}}}
        # den 1: Barbora ma tentyz den nocni; David slouzi az za 24 h, Cyril uz za 12 h
        self.assertEqual(kdo_zaskoci(priprav(cfg), rozpis, "Adam", 0), [(24, "David"), (12, "Cyril")])
        # den 3: David mel predchozi noc sluzbu, smi jen Cyril
        self.assertEqual(kdo_zaskoci(priprav(cfg), rozpis, "Adam", 4), [(12, "Cyril")])
        cfg["lekari"]["Cyril"]["max_smen"] = 1  # a Cyril uz ma plno, nezbyde nikdo
        self.assertEqual(kdo_zaskoci(priprav(cfg), rozpis, "Adam", 4), [])


if __name__ == "__main__":
    unittest.main()
