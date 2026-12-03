# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | **Svenska** | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP i arbete](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP fungerar annorlunda än andra MCP-servrar för Home Assistant. I stället för att börja med full åtkomst börjar det helt utan. Du skapar en åtkomstnyckel för varje uppgift, och nyckeln når bara de verktyg och entiteter du väljer. För en agent ser en entitet den inte kommer åt likadan ut som en som inte finns.

Ett extra säkerhetslager, [MESA](https://github.com/leecaochang/mesa-core), kan göra en entitet bekräftelsepliktig eller helt förbjuden, oavsett vad en åtkomstnyckel tillåter. Agenter behöver aldrig en långlivad åtkomsttoken (LLAT), som skulle ge dem full åtkomst till ditt konto.

- Ändringar kan förhandsgranskas och godkännas först, och de flesta kan ångras.
- Utformad för att minimera verktygsanrop, så att komplexa frågor blir klara snabbare.
- Hantera ESPHome-, Zigbee-, Matter-, Z-Wave- och Music Assistant-enheter.
- Varje åtgärd loggas som standard, och loggarna visas i ett lättförståeligt konversationsformat.
- Lägg till din leverantörs API-nyckel och chatta med ditt hem i Home Assistant. Ingen extern app behövs.
- Anslut dina appar med OAuth-inloggning eller en åtkomstnyckel. Phoenix visar det exakta konfigurationskommandot för Claude Code, Codex, Cursor och andra.
- En beslutsleverantör låter en moln- eller lokal modell utföra enkla kommandon, så att din huvudsakliga AI-modell används mindre.
- Koppla in dig i de inbyggda funktionerna i Home Assistant (Röstagent, Datagenerering, Bildgenerering, Assist-verktygsleverantör och beslutsleverantör) så att de får Phoenix fullständiga säkerhetsramverk med den modell du väljer.
- Gör en omfattande hälsokontroll av Home Assistant med hjälp av din AI-modell, så guidar Phoenix dig att hantera reparationerna själv eller via en agent.

Phoenix MCP körs helt inne i Home Assistant, utan någon separat tjänst att driftsätta. Det fungerar med 26 API-leverantörer, inklusive lokala servrar som Ollama, llama.cpp och vLLM, och panelen finns på 16 språk.

En guidad konfiguration tar dig från installation till en fungerande agent på några minuter. Bakom den finns 184 verktyg för att läsa, styra och skapa din konfiguration. Panelen har ett välbekant fönsterbaserat gränssnitt. Fullständig dokumentation finns inbyggd.

## Skärmbilder

![Fönstret Åtkomstnycklar med Behörighetsträd](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

I **Åtkomstnycklar** får varje agent en egen nyckel. Välj en **Persona** och bestäm sedan i **Behörighetsträd** vad agenten kommer åt, ner till en enskild entitet.

![Godkännandebegäran med förhandsgranskning av ett kort på kontrollpanelen](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

I **Godkännanden** förhandsgranskar du ett kort för kontrollpanelen innan det läggs till. Här bad en agent om att få lägga till ett, och inget ändras förrän du väljer **Godkänn**.

![Agent Chat öppen ovanpå en kontrollpanel](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** är tillgänglig överallt i Home Assistant. Här skapar den ett kort och väntar sedan på ditt godkännande innan något ändras.

![Hälsokontrollen söker igenom ditt system efter problem och hjälper dig att åtgärda dem](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Hälsokontroll** ber din AI-modell, lokal eller i molnet, att granska din installation och föreslå förbättringar.

## Dokumentation

En interaktiv guide finns inbyggd: öppna panelen **Phoenix MCP** och välj **Guide** i menyn **Hjälp**. Den förklarar varje fönster och inställning, behörigheter, funktioner och säkerhet. Medan du arbetar följer guiden det du har valt, och den går att söka i fullt ut.

<!-- ha-marketplace:exclude-start -->

## Krav

- Home Assistant 2026.7.0 eller senare.

## Installation

Välj den här knappen för att öppna Phoenix MCP i din Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Eller installera det själv.

**Home Assistant 2026.11 eller senare**

1. Gå till **Inställningar > Marknadsplatsen**, välj **Bläddra** och sök efter `Phoenix MCP`.
2. Öppna Phoenix MCP och välj **Installera**. Starta bara om Home Assistant om det ber dig.

**Home Assistant 2026.7 till 2026.10**

1. Öppna HACS och sök efter `Phoenix MCP`.
2. Öppna Phoenix MCP och välj **Ladda ned**.
3. Starta om Home Assistant.

**Manuell installation**

1. Kopiera mappen `custom_components/phoenix_mcp` till mappen `custom_components` i konfigurationskatalogen för Home Assistant.
2. Starta om Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Kom igång

Välj efter installationen den här knappen för att lägga till Phoenix MCP i Home Assistant:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Eller gå till **Inställningar > Enheter och tjänster > Lägg till integration** och sök efter **Phoenix MCP**. Slutför konfigurationen med ett steg, öppna sedan panelen **Phoenix MCP** i sidofältet och välj **Konfigurera en agent**. En konfigurationsassistent leder dig genom att skapa en åtkomstnyckel, välja vad den får göra och ansluta Agent Chat eller en extern app.

## Problem och återkoppling

Rapportera problem på [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Meddelande om framtida support

Phoenix MCP v2.3.0 är den sista versionen som stöder Home Assistant 2026.7 till 2026.10. Nästa version av Phoenix kräver Home Assistant 2026.11.0 eller senare.

- **På Home Assistant 2026.11 eller senare:** du behöver inte göra något.
- **På Home Assistant 2026.7 till 2026.10:** du kan fortsätta köra 2.3.x, men för att fortsätta få uppdateringar och säkerhetsfixar för Phoenix MCP bör du uppdatera Home Assistant till 2026.11 eller senare.
<!-- ha-marketplace:exclude-end -->
