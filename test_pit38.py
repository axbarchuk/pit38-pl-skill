"""Synthetic IBKR data, answer computed by hand with real NBP rates. Run: python3 -m unittest -v test_pit38
Covers: FIFO across years with an earlier partial sale, buy commissions spread per share, settle date
after a weekend (2024-06-03 -> 2024-05-31) and after a PL holiday (2025-01-07 -> 2025-01-03, 6 Jan is
Epiphany), FX and CLOSED_LOT rows ignored, US dividend with 15% credit, debit interest ignored."""
import os, unittest
from decimal import Decimal as D
import pit38

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "testdata")


class T(unittest.TestCase):
    def test_2025(self):
        r = pit38.compute(DATA, 2025)
        # proceeds 2250 * 4.1512 (002/A/NBP/2025, 2025-01-03)
        self.assertEqual(r["przychod"], D("9340.20"))
        # 7 * 100.1 * 4.4002 (2023-03-02) + 8 * 120.1 * 3.9389 (2024-05-31) + 1 * 4.1512
        self.assertEqual(r["koszty"], D("6871.87"))
        self.assertEqual(r["dochod"], D("2468.33"))
        self.assertEqual(r["podstawa"], D("2468"))
        self.assertEqual(r["podatek"], D("469"))
        # dividend 10 * 3.8568 = 38.57 -> 7.33, credit 1.5 * 3.8568 = 5.79; interest 5 * 4.1352 = 20.68 -> 3.93
        self.assertEqual(r["g_tax"], D("11.26"))
        self.assertEqual(r["g_credit"], D("5.79"))
        # poz. 49 stays in grosze, as the official PIT-38(18) / Twój e-PIT computes it (footnote 8, art. 63 § 1a OP)
        self.assertEqual(r["g_due"], D("5.47"))
        self.assertEqual(r["total"], D("474.47"))
        self.assertTrue(r["reconciled"])
        self.assertEqual(len(r["sales"]), 1)


if __name__ == "__main__":
    unittest.main()
