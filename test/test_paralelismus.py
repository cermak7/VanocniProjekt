# Projekt: Planovac sluzeb lekaru
# Autor:   Filip Cermak
# Soubor:  test_paralelismus.py - procesy, pauza, timeout, limit a dve instance najednou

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
        cfg["dny"] = 2  # tak malo reseni, ze se do pameti vejdou vsechna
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
        self.assertEqual(len(beh["rozpisy"]), 100)  # v pameti zustava jen vzorek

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
        for udalost in ("start", "vetev", "pauza", "resume", "nalezeno", "konec"):
            self.assertIn(udalost, zaznam)

    def test_timeout_ukonci_i_pozastaveny_vypocet(self):
        beh = spust(nacti_konfiguraci("O4V"), "timeout 1", 2)
        beh["sdilene"]["bezi"].clear()
        beh["sberac"].join(10)
        self.assertIn("zastaveno predcasne", beh["zprava"])

    def test_dve_instance_najednou(self):
        instance = [subprocess.Popen([sys.executable, str(SRC / "main.py")], text=True,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     cwd=Path.home()) for _ in range(2)]
        for aplikace in instance:
            aplikace.stdin.write("1\nVT2\n10\n2\n2\n")  # zadani VT2, 2 procesy, start
            aplikace.stdin.flush()
        logy = set()
        for aplikace in instance:
            vystup = ""
            while "Vypocet skoncil" not in vystup:
                radek = aplikace.stdout.readline()
                self.assertTrue(radek, "aplikace skoncila predcasne")
                vystup += radek
            aplikace.communicate("0\n", timeout=20)
            self.assertIn("Nalezeno rozpisu: 4066278", vystup)
            self.assertEqual(aplikace.returncode, 0)
            logy.add(re.search(r"beh_\w+\.log", vystup).group())
        self.assertEqual(len(logy), 2)
        self.assertTrue(all((LOGY / log).is_file() for log in logy))


if __name__ == "__main__":
    unittest.main()
