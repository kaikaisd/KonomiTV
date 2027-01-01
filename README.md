# 本フォクについて

このフォクは [本家 KonomiTV](https://github.com/tsukumijima/KonomiTV)と[ichigomoti](https://github.com/ichigomoti)をベースに、l3tnun様の[EPGStation](https://github.com/l3tnun/EPGStation)使用したのMirakurun録画ロジックをKononiTVに追加しました。

Telegram Bot を利用した録画完了通知機能を実装しました。録画完了時にサムネイル・番組情報・再生リンクを通知し、HTML テンプレートによるカスタマイズや設定のホットリロードにも対応しています。

ほとんどClaude Codeに作らせています(このREADME.mdも)、そのためバグも多くあります。インストールされる際はバックアップを取ることを強く推奨します。

なの、問題が発生しましたら、issueを呈してください。

作者の日本語レベルは有限ですので、できれば英語を説明してください。

何卒宜しくお願い致します。

## 追加機能の概要

### 1. Mirakurun バックエンドでの録画予約

EDCB を使わず、Mirakurun バックエンドのみで録画予約が行えるようになりました。

- **手動予約**: 番組表から番組を選択して録画予約を追加・編集・削除
- **予約一覧**: 予約済み番組の一覧表示（放送局・開始時刻・優先度・録画マージンを確認可能）
- **録画設定**: 優先度・録画開始/終了マージンをルールごとに個別設定
- **録画エンジン**: `server/app/recording/` に Mirakurun 向け録画ロジックを実装
  - 録画開始・停止・進捗管理をバックグラウンドで処理

### 2. キーワード自動予約（EPG 自動録画ルール）

キーワードや条件を指定して、マッチした番組を自動的に録画予約するルールエンジンを追加しました。

| 機能 | 説明 |
|------|------|
| **キーワード検索** | 番組名・説明文へのキーワード一致（正規表現・大小文字区別・タイトルのみ検索に対応） |
| **除外キーワード** | 指定キーワードを含む番組をルールから除外 |
| **チャンネルタイプ絞り込み** | 地デジ / BS / CS / CATV / SKY / BS4K から対象タイプを選択 |
| **ジャンル絞り込み** | ARIB 大分類ジャンルで対象番組を絞り込み（除外モードにも対応） |
| **曜日・時間帯指定** | 対象曜日と時間帯の範囲でフィルタリング（除外モードにも対応） |
| **放送種別フィルタ** | 無料放送のみ / 有料放送のみ / すべてから選択 |
| **番組長フィルタ** | 最短・最長番組長（分単位）で短すぎる/長すぎる番組を除外 |
| **重複タイトルチェック** | 同タイトルを再録画しないよう、チャンネル単位またはすべてのチャンネルで重複チェック |
| **プレビュー検索** | 保存前に条件に一致する番組を検索して件数・タイトルを確認 |
| **字幕・データ放送の録画設定** | 字幕・データ放送を録画するかどうかをルールごとに指定 |

- 番組表からルールを追加すると、番組名から話数やサブタイトルを除いたシリーズ名が、キーワードの初期値になります
- ルール一覧は有効 / 無効 / アーカイブに分けて表示し、ルールごとに追加された録画予約を展開して確認できます
- ルールから追加された録画予約には「ルール #ID」タグが付き、タグからルールへ移動できます
- 使わなくなったルールはアーカイブでき、「1クリックアーカイブ」で無効なルールをまとめてアーカイブできます

### 3. ストレージ使用量バー

ビデオページのホーム画面（録画番組一覧の上部）に、録画フォルダのディスク使用量をリアルタイムで表示するバーを追加しました。

- 録画フォルダをディスク単位にまとめて表示（同一ディスク上の複数フォルダは1エントリに集約）
- 使用量・合計容量・空き容量を人間が読みやすいサイズ形式（GB/TB）で表示
- 使用率に応じて色が変化: 通常（プライマリ）→ 75% 以上（警告黄）→ 90% 以上（エラー赤）
- `GET /api/videos/storage` エンドポイントから取得し、ページロード時に並行実行で取得

### 4. Cloudflare Access 連携

Cloudflare Access 環境向けの再認証・ログアウトボタンを複数箇所に追加しました。

- **マイページ**: CF Access 再認証・ログアウトボタン（セッション切れ時の再認証フロー対応）
- **視聴画面ナビ**: テレビ視聴・録画再生中にナビゲーションから直接 CF Access の再認証・ログアウトが可能
- **グローバルバナー**: CF Access セッション切れを検出した際に再認証を促すバナーを全画面に表示
- セッション切れの検出は `/cdn-cgi/access/get-identity` の HTTP ステータスで行い、`/cdn-cgi/access/logout` で Cloudflare Access のセッションを無効化

### 5. Docker によるコードチェック環境

開発環境の差異（OS・Python バージョン・Node.js バージョン）に関わらず、一貫したコードチェックを実行できる Docker ベースの環境を整備しました。

```bash
# 初回のみイメージをビルド
docker compose -f docker-compose.check.yaml build

# Python (ruff + pyright) と TypeScript/Vue (eslint + vue-tsc) を一括チェック
docker compose -f docker-compose.check.yaml run --rm check
```

- Python 側: `ruff` によるリントと `pyright` による型チェックを実行
- TypeScript/Vue 側: `eslint` によるリントと `vue-tsc` による型チェックを実行
- どちらかが失敗した場合は非ゼロの終了コードで終了し、CI 等でも利用可能
- ソースコードはホストからマウントされるため、変更後に毎回リビルドする必要はない

### 6. バッチエンコードキュー

Amatsukaze に着想を得た、録画ファイルのバッチトランスコード機能を追加しました。ナビゲーションの「エンコード」からアクセスできます。設定は 設定 → エンコード設定 から管理できます。

#### キュー管理

- **キュー管理**: 録画番組をエンコードキューに追加し、優先度順に自動処理
- **リアルタイム進捗表示**: SSE (Server-Sent Events) による進捗率のリアルタイム更新
- **タスク操作**: キャンセル・リトライ・削除・優先度変更をサポート
- **ステータス管理**: Pending (待機中) → Encoding (エンコード中) → Completed (完了) / Failed (失敗) / Cancelled (キャンセル)
- **サマリーダッシュボード**: ステータスごとの件数をカード形式で表示
- **コンテキストメニュー**: 録画番組一覧の右クリックメニューから直接エンコードキューに追加可能

#### エンコードプロファイル

Amatsukaze のプロファイルと同様に、用途別の設定セットを複数作成・管理できます。プロファイルはエンコードキューへの追加時に選択します。

| 設定項目 | 選択肢 |
|---------|--------|
| **エンコーダー** | FFmpeg / QSVEncC / NVEncC / VCEEncC / rkmppenc |
| **出力コンテナ形式** | MP4（汎用性最高）/ MKV（多コーデック・障害耐性）/ WebM（Web 向け VP9/AV1） |
| **映像コーデック** | H.264 / H.265 |
| **品質プリセット** | ultrafast〜veryslow（エンコーダー標準プリセット名） |
| **映像ビットレート** | 任意指定（例: `4000k`） |
| **音声ビットレート** | 任意指定（例: `192k`） |
| **CM 処理モード** | None（CM そのまま）/ Remove（CM 除去・本編のみ出力）/ SeparateOutput（本編と CM を別ファイルに分離） |
| **CM 映像ビットレート** | SeparateOutput 時の CM ファイル用ビットレート（省略時は映像ビットレートと同じ） |

#### CM 区間検出

- 録画ファイルのバックグラウンド解析時に CM 区間を自動検出し DB に保存
- `.chapter.txt` → join_logo_scp（ロゴ・シーンチェンジ・無音を併用した高精度な解析）→ FFmpeg の無音検出の順に、使える方法で検出
  - join_logo_scp による解析には専用ランタイム（Linux x64 のみ）が必要です。未導入の環境では FFmpeg の無音検出を使います
- 設定 → 全般の「録画番組の再生時に CM を自動でスキップする」を有効にすると、再生中に CM 区間を自動で飛ばします（デフォルト: オフ）
- CM 除去・分離出力は検出済み CM 区間を用いて `filter_complex trim` で実行
- 録画完了後に未解析の場合は、エンコード実行時にオンデマンドで検出

### 7. Telegram 録画完了通知

録画が完了したときに Telegram Bot 経由でサムネイル・番組情報・再生リンクを通知する機能を追加しました。

#### 基本機能

- 録画完了時にサムネイル画像（録画ファイルから自動生成）を添付して Telegram に通知
- 番組タイトル・チャンネル名・放送時刻・番組概要・録画サイズを通知メッセージに含める
- `telegram_base_url` を設定することで、通知に「再生」ボタン（インラインキーボード）を付与可能
- Mirakurun 録画・非 Mirakurun 録画（既存録画ファイルのメタデータ解析後）の両方に対応
- 通知音を鳴らさずに送信するサイレント通知に対応（`telegram_silent_notification`）

#### カスタムテンプレート

Telegram の **HTML モード**で送信されるメッセージ本文を自由にカスタマイズできます。

| 変数 | 内容 |
|------|------|
| `{title}` | 番組タイトル |
| `{channel}` | チャンネル名 |
| `{start_time}` | 放送開始時刻 |
| `{end_time}` | 放送終了時刻 |
| `{duration}` | 放送時間（分） |
| `{description}` | 番組概要 |
| `{file_size}` | 録画ファイルサイズ |

テンプレートは `<b>`, `<i>`, `<a href="...">` などの Telegram HTML タグを使用可能です。空欄の場合はデフォルト形式が使用されます。

#### テンプレートプレビュー

設定画面（設定 → 通知）の「テンプレートをプレビュー」ボタンから、保存前にサンプルデータで展開結果を確認できます。未知の変数名や括弧の不一致も事前に検出します。

#### config.yaml のホットリロード

`config.yaml` をエディタで直接編集した場合も、サーバーを再起動せずに設定が自動反映されます。

- `watchfiles` ライブラリによる非同期ファイル監視（`ConfigFileWatcher` クラス）
- ファイル変更検出後、約 1 秒以内にインメモリ設定が更新される
- UI 保存・手動編集の両方でホットリロードが機能する

### 8. シーズンアニメの一括予約

放送シーズン（3 か月）ごとのアニメの一覧から、録画したい作品を選んで自動予約ルールをまとめて作成できます。録画予約ページの「シーズンアニメ」からアクセスできます（Mirakurun バックエンド専用）。

- **作品一覧**: 冬・春・夏・秋のシーズンごとに、作品の画像・紹介文・声優（CV）・放送開始日を表示
- **一括予約**: 選んだ作品ごとに検索キーワードを編集し、録画するチャンネルを絞り込める。現在の番組表に一致する番組も予約前に確認可能
- **自動アーカイブ**: シーズンが終わって番組表から番組がなくなると、ルールを自動で無効化し、「2027年冬アニメ」などのタグごとのフォルダにアーカイブ。番組表に続きの放送がある間は有効なまま残す

作品情報は [Bangumi](https://bgm.tv/) から取得するため、サーバーから `api.bgm.tv` に接続できる必要があります。Bangumi アカウントは不要です。

### 9. 録画ファイルの自動バックアップ

録画が完了したファイルを、設定したバックアップ先へ自動でアップロードします。EDCB / Mirakurun のどちらで録画したファイルも対象です。

| 種類 | バックアップ先 |
|------|------|
| `WebDAV` | WebDAV サーバー（Nextcloud / ownCloud のチャンクアップロード、Synology DSM / Apache の再開可能なアップロード、Cloudflare Access のサービストークン認証に対応） |
| `Folder` | マウントした NAS の共有フォルダ・外付けディスク |
| `S3` / `Glacier` | Amazon S3 / S3 Glacier |
| `R2` | Cloudflare R2 |
| `B2` | Backblaze B2 |
| `GCSArchive` | Google Cloud Storage Archive |

- 複数のバックアップ先を設定でき、失敗した場合は間隔を空けて自動で再試行
- バックアップ先ごとに、同時アップロード数・速度の上限・録画中の一時停止・既存ファイルのスキップを設定可能
- **今すぐバックアップ**: 設定 → サーバーのメンテナンスから、次回の定期実行を待たずに開始。すべてのバックアップ先への保存が完了し、放送から一定日数（既定 90 日）が経った録画は、一覧を確認した上で KonomiTV から削除することも可能
- バックアップ先は、管理者アカウントでログインして設定 → サーバーから設定するか、`config.yaml` の `backup` に直接記述します（設定例は `config.example.yaml` を参照）

### 10. 録画品質の確認と録画サイズの削減

- **ドロップ警告**: 録画中にドロップ・エラー・スクランブルを集計し、問題のある録画には一覧で「ドロップあり」バッジを、視聴画面で警告を表示
- **ドロップの詳細**: 録画ファイル情報ダイアログで、映像・音声・字幕などストリームごとの件数を確認可能。集計結果は EDCB 互換の `.err` ファイルに保存し、EDCB で録画したファイルの `.err` も読み取り可能
- **字幕・データ放送を録画しない設定**: 不要なストリームを取り除いて保存し、録画ファイルのサイズを削減（Mirakurun バックエンド専用）。既定値は設定 → サーバーで、予約・ルールごとの設定は録画設定で変更可能

### 11. 追っかけ再生

録画中の番組を、録画の終了を待たずに最初から再生できます。

- ビデオページの「追っかけ再生」に、録画中の番組を一覧表示
- ライブ視聴中のチャンネルで番組を録画しているときは、録画の始まりから現在までのシークバーを表示。クリックした位置から追っかけ再生に切り替わる
- 追っかけ再生中は「ライブに戻る」で、録画しているチャンネルのライブ視聴に戻れる

### 12. ミニプレイヤー

視聴中に他のページへ移動しても、画面右下の小さなプレイヤーで再生を続けられます。番組表や録画一覧を見ながら視聴し、いつでも元の視聴画面に戻れます。

### 13. BS4K / BS8K（MMT/TLV）の直接再生

- **ライブ視聴**: Mirakurun から受け取った MMT/TLV をそのままブラウザへ配信し、再エンコードせずに元の解像度で視聴可能
- **録画再生**: 録画済みの MMT/TLV ファイル（`.mmts`）の番組情報の解析と再生に対応
- **データ放送**: BS4K / BS8K の HTML5 データ放送の表示に対応

### 14. Bangumi 連携

[Bangumi](https://bgm.tv/) アカウントと連携し、録画番組の視聴状況を反映できます。

- 録画番組を 90% 以上再生すると、対応する話数を視聴済みとして Bangumi に送信
- 録画番組と Bangumi の作品・話数は、連携したユーザーのコレクション（視聴中・視聴済み）をもとに自動で照合
- 設定 → Bangumi 連携から、個人アクセストークンを使って連携。トークンは暗号化してサーバーに保存

### 15. 録画番組の表示と管理

- **表示形式**: リスト / カード（画面幅に合わせる）/ カード（4 × 3）を切り替え可能
- **週間カレンダー**: 録画番組を曜日ごとに並べて表示
- **放送中シリーズ一覧**: 現在放送中のシリーズと、録画済みの話数をまとめて表示
- **チャンネルを選んで再解析**: 1 つの TS ファイルに複数のチャンネルが含まれる場合に、どのチャンネルとして解析するかを選択可能
- **トランスコード済みファイルへの差し替え**: 録画ファイルを同じ番組のトランスコード版に差し替えても、番組情報を保持

### 16. 複数端末での利用

- **視聴履歴のマージ**: 複数の端末で視聴しても、番組ごとに新しい方の再生位置を残す
- **端末ペアリング**: 文字入力が難しい端末を、別の端末でコードを入力して KonomiTV アカウントに連携するための承認ページ（`/pair/`）と API を追加

### 17. ログの自動整理

- サーバーログとアクセスログを日ごとに分割し、古いログを gzip で圧縮
- 保持期間を過ぎたログを自動で削除（サーバーログ 30 日 / アクセスログ・エンコーダーログ 7 日）

## 追加・拡張した API

### 録画予約関連（Mirakurun バックエンド）

| メソッド | パス | 説明 |
|---------|------|------|
| GET | `/api/recording/reservations` | 録画予約一覧取得 |
| POST | `/api/recording/reservations` | 録画予約追加 |
| PUT | `/api/recording/reservations/{reservation_id}` | 録画予約更新 |
| DELETE | `/api/recording/reservations/{reservation_id}` | 録画予約削除 |
| GET | `/api/recording/conditions` | 自動予約ルール一覧取得 |
| POST | `/api/recording/conditions` | 自動予約ルール追加 |
| PUT | `/api/recording/conditions/{reservation_condition_id}` | 自動予約ルール更新 |
| DELETE | `/api/recording/conditions/{reservation_condition_id}` | 自動予約ルール削除 |
| PUT | `/api/recording/conditions/{reservation_condition_id}/archive` | 自動予約ルールのアーカイブ |
| DELETE | `/api/recording/conditions/{reservation_condition_id}/archive` | 自動予約ルールのアーカイブ解除 |
| POST | `/api/recording/conditions/archive-disabled` | 無効な自動予約ルールの一括アーカイブ |
| GET | `/api/recording/anime-seasons/{year}/{season}` | シーズンアニメ一覧取得 |
| GET | `/api/recording/anime-seasons/subjects/{bangumi_subject_id}/casts` | シーズンアニメの声優一覧取得 |
| POST | `/api/recording/anime-seasons/{year}/{season}/rules` | 選択したシーズンアニメの自動予約ルールを一括作成 |
| POST | `/api/programs/search` | 番組検索（自動予約プレビュー・EDCB/Mirakurun 共通） |

### ストレージ関連

| メソッド | パス | 説明 |
|---------|------|------|
| GET | `/api/videos/storage` | 録画フォルダのディスク使用量取得（ディスク単位で重複排除） |

### エンコードキュー関連

| メソッド | パス | 説明 |
|---------|------|------|
| GET | `/api/encoding-tasks` | エンコードタスク一覧取得（ステータスフィルタ・ページネーション対応） |
| POST | `/api/encoding-tasks` | エンコードタスク追加 |
| GET | `/api/encoding-tasks/events` | SSE によるリアルタイム状態配信 |
| GET | `/api/encoding-tasks/{task_id}` | エンコードタスク取得 |
| PUT | `/api/encoding-tasks/{task_id}` | エンコードタスク更新（優先度変更・キャンセル） |
| DELETE | `/api/encoding-tasks/{task_id}` | エンコードタスク削除 |
| POST | `/api/encoding-tasks/{task_id}/retry` | エンコードタスクリトライ |
| GET | `/api/encoding-tasks/{task_id}/download` | エンコード済みファイルのダウンロード |

### バックアップ関連

| メソッド | パス | 説明 |
|---------|------|------|
| GET | `/api/maintenance/recording-backups` | バックアップ状況取得 |
| POST | `/api/maintenance/recording-backups/retry` | 失敗したバックアップの再試行 |
| GET | `/api/maintenance/recording-backups/cleanup-candidates` | 削除できるバックアップ済みの古い録画の一覧取得 |
| POST | `/api/maintenance/recording-backups/run` | バックアップの即時実行 |

### 録画番組・視聴関連

| メソッド | パス | 説明 |
|---------|------|------|
| GET | `/api/videos` | 録画番組一覧取得（チャンネル・ジャンル・録画状態・シリーズでの絞り込みと、1 ページの件数の指定を追加） |
| GET | `/api/videos/{video_id}/recording-errors` | 録画時のドロップの詳細取得 |
| GET | `/api/videos/{video_id}/available-channels` | 再解析で選択できるチャンネル一覧取得 |
| GET | `/api/streams/video/{video_id}/raw-mmts/mpegts` | 録画済み MMT/TLV ファイルの直接配信 |
| GET | `/api/settings/client/watched-history` | 視聴履歴取得 |
| PUT | `/api/settings/client/watched-history` | 視聴履歴更新（番組ごとにマージ） |

### Bangumi 連携関連

| メソッド | パス | 説明 |
|---------|------|------|
| POST | `/api/bangumi/auth` | 個人アクセストークンで連携 |
| POST | `/api/bangumi/videos/{video_id}/progress` | 録画番組の視聴進捗を送信 |
| DELETE | `/api/bangumi/logout` | 連携解除 |

### Telegram 通知関連

| メソッド | パス | 説明 |
|---------|------|------|
| POST | `/api/settings/notification/test` | テスト通知送信（Bot トークン・チャット ID の動作確認） |
| POST | `/api/settings/notification/validate-template` | 通知テンプレート検証・サンプルデータでのプレビュー生成 |


## 変更ファイル一覧

<details>
<summary>クリックで展開</summary>

### サーバー側 (Python)

| ファイル | 変更内容 |
|---------|---------|
| `server/app/config.py` | `ConfigFileWatcher` クラス追加・`ReadCurrentConfig()` バグ修正・`SaveConfig()` のインメモリ即時反映・`filename_format` 保存時 YAML 折り返し修正 |
| `server/app/app.py` | `ConfigFileWatcher` の起動・停止をサーバーライフサイクルに登録 |
| `server/app/utils/TelegramNotifier.py` | **[新規]** Telegram 通知送信クラス（サムネイル添付・HTML テンプレート対応） |
| `server/app/routers/SettingsRouter.py` | Telegram テスト通知 API・テンプレート検証 API の追加 |
| `config.example.yaml` | `telegram_notification_template`・エンコード設定セクションの追加とコメント整備 |
| `server/app/migrations/models/10_*.py` | **[新規]** Mirakurun 録画予約 DB マイグレーション |
| `server/app/models/MirakurunReservation.py` | **[新規]** Mirakurun 録画予約モデル |
| `server/app/models/MirakurunRecordingRule.py` | **[新規]** キーワード自動予約ルールモデル |
| `server/app/recording/` | **[新規]** Mirakurun 録画エンジン（予約管理・録画開始/停止） |
| `server/app/models/EncodingTask.py` | **[新規]** バッチエンコードタスク DB モデル |
| `server/app/encoding/EncodingQueueManager.py` | **[新規]** エンコードキューマネージャー（プロファイル管理・CM 処理・SeparateOutput 対応） |
| `server/app/routers/EncodingTasksRouter.py` | **[新規]** エンコードタスク CRUD + SSE API |
| `server/app/migrations/models/12_*.py` | **[新規]** エンコードタスク DB マイグレーション |
| `server/app/migrations/models/13_*.py` | **[新規]** エンコードプロファイル設定 DB マイグレーション |
| `server/app/migrations/models/14_*.py` | **[新規]** CM処理モード拡張 DB マイグレーション |
| `server/app/routers/ReservationsRouter.py` | Mirakurun 録画予約 CRUD API の追加 |
| `server/app/routers/ReservationConditionsRouter.py` | **[新規]** 自動予約ルール CRUD API |
| `server/app/routers/ProgramsRouter.py` | 番組検索 API に Mirakurun バックエンド対応を追加 |
| `server/app/routers/VideosRouter.py` | `GET /api/videos/storage` エンドポイントを追加（ディスク単位重複排除・使用量集計）|
| `server/app/schemas.py` | `FolderStorageInfo`・`StorageInfo`・エンコードプロファイル関連スキーマを追加 |
| `server/app/metadata/CMSectionsDetector.py` | FFmpeg 音声エネルギー解析による CM 検出・`save(update_fields)` によるレースコンディション修正 |
| `server/app/metadata/ThumbnailGenerator.py` | `save(update_fields)` によるレースコンディション修正 |
| `server/app/metadata/RecordedScanTask.py` | 録画中視聴時の解析スキップ競合バグを修正 |
| `server/app/routers/AnimeSeasonsRouter.py` | **[新規]** シーズンアニメ一覧・一括予約 API |
| `server/app/utils/SeasonalAnimeClient.py` | **[新規]** Bangumi からシーズンアニメと声優の情報を取得するクライアント |
| `server/app/models/SeasonalAnimeRule.py` | **[新規]** 自動予約ルールと放送シーズンの紐付けモデル |
| `server/app/models/ReservationConditionArchive.py` | **[新規]** 自動予約ルールのアーカイブ状態モデル |
| `server/app/recording/TSRecordingProcessor.py` | **[新規]** ドロップの集計と、字幕・データ放送の除去 |
| `server/app/backup/` | **[新規]** 録画ファイルの自動バックアップ |
| `server/app/streams/RecordingPlaybackTracker.py` | **[新規]** 追っかけ再生の再生可能範囲の管理 |
| `server/app/metadata/CMAnalyzer.py` | **[新規]** join_logo_scp による CM 区間解析 |
| `server/app/metadata/MMTSInfoAnalyzer.py` | **[新規]** MMT/TLV 録画ファイルの番組情報解析 |
| `server/app/utils/BangumiClient.py` | **[新規]** Bangumi 連携クライアント |
| `server/app/models/DeviceAuth.py` | **[新規]** 端末ペアリングのモデル |
| `server/app/utils/LogRotation.py` | **[新規]** ログの日次分割・圧縮・削除 |

### クライアント側 (TypeScript / Vue)

| ファイル | 変更内容 |
|---------|---------|
| `client/src/components/Reservations/ReservationConditionEditDialog.vue` | **[新規]** キーワード自動予約ルール編集ダイアログ（チャンネル・ジャンル・曜日・プレビュー対応） |
| `client/src/components/Reservations/ReservationRecordingSettings.vue` | 録画設定コンポーネントの拡張 |
| `client/src/views/Videos/Home.vue` | ストレージ使用量バーを追加（使用率に応じた警告色変化） |
| `client/src/services/Videos.ts` | `IFolderStorageInfo`・`IStorageInfo` インターフェースと `fetchStorageInfo()` を追加 |
| `client/src/views/Settings/Notification.vue` | **[新規]** Telegram 通知設定ページ（テンプレートプレビュー UI 含む） |
| `client/src/views/Settings/Encoding.vue` | **[新規]** エンコード設定ページ（プロファイル追加・編集・削除 UI） |
| `client/src/views/Settings/Base.vue` | エンコード設定へのナビゲーションリンクを追加 |
| `client/src/services/Settings.ts` | `validateTelegramTemplate()` メソッド追加・通知設定・エンコード設定フィールドの追加 |
| `client/src/services/Reservations.ts` | 録画予約 API クライアント |
| `client/src/services/ReservationConditions.ts` | 自動予約ルール API クライアント |
| `client/src/services/EncodingTasks.ts` | **[新規]** エンコードタスク API クライアント |
| `client/src/views/Encoding/Home.vue` | **[新規]** エンコードキュー表示ページ（SSE リアルタイム更新・プロファイル選択ダイアログ） |
| `client/src/components/Navigation.vue` | 予約メニュー項目・エンコードメニュー項目の追加 |
| `client/src/components/Watch/Navigation.vue` | 視聴画面に CF Access 再認証・ログアウトボタンを追加 |
| `client/src/components/Videos/RecordedProgram.vue` | コンテキストメニューに「エンコードキューに追加」を追加 |
| `client/src/router/index.ts` | エンコードキュー・エンコード設定ページのルート追加 |
| `client/src/stores/VersionStore.ts` | バージョン情報ストアの更新 |
| `client/src/views/Reservations/AnimeSeasons.vue` | **[新規]** シーズンアニメ一覧・一括予約ページ |
| `client/src/views/Reservations/ReservationConditions.vue` | ルールの状態別表示・シーズンごとのアーカイブフォルダ・1クリックアーカイブ |
| `client/src/components/Settings/BackupTargetSettings.vue` | **[新規]** バックアップ先の設定フォーム |
| `client/src/components/Watch/MiniPlayer.vue` | **[新規]** ミニプレイヤーの操作 UI |
| `client/src/components/Watch/ChasePlaybackBar.vue` | **[新規]** ライブ視聴画面の追っかけ再生シークバー |
| `client/src/services/player/managers/RecordedCMSkipManager.ts` | **[新規]** CM 自動スキップ |
| `client/src/services/player/managers/TLVDataBroadcastingManager.ts` | **[新規]** BS4K / BS8K のデータ放送表示 |
| `client/src/views/Videos/Recording.vue` | **[新規]** 追っかけ再生できる録画中番組の一覧ページ |
| `client/src/views/Videos/WeekKanban.vue` | **[新規]** 録画番組の週間カレンダー |
| `client/src/views/Series/OnAir.vue` | **[新規]** 放送中シリーズ一覧ページ |
| `client/src/views/Settings/Bangumi.vue` | **[新規]** Bangumi 連携設定ページ |
| `client/src/views/Pair.vue` | **[新規]** 端末ペアリングの承認ページ |

</details>

 ---
# KonomiTV Custom Fork

[本家 KonomiTV](https://github.com/tsukumijima/KonomiTV) をベースに、シリーズ管理機能の大幅拡張・キャプチャギャラリー・ログイン必須設定など、いくつかのカスタム機能を追加したフォークです。

9割以上をClaude Codeに作らせています(このRead.mdも)、そのためバグも多くあります。インストールされる際はバックアップを取ることを強く推奨します。

> **本家 KonomiTV について**: いろいろな場所とデバイスでテレビと録画を快適に見れる、モダンな Web ベースのソフトウェアです。
> 開発者: [tsukumijima](https://github.com/tsukumijima) / ライセンス: MIT

---

## 追加機能の概要

### 1. シリーズ自動グルーピング

録画番組のメタデータが解析されると、番組タイトルを自動解析してシリーズ（番組グループ）を自動的に作成します。

- **SeriesIndexer**: 番組タイトルから作品名・話数・サブタイトルを高精度に抽出するパーサー
  - 「〇〇 第3話」「〇〇 #03 サブタイトル」「〇〇（5）」など多様なフォーマットに対応
  - 半角/全角・括弧の揺れなども正規化して正確にグルーピング
- **自動シリーズ作成**: 録画スキャン時に同一作品の番組を自動的にシリーズにまとめる
- **放送期間ごとの整理**: 同じシリーズでもチャンネルや放送期間が異なる場合は別ブロックとして表示

### 2. シリーズ手動管理

自動グルーピングで完全にまとめきれない場合に、手動でシリーズを整理できます。

| 機能 | 説明 |
|------|------|
| **シリーズ作成** | 任意の名前で空のシリーズを新規作成 |
| **シリーズ名変更** | 既存シリーズのタイトルを編集 |
| **番組追加** | 検索して任意の録画番組をシリーズに追加 |
| **番組除外** | シリーズから個別の番組を除外（録画自体は削除されない） |
| **シリーズ削除** | シリーズを削除（紐付け解除のみ、録画番組は残る） |

- 手動で編集したシリーズには `is_series_manually_edited` フラグが自動的にセットされ、次回の自動スキャンで上書きされることを防ぎます。

### 3. シリーズ結合（マージ）

分かれてしまったシリーズ同士を1つに統合できます。

- シリーズ詳細画面のマージボタンから、マージ先シリーズを検索して選択
- マージ元の全録画番組がマージ先に移動し、マージ元シリーズは自動削除
- マージ先シリーズに自動遷移

### 4. キャプチャギャラリー

テレビ視聴中・録画再生中にキャプチャした画像を一覧・検索・整理できるギャラリー機能を追加しました。

#### ギャラリー画面

- **グリッド表示**: デスクトップ 4列 / タブレット 3列 / スマートフォン 2列のレスポンシブレイアウト
- **ソート**: 新しい順 / 古い順の切り替え
- **検索**: ファイル名・番組タイトル・チャンネル名で横断検索
- **ライトボックス**: サムネイルクリックで拡大表示、メタデータ（画像サイズ・ファイルサイズ・撮影日時）も確認可能
- **ページネーション**: 1ページ36件ずつ表示

#### フォルダ管理

キャプチャを仮想フォルダで整理できます（ファイルの物理的な移動は行わず、DB 上のブックマークで管理）。

| 機能 | 説明 |
|------|------|
| **フォルダ作成** | 任意の名前でフォルダを新規作成 |
| **フォルダ名変更** | 右クリックメニューからフォルダ名を編集 |
| **フォルダ削除** | フォルダを削除（キャプチャ画像自体は残る） |
| **キャプチャ追加** | ギャラリーからキャプチャをフォルダに追加（複数選択対応） |
| **キャプチャ除外** | フォルダからキャプチャを除外（画像自体は削除されない） |
| **複数フォルダ所属** | 1つのキャプチャを複数のフォルダに入れられる（タグのような運用が可能） |

#### 一括操作

- 右クリックで選択モードに入り、複数キャプチャを一括選択
- 選択したキャプチャをまとめてフォルダに追加・フォルダから除外・削除

#### キャプチャ設定

設定画面（設定 → キャプチャ）から以下を設定可能:

- **保存モード**: ブラウザダウンロード / サーバーアップロード / 両方
- **字幕合成モード**: 映像のみ / 字幕合成 / 両方
- **ファイル名パターン**: TVTest 互換マクロ展開（`%date%`, `%channel-name%`, `%event-name%` など）
- **クリップボードコピー**: キャプチャ時にクリップボードにもコピー

#### EXIF メタデータ

キャプチャ画像の EXIF に番組情報（タイトル・チャンネル・放送日時・字幕テキストなど）が JSON 形式で埋め込まれます。ギャラリーでの検索やメタデータ表示に活用されます。

### 5. ログイン必須設定

KonomiTV にアクセスする際にログインを必須にするサーバー設定を追加しました。

- **設定画面**: サーバー設定 → 「ログインを必須にする」スイッチで ON/OFF
- **動作**: 有効時、未ログインユーザーはすべてのページでログイン画面にリダイレクトされる
- **リダイレクト対応**: ログイン後、元々アクセスしようとしていたページに自動的に戻る

### 6. テーマ機能（ライト/ダークモード・アクセントカラー）

設定画面からテーマモードとアクセントカラーを切り替えられるようになりました。

#### テーマモード
- **ダークモード**（デフォルト）: 本家と同じダークテーマ
- **ライトモード**: 背景色がニュートラルな白色（`#f5f5f5`）のライトテーマ
  - サイドバー・ナビゲーションのアクティブ項目がテーマ色に合わせて自動的に変化
  - ヘッダーの KonomiTV ロゴがライトモード用の暗色テキストに自動切り替え
  - 録画番組サムネイルのステータスバッジ（「メタデータ解析中」等）がテーマに合わせた文字色で表示

#### アクセントカラー
9種類のプリセットカラーから UI 全体のアクセントカラーを変更できます:

ピンク（デフォルト）/ レッド / オレンジ / アンバー / グリーン / ティール / ブルー / インディゴ / パープル

### 7. モバイルレスポンシブ対応

シリーズ一覧・シリーズ詳細画面をスマートフォン縦画面で快適に使えるようにレイアウトを最適化しました。

- **シリーズ詳細**: タイトルとアクションボタンが2行に分かれて表示、エピソード件数も画面内に収まる
- **シリーズ一覧**: タイトル行とアクション行が2段に折り返し、「シリーズ一覧」テキストが改行されない

---

## 追加・拡張した API

### シリーズ関連

| メソッド | パス | 説明 |
|---------|------|------|
| GET | `/api/series` | シリーズ一覧取得（ソート・ページネーション対応） |
| GET | `/api/series/{series_id}` | シリーズ詳細取得 |
| GET | `/api/series/search` | シリーズ検索 |
| GET | `/api/series/on-air` | 放送中シリーズ一覧取得 |
| POST | `/api/series` | シリーズ新規作成 |
| PUT | `/api/series/{series_id}` | シリーズ名変更 |
| DELETE | `/api/series/{series_id}` | シリーズ削除 |
| POST | `/api/series/{series_id}/programs/{program_id}` | シリーズに番組追加 |
| DELETE | `/api/series/{series_id}/programs/{program_id}` | シリーズから番組除外 |
| POST | `/api/series/{source_id}/merge/{target_id}` | シリーズ結合（source → target） |

### キャプチャギャラリー関連

| メソッド | パス | 説明 |
|---------|------|------|
| GET | `/api/captures` | キャプチャ一覧取得（ソート・ページネーション・検索対応） |
| GET | `/api/captures/{filename}` | キャプチャ画像取得（サムネイル生成対応） |
| POST | `/api/captures` | キャプチャ画像アップロード |
| DELETE | `/api/captures/{filename}` | キャプチャ画像削除 |
| GET | `/api/captures/folders` | フォルダ一覧取得 |
| POST | `/api/captures/folders` | フォルダ新規作成 |
| PUT | `/api/captures/folders/{folder_id}` | フォルダ名変更・並び順変更 |
| DELETE | `/api/captures/folders/{folder_id}` | フォルダ削除（画像は残る） |
| GET | `/api/captures/folders/{folder_id}/captures` | フォルダ内キャプチャ一覧取得 |
| POST | `/api/captures/folders/{folder_id}/captures` | フォルダにキャプチャ追加 |
| DELETE | `/api/captures/folders/{folder_id}/captures` | フォルダからキャプチャ除外 |

---

## 変更ファイル一覧

<details>
<summary>クリックで展開</summary>

### サーバー側 (Python)

| ファイル | 変更内容 |
|---------|---------|
| `server/app/config.py` | `require_login` 設定フィールドの追加 |
| `server/app/metadata/SeriesIndexer.py` | **[新規]** 番組タイトルを解析してシリーズへ関連付けるクラス |
| `server/app/metadata/RecordedScanTask.py` | シリーズ自動グルーピングロジックの追加 |
| `server/app/models/Series.py` | シリーズモデルの拡張 |
| `server/app/models/SeriesBroadcastPeriod.py` | 放送期間モデルの拡張 |
| `server/app/models/RecordedProgram.py` | `is_series_manually_edited` フラグ追加 |
| `server/app/routers/SeriesRouter.py` | シリーズ CRUD + マージ API の追加 |
| `server/app/routers/CapturesRouter.py` | キャプチャギャラリー API の拡張（フォルダ CRUD・検索・サムネイル） |
| `server/app/models/CaptureFolder.py` | **[新規]** キャプチャフォルダモデル |
| `server/app/models/CaptureBookmark.py` | **[新規]** キャプチャブックマーク（フォルダ紐付け）モデル |
| `server/app/schemas.py` | シリーズ・キャプチャ関連スキーマの追加 |
| `server/app/migrations/models/8_*.py` | **[新規]** シリーズ関連 DB マイグレーション |
| `server/app/migrations/models/9_*.py` | **[新規]** 追加マイグレーション |

### クライアント側 (TypeScript / Vue)

| ファイル | 変更内容 |
|---------|---------|
| `client/src/views/Videos/Series.vue` | **[新規]** シリーズ一覧ページ |
| `client/src/views/Videos/SeriesDetail.vue` | **[新規]** シリーズ詳細ページ (編集・マージ UI 含む) |
| `client/src/views/Captures.vue` | **[新規]** キャプチャギャラリーページ（一覧・検索・フォルダ・ライトボックス） |
| `client/src/views/Settings/Capture.vue` | **[新規]** キャプチャ設定ページ |
| `client/src/services/Captures.ts` | キャプチャ API クライアント（アップロード・フォルダ CRUD） |
| `client/src/services/Series.ts` | シリーズ API クライアント (CRUD + マージ) |
| `client/src/services/Settings.ts` | `require_login` フィールド追加 |
| `client/src/views/Settings/General.vue` | テーマモード・アクセントカラー設定 UI の追加 |
| `client/src/views/Settings/Server.vue` | ログイン必須設定の v-switch 追加 |
| `client/src/services/player/managers/CaptureManager.ts` | EXIF メタデータ埋め込み・サーバーアップロード対応 |
| `client/src/plugins/vuetify.ts` | ライトテーマ定義・アクセントカラープリセット・動的テーマ切り替え関数 |
| `client/src/stores/SettingsStore.ts` | テーマモード・アクセントカラー設定フィールドの追加 |
| `client/src/main.ts` | テーマ初期化・設定変更時のテーマ即時反映 |
| `client/src/components/HeaderBar.vue` | テーマに応じたロゴ画像の動的切り替え |
| `client/src/components/SPHeaderBar.vue` | テーマに応じたロゴ画像の動的切り替え |
| `client/src/components/Navigation.vue` | サイドバーのアクティブ項目色をテーマ対応に変更 |
| `client/src/components/Videos/RecordedProgram.vue` | サムネイルバッジのテキスト色をテーマ対応に変更 |
| `client/src/App.vue` | テキスト選択色をテーマ変数に変更 |
| `client/public/assets/images/logo-light.svg` | **[新規]** ライトモード用ロゴ画像 |
| `client/src/router/index.ts` | キャプチャギャラリールート追加・ログイン必須 `beforeEach` ガード追加 |
| `client/src/views/Login.vue` | リダイレクト対応 |
| `client/src/components/Videos/RecordedProgramList.vue` | シリーズ向け表示対応 |

</details>

---

## ライセンス

本家 KonomiTV と同じく [MIT License](License.txt) です。

Copyright (c) 2021-2026 [tsukumijima](https://github.com/tsukumijima) (本家)
カスタム機能の追加: [ichigomoti](https://github.com/ichigomoti)
