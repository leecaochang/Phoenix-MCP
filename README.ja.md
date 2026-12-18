# Phoenix MCP

[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | **日本語** | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![動作中の Phoenix MCP](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP は、Home Assistant 向けの他の MCP サーバーとは異なる仕組みで動作します。フルアクセスで始まるのではなく、アクセス権なしで始まります。タスクごとにアクセスキーを作成し、そのキーは選択したツールとエンティティにのみアクセスできます。エージェントから見ると、アクセスできないエンティティは存在しないエンティティと区別がつきません。

ガードレールを使うと、アクセスキーの許可内容にかかわらず、エンティティ、デバイス、エリア、統合を確認必須、読み取り専用、またはすべてのエージェントから非表示にできます。エージェントは長期アクセストークン（LLAT）を必要としません。LLAT を渡すと、アカウントへのフルアクセスを与えることになるためです。

- 変更は事前にプレビューして承認でき、ほとんどの変更は元に戻せます。
- ツール呼び出しを最小限に抑えるよう設計されているため、複雑なクエリもより速く完了します。
- ESPHome、Zigbee、Matter、Z-Wave、Music Assistant のデバイスを管理できます。
- すべての操作はデフォルトで記録され、ログは分かりやすい会話形式で表示されます。
- お使いのプロバイダーの API キーを追加すれば、Home Assistant 内で自宅とチャットできます。外部アプリは不要です。
- OAuth ログインまたはアクセスキーでアプリを接続できます。Phoenix は、Claude Code、Codex、Grok Build などに対応した正確なセットアップコマンドを表示します。
- 判断プロバイダーを使うと、クラウドまたはローカルのモデルが簡単なコマンドを実行するため、メインの AI モデルの使用量を減らせます。
- Home Assistant 標準の音声エージェント、データ生成、画像生成、アシストツールプロバイダー、判断プロバイダーの各機能と連携し、お好みのモデルで Phoenix のセキュリティフレームワークをフルに活用できます。
- AI モデルの支援を受けて Home Assistant の包括的なヘルスチェックを実行でき、Phoenix が自分で、またはエージェント経由で修復を進められるようガイドします。

Phoenix MCP は Home Assistant 内で完結して動作し、別途デプロイするサービスは不要です。27 の API プロバイダーに対応しており、Ollama、llama.cpp、vLLM などのローカルサーバーも利用できます。パネルは 16 言語で利用できます。

ガイド付きセットアップにより、インストールから動作するエージェントまで数分で到達できます。その裏には、設定の読み取り、制御、作成を行う 178 個のツールがあります。パネルは使い慣れたウィンドウ型のインターフェースです。完全なドキュメントも組み込まれています。

## スクリーンショット

![アクセスキーウィンドウと権限ツリー](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

**アクセスキー**では、エージェントごとに専用のキーを用意します。**ペルソナ**を選び、**権限ツリー**でアクセスできる範囲を単一のエンティティまで指定します。

![ダッシュボードカードのプレビューが付いた承認リクエスト](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

**承認**では、ダッシュボードカードが追加される前にプレビューを確認します。この例ではエージェントがカードの追加を依頼しており、**承認**を選ぶまで何も変更されません。

![ダッシュボードの上に開いた Agent Chat](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** は Home Assistant のどこでも利用できます。この例ではカードを作成し、変更を加える前に承認を待っています。

![ヘルスチェックはシステムの問題をスキャンし、修復を支援します](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**ヘルスチェック**は、ローカルまたはクラウドの AI モデルにインストール内容を確認させ、改善案を提案させます。

## ドキュメント

インタラクティブなガイドが組み込まれています。**Phoenix MCP** パネルを開き、**ヘルプ**メニューから**ガイド**を選択してください。すべてのウィンドウと設定、権限、機能、セキュリティについて説明しています。作業中はガイドが選択内容に追従し、全文を検索できます。

<!-- ha-marketplace:exclude-start -->

## 動作要件

- Home Assistant 2026.11.0 以降。

## インストール

このボタンを選択すると、お使いの Home Assistant で Phoenix MCP が開きます:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

または、自分でインストールします。

1. **設定 > Marketplace** を開き、**ブラウズ** を選択して `Phoenix MCP` を検索します。
2. Phoenix MCP を開き、**インストール** を選択します。Home Assistant の再起動は、求められた場合にのみ行ってください。

**手動インストール**

1. `custom_components/phoenix_mcp` フォルダーを、Home Assistant の設定ディレクトリ内の `custom_components` フォルダーにコピーします。
2. Home Assistant を再起動します。

## Phoenix MCP Pro

Phoenix MCP Pro はもう一つのエディションで、[GitHubリンク](https://github.com/leecaochang/Phoenix-MCP-Pro)から Marketplace に追加します。YAML 設定、ファイル、ESPHome デバイスファイルの変更など、Marketplace では許可されない機能と、ヘルスチェックの追加の修復を備えています。Pro の機能を含むペルソナを使うキーには、それらの機能が確認に設定されて付与されます。その他の Pro の機能は、最初はアクセス拒否に設定されています。

Pro はこのエディションを置き換えます。切り替えると、アクセスキーは取り消され、AI プロバイダーアカウントは削除され、一部の設定が消去されます。ガードレール、その他の設定、ログ、変更履歴は残ります。切り替え方法と元に戻す方法は、ガイドの **Phoenix MCP Pro** ページで説明しています。
<!-- ha-marketplace:exclude-end -->

## はじめに

インストール後、このボタンを選択して Phoenix MCP を Home Assistant に追加します:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

または、**設定 > デバイスとサービス > 統合を追加**を開き、**Phoenix MCP** を検索します。一段階のセットアップを完了したら、サイドバーから **Phoenix MCP** パネルを開き、**エージェントを設定**を選択してください。ウィザードが、アクセスキーの作成、できることの選択、Agent Chat や外部アプリの接続を案内します。

## 問題の報告とフィードバック

問題は [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues) で報告してください。
