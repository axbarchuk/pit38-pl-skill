# pit38-pl — PIT-38 z Interactive Brokers dla polskiego rezydenta podatkowego

[🇺🇦 Українська](README.md) · 🇵🇱 Polski

Skill w formacie [Agent Skills](https://agentskills.io) (`SKILL.md`): działa w Claude Code i w innych agentach, które czytają `SKILL.md`, uruchamiają polecenia i mają dostęp do internetu. Oblicza roczny podatek od inwestycji w Interactive Brokers (IBKR) i pomaga złożyć **PIT-38 + PIT/ZG**.

## Co robi

- Liczy dochód ze sprzedaży akcji i ETF metodą FIFO, po kursie NBP z dnia roboczego poprzedzającego **dzień rozliczenia** transakcji.
- Liczy dywidendy i odsetki (część G) z odliczeniem podatku zapłaconego za granicą w granicach stawki z umowy o unikaniu podwójnego opodatkowania.
- Porównuje wynik z zyskiem wyliczonym przez IBKR i zatrzymuje się, jeśli się nie zgadza.
- Przygotowuje raport z wartościami do pól zeznania, a potem krok po kroku prowadzi przez zapłatę i złożenie PIT-38 + PIT/ZG. Przy przekroczonym terminie — przez wyliczenie odsetek za zwłokę, zapłatę i czynny żal.

**Czego nie robi:** nie składa zeznania ani nie płaci za użytkownika. Nie obejmuje wynagrodzeń ani JDG (PIT-36/36L/37/28). Nie jest doradztwem podatkowym.

**Ograniczenia:** jedno konto IBKR na jeden folder danych; dywidendy z odliczeniem podatku — na razie tylko z USA (dla innych krajów skrypt zatrzyma się i poprosi o dodanie stawki z umowy); sprzedaży i dywidend sprzed daty rezydencji skrypt nie odcina — skill o to zapyta.

## Instalacja

```bash
git clone https://github.com/axbarchuk/pit38-pl-skill.git ~/.claude/skills/pit38-pl
```

To ścieżka dla Claude Code. W innym agencie sklonuj do jego folderu skilli. Skrypt `pit38.py` działa też bez agenta (niżej).

Wymagania: Python 3.9+ (tylko biblioteka standardowa) oraz dostęp do internetu, bo kursy są pobierane z api.nbp.pl.

## Jak używać

1. Przy pierwszym uruchomieniu skill zapyta, w jakim folderze trzymać Twoje dane (dowolny, poza folderem skilla), i zapamięta go w `~/.config/pit38-pl/data-root`. Nie trzeba go wypełniać ręcznie — skill sam rozłoży pliki:
   ```
   profile.md                          profil: NIP/PESEL, data rezydencji, podmiot IBKR, urząd skarbowy
   data/flex-trades-<rok>.csv          transakcje z Flex Query za wszystkie lata od pierwszego zakupu
   data/activity-<rok>.csv             Activity Statement CSV za rok podatkowy
   output/<rok>/                       wynik
   ```
2. W agencie wpisz `/pit38-pl` (w Claude Code) albo napisz na przykład „policz PIT-38 za 2025”.
3. **Przy pierwszym uruchomieniu** skill sprawdza, czego brakuje, i krok po kroku wyjaśnia, co dostarczyć i skąd to wziąć: konfigurację Flex Query w IBKR, pobranie Activity Statement oraz dane do profilu.
4. Skill sprawdza na podatki.gov.pl aktualny formularz, numery pól i terminy, uruchamia obliczenia i objaśnia wynik.
5. Wynik trafia do `output/<rok>/`:
   - `report.md`: kwoty do części C/D i G PIT-38 oraz PIT/ZG, kwota do zapłaty, wynik porównania z IBKR;
   - `sales_fifo.csv`: sprzedaże i dopasowane zakupy według FIFO;
   - `dividends_interest.csv`: dywidendy, odsetki i podatek zapłacony za granicą;
   - `nbp_rates.csv`: użyte kursy NBP z numerem tabeli;
   - `podannya.md`: lista kroków zapłaty i złożenia z numerami pól (poz.), mikrorachunkiem, datami i numerami UPO; prowadzi ją skill.
6. Zeznanie składasz w e-Urzędzie Skarbowym i płacisz podatek samodzielnie — skill podpowiada każdy krok.

Dane osobowe (wyciągi, profil, raporty) są przechowywane wyłącznie w folderze danych i nigdy nie trafiają do tego repozytorium.

## Ręczne uruchomienie

```bash
DATA="$(cat ~/.config/pit38-pl/data-root)"   # albo ścieżka do Twojego folderu z danymi
python3 ~/.claude/skills/pit38-pl/pit38.py --data "$DATA/data" --year 2025 --out "$DATA/output/2025"
```

Opcja `--date-basis trade` liczy według daty zawarcia transakcji zamiast daty rozliczenia. Opcja `--skip-reconcile` pomija porównanie z IBKR. Używaj jej tylko świadomie: raport odnotuje, że porównanie zostało pominięte.

## Testy

```bash
cd ~/.claude/skills/pit38-pl && python3 -m unittest -v test_pit38
```

Test działa na danych syntetycznych, a oczekiwany wynik został policzony ręcznie po rzeczywistych kursach NBP.

## Zastrzeżenie

Część kwestii jest interpretowana niejednolicie: data rozliczenia czy data transakcji, kraj w PIT/ZG, pierwszy rok rezydencji. Skill oznacza je w raporcie. To narzędzie do obliczeń, a nie porada podatkowa.

## Licencja

[MIT](LICENSE).
