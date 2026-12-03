# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | **Polski** | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP w działaniu](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP działa inaczej niż inne serwery MCP dla Home Assistant. Zamiast zaczynać z pełnym dostępem, zaczyna bez żadnego. Dla każdego zadania tworzysz klucz dostępu, a klucz może sięgać tylko po narzędzia i encje, które wybierzesz. Dla agenta encja, do której nie ma dostępu, wygląda tak samo jak encja, która nie istnieje.

Dodatkowa warstwa bezpieczeństwa, [MESA](https://github.com/leecaochang/mesa-core), może sprawić, że encja będzie wymagać potwierdzenia lub będzie całkowicie niedostępna, niezależnie od tego, na co pozwala klucz dostępu. Agenci nigdy nie potrzebują długoterminowego tokena dostępu (LLAT), który dałby im pełny dostęp do Twojego konta.

- Zmiany można najpierw obejrzeć w podglądzie i zatwierdzić, a większość z nich da się cofnąć.
- Zaprojektowany tak, by ograniczać liczbę wywołań narzędzi, dzięki czemu złożone zapytania kończą się szybciej.
- Zarządzaj urządzeniami ESPHome, Zigbee, Matter, Z-Wave i Music Assistant.
- Każda operacja jest domyślnie rejestrowana, a dzienniki są przedstawiane w łatwym do śledzenia formacie rozmowy.
- Dodaj klucz API swojego dostawcy i rozmawiaj ze swoim domem w Home Assistant. Nie potrzeba zewnętrznej aplikacji.
- Połącz swoje aplikacje przez logowanie OAuth lub klucz dostępu. Phoenix pokazuje dokładne polecenie konfiguracji dla Claude Code, Codex, Cursor i innych.
- Dostawca decyzji pozwala modelowi chmurowemu lub lokalnemu wykonywać proste polecenia, więc Twój główny model AI jest używany rzadziej.
- Zintegruj się z własnymi funkcjami Home Assistant (Agent głosowy, Generowanie danych, Generowanie obrazu, Dostawca narzędzi Assist i dostawca decyzji), aby korzystały z pełnych zabezpieczeń Phoenix z wybranym przez Ciebie modelem.
- Przeprowadź kompleksowy audyt stanu Home Assistant z pomocą swojego modelu AI, a Phoenix poprowadzi Cię przez naprawy, które wykonasz samodzielnie lub za pośrednictwem agenta.

Phoenix MCP działa w całości wewnątrz Home Assistant, bez osobnej usługi do wdrożenia. Współpracuje z 26 dostawcami API, w tym z lokalnymi serwerami, takimi jak Ollama, llama.cpp i vLLM, a panel jest dostępny w 16 językach.

Kreator konfiguracji prowadzi od instalacji do działającego agenta w ciągu kilku minut. Za nim stoją 184 narzędzia do odczytu, sterowania i tworzenia Twojej konfiguracji. Panel ma znajomy interfejs okienkowy. Pełna dokumentacja jest wbudowana.

## Zrzuty ekranu

![Okno Klucze dostępu z Drzewem uprawnień](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

W oknie **Klucze dostępu** każdy agent ma własny klucz. Wybierz rolę w oknie **Persona**, a następnie w oknie **Drzewo uprawnień** zdecyduj, do czego agent ma dostęp, aż do pojedynczej encji.

![Prośba o zatwierdzenie z podglądem karty panelu](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

W oknie **Zatwierdzenia** oglądasz podgląd karty panelu, zanim zostanie dodana. Tutaj agent poprosił o dodanie karty i nic się nie zmieni, dopóki nie wybierzesz **Zatwierdź**.

![Agent Chat otwarty nad panelem](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** jest dostępny wszędzie w Home Assistant. Tutaj tworzy kartę, a potem czeka na Twoje zatwierdzenie, zanim cokolwiek zmieni.

![Przegląd stanu skanuje Twój system w poszukiwaniu problemów i pomaga je naprawić](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Przegląd stanu** prosi Twój model AI, lokalny lub w chmurze, o ocenę Twojej instalacji i zasugerowanie ulepszeń.

## Dokumentacja

Wbudowany jest interaktywny przewodnik: otwórz panel **Phoenix MCP** i wybierz **Przewodnik** z menu **Pomoc**. Wyjaśnia każde okno i ustawienie, uprawnienia, możliwości oraz bezpieczeństwo. Podczas pracy Przewodnik podąża za tym, co wybierzesz, i można w nim wyszukiwać w całej treści.

<!-- ha-marketplace:exclude-start -->

## Wymagania

- Home Assistant 2026.7.0 lub nowszy.

## Instalacja

Wybierz ten przycisk, aby otworzyć Phoenix MCP w Twoim Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Albo zainstaluj go samodzielnie.

**Home Assistant 2026.11 lub nowszy**

1. Przejdź do **Ustawienia > Katalog społeczności**, wybierz **Przeglądaj** i wyszukaj `Phoenix MCP`.
2. Otwórz Phoenix MCP i wybierz **Zainstaluj**. Uruchom ponownie Home Assistant tylko wtedy, gdy o to poprosi.

**Home Assistant od 2026.7 do 2026.10**

1. Otwórz HACS i wyszukaj `Phoenix MCP`.
2. Otwórz Phoenix MCP i wybierz **Pobierz**.
3. Uruchom ponownie Home Assistant.

**Instalacja ręczna**

1. Skopiuj folder `custom_components/phoenix_mcp` do folderu `custom_components` w katalogu konfiguracji Home Assistant.
2. Uruchom ponownie Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Pierwsze kroki

Po instalacji wybierz ten przycisk, aby dodać Phoenix MCP do Home Assistant:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Albo przejdź do **Ustawienia > Urządzenia i usługi > Dodaj integrację** i wyszukaj **Phoenix MCP**. Zakończ jednoetapową konfigurację, a następnie otwórz panel **Phoenix MCP** na pasku bocznym i wybierz **Skonfiguruj agenta**. Kreator przeprowadzi Cię przez utworzenie klucza dostępu, wybór tego, co może robić, i połączenie Agent Chat lub zewnętrznej aplikacji.

## Problemy i opinie

Zgłaszaj problemy na [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Informacja o przyszłym wsparciu

Phoenix MCP v2.3.0 to ostatnia wersja obsługująca Home Assistant od 2026.7 do 2026.10. Następna wersja Phoenix będzie wymagać Home Assistant 2026.11.0 lub nowszego.

- **W Home Assistant 2026.11 lub nowszym:** nie musisz nic robić.
- **W Home Assistant od 2026.7 do 2026.10:** możesz nadal używać wersji 2.3.x, ale aby dalej otrzymywać aktualizacje i poprawki bezpieczeństwa Phoenix MCP, zaktualizuj Home Assistant do wersji 2026.11 lub nowszej.
<!-- ha-marketplace:exclude-end -->
