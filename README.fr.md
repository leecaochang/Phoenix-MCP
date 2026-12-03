# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | **Français** | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP en action](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP fonctionne autrement que les autres serveurs MCP pour Home Assistant. Au lieu de démarrer avec un accès complet, il démarre sans aucun accès. Vous créez une clé d’accès pour chaque tâche, et cette clé ne peut atteindre que les outils et les entités que vous choisissez. Pour un agent, une entité inaccessible a le même aspect qu’une entité qui n’existe pas.

Une couche de sécurité supplémentaire, [MESA](https://github.com/leecaochang/mesa-core), peut exiger une confirmation pour une entité ou la rendre interdite, quoi que permette une clé d’accès. Les agents n’ont jamais besoin d’un jeton d’accès longue durée (LLAT), qui leur donnerait un accès complet à votre compte.

- Les modifications peuvent être prévisualisées et approuvées au préalable, et la plupart peuvent être annulées.
- Conçu pour réduire au minimum les appels d’outils, afin que les requêtes complexes se terminent plus vite.
- Gérez les appareils ESPHome, Zigbee, Matter, Z-Wave et Music Assistant.
- Chaque opération est consignée par défaut, et les journaux sont présentés dans un format conversationnel facile à suivre.
- Ajoutez la clé API de votre fournisseur et discutez avec votre maison dans Home Assistant. Aucune application externe n’est nécessaire.
- Connectez vos applications avec une connexion OAuth ou une clé d’accès. Phoenix affiche la commande de configuration exacte pour Claude Code, Codex, Cursor et d’autres.
- Un fournisseur de décisions permet à un modèle cloud ou local d’exécuter des commandes simples, ce qui sollicite moins votre modèle d’IA principal.
- Intégrez-vous aux fonctions propres à Home Assistant (Agent vocal, Génération de données, Génération d’images, Fournisseur d’outils Assist et fournisseur de décisions) pour qu’elles bénéficient de tout le cadre de sécurité de Phoenix avec le modèle de votre choix.
- Effectuez un audit de santé complet de Home Assistant avec l’aide de votre modèle d’IA, et Phoenix vous guidera pour gérer les réparations vous-même ou via un agent.

Phoenix MCP s’exécute entièrement dans Home Assistant, sans service séparé à déployer. Il fonctionne avec 26 fournisseurs d’API, y compris des serveurs locaux comme Ollama, llama.cpp et vLLM, et le panneau est disponible en 16 langues.

Une configuration guidée vous mène de l’installation à un agent opérationnel en quelques minutes. Derrière elle, 184 outils permettent de lire, de contrôler et de rédiger votre configuration. Le panneau utilise une interface à fenêtres familière. La documentation complète est intégrée.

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

Un guide interactif est intégré : ouvrez le panneau **Phoenix MCP** et choisissez **Guide** dans le menu **Aide**. Il explique chaque fenêtre et chaque paramètre, les autorisations, les capacités et la sécurité. Pendant que vous travaillez, le Guide suit votre sélection, et vous pouvez y effectuer des recherches.

<!-- ha-marketplace:exclude-start -->

## Prérequis

- Home Assistant 2026.7.0 ou version ultérieure.

## Installation

Sélectionnez ce bouton pour ouvrir Phoenix MCP dans votre Home Assistant :

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Ou installez-le vous-même.

**Home Assistant 2026.11 ou version ultérieure**

1. Accédez à **Paramètres > Marketplace**, sélectionnez **Parcourir** et recherchez `Phoenix MCP`.
2. Ouvrez Phoenix MCP et sélectionnez **Installer**. Redémarrez Home Assistant uniquement s’il vous le demande.

**Home Assistant 2026.7 à 2026.10**

1. Ouvrez HACS et recherchez `Phoenix MCP`.
2. Ouvrez Phoenix MCP et sélectionnez **Télécharger**.
3. Redémarrez Home Assistant.

**Installation manuelle**

1. Copiez le dossier `custom_components/phoenix_mcp` dans le dossier `custom_components` du répertoire de configuration de Home Assistant.
2. Redémarrez Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Premiers pas

Après l’installation, sélectionnez ce bouton pour ajouter Phoenix MCP à Home Assistant :

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Ou accédez à **Paramètres > Appareils et services > Ajouter une intégration** et recherchez **Phoenix MCP**. Terminez la configuration en une étape, puis ouvrez le panneau **Phoenix MCP** dans la barre latérale et choisissez **Configurer un agent**. Un assistant vous guide pour créer une clé d’accès, choisir ce qu’elle peut faire et connecter Agent Chat ou une application externe.

## Problèmes et retours

Signalez les problèmes sur [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Avis sur la prise en charge future

Phoenix MCP v2.3.0 est la dernière version compatible avec Home Assistant 2026.7 à 2026.10. La prochaine version de Phoenix exigera Home Assistant 2026.11.0 ou version ultérieure.

- **Sur Home Assistant 2026.11 ou version ultérieure :** vous n’avez rien à faire.
- **Sur Home Assistant 2026.7 à 2026.10 :** vous pouvez continuer à utiliser la version 2.3.x, mais pour continuer à recevoir les mises à jour et les correctifs de sécurité de Phoenix MCP, mettez Home Assistant à jour vers la version 2026.11 ou ultérieure.
<!-- ha-marketplace:exclude-end -->
