# Słowniki

- `programy_lekowe.json` – lista programów lekowych (numer B.xx, nazwa, kod zakresu NFZ 03.0000.xxx.02, ICD-10) z przeglądarki programylekowe.info.pl. Odświeżany przy każdym przebiegu scrapera.
- `mapowanie_reczne.json` – ręczne przypisania: nazwa programu z postępowania NFZ → numer B.xx. Dopisz tu pozycję, gdy postępowanie trafi do `niedopasowane.json`.
- `niedopasowane.json` – postępowania, którym nie udało się przypisać numeru (do przejrzenia).

Kolejność dopasowania: kod zakresu w numerze postępowania → kod zakresu w dokumentach → mapowanie ręczne → nazwa (dokładna lub podobna).
