# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | **Dansk** | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP i aktion](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP fungerer anderledes end andre MCP-servere til Home Assistant. I stedet for at starte med fuld adgang starter det helt uden. Du opretter en adgangsnøgle til hver opgave, og nøglen kan kun nå de værktøjer og entiteter, du vælger. For en agent ser en entitet, den ikke kan nå, ud som en, der ikke findes.

Et ekstra sikkerhedslag, [MESA](https://github.com/leecaochang/mesa-core), kan gøre en entitet bekræftelseskrævende eller helt forbudt, uanset hvad en adgangsnøgle tillader. Agenter har aldrig brug for et langtidsgyldigt adgangstoken (LLAT), som ville give dem fuld adgang til din konto.

- Ændringer kan forhåndsvises og godkendes først, og de fleste kan fortrydes.
- Designet til at minimere værktøjskald, så komplekse forespørgsler bliver færdige hurtigere.
- Administrer ESPHome-, Zigbee-, Matter-, Z-Wave- og Music Assistant-enheder.
- Hver handling logges som standard, og loggene vises i et letforståeligt samtaleformat.
- Tilføj din udbyders API-nøgle, og chat med dit hjem i Home Assistant. Ingen ekstern app nødvendig.
- Forbind dine apps med OAuth-login eller en adgangsnøgle. Phoenix viser den præcise opsætningskommando til Claude Code, Codex, Cursor og andre.
- En beslutningsudbyder lader en sky- eller lokal model udføre simple kommandoer, så din primære AI-model bruges mindre.
- Tilslut dig de indbyggede funktioner i Home Assistant (Stemmeagent, Datagenerering, Billedgenerering, Assist-værktøjsudbyder og beslutningsudbyder), så de får Phoenix' fulde sikkerhedsramme med den model, du vælger.
- Gennemfør et omfattende sundhedstjek af Home Assistant med hjælp fra din AI-model, og Phoenix guider dig til at håndtere reparationerne selv eller via en agent.

Phoenix MCP kører helt inde i Home Assistant, uden en separat tjeneste at implementere. Det fungerer med 26 API-udbydere, herunder lokale servere som Ollama, llama.cpp og vLLM, og panelet findes på 16 sprog.

En guidet opsætning fører dig fra installation til en fungerende agent på få minutter. Bag den ligger 184 værktøjer til at læse, styre og oprette din konfiguration. Panelet bruger en velkendt vinduesbaseret grænseflade. Den komplette dokumentation er indbygget.

## Skærmbilleder

![Vinduet Adgangsnøgler med Tilladelsestræ](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

I **Adgangsnøgler** får hver agent sin egen nøgle. Vælg en **Persona**, og bestem derefter i **Tilladelsestræ**, hvad agenten kan nå, helt ned til en enkelt entitet.

![Godkendelsesanmodning med forhåndsvisning af et kort til betjeningspanelet](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

I **Godkendelser** får du vist et kort til betjeningspanelet, før det tilføjes. Her bad en agent om at tilføje et, og intet ændres, før du vælger **Godkend**.

![Agent Chat åbnet oven på et betjeningspanel](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** er tilgængelig overalt i Home Assistant. Her opretter den et kort og venter derefter på din godkendelse, før noget ændres.

![Sundhedstjekket gennemsøger dit system for problemer og hjælper dig med at udbedre dem](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Sundhedstjek** beder din AI-model, lokal eller i skyen, om at gennemgå din installation og foreslå forbedringer.

## Dokumentation

En interaktiv guide er indbygget: åbn panelet **Phoenix MCP**, og vælg **Guide** i menuen **Hjælp**. Den forklarer hvert vindue og hver indstilling, tilladelser, muligheder og sikkerhed. Mens du arbejder, følger guiden det, du har valgt, og den kan søges igennem.

<!-- ha-marketplace:exclude-start -->

## Krav

- Home Assistant 2026.7.0 eller nyere.

## Installation

Vælg denne knap for at åbne Phoenix MCP i din Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Eller installer det selv.

**Home Assistant 2026.11 eller nyere**

1. Gå til **Indstillinger > Markedspladsen**, vælg **Gennemse**, og søg efter `Phoenix MCP`.
2. Åbn Phoenix MCP, og vælg **Installer**. Genstart kun Home Assistant, hvis det beder dig om det.

**Home Assistant 2026.7 til 2026.10**

1. Åbn HACS, og søg efter `Phoenix MCP`.
2. Åbn Phoenix MCP, og vælg **Download**.
3. Genstart Home Assistant.

**Manuel installation**

1. Kopiér mappen `custom_components/phoenix_mcp` til mappen `custom_components` i konfigurationsmappen til Home Assistant.
2. Genstart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Kom godt i gang

Vælg efter installationen denne knap for at føje Phoenix MCP til Home Assistant:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Eller gå til **Indstillinger > Enheder og tjenester > Tilføj integration**, og søg efter **Phoenix MCP**. Gennemfør opsætningen med ét trin, åbn derefter panelet **Phoenix MCP** i sidepanelet, og vælg **Opsæt en agent**. En opsætningsguide fører dig gennem oprettelsen af en adgangsnøgle, valget af, hvad den må, og forbindelsen af Agent Chat eller en ekstern app.

## Problemer og feedback

Rapportér problemer på [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Meddelelse om fremtidig support

Phoenix MCP v2.3.0 er den sidste version, der understøtter Home Assistant 2026.7 til 2026.10. Den næste version af Phoenix kræver Home Assistant 2026.11.0 eller nyere.

- **På Home Assistant 2026.11 eller nyere:** du behøver ikke at gøre noget.
- **På Home Assistant 2026.7 til 2026.10:** du kan blive ved med at køre 2.3.x, men for fortsat at få opdateringer og sikkerhedsrettelser til Phoenix MCP skal du opdatere Home Assistant til 2026.11 eller nyere.
<!-- ha-marketplace:exclude-end -->
