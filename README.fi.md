# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | **Suomi**

![Phoenix MCP työssä](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP toimii eri tavalla kuin muut Home Assistant -järjestelmän MCP-palvelimet. Täyden käyttöoikeuden sijaan se aloittaa ilman mitään oikeuksia. Luot käyttöavaimen jokaista tehtävää varten, ja avain yltää vain valitsemiisi työkaluihin ja entiteetteihin. Agentin kannalta entiteetti, johon se ei pääse, näyttää samalta kuin entiteetti, jota ei ole olemassa.

Ylimääräinen turvakerros, [MESA](https://github.com/leecaochang/mesa-core), voi tehdä entiteetistä vahvistusta vaativan tai kokonaan kielletyn riippumatta siitä, mitä käyttöavain sallii. Agentit eivät koskaan tarvitse pitkäaikaista käyttötunnusta (LLAT), joka antaisi niille täydet oikeudet tiliisi.

- Muutokset voi esikatsella ja hyväksyä ensin, ja useimmat voi perua.
- Suunniteltu minimoimaan työkalukutsut, jotta monimutkaiset kyselyt valmistuvat nopeammin.
- Hallitse ESPHome-, Zigbee-, Matter-, Z-Wave- ja Music Assistant -laitteita.
- Jokainen toiminto kirjataan oletuksena, ja lokit esitetään helposti seurattavassa keskustelumuodossa.
- Lisää palveluntarjoajasi API-avain ja keskustele kotisi kanssa Home Assistant -järjestelmässä. Ulkoista sovellusta ei tarvita.
- Yhdistä sovelluksesi OAuth-kirjautumisella tai käyttöavaimella. Phoenix näyttää tarkan asennuskomennon seuraaville sovelluksille: Claude Code, Codex, Cursor ja muut.
- Päätöstarjoaja antaa pilvi- tai paikalliselle mallille mahdollisuuden suorittaa yksinkertaisia komentoja, joten pääasiallista tekoälymalliasi käytetään vähemmän.
- Liity Home Assistant -järjestelmän omiin toimintoihin (Ääniagentti, Tiedonluonti, Kuvanluonti, Assist-työkalujen tarjoaja ja päätöstarjoaja), jotta ne saavat Phoenixin täyden tietoturvakehyksen valitsemallasi mallilla.
- Tee kattava Home Assistant -järjestelmän kuntotarkastus tekoälymallisi avulla, ja Phoenix opastaa sinua hoitamaan korjaukset itse tai agentin kautta.

Phoenix MCP toimii kokonaan Home Assistant -järjestelmän sisällä, ilman erillistä käyttöönotettavaa palvelua. Se toimii 26 API-palveluntarjoajan kanssa, mukaan lukien paikalliset palvelimet kuten Ollama, llama.cpp ja vLLM, ja paneeli on saatavilla 16 kielellä.

Opastettu käyttöönotto vie sinut asennuksesta toimivaan agenttiin minuuteissa. Sen takana on 184 työkalua konfiguraatiosi lukemiseen, ohjaamiseen ja luomiseen. Paneelissa on tuttu ikkunapohjainen käyttöliittymä. Täydellinen dokumentaatio on sisäänrakennettu.

## Kuvakaappaukset

![Käyttöavaimet-ikkuna ja Käyttöoikeuspuu](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

**Käyttöavaimet**-kohdassa jokaisella agentilla on oma avaimensa. Valitse **Persona** ja päätä sitten **Käyttöoikeuspuu**-ikkunassa, mihin agentti pääsee, aina yksittäiseen entiteettiin asti.

![Hyväksyntäpyyntö ja kojelaudan kortin esikatselu](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

**Hyväksynnät**-kohdassa esikatselet kojelaudan kortin ennen sen lisäämistä. Tässä agentti pyysi lisäämään kortin, eikä mikään muutu ennen kuin valitset **Hyväksy**.

![Agent Chat avattuna kojelaudan päälle](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** on käytettävissä kaikkialla Home Assistant -järjestelmässä. Tässä se luo kortin ja odottaa sitten hyväksyntääsi ennen kuin muuttaa mitään.

![Kuntotarkastus skannaa järjestelmäsi ongelmien varalta ja auttaa korjaamaan ne](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Kuntotarkastus** pyytää tekoälymalliasi, paikallista tai pilvessä toimivaa, tarkastelemaan asennustasi ja ehdottamaan parannuksia.

## Dokumentaatio

Interaktiivinen opas on sisäänrakennettu: avaa **Phoenix MCP** -paneeli ja valitse **Ohje**-valikosta **Opas**. Se selittää jokaisen ikkunan ja asetuksen, käyttöoikeudet, ominaisuudet ja tietoturvan. Työskennellessäsi opas seuraa valintojasi, ja siitä voi hakea kaikkea.

<!-- ha-marketplace:exclude-start -->

## Vaatimukset

- Home Assistant 2026.7.0 tai uudempi.

## Asennus

Valitse tämä painike avataksesi Phoenix MCP:n Home Assistant -järjestelmässäsi:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Tai asenna se itse.

**Home Assistant 2026.11 tai uudempi**

1. Avaa **Asetukset > Markkinapaikka**, valitse **Selaa** ja hae `Phoenix MCP`.
2. Avaa Phoenix MCP ja valitse **Asenna**. Käynnistä Home Assistant uudelleen vain, jos sitä pyydetään.

**Home Assistant 2026.7:stä 2026.10:een**

1. Avaa HACS ja hae `Phoenix MCP`.
2. Avaa Phoenix MCP ja valitse **Lataa**.
3. Käynnistä Home Assistant uudelleen.

**Manuaalinen asennus**

1. Kopioi `custom_components/phoenix_mcp`-kansio Home Assistant -järjestelmän konfiguraatiohakemiston `custom_components`-kansioon.
2. Käynnistä Home Assistant uudelleen.
<!-- ha-marketplace:exclude-end -->

## Aloittaminen

Valitse asennuksen jälkeen tämä painike lisätäksesi Phoenix MCP:n Home Assistant -järjestelmään:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Tai siirry kohtaan **Asetukset > Laitteet ja palvelut > Lisää integraatio** ja etsi **Phoenix MCP**. Viimeistele yksivaiheinen käyttöönotto, avaa sitten **Phoenix MCP** -paneeli sivupalkista ja valitse **Määritä agentti**. Ohjattu toiminto opastaa sinut käyttöavaimen luomisessa, sen oikeuksien valinnassa sekä Agent Chatin tai ulkoisen sovelluksen yhdistämisessä.

## Ongelmat ja palaute

Ilmoita ongelmista osoitteessa [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Ilmoitus tulevasta tuesta

Phoenix MCP v2.3.0 on viimeinen versio, joka tukee Home Assistant -versioita 2026.7:stä 2026.10:een. Phoenixin seuraava versio edellyttää Home Assistant -versiota 2026.11.0 tai uudempaa.

- **Home Assistant 2026.11:ssä tai uudemmassa:** sinun ei tarvitse tehdä mitään.
- **Home Assistant 2026.7:stä 2026.10:een:** voit jatkaa version 2.3.x käyttöä, mutta jotta saat jatkossakin Phoenix MCP:n päivitykset ja tietoturvakorjaukset, päivitä Home Assistant versioon 2026.11 tai uudempaan.
<!-- ha-marketplace:exclude-end -->
