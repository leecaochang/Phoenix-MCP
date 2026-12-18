# Phoenix MCP

[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | **Français** | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP en action](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP fonctionne autrement que les autres serveurs MCP pour Home Assistant. Au lieu de démarrer avec un accès complet, il démarre sans aucun accès. Vous créez une clé d’accès pour chaque tâche, et cette clé ne peut atteindre que les outils et les entités que vous choisissez. Pour un agent, une entité inaccessible a le même aspect qu’une entité qui n’existe pas.

Les garde-fous peuvent exiger une confirmation pour une entité, un appareil, une pièce ou une intégration, les mettre en lecture seule ou les masquer à tous les agents, quoi que permette une clé d’accès. Les agents n’ont jamais besoin d’un jeton d’accès longue durée (LLAT), qui leur donnerait un accès complet à votre compte.

- Les modifications peuvent être prévisualisées et approuvées au préalable, et la plupart peuvent être annulées.
- Conçu pour réduire au minimum les appels d’outils, afin que les requêtes complexes se terminent plus vite.
- Gérez les appareils ESPHome, Zigbee, Matter, Z-Wave et Music Assistant.
- Chaque opération est consignée par défaut, et les journaux sont présentés dans un format conversationnel facile à suivre.
- Ajoutez la clé API de votre fournisseur et discutez avec votre maison dans Home Assistant. Aucune application externe n’est nécessaire.
- Connectez vos applications avec une connexion OAuth ou une clé d’accès. Phoenix affiche la commande de configuration exacte pour Claude Code, Codex, Grok Build et d’autres.
- Un fournisseur de décisions permet à un modèle cloud ou local d’exécuter des commandes simples, ce qui sollicite moins votre modèle d’IA principal.
- Intégrez-vous aux fonctions propres à Home Assistant (Agent vocal, Génération de données, Génération d’images, Fournisseur d’outils Assist et fournisseur de décisions) pour qu’elles bénéficient de tout le cadre de sécurité de Phoenix avec le modèle de votre choix.
- Effectuez un audit de santé complet de Home Assistant avec l’aide de votre modèle d’IA, et Phoenix vous guidera pour gérer les réparations vous-même ou via un agent.

Phoenix MCP s’exécute entièrement dans Home Assistant, sans service séparé à déployer. Il fonctionne avec 27 fournisseurs d’API, y compris des serveurs locaux comme Ollama, llama.cpp et vLLM, et le panneau est disponible en 16 langues.

Une configuration guidée vous mène de l’installation à un agent opérationnel en quelques minutes. Derrière elle, 178 outils permettent de lire, de contrôler et de rédiger votre configuration. Le panneau utilise une interface à fenêtres familière. La documentation complète est intégrée.

## Captures d’écran

![Fenêtre Clés d’accès avec l’Arbre des autorisations](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

Dans **Clés d’accès**, chaque agent possède sa propre clé. Choisissez une **Personnalité**, puis utilisez l’**Arbre des autorisations** pour décider ce qu’il peut atteindre, jusqu’à une seule entité.

![Demande d’approbation avec l’aperçu d’une carte de tableau de bord](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

Dans **Approbations**, vous prévisualisez une carte de tableau de bord avant son ajout. Ici, un agent a demandé d’en ajouter une, et rien ne change tant que vous n’avez pas choisi **Approuver**.

![Agent Chat ouvert par-dessus un tableau de bord](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** est disponible partout dans Home Assistant. Ici, il crée une carte, puis attend votre approbation avant de modifier quoi que ce soit.

![Le Bilan de santé analyse votre système à la recherche de problèmes et vous aide à les réparer](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Santé** demande à votre modèle d’IA, local ou dans le cloud, d’examiner votre installation et de proposer des améliorations.

## Documentation

Un guide interactif est intégré : ouvrez le panneau **Phoenix MCP** et choisissez **Guide** dans le menu **Aide**. Il explique chaque fenêtre et chaque paramètre, les autorisations, les capacités et la sécurité. Pendant que vous travaillez, le Guide suit votre sélection, et vous pouvez y effectuer des recherches.

<!-- ha-marketplace:exclude-start -->

## Prérequis

- Home Assistant 2026.11.0 ou version ultérieure.

## Installation

Sélectionnez ce bouton pour ouvrir Phoenix MCP dans votre Home Assistant :

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Ou installez-le vous-même.

1. Accédez à **Paramètres > Marketplace**, sélectionnez **Parcourir** et recherchez `Phoenix MCP`.
2. Ouvrez Phoenix MCP et sélectionnez **Installer**. Redémarrez Home Assistant uniquement s’il vous le demande.

**Installation manuelle**

1. Copiez le dossier `custom_components/phoenix_mcp` dans le dossier `custom_components` du répertoire de configuration de Home Assistant.
2. Redémarrez Home Assistant.

## Phoenix MCP Pro

Phoenix MCP Pro est une deuxième édition, que vous ajoutez au Marketplace depuis [son lien GitHub](https://github.com/leecaochang/Phoenix-MCP-Pro). Elle ajoute ce que le Marketplace n’autorise pas, comme la modification de votre configuration YAML, de fichiers et des fichiers d’appareils ESPHome, ainsi que davantage de correctifs dans Santé. Les clés dont la personnalité inclut des capacités Pro les reçoivent sur Confirmer, et toute autre capacité Pro démarre sur Refuser.

Pro remplace cette édition. Le passage à Pro révoque vos clés d’accès, retire vos comptes de fournisseurs d’IA et efface certains paramètres. Les garde-fous, les autres paramètres, les journaux et l’historique des modifications sont conservés. La page **Phoenix MCP Pro** du Guide explique comment passer à Pro et comment revenir en arrière.
<!-- ha-marketplace:exclude-end -->

## Premiers pas

Après l’installation, sélectionnez ce bouton pour ajouter Phoenix MCP à Home Assistant :

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Ou accédez à **Paramètres > Appareils et services > Ajouter une intégration** et recherchez **Phoenix MCP**. Terminez la configuration en une étape, puis ouvrez le panneau **Phoenix MCP** dans la barre latérale et choisissez **Configurer un agent**. Un assistant vous guide pour créer une clé d’accès, choisir ce qu’elle peut faire et connecter Agent Chat ou une application externe.

## Problèmes et retours

Signalez les problèmes sur [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).
