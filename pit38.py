#!/usr/bin/env python3
"""PIT-38 (+ PIT/ZG) calculator for an IBKR account of a Polish tax resident.

Usage: pit38.py --data DIR --year YYYY --out DIR [--date-basis settle|trade] [--skip-reconcile]

DIR holds flex-trades*.csv (Flex Query, all years since the first buy) and activity-YYYY.csv
(Activity Statement CSV for the tax year). Stdlib only. Stops (exit != 0) instead of guessing.
"""
import argparse, csv, glob, json, os, re, sys, urllib.request
from collections import defaultdict, deque
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_UP

TAX = D("0.19")
# Dividend withholding creditable under the tax treaty with Poland, by ISIN country.
# ponytail: only countries seen so far; an unknown country stops the run, add it after checking the treaty.
TREATY_DIV = {"US": D("0.15")}
TRADE_COLS = ["ISIN", "CurrencyPrimary", "TradeDate", "SettleDateTarget", "Quantity",
              "Proceeds", "IBCommission", "IBCommissionCurrency", "FifoPnlRealized"]
ISIN_RE = re.compile(r"\(([A-Z]{2}[A-Z0-9]{9}[0-9])\)")


class Stop(Exception):
    pass


def r2(x): return x.quantize(D("0.01"), ROUND_HALF_UP)
def r0(x): return x.quantize(D(1), ROUND_HALF_UP)


def pdate(s):
    s = s.strip().split(",")[0].split(";")[0].replace("-", "")
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


RATES = {}  # (currency, date) -> (mid, table no, effective date)


def nbp(cur, d):
    """NBP table A mid rate from the last working day before d."""
    if cur == "PLN":
        return D(1)
    if (cur, d) not in RATES:
        url = "https://api.nbp.pl/api/exchangerates/rates/a/%s/%s/%s/?format=json" % (
            cur.lower(), d - timedelta(days=14), d - timedelta(days=1))
        try:
            with urllib.request.urlopen(url, timeout=30) as f:
                last = json.load(f)["rates"][-1]
        except Exception as e:
            raise Stop("NBP API недоступне або немає курсу (%s): %s" % (url, e))
        RATES[(cur, d)] = (D(str(last["mid"])), last["no"], last["effectiveDate"])
    return RATES[(cur, d)][0]


def read_trades(data):
    files = sorted(glob.glob(os.path.join(data, "flex-trades*.csv")))
    if not files:
        raise Stop("немає flex-trades*.csv у %s" % data)
    rows, seen = [], set()
    for fn in files:
        with open(fn, newline="", encoding="utf-8-sig") as f:
            hdr = None
            for row in csv.reader(f):
                if "TradeDate" in row and "SettleDateTarget" in row:
                    hdr = row
                    missing = [c for c in TRADE_COLS if c not in hdr]
                    if missing:
                        raise Stop("%s: у Flex Query бракує колонок %s" % (fn, missing))
                    continue
                if not hdr or len(row) != len(hdr):
                    continue
                r = dict(zip(hdr, row))
                if r.get("LevelOfDetail", "EXECUTION") != "EXECUTION" or r.get("AssetClass", "STK") != "STK":
                    continue  # closed-lot rows, FX conversions etc.
                key = tuple(sorted(r.items()))  # the same trade in overlapping files counts once
                if key not in seen:
                    seen.add(key)
                    rows.append(r)
    rows.sort(key=lambda r: pdate(r["TradeDate"]))  # stable: same-day order from IBKR kept
    return rows


def read_activity(data, year):
    fn = os.path.join(data, "activity-%d.csv" % year)
    if not os.path.exists(fn):
        raise Stop("немає %s" % fn)
    sec, hdrs = defaultdict(list), {}
    with open(fn, newline="", encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if len(row) < 3:
                continue
            if row[1] == "Header":
                hdrs[row[0]] = row[2:]
            elif row[1] == "Data" and row[0] in hdrs:
                r = dict(zip(hdrs[row[0]], row[2:]))
                if r.get("Date") and not r.get("Currency", "").startswith("Total") and pdate(r["Date"]).year == year:
                    sec[row[0]].append(r)
    return sec


def compute(data, year, basis="settle", skip_reconcile=False):
    lots = defaultdict(deque)  # isin -> [qty, cost/share PLN, cost/share in trade ccy, date]
    sales, realized = [], defaultdict(lambda: [D(0), D(0)])  # ccy -> [ours, IBKR]
    for t in read_trades(data):
        isin, cur, q = t["ISIN"], t["CurrencyPrimary"], D(t["Quantity"])
        d = pdate(t["SettleDateTarget"] if basis == "settle" else t["TradeDate"])
        gross, comm = abs(D(t["Proceeds"])), abs(D(t["IBCommission"] or 0))
        ccur = t["IBCommissionCurrency"] or cur
        rate = nbp(cur, d)
        comm_pln = comm * nbp(ccur, d)
        comm_cur = comm if ccur == cur else comm_pln / rate
        if q > 0:
            lots[isin].append([q, (gross * rate + comm_pln) / q, (gross + comm_cur) / q, d])
            continue
        need, cost_pln, cost_cur, used = -q, D(0), D(0), []
        while need > 0:
            if not lots[isin]:
                raise Stop("продаж %s %s без покупки: бракує Flex Query за ранні роки?" % (isin, d))
            lot = lots[isin][0]
            take = min(need, lot[0])
            cost_pln += take * lot[1]
            cost_cur += take * lot[2]
            used.append("%s×%s" % (lot[3], take))
            lot[0] -= take
            need -= take
            if lot[0] == 0:
                lots[isin].popleft()
        if d.year != year:
            continue
        sales.append({"date": d, "trade_date": t["TradeDate"], "isin": isin, "symbol": t.get("Symbol", ""),
                      "qty": -q, "currency": cur, "rate": rate, "proceeds_pln": gross * rate,
                      "cost_pln": cost_pln + comm_pln, "lots": " ".join(used)})
        realized[cur][0] += gross - comm_cur - cost_cur
        realized[cur][1] += D(t["FifoPnlRealized"] or 0)

    bad = {c: v for c, v in realized.items() if abs(v[0] - v[1]) > 1}
    if bad and not skip_reconcile:
        raise Stop("результат у валюті не збігається з FifoPnlRealized IBKR: %s. "
                   "Перевірте повноту Flex Query і метод lot matching в IBKR (має бути FIFO)."
                   % {c: ("наш %s" % r2(v[0]), "IBKR %s" % r2(v[1])) for c, v in bad.items()})

    sec, g, warnings = read_activity(data, year), [], []
    wh = defaultdict(D)
    for r in sec["Withholding Tax"]:
        m = ISIN_RE.search(r["Description"])
        if not m:
            raise Stop("утримання без ISIN (%s %s) — розібрати вручну" % (r["Date"], r["Description"]))
        wh[(pdate(r["Date"]), m.group(1), r["Currency"])] += D(r["Amount"])
    divs = defaultdict(D)
    for r in sec["Dividends"] + sec["Payment In Lieu Of Dividends"]:
        m = ISIN_RE.search(r["Description"])
        if not m:
            raise Stop("дивіденд без ISIN (%s %s)" % (r["Date"], r["Description"]))
        divs[(pdate(r["Date"]), m.group(1), r["Currency"])] += D(r["Amount"])
    for k in [k for k in wh if k not in divs]:
        warnings.append("утримання %s без дивіденду в цьому році: %s %s — до зарахування НЕ взято, перевірити вручну"
                        % (k[1], k[0], wh.pop(k)))
    for (d, isin, cur), amt in sorted(divs.items()):
        if isin[:2] not in TREATY_DIV:
            raise Stop("немає ставки угоди для країни %s (%s): додати в TREATY_DIV після перевірки" % (isin[:2], isin))
        rate = nbp(cur, d)
        pln = r2(amt * rate)
        tax = r2(pln * TAX)
        paid = r2(-wh.get((d, isin, cur), D(0)) * rate)
        g.append({"type": "dywidenda", "date": d, "what": isin, "currency": cur, "amount": amt, "rate": rate,
                  "pln": pln, "tax_19": tax, "foreign_paid": paid, "credit": min(paid, r2(pln * TREATY_DIV[isin[:2]]), tax)})
    for r in sec["Interest"]:
        if "Credit Interest" not in r["Description"]:
            continue  # debit interest is not a cost
        d, amt = pdate(r["Date"]), D(r["Amount"])
        rate = nbp(r["Currency"], d)
        pln = r2(amt * rate)
        g.append({"type": "odsetki", "date": d, "what": r["Description"], "currency": r["Currency"], "amount": amt,
                  "rate": rate, "pln": pln, "tax_19": r2(pln * TAX), "foreign_paid": D(0), "credit": D(0)})
    for name in sec:
        if name not in ("Dividends", "Payment In Lieu Of Dividends", "Withholding Tax", "Interest") and \
                re.search(r"Yield Enhancement|Bond|Option|Futures|Fund Distributions", name):
            warnings.append("у виписці є розділ «%s» — скрипт його не рахує, перевірити вручну" % name)

    przychod = r2(sum((s["proceeds_pln"] for s in sales), D(0)))
    koszty = r2(sum((s["cost_pln"] for s in sales), D(0)))
    dochod = max(przychod - koszty, D(0))
    strata = max(koszty - przychod, D(0))
    podstawa = r0(dochod)
    podatek = r0(podstawa * TAX)
    g_tax = sum((x["tax_19"] for x in g), D(0))
    g_credit = sum((x["credit"] for x in g), D(0))
    # ponytail: poz. 49 kept in grosze, matching how the official PIT-38(18) / Twój e-PIT computes it
    g_due = r2(max(g_tax - g_credit, D(0)))
    return {"year": year, "basis": basis, "sales": sales, "g": g, "warnings": warnings, "realized": dict(realized),
            "reconciled": not bad, "przychod": przychod, "koszty": koszty, "dochod": dochod, "strata": strata,
            "podstawa": podstawa, "podatek": podatek, "g_tax": g_tax, "g_credit": g_credit, "g_due": g_due,
            "total": podatek + g_due}


def write(res, out):
    os.makedirs(out, exist_ok=True)

    def dump(name, rows, cols):
        with open(os.path.join(out, name), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for r in rows:
                w.writerow([r[c] if not isinstance(r[c], D) else (r2(r[c]) if c.endswith("pln") else r[c]) for c in cols])

    dump("sales_fifo.csv", res["sales"], ["date", "trade_date", "isin", "symbol", "qty", "currency", "rate",
                                          "proceeds_pln", "cost_pln", "lots"])
    dump("dividends_interest.csv", res["g"], ["type", "date", "what", "currency", "amount", "rate", "pln", "tax_19",
                                              "foreign_paid", "credit"])
    with open(os.path.join(out, "nbp_rates.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["currency", "for_date", "rate_date", "table", "mid", "source"])
        for (cur, d), (mid, no, eff) in sorted(RATES.items()):
            w.writerow([cur, d, eff, no, mid, "https://api.nbp.pl/api/exchangerates/rates/a/%s/%s/" % (cur.lower(), eff)])

    basis = "дата розрахунку (SettleDateTarget)" if res["basis"] == "settle" else "дата угоди (TradeDate)"
    rec = "так" if res["reconciled"] else "НІ — запущено з --skip-reconcile"
    lines = [
        "# PIT-38 за %d рік — розрахунок" % res["year"], "",
        "Курс НБП: таблиця A, останній робочий день перед датою; база дати: %s. FIFO за ISIN у межах рахунку." % basis, "",
        "## Частина C/D — продаж цінних паперів (art. 30b)", "",
        "| Що | PLN |", "|---|---:|",
        "| Przychód | %s |" % res["przychod"], "| Koszty uzyskania przychodu | %s |" % res["koszty"],
        "| Dochód | %s |" % res["dochod"], "| Strata | %s |" % res["strata"],
        "| Podstawa opodatkowania (округлено) | %s |" % res["podstawa"], "| Podatek 19%% | %s |" % res["podatek"], "",
        "Збиток цього року: %s; використано збитків минулих років: 0 (перенесення ще не реалізовано); залишок до перенесення: %s."
        % (res["strata"], res["strata"]), "",
        "## Частина G — дивіденди та відсотки з-за кордону", "",
        "| Що | PLN |", "|---|---:|",
        "| Zryczałtowany podatek 19%% | %s |" % r2(res["g_tax"]), "| Podatek zapłacony za granicą (до зарахування) | %s |" % r2(res["g_credit"]),
        "| Різниця (poz. 49) | %s |" % res["g_due"], "",
        "## PIT/ZG", "",
        "Dochód з-за кордону (C.3): %s PLN; podatek zapłacony za granicą: 0,00. Країна — з профілю (юр. особа брокера)." % res["dochod"], "",
        "## Разом до сплати", "", "**%s PLN** (poz. 51; без відсотків за прострочення)." % res["total"], "",
        "## Контроль", "",
        "- Звірка з FifoPnlRealized IBKR: %s; %s" % (rec, {c: "наш %s / IBKR %s" % (r2(v[0]), r2(v[1])) for c, v in res["realized"].items()}),
        "- Продажів у році: %d; позицій у частині G: %d." % (len(res["sales"]), len(res["g"])),
    ] + ["- УВАГА: " + w for w in res["warnings"]] + [
        "", "Деталі: sales_fifo.csv, dividends_interest.csv, nbp_rates.csv.", ""]
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True)
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--date-basis", choices=["settle", "trade"], default="settle")
    p.add_argument("--skip-reconcile", action="store_true")
    a = p.parse_args()
    try:
        print(write(compute(a.data, a.year, a.date_basis, a.skip_reconcile), a.out))
    except Stop as e:
        sys.exit("STOP: %s" % e)


if __name__ == "__main__":
    main()
