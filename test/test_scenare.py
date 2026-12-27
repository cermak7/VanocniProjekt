# Projekt: Plánovač služeb lékařů
# Autor:   Filip Čermák
# Soubor:  test_scenare.py - 5 povinných scénářů; výsledky se ověřují nezávisle na /src

import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hledani import kdo_zaskoci, proc_to_nejde
from konfigurace import ChybaPlanovani, nacti_konfiguraci, priprav, zkontroluj
from paralelismus import spust


def spocitej(nazev, procesu=4):
    """Spustí scénář s režimem z jeho JSON souboru a vrátí (počet řešení, uložené rozpisy)."""
    cfg = nacti_konfiguraci(nazev)
    beh = spust(cfg, cfg["rezim"], procesu)
    beh["sberac"].join()
    return beh["sdilene"]["pocet"].value, [rozpis for _, rozpis in beh["rozpisy"]]


def pocet_vt2():
    """Druhý, nezávislý výpočet VT2: sčítání po dnech místo procházení všech rozpisů."""
    stavy = Counter({("", 0, 0): 1})  # (kdo sloužil včera noční, směn Davida, směn Evy): počet
    for den in range(7):
        dalsi = Counter()
        for (vcera, david, eva), pocet in stavy.items():
            for denni in "ABDE":  # Cyril slouží jen noční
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
        """Správné počty lékařů na směnách a nikdo nemá víc než jednu směnu za den."""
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
        vysvetleni = "\n".join(proc_to_nejde(nacti_konfiguraci("R5X")))
        self.assertIn("Den 5 (Pá) nejde obsadit", vysvetleni)
        self.assertIn("k dispozici 2 (Eva, Filip)", vysvetleni)
        self.assertIn("David (dovolena)", vysvetleni)


class TestKonfigurace(unittest.TestCase):
    def test_chybna_konfigurace(self):
        with self.assertRaises(ChybaPlanovani):
            nacti_konfiguraci("neexistuje")
        for zmena in ({"max_smeny": 1}, {"rezim": "limit"}, {"lekari": {"A": {"jen_s": ["X"]}}}):
            with self.assertRaises(ChybaPlanovani):
                zkontroluj({"dny": 1, "denni": 1, "nocni": 1, "lekari": {}, **zmena})

    def test_proc_najde_blokujici_pravidlo(self):
        cfg = nacti_konfiguraci("VO1")
        cfg["po_nocni_ne_denni"] = True  # dva lékaři se pak nemohou vystřídat
        cfg["lekari"]["Adam"]["max_smen"] = 1
        self.assertIn("Pomůže vypnout pravidlo max_smen (Adam).", proc_to_nejde(cfg))

    def test_nemoc_seradi_nahradniky_podle_odpocinku(self):
        a, b, c, d = ("Adam",), ("Barbora",), ("Cyril",), ("David",)
        rozpis = [a, b, c, d, a, b]  # tři dny, vždy denní a noční
        cfg = {"dny": 3, "denni": 1, "nocni": 1, "max_smen_za_den": 1, "po_nocni_ne_denni": True,
               "lekari": {"Adam": {"min_smen": 2}, "Barbora": {}, "Cyril": {}, "David": {}}}
        # den 1: Barbora má tentýž den noční; David slouží až za 24 h, Cyril už za 12 h
        self.assertEqual(kdo_zaskoci(priprav(cfg), rozpis, "Adam", 0), [(24, "David"), (12, "Cyril")])
        # den 3: David měl předchozí noc službu, smí jen Cyril
        self.assertEqual(kdo_zaskoci(priprav(cfg), rozpis, "Adam", 4), [(12, "Cyril")])
        cfg["lekari"]["Cyril"]["max_smen"] = 1  # a Cyril už má plno, nezbyde nikdo
        self.assertEqual(kdo_zaskoci(priprav(cfg), rozpis, "Adam", 4), [])


if __name__ == "__main__":
    unittest.main()
