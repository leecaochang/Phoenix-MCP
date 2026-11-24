# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | **Deutsch** | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

Phoenix MCP gibt deinen KI-Agenten sicheren, begrenzten Zugriff auf Home Assistant über MCP (Model Context Protocol), einen offenen Standard, der KI-Apps mit Werkzeugen und Daten verbindet. Sicherheit ist beim Einsatz von KI entscheidend, und Phoenix MCP hat viele Monate Entwicklung und Sicherheitsprüfungen durchlaufen. Jeder Agent hat seinen eigenen Zugriffsschlüssel, der nur auf die von dir erlaubten Entitäten und Fähigkeiten beschränkt ist. Eine zusätzliche Sicherheitsebene ([MESA](https://github.com/leecaochang/mesa-core)) kann für eine ausgewählte Entität deine Bestätigung verlangen oder sie ganz sperren, unabhängig davon, welche Berechtigungen ein Zugriffsschlüssel hat.

Phoenix MCP läuft vollständig in Home Assistant, ohne separaten Dienst, der bereitgestellt werden muss. Nutze die Apps, die du bereits hast, etwa Claude Code, Cursor, ChatGPT oder Gemini CLI, oder chatte direkt in Home Assistant mit dem KI-Anbieter deiner Wahl, in der Cloud oder lokal über Ollama.

Eine geführte Einrichtung bringt dich in wenigen Minuten von der Installation zu einem funktionierenden Agenten, unterstützt von einem Katalog mit 181 Werkzeugen zum Lesen, Steuern und Bearbeiten deiner Konfiguration. Phoenix MCP hat eine vertraute und anpassbare Fensteroberfläche, die den Einstieg leicht macht. Die vollständige Dokumentation ist integriert und jederzeit verfügbar.

## Screenshots

![Fenster Zugriffsschlüssel mit dem Berechtigungsbaum](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

In **Zugriffsschlüssel** erhält jeder Agent seinen eigenen Schlüssel. Wähle eine **Persona** und lege im **Berechtigungsbaum** fest, worauf er zugreifen darf, bis hin zu einer einzelnen Entität.

![Genehmigungsanfrage mit der Vorschau einer Dashboard-Karte](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

In **Genehmigungen** siehst du eine Dashboard-Karte in der Vorschau, bevor sie hinzugefügt wird. Hier hat ein Agent darum gebeten, eine Karte hinzuzufügen, und nichts ändert sich, bis du **Genehmigen** wählst.

![Agent Chat geöffnet über einem Dashboard](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** ist überall in Home Assistant verfügbar. Hier erstellt es eine Karte und wartet auf deine Genehmigung, bevor es etwas ändert.

![Mein Arbeitsbereich mit angedocktem Agent Chat](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-my-workspace.png)

**Mein Arbeitsbereich** enthält die Fenster, die du am häufigsten nutzt. Hier steht **Agent Chat** neben **Prüfprotokoll** und **Änderungen**.

## Sprachen

Das Bedienfeld unterstützt derzeit Englisch, Spanisch, Französisch, Italienisch, Deutsch, Niederländisch, Polnisch, Russisch, vereinfachtes Chinesisch, traditionelles Chinesisch, Koreanisch, Japanisch, Schwedisch, Dänisch, Norwegisch und Finnisch. Um die Sprache des Bedienfelds manuell zu ändern, öffne **Phoenix MCP > Einstellungen > Sprache** und wähle eine Sprache aus. Wähle **Auto**, um wieder der Sprache deines Home Assistant-Profils zu folgen.

## Dokumentation

Das Handbuch ist in das Bedienfeld integriert: Öffne das **Phoenix MCP**-Bedienfeld und wähle im Menü **Hilfe** den Eintrag **Leitfaden**. Es erklärt jedes Fenster und jede Einstellung, was Agenten tun können, Berechtigungen, Fähigkeiten, MESA und Sicherheit. Es folgt deiner Auswahl, und du kannst es durchsuchen. Der Leitfaden ist auf Englisch, vereinfachtem Chinesisch und traditionellem Chinesisch verfasst. In den anderen Sprachen ist nur seine Willkommensseite übersetzt, die übrigen Seiten erscheinen auf Englisch.

Zum ersten Mal hier? Öffne nach der unten beschriebenen Einrichtung das **Phoenix MCP**-Bedienfeld und wähle **Agenten einrichten**. Ein Assistent führt dich durch das Erstellen eines Zugriffsschlüssels, die Auswahl seiner Rechte und das Verbinden von Agent Chat oder deiner eigenen App.

## Voraussetzungen

- Home Assistant 2026.7.0 oder neuer.
- Eine Phoenix MCP-Instanz pro Home Assistant. Home Assistant installiert die Abhängigkeiten `Babel>=2.18.0`, `jsonschema>=4.26.0` und `maxminddb==3.3.0` für dich. Bei einer Home Assistant Core-Installation installiert es außerdem die Anforderungen der Integrationen, nach denen Phoenix MCP startet, etwa ZHA, Bluetooth und ESPHome, auch wenn du diese nicht nutzt.

## Installation über den Marketplace

Unter Home Assistant 2026.11 oder neuer:

1. Öffne **Einstellungen > Marketplace** und wähle **Über Link hinzufügen**.
2. Gib `https://github.com/leecaochang/Phoenix-MCP` ein und wähle **Hinzufügen**. Beim ersten Mal bittet der Marketplace dich, GitHub zu verbinden.
3. Öffne Phoenix MCP und wähle **Installieren**. Starte Home Assistant nur neu, wenn du dazu aufgefordert wirst.

Beim Upgrade von HACS wechselt Phoenix MCP von selbst in den Marketplace. Verbinde dort GitHub, um weiterhin Updates zu erhalten.

## Installation über HACS

Unter Home Assistant 2026.10 oder älter:

1. Öffne in HACS das Menü oben rechts und wähle **Benutzerdefinierte Repositories**.
2. Gib `https://github.com/leecaochang/Phoenix-MCP` ein, wähle **Integration** als Kategorie und klicke dann auf **Hinzufügen**.
3. Suche Phoenix MCP in der HACS-Integrationsliste, installiere es und starte Home Assistant neu.

Möchtest du lieber manuell installieren? Kopiere den Ordner `custom_components/phoenix_mcp` in das Home-Assistant-Konfigurationsverzeichnis unter `custom_components/phoenix_mcp` und starte Home Assistant neu.

## Einrichtung

Öffne **Einstellungen > Geräte & Dienste > Integration hinzufügen** und suche nach **Phoenix MCP**. Schließe die einstufige Einrichtung ab, öffne anschließend das **Phoenix MCP**-Bedienfeld in der Seitenleiste und wähle **Agenten einrichten**.

## Probleme und Feedback

Melde Probleme unter [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).
