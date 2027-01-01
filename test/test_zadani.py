# Projekt: Planovac sluzeb lekaru, autor: Filip Cermak
# Soubor:  test_zadani.py - overi vysledky ukazkovych zadani

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from pravidla import kdo_zaskoci, nacti, priprav
from vypocet import spust


def spocitej(nazev):
    """Pocka na konec vypoctu a vrati, kolik rozpisu se naslo."""
    cfg = nacti(nazev)
    beh = spust(cfg, cfg["rezim"], 4)
    for proces in beh["procesy"]:
        proces.join()
    return beh["sdilene"]["pocet"].value


class TestZadani(unittest.TestCase):
    def test_pocty(self):
        for nazev, spravne in (("VO1", 4), ("VT2", 4066278), ("VU3", 10), ("O4V", 1)):
            self.assertEqual(spocitej(nazev), spravne)

    def test_r5x_nema_reseni(self):
        with self.assertRaises(ValueError):
            spocitej("R5X")

    def test_nemoc(self):
        rozpis = [("Adam",), ("Barbora",), ("Cyril",), ("David",)] + [("Adam",), ("Barbora",)] * 5
        self.assertEqual(kdo_zaskoci(priprav(nacti("vzor")), rozpis, "Adam", 0), [(24, "David"), (12, "Cyril")])


if __name__ == "__main__":
    unittest.main()
