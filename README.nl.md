# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | **Nederlands** | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP aan het werk](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP werkt anders dan andere MCP-servers voor Home Assistant. In plaats van met volledige toegang te beginnen, begint het zonder toegang. Je maakt voor elke taak een toegangssleutel, en die sleutel kan alleen bij de tools en entiteiten die je kiest. Voor een agent ziet een entiteit die hij niet kan bereiken er hetzelfde uit als een entiteit die niet bestaat.

Een extra beveiligingslaag, [MESA](https://github.com/leecaochang/mesa-core), kan een entiteit alleen met bevestiging toegankelijk maken of volledig afschermen, wat een toegangssleutel ook toestaat. Agenten hebben nooit een langlevend toegangstoken (LLAT) nodig, dat hun volledige toegang tot je account zou geven.

- Wijzigingen kun je vooraf bekijken en goedkeuren, en de meeste kunnen ongedaan worden gemaakt.
- Ontworpen om het aantal toolaanroepen te beperken, zodat complexe vragen sneller klaar zijn.
- Beheer ESPHome-, Zigbee-, Matter-, Z-Wave- en Music Assistant-apparaten.
- Elke bewerking wordt standaard vastgelegd, en de logboeken worden getoond in een gemakkelijk te volgen gespreksformaat.
- Voeg de API-sleutel van je provider toe en chat met je huis binnen Home Assistant. Geen externe app nodig.
- Koppel je apps met OAuth-aanmelding of een toegangssleutel. Phoenix toont de exacte installatieopdracht voor Claude Code, Codex, Cursor en andere.
- Een beslissingsprovider laat een cloud- of lokaal model eenvoudige opdrachten uitvoeren, zodat je hoofd-AI-model minder wordt gebruikt.
- Sluit aan op de eigen functies van Home Assistant (Spraakagent, Gegevensgeneratie, Afbeeldingsgeneratie, Assist-toolprovider en beslissingsprovider), zodat ze het volledige beveiligingsraamwerk van Phoenix krijgen met het model van jouw keuze.
- Voer met hulp van je AI-model een uitgebreide gezondheidscontrole van Home Assistant uit, en Phoenix helpt je de reparaties zelf of via een agent te beheren.

Phoenix MCP draait volledig binnen Home Assistant, zonder aparte service om te implementeren. Het werkt met 26 API-providers, waaronder lokale servers zoals Ollama, llama.cpp en vLLM, en het paneel is beschikbaar in 16 talen.

Een begeleide installatie brengt je binnen enkele minuten van installatie naar een werkende agent. Daarachter zitten 184 tools om je configuratie te lezen, te bedienen en op te stellen. Het paneel heeft een vertrouwde vensterinterface. De volledige documentatie is ingebouwd.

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

- Home Assistant 2026.7.0 of nieuwer.

## Installatie

Selecteer deze knop om Phoenix MCP te openen in je Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Of installeer het zelf.

**Home Assistant 2026.11 of nieuwer**

1. Ga naar **Instellingen > Marktplaats**, selecteer **Bladeren** en zoek naar `Phoenix MCP`.
2. Open Phoenix MCP en selecteer **Installeren**. Herstart Home Assistant alleen als daarom wordt gevraagd.

**Home Assistant 2026.7 tot 2026.10**

1. Open HACS en zoek naar `Phoenix MCP`.
2. Open Phoenix MCP en selecteer **Downloaden**.
3. Herstart Home Assistant.

**Handmatig installeren**

1. Kopieer de map `custom_components/phoenix_mcp` naar de map `custom_components` van je Home Assistant-configuratiemap.
2. Herstart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Aan de slag

Selecteer na de installatie deze knop om Phoenix MCP aan Home Assistant toe te voegen:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Of ga naar **Instellingen > Apparaten en services > Integratie toevoegen** en zoek naar **Phoenix MCP**. Rond de configuratie in één stap af, open vervolgens het **Phoenix MCP**-paneel in de zijbalk en kies **Een agent instellen**. Een wizard begeleidt je bij het maken van een toegangssleutel, het kiezen van wat die mag doen en het koppelen van Agent Chat of een externe app.

## Problemen en feedback

Meld problemen op [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Mededeling over toekomstige ondersteuning

Phoenix MCP v2.3.0 is de laatste versie die Home Assistant 2026.7 tot 2026.10 ondersteunt. De volgende versie van Phoenix vereist Home Assistant 2026.11.0 of nieuwer.

- **Op Home Assistant 2026.11 of nieuwer:** je hoeft niets te doen.
- **Op Home Assistant 2026.7 tot 2026.10:** je kunt 2.3.x blijven gebruiken, maar om updates en beveiligingsfixes voor Phoenix MCP te blijven ontvangen, werk je Home Assistant bij naar 2026.11 of nieuwer.
<!-- ha-marketplace:exclude-end -->
