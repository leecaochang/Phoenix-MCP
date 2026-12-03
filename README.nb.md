# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | **Norsk Bokmål** | [Suomi](README.fi.md)

![Phoenix MCP i arbeid](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP fungerer annerledes enn andre MCP-servere for Home Assistant. I stedet for å starte med full tilgang starter det helt uten. Du oppretter en tilgangsnøkkel for hver oppgave, og nøkkelen kan bare nå verktøyene og entitetene du velger. For en agent ser en entitet den ikke kommer til, lik ut som en som ikke finnes.

Et ekstra sikkerhetslag, [MESA](https://github.com/leecaochang/mesa-core), kan gjøre en entitet bekreftelseskrevende eller helt forbudt, uansett hva en tilgangsnøkkel tillater. Agenter trenger aldri et langtidstoken (LLAT), som ville gitt dem full tilgang til kontoen din.

- Endringer kan forhåndsvises og godkjennes først, og de fleste kan angres.
- Utformet for å minimere verktøykall, slik at komplekse spørringer blir ferdige raskere.
- Administrer ESPHome-, Zigbee-, Matter-, Z-Wave- og Music Assistant-enheter.
- Hver handling logges som standard, og loggene vises i et lettfattelig samtaleformat.
- Legg til leverandørens API-nøkkel og chat med hjemmet ditt i Home Assistant. Ingen ekstern app nødvendig.
- Koble til appene dine med OAuth-pålogging eller en tilgangsnøkkel. Phoenix viser den nøyaktige oppsettskommandoen for Claude Code, Codex, Cursor og andre.
- En beslutningsleverandør lar en sky- eller lokal modell utføre enkle kommandoer, slik at den viktigste AI-modellen din brukes mindre.
- Koble til de innebygde funksjonene i Home Assistant (Taleagent, Datagenerering, Bildegenerering, Assist-verktøyleverandør og beslutningsleverandør), slik at de får Phoenix sitt fulle sikkerhetsrammeverk med modellen du velger.
- Gjennomfør en omfattende helsesjekk av Home Assistant med hjelp fra AI-modellen din, og Phoenix veileder deg i å håndtere reparasjonene selv eller via en agent.

Phoenix MCP kjører helt inne i Home Assistant, uten en egen tjeneste å distribuere. Det fungerer med 26 API-leverandører, inkludert lokale servere som Ollama, llama.cpp og vLLM, og panelet er tilgjengelig på 16 språk.

Et veiledet oppsett tar deg fra installasjon til en fungerende agent på få minutter. Bak det ligger 184 verktøy for å lese, styre og opprette konfigurasjonen din. Panelet bruker et kjent vindusbasert grensesnitt. Full dokumentasjon er innebygd.

## Skjermbilder

![Vinduet Tilgangsnøkler med Tillatelsestre](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

I **Tilgangsnøkler** får hver agent sin egen nøkkel. Velg en **Persona**, og bestem deretter i **Tillatelsestre** hva agenten kan nå, helt ned til én enkelt entitet.

![Godkjenningsforespørsel med forhåndsvisning av et dashbordkort](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

I **Godkjenninger** forhåndsviser du et dashbordkort før det legges til. Her ba en agent om å legge til et, og ingenting endres før du velger **Godkjenn**.

![Agent Chat åpnet over et dashbord](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** er tilgjengelig overalt i Home Assistant. Her lager den et kort og venter deretter på godkjenningen din før noe endres.

![Helsesjekken søker gjennom systemet ditt etter problemer og hjelper deg med å utbedre dem](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Helsesjekk** ber AI-modellen din, lokal eller i skyen, om å gjennomgå installasjonen din og foreslå forbedringer.

## Dokumentasjon

En interaktiv veiledning er innebygd: åpne panelet **Phoenix MCP** og velg **Veiledning** i menyen **Hjelp**. Den forklarer hvert vindu og hver innstilling, tillatelser, funksjoner og sikkerhet. Mens du jobber, følger veiledningen det du har valgt, og den kan søkes i.

<!-- ha-marketplace:exclude-start -->

## Krav

- Home Assistant 2026.7.0 eller nyere.

## Installasjon

Velg denne knappen for å åpne Phoenix MCP i din Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Eller installer det selv.

**Home Assistant 2026.11 eller nyere**

1. Gå til **Innstillinger > Markedsplassen**, velg **Bla gjennom**, og søk etter `Phoenix MCP`.
2. Åpne Phoenix MCP og velg **Installer**. Start Home Assistant på nytt bare hvis det ber deg om det.

**Home Assistant 2026.7 til 2026.10**

1. Åpne HACS og søk etter `Phoenix MCP`.
2. Åpne Phoenix MCP og velg **Last ned**.
3. Start Home Assistant på nytt.

**Manuell installasjon**

1. Kopier mappen `custom_components/phoenix_mcp` til mappen `custom_components` i konfigurasjonsmappen til Home Assistant.
2. Start Home Assistant på nytt.
<!-- ha-marketplace:exclude-end -->

## Kom i gang

Etter installasjonen velger du denne knappen for å legge til Phoenix MCP i Home Assistant:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Eller gå til **Innstillinger > Enheter og tjenester > Legg til integrasjon** og søk etter **Phoenix MCP**. Fullfør oppsettet med ett trinn, åpne deretter panelet **Phoenix MCP** i sidepanelet og velg **Sett opp en agent**. En veiviser leder deg gjennom å opprette en tilgangsnøkkel, velge hva den kan gjøre og koble til Agent Chat eller en ekstern app.

## Problemer og tilbakemelding

Rapporter problemer på [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Varsel om fremtidig støtte

Phoenix MCP v2.3.0 er den siste versjonen som støtter Home Assistant 2026.7 til 2026.10. Neste versjon av Phoenix krever Home Assistant 2026.11.0 eller nyere.

- **På Home Assistant 2026.11 eller nyere:** du trenger ikke å gjøre noe.
- **På Home Assistant 2026.7 til 2026.10:** du kan fortsette å kjøre 2.3.x, men for å fortsette å få oppdateringer og sikkerhetsrettinger for Phoenix MCP bør du oppdatere Home Assistant til 2026.11 eller nyere.
<!-- ha-marketplace:exclude-end -->
