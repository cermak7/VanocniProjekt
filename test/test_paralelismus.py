# Projekt: Plánovač služeb lékařů
# Autor:   Filip Čermák
# Soubor:  test_paralelismus.py - procesy, pauza, timeout, limit a dvě instance najednou

import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))
from konfigurace import nacti_konfiguraci
from paralelismus import LOGY, spust, ukonci


class TestParalelismus(unittest.TestCase):
    def test_1_a_4_procesy_stejna_reseni_bez_duplicit(self):
        cfg = nacti_konfiguraci("VT2")
        cfg["dny"] = 2  # tak málo řešení, že se do paměti vejdou všechna
        vysledky = []
        for procesu in (1, 4):
            beh = spust(cfg, "bez", procesu)
            beh["sberac"].join()
            rozpisy = [tuple(rozpis) for _, rozpis in beh["rozpisy"]]
            self.assertEqual(len(rozpisy), beh["sdilene"]["pocet"].value)
            self.assertEqual(len(rozpisy), len(set(rozpisy)))
            vysledky.append(rozpisy)
        self.assertGreater(len(vysledky[0]), 10)
        self.assertEqual(vysledky[0], vysledky[1])

    def test_limit_se_neprekroci(self):
        beh = spust(nacti_konfiguraci("O4V"), "limit 2500", 4)
        beh["sberac"].join()
        self.assertEqual(beh["sdilene"]["pocet"].value, 2500)
        self.assertEqual(len(beh["rozpisy"]), 100)  # v paměti zůstává jen vzorek

    def test_pauza_a_resume(self):
        beh = spust(nacti_konfiguraci("O4V"), "bez", 2)
        sdilene = beh["sdilene"]
        while sdilene["pocet"].value == 0:
            time.sleep(0.05)
        sdilene["bezi"].clear()
        time.sleep(0.5)
        pri_pauze = sdilene["pocet"].value
        time.sleep(0.5)
        self.assertEqual(sdilene["pocet"].value, pri_pauze)
        sdilene["bezi"].set()
        time.sleep(0.5)
        self.assertGreater(sdilene["pocet"].value, pri_pauze)
        ukonci(beh)
        self.assertFalse(any(p.is_alive() for p in beh["procesy"]))
        zaznam = Path(sdilene["log"]).read_text(encoding="utf-8")
        for udalost in ("start", "větev", "pauza", "resume", "nalezeno", "konec"):
            self.assertIn(udalost, zaznam)

    def test_timeout_ukonci_i_pozastaveny_vypocet(self):
        beh = spust(nacti_konfiguraci("O4V"), "timeout 1", 2)
        beh["sdilene"]["bezi"].clear()
        beh["sberac"].join(10)
        self.assertIn("zastaveno předčasně", beh["zprava"])

    def test_dve_instance_najednou(self):
        prostredi = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        instance = [subprocess.Popen([sys.executable, str(SRC / "main.py")], env=prostredi,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     encoding="utf-8", cwd=Path.home()) for _ in range(2)]
        # jedna se ovládá příkazy, druhá čísly z menu
        for aplikace, vstup in zip(instance, ("nacti VT2\nprocesy 2\nstart\n", "1\nVT2\n10\n2\n2\n")):
            aplikace.stdin.write(vstup)
            aplikace.stdin.flush()
        logy = set()
        for aplikace in instance:
            vystup = ""
            while "Výpočet skončil" not in vystup:
                radek = aplikace.stdout.readline()
                self.assertTrue(radek, "aplikace skončila předčasně")
                vystup += radek
            aplikace.communicate("konec\n", timeout=20)
            self.assertIn("Nalezeno rozpisů: 4066278", vystup)
            self.assertEqual(aplikace.returncode, 0)
            logy.add(re.search(r"beh_\w+\.log", vystup).group())
        self.assertEqual(len(logy), 2)
        self.assertTrue(all((LOGY / log).is_file() for log in logy))


if __name__ == "__main__":
    unittest.main()
