# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | **Deutsch** | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP bei der Arbeit](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP funktioniert anders als andere MCP-Server für Home Assistant. Statt mit vollem Zugriff zu starten, beginnt es ganz ohne Zugriff. Du erstellst für jede Aufgabe einen Zugriffsschlüssel, und der Schlüssel erreicht nur die Tools und Entitäten, die du auswählst. Für einen Agenten sieht eine Entität, die er nicht erreichen kann, genauso aus wie eine, die nicht existiert.

Eine zusätzliche Sicherheitsebene, [MESA](https://github.com/leecaochang/mesa-core), kann eine Entität auf Bestätigung beschränken oder komplett sperren, ganz gleich, was ein Zugriffsschlüssel erlaubt. Agenten brauchen nie ein langlebiges Zugriffstoken (LLAT), das ihnen vollen Zugriff auf dein Konto geben würde.

- Änderungen lassen sich vorab ansehen und genehmigen, und die meisten können rückgängig gemacht werden.
- Entwickelt, um Tool-Aufrufe zu minimieren, damit komplexe Abfragen schneller fertig sind.
- Verwalte ESPHome-, Zigbee-, Matter-, Z-Wave- und Music-Assistant-Geräte.
- Jeder Vorgang wird standardmäßig protokolliert, und die Protokolle werden in einem leicht verständlichen Gesprächsformat dargestellt.
- Füge den API-Schlüssel deines Anbieters hinzu und chatte mit deinem Zuhause direkt in Home Assistant. Keine externe App nötig.
- Verbinde deine Apps per OAuth-Anmeldung oder mit einem Zugriffsschlüssel. Phoenix zeigt den genauen Einrichtungsbefehl für Claude Code, Codex, Cursor und andere an.
- Ein Entscheidungsanbieter lässt ein Cloud- oder lokales Modell einfache Befehle ausführen, sodass dein Haupt-KI-Modell weniger genutzt wird.
- Binde dich in die eigenen Funktionen von Home Assistant ein (Sprachagent, Datengenerierung, Bildgenerierung, Assist-Tool-Anbieter und Entscheidungsanbieter), damit sie das komplette Sicherheitsframework von Phoenix mit dem Modell deiner Wahl erhalten.
- Führe mit Unterstützung deines KI-Modells einen umfassenden Gesundheitscheck von Home Assistant durch, und Phoenix führt dich dabei, Reparaturen selbst oder über einen Agenten zu erledigen.

Phoenix MCP läuft vollständig in Home Assistant, ganz ohne separaten Dienst, den du bereitstellen müsstest. Es funktioniert mit 26 API-Anbietern, darunter lokale Server wie Ollama, llama.cpp und vLLM, und das Bedienfeld ist in 16 Sprachen verfügbar.

Eine geführte Einrichtung bringt dich in wenigen Minuten von der Installation zu einem funktionierenden Agenten. Dahinter stehen 184 Tools zum Lesen, Steuern und Erstellen deiner Konfiguration. Das Bedienfeld nutzt eine vertraute Fensteroberfläche. Die vollständige Dokumentation ist integriert.

## Screenshots

![Fenster Zugriffsschlüssel mit dem Berechtigungsbaum](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

In **Zugriffsschlüssel** erhält jeder Agent seinen eigenen Schlüssel. Wähle eine **Persona** und lege im **Berechtigungsbaum** fest, worauf er zugreifen darf, bis hin zu einer einzelnen Entität.

![Genehmigungsanfrage mit der Vorschau einer Dashboard-Karte](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

In **Genehmigungen** siehst du eine Dashboard-Karte in der Vorschau, bevor sie hinzugefügt wird. Hier hat ein Agent darum gebeten, eine Karte hinzuzufügen, und nichts ändert sich, bis du **Genehmigen** wählst.

![Agent Chat geöffnet über einem Dashboard](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** ist überall in Home Assistant verfügbar. Hier erstellt es eine Karte und wartet auf deine Genehmigung, bevor es etwas ändert.

![Der Gesundheitscheck durchsucht dein System nach Problemen und hilft dir, sie zu beheben](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Gesundheit** bittet dein KI-Modell, lokal oder in der Cloud, deine Installation zu prüfen und Verbesserungen vorzuschlagen.

## Dokumentation

Ein interaktiver Leitfaden ist integriert: Öffne das **Phoenix MCP**-Bedienfeld und wähle **Leitfaden** im Menü **Hilfe**. Er erklärt jedes Fenster und jede Einstellung, Berechtigungen, Fähigkeiten und Sicherheit. Während du arbeitest, folgt der Leitfaden deiner Auswahl und ist vollständig durchsuchbar.

<!-- ha-marketplace:exclude-start -->

## Voraussetzungen

- Home Assistant 2026.7.0 oder neuer.

## Installation

Wähle diese Schaltfläche, um Phoenix MCP in deinem Home Assistant zu öffnen:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Oder installiere es selbst.

**Home Assistant 2026.11 oder neuer**

1. Öffne **Einstellungen > Marketplace**, wähle **Durchstöbern** und suche nach `Phoenix MCP`.
2. Öffne Phoenix MCP und wähle **Installieren**. Starte Home Assistant nur neu, wenn du dazu aufgefordert wirst.

**Home Assistant 2026.7 bis 2026.10**

1. Öffne HACS und suche nach `Phoenix MCP`.
2. Öffne Phoenix MCP und wähle **Herunterladen**.
3. Starte Home Assistant neu.

**Manuelle Installation**

1. Kopiere den Ordner `custom_components/phoenix_mcp` in den Ordner `custom_components` des Konfigurationsverzeichnisses von Home Assistant.
2. Starte Home Assistant neu.
<!-- ha-marketplace:exclude-end -->

## Erste Schritte

Wähle nach der Installation diese Schaltfläche, um Phoenix MCP zu Home Assistant hinzuzufügen:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Oder öffne **Einstellungen > Geräte & Dienste > Integration hinzufügen** und suche nach **Phoenix MCP**. Schließe die einstufige Einrichtung ab, öffne anschließend das **Phoenix MCP**-Bedienfeld in der Seitenleiste und wähle **Agenten einrichten**. Ein Assistent führt dich durch das Erstellen eines Zugriffsschlüssels, die Auswahl seiner Möglichkeiten und das Verbinden von Agent Chat oder einer externen App.

## Probleme und Feedback

Melde Probleme unter [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Hinweis zum künftigen Support

Phoenix MCP v2.3.0 ist die letzte Version, die Home Assistant 2026.7 bis 2026.10 unterstützt. Die nächste Version von Phoenix setzt Home Assistant 2026.11.0 oder neuer voraus.

- **Unter Home Assistant 2026.11 oder neuer:** Du musst nichts tun.
- **Unter Home Assistant 2026.7 bis 2026.10:** Du kannst 2.3.x weiter nutzen, aber um weiterhin Updates und Sicherheitskorrekturen für Phoenix MCP zu erhalten, aktualisiere Home Assistant auf 2026.11 oder neuer.
<!-- ha-marketplace:exclude-end -->
