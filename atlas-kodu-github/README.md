# Atlas kodu

Deterministyczny generator map 3D repozytoriów. Atlas tworzy migawkę źródeł, wyznacza odwołania statyczne, łączy je z opisem projektu zgodnym z jednym schematem JSON i zapisuje jeden samodzielny HTML. Gotowe mapy działają offline w przeglądarce.

Atlas jest przeznaczony do pracy z dowolnym agentem kodującym opartym na LLM (GPT/Codex, Claude, Gemini, Copilot, Cursor i inne). Model językowy pisze wyłącznie opis projektu (`analysis.json`). Migawkę, relacje, walidację i HTML wyznacza deterministyczny pipeline: `prepare` → `inspect` → `render`. Atlas nie łączy się z żadnym API modelu.

## Użycie z agentem

Otwórz ten katalog w agencie kodowym i wpisz na przykład:

> Przygotuj mapę dla https://github.com/FractalBoy9X/StepAgent i zapisz jako wynik/stepagent.html.

W miejsce URL możesz podać ścieżkę do katalogu. Każdy agent postępuje według jednej instrukcji, [AGENTS.md](AGENTS.md). Agenci, którzy szukają własnego pliku, dostają tylko wskaźnik na nią:

| Agent | Plik |
|---|---|
| OpenAI Codex / GPT, Cursor, Windsurf, Copilot coding agent, Jules, Zed, Amp i inne zgodne ze standardem AGENTS.md | `AGENTS.md` |
| Claude Code | `CLAUDE.md` → `@AGENTS.md` |
| Gemini CLI | `GEMINI.md` → `@./AGENTS.md` |
| GitHub Copilot (VS Code, czat) | `.github/copilot-instructions.md` |
| Cursor (reguły projektu) | `.cursor/rules/atlas.mdc` |
| Aider | `.aider.conf.yml` (`read: AGENTS.md`) |

Agent spoza listy wystarczy poprosić: „Przeczytaj AGENTS.md i postępuj według niego”. Instrukcja określa kontrolę środowiska, kolejne polecenia, zasady pisania opisu ([analyst.md](atlas/contracts/analyst.md)), [schemat JSON](atlas/contracts/analysis-v1.json), kontrolę powtarzalności i raport końcowy.

## Determinizm

Ten sam `snapshot.json`, ten sam `analysis.json` i to samo środowisko dają bajtowo identyczny HTML. Dlatego:

- repozytorium z GitHuba jest pobierane z `--ref` równym pełnemu SHA commita,
- migawka zawiera pełny tekst źródeł i ich hash, a opis musi wskazywać ten hash,
- wersje Jedi, Pygments, TypeScript i parse5 są przypięte (`requirements.txt`, `package-lock.json`),
- agent odtwarza mapę ponownym `render` na zapisanych plikach, bez ponownej analizy, i porównuje wynik przez `cmp`.

## Instalacja

Generator używa Pythona 3.10+ i Node.js 20+. Z katalogu Atlasu zainstaluj przypięte zależności analizatora.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --ignore-scripts
.venv/bin/python -m unittest discover -s tests -v   # pełne środowisko: OK bez „skipped”
```

Pygments dobiera kolorowanie do języka pliku. Jedi rozwiązuje symbole Pythona, TypeScript Compiler API analizuje projekty JS/TS, a parse5 czyta HTML. Bez nich mapa nadal powstaje w trybie podstawowym, ale z uboższymi relacjami, a legenda opisuje dostępny zakres. Taki wynik różni się od mapy z pełnego środowiska. Gotowe przykłady zawierają wyniki pełnej analizy.

## Ręcznie, bez agenta

```sh
python -m atlas prepare https://github.com/FractalBoy9X/StepAgent --ref SHA_COMMITA -o praca/stepagent/snapshot.json
python -m atlas inspect praca/stepagent/snapshot.json                         # indeks plików i hash migawki
python -m atlas inspect praca/stepagent/snapshot.json ŚCIEŻKA --start 1 --count 60
# zapisz opis w praca/stepagent/analysis.json według atlas/contracts/analysis-v1.json
python -m atlas render praca/stepagent/snapshot.json praca/stepagent/analysis.json -o wynik/stepagent.html
```

## Źródła i zakres

- Lokalny katalog, publiczne repozytorium GitHub lub pobrane z GitHuba archiwum ZIP z jednym katalogiem głównym. Dla prywatnego repozytorium podaj ścieżkę do swojej lokalnej kopii.
- `--ref SHA` wybiera wersję repozytorium pobieranego przez URL. Bez niego pobierana jest bieżąca, ruchoma wersja domyślnej gałęzi, więc dla powtarzalności podawaj pełny SHA. Skrót zawartości wiąże analizę z dokładną migawką.
- Powtarzalna opcja `--exclude 'wzorzec/*'` zawęża zakres. Wzorce odnoszą się do ścieżek względem katalogu projektu. Przykład: `--exclude 'visualization/data/*' --exclude 'locale/*'`.
- Czytane są pliki tekstowe, w tym pliki z nieznanym rozszerzeniem. Filtr pomija m.in. ukryte katalogi (z wyjątkiem .github), środowiska zależności, popularne binaria, dowiązania symboliczne i typowe pliki kluczy. Zakres lokalny jest oparty na plikach na dysku, również nieśledzonych przez Git. Filtry nie interpretują .gitignore. Wyklucz własne dane, których odbiorca HTML-a nie powinien otrzymać.
- Limity v1: 768 KiB na plik, 16 MiB zakwalifikowanych źródeł, 1200 plików, 64 MiB pobieranego ZIP-a. Legenda pokazuje liczbę pominięć przy przetwarzaniu wpisów. Katalogi odcięte w całości przy odczycie lokalnym nie są zliczane plik po pliku.
- Tekst i odsyłacze są osadzone w HTML-u. Otwieranie mapy działa offline. Atlas nie uruchamia skryptów, instalatorów ani testów badanego projektu. Przechowuj wyniki i migawki poza katalogiem badanego projektu, jeśli planujesz go analizować ponownie.

## Jak czytać mapę

Domyślny widok „Mapa 3D” pokazuje wspólną scenę projektu. Platforma oznacza katalog, a bryła plik. Wysokość bryły rośnie logarytmicznie z liczbą linii, a kolor wskazuje rodzinę pliku. Etykieta platformy pokazuje pełną ścieżkę i otwiera szczegóły katalogu. „Izoluj katalog” pokazuje jego platformę i pliki, a „Pokaż całość” przywraca widok projektu. Przeciąganie przesuwa scenę, a przyciski zmieniają skalę.

Przełącznik „Katalogi” otwiera podglądy folderów z liczbą plików i linii. „Cały ekran” powiększa scenę i ukrywa panele. „Z interfejsem” przywraca panele wraz z otwartym kodem.

Po wyborze katalogu łuki pokazują odwołania między platformami. Liczba na łuku podaje liczbę odwołań. Kliknięcie łuku otwiera ich listę. Po wyborze pliku inspektor pozwala przejść do dowodów relacji. Przycisk „Połączenia” steruje łukami, a „Wywołania” dodaje wywołania funkcji do sceny.

- **Python.** Lokalne importy i wywołania z konkretną definicją znalezioną przez Jedi. Prosty `importlib.import_module` z dosłowną nazwą modułu.
- **JS i TS.** Importy i reeksporty rozwiązywane w kontekście `tsconfig.json` lub `jsconfig.json`. Import dynamiczny z literałem i wywołania z definicją w migawce.
- **HTML.** Skrypty, arkusze CSS, względna baza `<base>` oraz importy w osadzonych modułach JavaScript.
- **Django.** Dosłowne trasy `path()` i `include("moduł")` od wskazanego `ROOT_URLCONF`. Lokalne żądania `fetch()` i formularze można powiązać z handlerem oraz wskazać deklarację trasy. Adapter rozpoznaje także `render()`, tagi `extends`, `include`, `static`, `url` i pokazuje warunki otaczające odwołania do zasobów.

Analiza działa na plikach migawki i deklaratywnej konfiguracji. Obliczane ścieżki, własne loadery, niestandardowe konwertery tras i konfiguracje bundlera wymagają dodatkowych reguł. Wieloznaczne odwołanie widać w sekcji „Nierozstrzygnięte” przy odpowiedniej linii.

Rzetelność objaśnień wymaga oceny treści cytowanych linii. Walidator weryfikuje istnienie odsyłaczy. Karty i hipotezy noszą etykietę interpretacji LLM. Układ przestrzenny oblicza renderer i można go odtworzyć bez kolejnej analizy.

## Gotowe mapy

Otwórz pliki bezpośrednio w Safari lub innej przeglądarce.

- [StepAgent](examples/StepAgent.html) pokazuje drogę od dziennika do widoku tur oraz od wyboru interakcji do jej źródeł. Zakres przykładu pomija dane sesji z visualization/data.
- [Cantor dust variations](examples/Cantor.html) pokazuje, jak poruszać się wewnątrz dwóch dużych stron HTML.
- [SMILES Conformer Viewer](examples/SMILES.html) prowadzi od indeksu atomu do wspólnego zaznaczenia w dwóch widokach.

Źródła przykładów pochodzą z publicznych repozytoriów FractalBoy9X. Ich tekst i pliki LICENSE są danymi mapy. Identyfikator wersji archiwum znajdziesz w legendzie. Renderer i generator są wspólne dla wszystkich przykładów, napisane od podstaw.

## Pliki projektu

- `atlas/sources.py` — pozyskanie, filtracja i bazowa analiza źródeł.
- `atlas/relations.py` i `atlas/analyzers/web.mjs` — adaptery języków i Django, dowody i graf relacji.
- `atlas/highlight.py` — przygotowanie kolorowania składni z zachowaniem pozycji w źródle.
- `atlas/contract.py` oraz `atlas/contracts/` — schemat opisu, instrukcja dla analityka i walidacja migawki oraz odsyłaczy.
- `atlas/viewer/` — wspólna izometryczna scena na Canvas 2D, podglądy katalogów i czytnik źródeł.
- `atlas/__main__.py` — polecenia prepare, inspect i render oraz eksport samodzielnego HTML-a.
- `AGENTS.md` — procedura dla modelu językowego. `CLAUDE.md`, `GEMINI.md`, `.github/copilot-instructions.md`, `.cursor/rules/atlas.mdc` i `.aider.conf.yml` tylko na nią wskazują.

`python3 -m unittest discover -s tests` uruchamia testy generatora na syntetycznych danych.
