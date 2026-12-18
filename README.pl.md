# Phoenix MCP

[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | **Polski** | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP w działaniu](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP działa inaczej niż inne serwery MCP dla Home Assistant. Zamiast zaczynać z pełnym dostępem, zaczyna bez żadnego. Dla każdego zadania tworzysz klucz dostępu, a klucz może sięgać tylko po narzędzia i encje, które wybierzesz. Dla agenta encja, do której nie ma dostępu, wygląda tak samo jak encja, która nie istnieje.

Bariery ochronne mogą sprawić, że encja, urządzenie, obszar lub integracja będą wymagać potwierdzenia, będą tylko do odczytu albo zostaną ukryte przed wszystkimi agentami, niezależnie od tego, na co pozwala klucz dostępu. Agenci nigdy nie potrzebują długotrwałego tokena dostępu (LLAT), który dałby im pełny dostęp do Twojego konta.

- Zmiany można najpierw obejrzeć w podglądzie i zatwierdzić, a większość z nich da się cofnąć.
- Zaprojektowany tak, by ograniczać liczbę wywołań narzędzi, dzięki czemu złożone zapytania kończą się szybciej.
- Zarządzaj urządzeniami ESPHome, Zigbee, Matter, Z-Wave i Music Assistant.
- Każda operacja jest domyślnie rejestrowana, a dzienniki są przedstawiane w łatwym do śledzenia formacie rozmowy.
- Dodaj klucz API swojego dostawcy i rozmawiaj ze swoim domem w Home Assistant. Nie potrzeba zewnętrznej aplikacji.
- Połącz swoje aplikacje przez logowanie OAuth lub klucz dostępu. Phoenix pokazuje dokładne polecenie konfiguracji dla Claude Code, Codex, Grok Build i innych.
- Dostawca decyzji pozwala modelowi chmurowemu lub lokalnemu wykonywać proste polecenia, więc Twój główny model AI jest używany rzadziej.
- Zintegruj się z własnymi funkcjami Home Assistant (Agent głosowy, Generowanie danych, Generowanie obrazu, Dostawca narzędzi Asystenta i dostawca decyzji), aby korzystały z pełnych zabezpieczeń Phoenix z wybranym przez Ciebie modelem.
- Przeprowadź kompleksowy audyt stanu Home Assistant z pomocą swojego modelu AI, a Phoenix poprowadzi Cię przez naprawy, które wykonasz samodzielnie lub za pośrednictwem agenta.

Phoenix MCP działa w całości wewnątrz Home Assistant, bez osobnej usługi do wdrożenia. Współpracuje z 27 dostawcami API, w tym z lokalnymi serwerami, takimi jak Ollama, llama.cpp i vLLM, a panel jest dostępny w 16 językach.

Kreator konfiguracji prowadzi od instalacji do działającego agenta w ciągu kilku minut. Za nim stoi 178 narzędzi do odczytu, sterowania i tworzenia Twojej konfiguracji. Panel ma znajomy interfejs okienkowy. Pełna dokumentacja jest wbudowana.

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

- Home Assistant 2026.11.0 lub nowszy.

## Instalacja

Wybierz ten przycisk, aby otworzyć Phoenix MCP w Twoim Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Albo zainstaluj go samodzielnie.

1. Przejdź do **Ustawienia > Marketplace**, wybierz **Przeglądaj** i wyszukaj `Phoenix MCP`.
2. Otwórz Phoenix MCP i wybierz **Zainstaluj**. Uruchom ponownie Home Assistant tylko wtedy, gdy o to poprosi.

**Instalacja ręczna**

1. Skopiuj folder `custom_components/phoenix_mcp` do folderu `custom_components` w katalogu konfiguracji Home Assistant.
2. Uruchom ponownie Home Assistant.

## Phoenix MCP Pro

Phoenix MCP Pro to drugie wydanie, które dodajesz do Marketplace przez [jego link do GitHub](https://github.com/leecaochang/Phoenix-MCP-Pro). Dodaje to, na co Marketplace nie pozwala, na przykład zmiany w Twojej konfiguracji YAML, plikach i plikach urządzeń ESPHome, oraz więcej napraw w Przeglądzie stanu. Klucze, których persona obejmuje możliwości Pro, otrzymują je z ustawieniem Potwierdź, a każda inna możliwość Pro ma na początku ustawienie Odmów.

Pro zastępuje to wydanie. Przejście na Pro unieważnia klucze dostępu, usuwa konta dostawców AI i czyści część ustawień. Bariery ochronne, pozostałe ustawienia, dzienniki i historia zmian zostają zachowane. Strona **Phoenix MCP Pro** w Przewodniku wyjaśnia, jak przejść na Pro i jak wrócić.
<!-- ha-marketplace:exclude-end -->

## Pierwsze kroki

Po instalacji wybierz ten przycisk, aby dodać Phoenix MCP do Home Assistant:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Albo przejdź do **Ustawienia > Urządzenia oraz usługi > Dodaj integrację** i wyszukaj **Phoenix MCP**. Zakończ jednoetapową konfigurację, a następnie otwórz panel **Phoenix MCP** na pasku bocznym i wybierz **Skonfiguruj agenta**. Kreator przeprowadzi Cię przez utworzenie klucza dostępu, wybór tego, co może robić, i połączenie Agent Chat lub zewnętrznej aplikacji.

## Problemy i opinie

Zgłaszaj problemy na [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).
