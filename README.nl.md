# Phoenix MCP

[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | **Nederlands** | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP aan het werk](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP werkt anders dan andere MCP-servers voor Home Assistant. In plaats van met volledige toegang te beginnen, begint het zonder toegang. Je maakt voor elke taak een toegangssleutel, en die sleutel kan alleen bij de tools en entiteiten die je kiest. Voor een agent ziet een entiteit die hij niet kan bereiken er hetzelfde uit als een entiteit die niet bestaat.

Vangrails kunnen een entiteit, apparaat, ruimte of integratie alleen met bevestiging toegankelijk maken, alleen-lezen maken of verbergen voor alle agents, wat een toegangssleutel ook toestaat. Agents hebben nooit een toegangstoken met lange levensduur (LLAT) nodig, dat hun volledige toegang tot je account zou geven.

- Wijzigingen kun je vooraf bekijken en goedkeuren, en de meeste kunnen ongedaan worden gemaakt.
- Ontworpen om het aantal toolaanroepen te beperken, zodat complexe vragen sneller klaar zijn.
- Beheer ESPHome-, Zigbee-, Matter-, Z-Wave- en Music Assistant-apparaten.
- Elke bewerking wordt standaard vastgelegd, en de logboeken worden getoond in een gemakkelijk te volgen gespreksformaat.
- Voeg de API-sleutel van je provider toe en chat met je huis binnen Home Assistant. Geen externe app nodig.
- Koppel je apps met OAuth-aanmelding of een toegangssleutel. Phoenix toont de exacte installatieopdracht voor Claude Code, Codex, Grok Build en andere.
- Een beslissingsprovider laat een cloud- of lokaal model eenvoudige opdrachten uitvoeren, zodat je hoofd-AI-model minder wordt gebruikt.
- Sluit aan op de eigen functies van Home Assistant (Spraakagent, Gegevensgeneratie, Afbeeldingsgeneratie, Assist-toolprovider en beslissingsprovider), zodat ze het volledige beveiligingsraamwerk van Phoenix krijgen met het model van jouw keuze.
- Voer met hulp van je AI-model een uitgebreide gezondheidscheck van Home Assistant uit, en Phoenix helpt je de reparaties zelf of via een agent te beheren.

Phoenix MCP draait volledig binnen Home Assistant, zonder aparte service om te implementeren. Het werkt met 27 API-providers, waaronder lokale servers zoals Ollama, llama.cpp en vLLM, en het paneel is beschikbaar in 16 talen.

Een begeleide installatie brengt je binnen enkele minuten van installatie naar een werkende agent. Daarachter zitten 178 tools om je configuratie te lezen, te bedienen en op te stellen. Het paneel heeft een vertrouwde vensterinterface. De volledige documentatie is ingebouwd.

## Schermafbeeldingen

![Venster Toegangssleutels met de Machtigingsboom](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

In **Toegangssleutels** krijgt elke agent een eigen sleutel. Kies een **Persona** en bepaal in de **Machtigingsboom** waar de agent bij kan, tot op één entiteit.

![Goedkeuringsverzoek met een voorbeeld van een dashboardkaart](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

In **Goedkeuringen** bekijk je een dashboardkaart voordat die wordt toegevoegd. Hier vroeg een agent om er een toe te voegen, en er verandert niets totdat je **Goedkeuren** kiest.

![Agent Chat geopend boven een dashboard](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** is overal in Home Assistant beschikbaar. Hier maakt het een kaart en wacht het op je goedkeuring voordat het iets wijzigt.

![De Gezondheidscheck doorzoekt je systeem op problemen en helpt je ze te herstellen](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Gezondheid** vraagt je AI-model, lokaal of in de cloud, je installatie te beoordelen en verbeteringen voor te stellen.

## Documentatie

Een interactieve gids is ingebouwd: open het **Phoenix MCP**-paneel en kies **Gids** in het menu **Help**. Hij legt elk venster en elke instelling, machtigingen, mogelijkheden en beveiliging uit. Terwijl je werkt, volgt de Gids wat je hebt geselecteerd en is hij volledig doorzoekbaar.

<!-- ha-marketplace:exclude-start -->

## Vereisten

- Home Assistant 2026.11.0 of nieuwer.

## Installatie

Selecteer deze knop om Phoenix MCP te openen in je Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Of installeer het zelf.

1. Ga naar **Instellingen > Marketplace**, selecteer **Bladeren** en zoek naar `Phoenix MCP`.
2. Open Phoenix MCP en selecteer **Installeren**. Herstart Home Assistant alleen als daarom wordt gevraagd.

**Handmatig installeren**

1. Kopieer de map `custom_components/phoenix_mcp` naar de map `custom_components` van je Home Assistant-configuratiemap.
2. Herstart Home Assistant.

## Phoenix MCP Pro

Phoenix MCP Pro is een tweede editie, die je via [de GitHub-link](https://github.com/leecaochang/Phoenix-MCP-Pro) aan de Marketplace toevoegt. Het voegt toe wat de Marketplace niet toestaat, zoals het wijzigen van je YAML-configuratie, bestanden en ESPHome-apparaatbestanden, en meer reparaties in Gezondheid. Sleutels waarvan de persona Pro-mogelijkheden bevat, krijgen die op Bevestigen, en elke andere Pro-mogelijkheid begint op Weigeren.

Pro vervangt deze editie. Bij het overstappen worden je toegangssleutels ingetrokken, je AI-provideraccounts verwijderd en enkele instellingen gewist. Vangrails, andere instellingen, logboeken en wijzigingsgeschiedenis blijven behouden. De pagina **Phoenix MCP Pro** in de Gids legt uit hoe je overstapt en hoe je teruggaat.
<!-- ha-marketplace:exclude-end -->

## Aan de slag

Selecteer na de installatie deze knop om Phoenix MCP aan Home Assistant toe te voegen:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Of ga naar **Instellingen > Apparaten en diensten > Integratie toevoegen** en zoek naar **Phoenix MCP**. Rond de configuratie in één stap af, open vervolgens het **Phoenix MCP**-paneel in de zijbalk en kies **Een agent instellen**. Een wizard begeleidt je bij het maken van een toegangssleutel, het kiezen van wat die mag doen en het koppelen van Agent Chat of een externe app.

## Problemen en feedback

Meld problemen op [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).
