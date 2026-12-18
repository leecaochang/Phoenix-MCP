# Phoenix MCP

[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | **Italiano** | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP al lavoro](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP funziona in modo diverso dagli altri server MCP per Home Assistant. Invece di partire con accesso completo, parte senza alcun accesso. Crei una chiave di accesso per ogni attività, e quella chiave raggiunge solo gli strumenti e le entità che scegli. Per un agente, un'entità che non può raggiungere appare uguale a una che non esiste.

I guardrail possono rendere un'entità, un dispositivo, un'area o un'integrazione accessibile solo con conferma, in sola lettura o nascosta a tutti gli agenti, qualunque cosa consenta una chiave di accesso. Gli agenti non hanno mai bisogno di un token di accesso a lungo termine (LLAT), che darebbe loro pieno accesso al tuo account.

- Le modifiche possono essere visualizzate in anteprima e approvate prima, e la maggior parte può essere annullata.
- Progettato per ridurre al minimo le chiamate agli strumenti, così le richieste complesse si completano più in fretta.
- Gestisci i dispositivi ESPHome, Zigbee, Matter, Z-Wave e Music Assistant.
- Ogni operazione viene registrata per impostazione predefinita, e i registri sono presentati in un formato conversazionale facile da seguire.
- Aggiungi la chiave API del tuo provider e chatta con la tua casa all'interno di Home Assistant. Non serve nessuna app esterna.
- Collega le tue app con l'accesso OAuth o con una chiave di accesso. Phoenix mostra il comando di configurazione esatto per Claude Code, Codex, Grok Build e altri.
- Un provider di decisioni permette a un modello cloud o locale di eseguire comandi semplici, così il tuo modello di IA principale viene usato meno.
- Integrati con le funzioni proprie di Home Assistant (Agente vocale, Generazione dei dati, Generazione immagine, Provider di strumenti Assist e provider di decisioni), così ottengono l'intero framework di sicurezza di Phoenix con il modello che preferisci.
- Esegui un controllo di salute completo di Home Assistant con l'aiuto del tuo modello di IA, e Phoenix ti guiderà a gestire le riparazioni da solo o tramite un agente.

Phoenix MCP funziona interamente all'interno di Home Assistant, senza servizi separati da distribuire. Funziona con 27 provider API, inclusi server locali come Ollama, llama.cpp e vLLM, e il pannello è disponibile in 16 lingue.

Una configurazione guidata ti porta dall'installazione a un agente funzionante in pochi minuti. Dietro ci sono 178 strumenti per leggere, controllare e creare la tua configurazione. Il pannello usa un'interfaccia a finestre familiare. La documentazione completa è integrata.

## Schermate

![Finestra Chiavi di accesso con l'Albero delle autorizzazioni](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

In **Chiavi di accesso**, ogni agente ha la propria chiave. Scegli una **Persona**, poi usa l'**Albero delle autorizzazioni** per decidere a cosa può accedere, fino a una singola entità.

![Richiesta di approvazione con l'anteprima di una scheda della plancia](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

In **Approvazioni** vedi l'anteprima di una scheda della plancia prima che venga aggiunta. Qui un agente ha chiesto di aggiungerne una, e nulla cambia finché non scegli **Approva**.

![Agent Chat aperto sopra una plancia](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** è disponibile ovunque in Home Assistant. Qui crea una scheda, poi attende la tua approvazione prima di modificare qualcosa.

![Il Controllo di salute analizza il tuo sistema alla ricerca di problemi e ti aiuta a risolverli](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Salute** chiede al tuo modello di IA, locale o cloud, di esaminare la tua installazione e di suggerire miglioramenti.

## Documentazione

Una guida interattiva è integrata: apri il pannello **Phoenix MCP** e scegli **Guida** dal menu **Aiuto**. Spiega ogni finestra e ogni impostazione, le autorizzazioni, le capacità e la sicurezza. Mentre lavori, la Guida segue ciò che hai selezionato e permette di cercare in tutto il suo contenuto.

<!-- ha-marketplace:exclude-start -->

## Requisiti

- Home Assistant 2026.11.0 o versioni successive.

## Installazione

Seleziona questo pulsante per aprire Phoenix MCP nel tuo Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Oppure installalo da solo.

1. Vai in **Impostazioni > Marketplace**, seleziona **Sfoglia** e cerca `Phoenix MCP`.
2. Apri Phoenix MCP e seleziona **Installa**. Riavvia Home Assistant solo se te lo chiede.

**Installazione manuale**

1. Copia la cartella `custom_components/phoenix_mcp` nella cartella `custom_components` della directory di configurazione di Home Assistant.
2. Riavvia Home Assistant.

## Phoenix MCP Pro

Phoenix MCP Pro è una seconda edizione, che si aggiunge al Marketplace dal [suo collegamento GitHub](https://github.com/leecaochang/Phoenix-MCP-Pro). Aggiunge ciò che il Marketplace non consente, come modificare la configurazione YAML, i file e i file dei dispositivi ESPHome, e più riparazioni in Salute. Le chiavi la cui persona include capacità Pro le ricevono su Conferma, e ogni altra capacità Pro parte da Nega.

Pro sostituisce questa edizione. Il passaggio revoca le tue chiavi di accesso, rimuove i tuoi account dei provider di IA e cancella alcune impostazioni. I guardrail, le altre impostazioni, i registri e la cronologia delle modifiche restano. La pagina **Phoenix MCP Pro** della Guida spiega come passare a Pro e come tornare indietro.
<!-- ha-marketplace:exclude-end -->

## Per iniziare

Dopo l'installazione, seleziona questo pulsante per aggiungere Phoenix MCP a Home Assistant:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Oppure vai su **Impostazioni > Dispositivi e servizi > Aggiungi integrazione** e cerca **Phoenix MCP**. Completa la configurazione a un solo passaggio, poi apri il pannello **Phoenix MCP** nella barra laterale e scegli **Configura un agente**. Una procedura guidata ti accompagna nella creazione di una chiave di accesso, nella scelta di ciò che può fare e nel collegamento di Agent Chat o di un'app esterna.

## Problemi e commenti

Segnala i problemi su [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).
