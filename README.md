# Opłaty Vulcan dla Home Assistant

Niestandartowa integracja Home Assistant pobierająca raz dziennie kwotę do zapłaty,
numer rachunku i datę synchronizacji z dziennika Vulcan.

## Instalacja przez HACS

1. Otwórz HACS.
2. Wejdź w **Integracje**.
3. W menu otwórz **Niestandardowe repozytoria**.
4. Wpisz adres repozytorium GitHub i jako typ wybierz **Integration**.
5. Znajdź `Opłaty Vulcan` na liście integracji i wybierz **Pobierz**.
6. Uruchom ponownie Home Assistant.
7. Otwórz **Ustawienia > Urządzenia i usługi > Dodaj integrację**.
8. Wybierz **Opłaty Vulcan** i wpisz login, hasło oraz jednostkę, np. `gliwice`.

## Aktualizowanie

Po opublikowaniu nowego wydania na GitHub HACS pokaże dostępność aktualizacji.
Możesz też pobrać najnowszą zmianę z zakładki integracji w HACS.

## Sensor

Integracja tworzy czujnik `Kwota do zapłaty`. Jego atrybuty to:

- `rachunek`
- `tytul`
- `operacja`
- `data_synchronizacji`
- `uczen`

## Wymagania

- Home Assistant 2024.1 lub nowszy.
- Konto dostępu do strony ucznia Vulcan.
- Dostęp aplikacji do Internetu.

## Bezpieczeństwo

Nie commituj loginów, haseł, cookies ani plików sesji. Poświadczenia wpisuje się
wyłącznie przez konfigurację integracji w interfejsie Home Assistant.
