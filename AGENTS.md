# AGENTS.md

## プロジェクト固有の注意事項

- yarn や poetry はそれぞれ `client/` と `server/` のディレクトリに移動した状態で実行してください。ルートディレクトリにはパッケージ管理系のファイルは一切配置していません。
- `client/` の `yarn install` では `preinstall` フックで `scripts/ensure-git-deps.cjs` が自動実行される。これは yarn v1 が git 依存を「パッケージ名 @ version」でキャッシュする仕様上、同じ version を名乗る別リポジトリ/別コミットのフォーク (例: `makeding/DPlayer#4f5f7892` と `tsukumijima/DPlayer#v1.32.8` はどちらも 1.32.8) がキャッシュ衝突し、誤った内容がインストールされる問題を防ぐためのもの。`package.json` の `github:` 依存とキャッシュの解決先を突き合わせ、食い違うキャッシュだけを削除して再取得させる (正しい/空のキャッシュでは何もしない)。**この仕組みを削除すると TLV 再生の破損などが再発しうるため、安易に消さないこと。**
- バージョンを上げる際は、ユーザーの確認を得た後、以下の5ファイルのバージョンを揃えて更新する:
  - `server/app/constants.py` の `VERSION` (例: `'0.13.7.mirakurun'`)
  - `client/package.json` の `"version"` (例: `"0.13.7.mirakurun"`)
  - `server/pyproject.toml` の `version` (例: `"0.13.7+mirakurun"`)
  - `installer/KonomiTV-Installer.py` の `TARGET_VERSION` (例: `'0.13.7.mirakurun'`)
  - `installer/pyproject.toml` の `version` (例: `"0.13.7+mirakurun"`)
  - pyproject.toml の2ファイルのみ、PEP 440 に従い `+mirakurun` 形式になる点に注意する
  - バージョンアップのコミット後、必ず同じバージョン番号で git tag を打ち、タグも push する:
    ```
    git tag v0.13.7.mirakurun
    git push origin v0.13.7.mirakurun
    ```
- サーバー側では poetry を使っているので、python コマンドは必ず全て poetry run 経由で実行します。python を直接実行すると .venv/ 以下のライブラリがインストールされていないために失敗します。

## 開発環境構成

### サーバー API (port 7000、常にユーザー管理)

- 依頼を受けた時点で、サーバー API は次のいずれかの状態で常駐しています。**いずれもユーザーが管理しているプロセスであり、エージェントが直接起動・停止すべきではありません**
  - **リロードモード**: `server/` で `poetry run task dev` で起動。コード変更が hot reload されます。基本的にこの状態で依頼が来ます
  - **リロードなしの開発サーバー**: `server/` で `poetry run task serve` で起動。hot reload なしのユーザー権限プロセスです
  - **pm2 常駐**: `sudo pm2 start KonomiTV` で起動。KonomiTV は root 側の pm2 プロファイルにしかインストールされていないため、`pm2` コマンドの実行には必ず `sudo` が必要であり、**エージェントがユーザーの許可なく `pm2` を実行することはできません**
- FastAPI の listen ポートは常に 7000 で固定です (Akebi HTTPS Server が `127.0.0.77:7010` をリバースプロキシしています)
- サーバー側コードを変更して挙動を確認したい場合の手順:
  - リロードモードで動いている場合は、変更が自動で反映されます
  - リロードなし開発サーバー / pm2 常駐で動いている場合は、**ユーザーに「リロードモードでの起動への切り替え、もしくはサーバー再起動」を依頼してください**
- エージェントが直接 `python KonomiTV.py` や `poetry run python KonomiTV.py` を実行するのは禁止です。サーバーの起動には必ず taskipy で定義済みの `poetry run task serve` / `poetry run task dev` を使用してください (それでも、上記の通り既存プロセスとの衝突を避けるためエージェント自身が起動することは原則避けてください)
- **async def で定義された関数で pathlib のうち同期 I/O が発生する関数を絶対に呼び出さないでください。代わりに `anyio.Path` を使ってください**

### クライアント開発サーバー (port 7001、必要ならエージェントが起動可)

- クライアントの開発サーバーは普段は起動していません
- UI を検証する必要がある場合は、`client/` で `yarn dev` をエージェントが起動して構いません
  - 起動すると port 7001 で Akebi HTTPS Server 経由でリッスンされます (内部の Vite は `127.0.0.77:7011` でリッスンします)
- **重複起動は禁止**です。起動前に必ず `ps -ef | grep vite` などで既存プロセスの有無を確認してください
- `yarn dev` で起動するクライアントは、開発モード時のみ同じドメインの `:7000` のサーバー API を直接叩くようハードコードされています ([client/src/utils/Utils.ts](client/src/utils/Utils.ts) の `Utils.api_base_url` を参照)。Vite の proxy 設定は不要です
- Chrome DevTools MCP からの検証時は `https://my.local.konomi.tv:7001` にアクセスしてください
- クライアント開発サーバー経由で API リクエストが想定通りに動かない場合でも、**サーバーを立て直そうとしないでください**。まず `Utils.api_base_url` の DEV 分岐の挙動を読み直し、port 7000 で動いているサーバー側の状態を `ps -ef | grep KonomiTV` などで確認してください
- 番組タイトルや番組概要を表示するときは必ず `ProgramUtils.decorateProgramInfo(program, 'field_name')` を使用してください

### Docker 版ステージング (port 7100、別物)

- `/Develop/KonomiTV-Docker` 以下には別途 Docker 版のステージング環境があります (port 7100、内部 HTTP は `127.0.0.77:7110`)
- 本リポジトリの開発環境とは独立した別プロセスです

### HTTPS が必須な理由

- KonomiTV はクリップボードなど Secure Context (HTTPS) でしか動作しない API を使用しています
- localhost 以外でも正規の HTTPS で提供できるよう、Akebi HTTPS Server が `akebi.konomi.tv` の keyless server を経由してリバースプロキシを行っています
- HTTP に直接アクセスされると Secure Context API が動かず混乱を招くため、内部の HTTP は `127.0.0.77` でリッスンする構成になっています

## 技術スタック

KonomiTV は、クライアント・サーバーアーキテクチャに基づく Web アプリケーション (PWA) です。
以下の2つの主要部分で構成されています。

KonomiTV が一般的な Web サービスと異なる点は、フロントエンドと API サーバーの両方が各ユーザーの PC 環境で動作する点です。
したがって、Windows と Linux の両方で動作するように開発する必要があります。
Windows では Windows サービス、Linux では pm2 サービスとして動作するよう設計しています。

- `client/`: KonomiTV のフロントエンドアプリケーション (PWA)
  - TypeScript
  - yarn v1
  - Vite
  - Vue.js 3.x
    - Vuetify 3.x
    - Pinia
- `server/`: KonomiTV のバックエンド API サーバー
  - Python 3.11
  - Poetry
  - Uvicorn
  - FastAPI
    - Pydantic v2
  - Tortoise ORM
    - SQLite (ローカル動作が必要なため MySQL や PostgreSQL は採用できなかった)
    - Aerich

## ディレクトリ構成

### クライアント (`client/`)

- `public/`: 直接提供される静的ファイル
- `src/`: ソースコード
  - `views/`: Vue ルートコンポーネント/ページ
    - `TV/`: テレビ視聴関連ページ
    - `Videos/`: 動画関連ページ
    - `Reservations/`: 予約関連ページ（録画予約一覧・予約追加/編集ダイアログ・自動予約ルール管理。自動予約ルール一覧は有効/無効/アーカイブに分けて表示し、アーカイブ内は放送シーズンのタグごとのフォルダにまとめる。無効なルールは「1クリックアーカイブ」でまとめてアーカイブできる。各ルールから追加された録画予約を録画予約一覧と同じ表示で展開できる）
      - `AnimeSeasons.vue`: 放送シーズン (3 か月) ごとのアニメを画像・紹介文・声優とともに一覧表示し、選択した作品の自動予約ルールをまとめて作成するページ（予約済みの作品は別のグループに分けて無効化表示する。Mirakurun バックエンド専用）
    - `Settings/`: アプリケーション設定ページ
      - `Notification.vue`: Telegram 通知設定ページ（Bot トークン・チャット ID・テンプレート・プレビュー UI）
      - `Server.vue`: サーバー設定ページ（録画ファイルのバックアップ先の設定は、管理者アカウントでログインしている場合のみ表示する。各バックアップ先の入力欄は `components/Settings/BackupTargetSettings.vue`）
    - `Login.vue`: ログインページ
    - `Register.vue`: アカウント登録ページ
    - `MyList.vue`: マイリストページ
    - `WatchedHistory.vue`: 視聴履歴ページ
    - `MyPage.vue`: マイページ
    - `NotFound.vue`: 404 エラーページ
  - `components/`: Vue コンポーネント
    - `Watch/`: テレビ・録画番組視聴画面向けコンポーネント群
      - `WatchShell.vue`: 視聴中だけ視聴画面 (`Watch.vue`) を表示するコンポーネント。ページ遷移で破棄されないよう `App.vue` の直下に置いており、通常の視聴画面とミニプレイヤーは DOM を移動せず CSS だけで切り替える (DOM を移動すると、各 PlayerManager や ResizeObserver が保持する要素への参照が無効になり、映像やコメントの大きさがウインドウに追従しなくなる)
      - `MiniPlayer.vue`: ミニプレイヤー表示時に映像へ重ねる、操作ボタンと番組タイトルの UI
      - `ChasePlaybackBar.vue`: ライブ視聴中のチャンネルで番組を録画しているときに表示する、録画中の番組の追っかけ再生へ切り替えるシークバー (追っかけ再生中は `Header.vue` の [ライブに戻る] でライブ視聴へ戻れる)
      - `Panel/`: 視聴画面右側のパネル内表示用コンポーネント群
        - `Twitter/`: ツイート検索/タイムライン表示/キャプチャ管理/ツイート表示用コンポーネント群
    - `Settings/`: 設定ページから呼び出されるダイアログコンポーネント群
    - `HeaderBar.vue`: ヘッダーバー
    - `SPHeaderBar.vue`: スマートフォン用ヘッダーバー
    - `Navigation.vue`: ナビゲーション
    - `BottomNavigation.vue`: スマートフォン用下部ナビゲーション
    - `Snackbars.vue`: 通知メッセージ表示コンポーネント
    - `Breadcrumbs.vue`: パンくずリスト表示コンポーネント
  - `stores/`: 状態管理 (Pinia ストア)
  - `services/`: サーバー API へのサービスクライアント
    - `Reservations.ts`: 録画予約 CRUD API クライアント（Mirakurun バックエンド向け）
    - `ReservationConditions.ts`: キーワード自動予約ルール CRUD API クライアント
    - `AnimeSeasons.ts`: シーズンアニメの一覧・声優の取得と、自動予約ルールの一括作成 API クライアント
    - `player/`: KonomiTV の視聴画面で用いられるライブ/ビデオプレイヤーのロジック (重要)
      - `managers/`: PlayerController に紐づく様々な機能のロジックを提供し、各機能に責任を持つ PlayerManager 群
        - `TLVDataBroadcastingManager.ts`: BS4K/BS8K (MMT/TLV) の ARIB STD-B62 HTML5 データ放送を libaribhtml5 で表示する PlayerManager（`/data-broadcast/` スコープの VFS Service Worker を利用する）
      - `PlaybackSessionController.ts`: 視聴画面のルートから独立して、再生の開始・終了・番組の切り替えと、ミニプレイヤーへの縮小・復帰を管理するクラス（PlayerController の生成・破棄は必ずこのクラスが行う）
      - `PlayerController.ts`: 動画プレイヤーである DPlayer に関連するロジックを丸ごとラップするクラスで、KonomiTV の再生系ロジックの中核を担う（ビデオ視聴のオリジナル画質 (mpeg2toh264) では、再生位置が進んでいるのに Deinterlacer の描画だけが止まった場合に、現在の再生位置へシークして描画を再開させる監視 `setupVideoRenderWatchdog()` を含む）
  - `utils/`: ユーティリティ関数とヘルパー
  - `workers/`: 重い処理をバックグラウンドで実行するための Web Workers コード (with Comlink)
  - `styles/`: グローバル CSS の定義 (グローバル CSS は `App.vue` の方がメイン)
  - `router/`: Vue Router 設定
  - `plugins/`: Vue プラグインの初期化定義
  - `App.vue`: アプリケーションのルートコンポーネント (グローバル CSS 定義もここに含まれる)
  - `main.ts`: アプリケーションのエントリーポイント・初期化処理
- `package.json`: Node.js プロジェクト設定と依存関係 (yarn)
- `vendor/mpeg2toh264/`: 上流 (soraneoumi/mpeg2toh264) が GitHub から取得できなくなったため同梱している、mpeg2toh264 のビルド済みパッケージ (コミット `ee8e1da`)。`package.json` からは `file:vendor/mpeg2toh264` で参照しており、Dockerfile では `yarn install` より前にこのディレクトリをコピーする必要がある。中身は上流のビルド済みファイルのまま変更しないこと (経緯は同ディレクトリの `README.KonomiTV.md` を参照)
- `vite.config.mts`: Vite ビルド設定（libaribhtml5 の VFS Service Worker を `/data-broadcast/arib-vfs-sw.js` として提供するプラグインを含む）
- `vite.arib-vfs-worker.mts`: libaribhtml5 の VFS Service Worker に、許可ホストの外部文書をサーバー経由で取得する処理を追加するパッチ
- `tsconfig.json`: TypeScript 設定
- `.eslintrc.json`: ESLint コードスタイル設定

### サーバー (`server/`)

- `app/`: FastAPI アプリケーションコード
  - `routers/`: API ルートハンドラー
    - `ChannelsRouter.py`: チャンネル関連メタデータ取得 API
    - `ProgramsRouter.py`: 番組関連メタデータ取得 API
    - `VideosRouter.py`: 録画番組メタデータ取得 API（`GET /videos/storage` によるディスク使用量集計を含む）
    - `SeriesRouter.py`: 番組シリーズ関連 API
    - `LiveStreamsRouter.py`: 放送中テレビ放送のライブストリーミング配信関連 API
    - `VideoStreamsRouter.py`: 録画番組のストリーミング配信関連 API
    - `ReservationsRouter.py`: 録画予約関連 API（EDCB 連携 + Mirakurun バックエンド向け CRUD）
    - `ReservationConditionsRouter.py`: キーワード自動予約ルール CRUD API（Mirakurun バックエンド専用）と、無効化したルールのアーカイブ・アーカイブ解除・無効なルールの一括アーカイブ API（EDCB / Mirakurun 共通。アーカイブ状態は `ReservationConditionArchive` に保持し、ルールを有効に戻すと自動で解除される）
    - `AnimeSeasonsRouter.py`: シーズンアニメの一覧・声優・PV・放送種別ごとの最初の放送の取得と、選択した作品からキーワード自動予約ルールをまとめて作成する API（Mirakurun バックエンド専用）
    - `RecordingPresetsRouter.py`: 録画設定プリセット一覧 API
    - `DataBroadcastingRouter.py`: データ放送のインターネット接続機能向け API（BML 向けの汎用プロキシと、BS4K/BS8K の ARIB HTML5 データ放送向けに許可ホスト・公開 IP のみへ中継する `/arib-html5/request` を含む）
    - `CapturesRouter.py`: キャプチャ画像管理 API
    - `EncodingTasksRouter.py`: 録画番組のバッチエンコードタスク管理 API（タスクの追加・更新・進捗イベント・エンコード済みファイルのダウンロード）
    - `TwitterRouter.py`: Twitter 連携 API
    - `BlueskyRouter.py`: Bluesky 連携 API（アカウント連携・投稿・リポスト・いいね）
    - `NiconicoRouter.py`: ニコニコ実況連携 API
    - `BangumiRouter.py`: Bangumi (bgm.tv) 連携 API（個人アクセストークン認証・録画視聴進捗の送信・連携解除）
    - `UsersRouter.py`: ユーザーアカウント管理 API
    - `SettingsRouter.py`: クライアント・サーバー設定管理 API（Telegram テスト通知 `POST /notification/test`・テンプレート検証 `POST /notification/validate-template` を含む）。サーバー設定取得 API はログインなしでも呼べるため、録画ファイルのバックアップ先 (`backup.targets`) は管理者にだけ返し、管理者にもパスワードなどの認証情報は `BACKUP_SECRET_PLACEHOLDER` に置き換えて返す。更新 API はこの値のまま送り返された認証情報を保存済みの値に戻す (名前を変更したバックアップ先は、クライアントが送る `original_name` で保存済みの設定を探す)
    - `MaintenanceRouter.py`: サーバーメンテナンス用 API（録画ファイルのバックアップ状況の取得・失敗したバックアップの再試行・設定画面の「今すぐバックアップ」ボタンから呼ばれる即時バックアップと、放送から config.yaml の `backup.cleanup_older_than_days` 日 (既定 90 日) 以上経ち有効なすべてのバックアップ先へのバックアップが完了した録画の削除を含む）
    - `VersionRouter.py`: バージョン情報 API
  - `models/`: データベースモデルとスキーマ
    - `MirakurunReservation.py`: Mirakurun バックエンドの録画予約を管理するモデル（チャンネル FK・番組情報・録画設定・ステータス管理。自動予約ルールから生成された予約は、コメントの `自動予約ルール ID:{id}` から `getRecordingRuleId()` で生成元のルールを判別する。部分一致では ID:1 と ID:12 を区別できないため、必ずこのメソッドか `filterByRecordingRule()` を使う）
    - `MirakurunRecordingRule.py`: キーワード自動予約ルールを管理するモデル（`ProgramSearchCondition` + `RecordSettings` を JSON で保存）
    - `ReservationConditionArchive.py`: 無効化したキーワード自動予約条件をアーカイブしたことを、録画バックエンドとルール ID の組ごとに保持するモデル（EDCB の自動予約条件には独自情報を保存できないため KonomiTV 側で保持する）
    - `SeasonalAnimeRule.py`: シーズンアニメ一覧から作成した自動予約ルールと、その作品情報・放送シーズンの紐付けを管理するモデル（自動アーカイブした日時も保持し、ユーザーが有効に戻したルールを再びアーカイブしないようにする）
    - `Channel.py`: チャンネル情報を管理するモデル（放送局情報、チャンネル番号、ロゴ、ストリーム設定など）
    - `Program.py`: 放送番組情報を管理するモデル（番組メタデータ、EPG 番組情報、タイトル、番組詳細、ジャンルなど）
    - `RecordedProgram.py`: 録画済み番組のメタデータを管理するモデル（EPG 録画番組情報、録画開始/終了時刻など）
    - `RecordedVideo.py`: 録画済み番組の動画ファイル情報を管理するモデル（ファイルパス、映像/音声コーデック、ファイルサイズなど）
    - `EncodingTask.py`: 録画 TS ファイルを MP4 へバッチトランスコードするエンコードタスクを管理するモデル
    - `Series.py`: 番組シリーズ情報を管理するモデル（シリーズ名、シリーズ ID など）
    - `SeriesBroadcastPeriod.py`: 番組シリーズの放送期間情報を管理するモデル
    - `BangumiEpisodeCompletion.py`: Bangumi への視聴完了同期をユーザーとエピソード単位で保持するモデル（重播や複数タブからの重複同期を防ぐ）
    - `TwitterAccount.py`: Twitter アカウント連携情報を管理するモデル（トークン、認証情報など）
    - `BlueskyAccount.py`: Bluesky アカウント連携情報を管理するモデル（DID・ハンドル・暗号化済みセッションなど）
    - `AccountLink.py`: Twitter アカウントと Bluesky アカウントの紐付けを管理するモデル（同時投稿の送信先設定に用いる）
    - `CaptureFolder.py`: キャプチャ画像を整理するための仮想フォルダを管理するモデル（実際のファイル移動は行わない）
    - `CaptureBookmark.py`: キャプチャフォルダとキャプチャ画像の紐付けを管理する中間テーブル
    - `User.py`: ユーザーアカウント情報を管理するモデル（認証情報、権限など）
    - `DeviceAuth.py`: 文字入力が困難な端末を KonomiTV アカウントへ紐付けるための、一時的なデバイスペアリング要求を管理するモデル（OAuth 2.0 Device Authorization Grant 相当）
    - `RecordingBackup.py`: 録画ファイルを 1 つのバックアップ先へアップロードした状況を、バックアップ先とファイルハッシュの組ごとに管理するモデル（再試行回数・次回再試行日時を含む）
    - `RecordingBackupTarget.py`: バックアップ先を初めて有効にした日時をバックアップ先の名前ごとに管理するモデル（`include_existing: false` のバックアップ先で対象の録画を絞り込むのに用いる）
  - `migrations/`: Tortoise ORM のマイグレーションツール: Aerich 向けの DB マイグレーション定義 (Aerich で自動生成されたコードを修正したもの)
  - `streams/`: テレビ放送のライブストリーミング・録画番組のオンデマンドストリーミング関連の実装
    - `LiveEncodingTask.py`: ライブストリーミング用のエンコード・ストリーミングタスクを管理
    - `VideoEncodingTask.py`: 録画番組用のエンコード・ストリーミングタスクを管理
    - `StreamEncodingOptions.py`: ライブ/録画ストリームでベース画質に追加するエンコードオプション（10bit・24fps など）の定義と分解処理
    - `LiveStream.py`: 放送波のライブストリーミングの状態管理
    - `VideoStream.py`: 録画番組のオンデマンドストリーミングの状態管理
    - `VideoSegmentPlanner.py`: 仮想 HLS セグメント長と `segment_map` の変換規則をまとめるユーティリティ
    - `VideoSourceTimeline.py`: 同一話の複数録画ファイルから構成した仮想番組時間軸を表すクラス
    - `RecordingPlaybackTracker.py`: 録画中ファイルの追っかけ再生に用いる、ファイル単位の共有トラッカー（録画の伸長に合わせて再生可能範囲を更新する）
    - `LivePSIDataArchiver.py`: 放送波から PSI/SI データを抽出・アーカイブする機能の実装
  - `recording/`: Mirakurun バックエンド専用の録画エンジン実装
    - `MirakurunRecordingTask.py`: 録画予約スケジューラー・Mirakurun ストリーム受信・TS ファイル書き込み・Telegram 通知送信を管理するバックグラウンドタスク
    - `MirakurunRuleMatchTask.py`: キーワード自動予約ルールに基づき番組 DB を定期スキャンし、マッチした番組の `MirakurunReservation` を自動生成するバックグラウンドタスク（5分ごと、14日先読み）。シーズンアニメ一覧から作成されたルールは、シーズンが終了して番組表に一致する番組がなくなった時点で無効化し、アーカイブする。録画するチャンネルが未定のルール (`SeasonalAnimeRule.is_channel_selection_pending`) は、番組表に最初の放送が載った時点で、第 1 話が最も早く放送されるチャンネルだけに絞り込む（それまで予約は生成しない）
    - `TSRecordingProcessor.py`: 録画中の MPEG-TS を 1 パケットずつ検査し、ドロップ・エラー・スクランブルを集計して EDCB 互換の `.err` ファイルに書き出すクラス（録画予約で「録画しない」とした字幕・データ放送のストリームを取り除き、PMT を書き換える処理を含む）と、`.err` ファイルの読み取り関数
  - `backup/`: 録画ファイルのバックアップ・同期の実装
    - `BackupProviders.py`: バックアップ先ごとのアップロード処理（WebDAV: Cloudflare Access のサービストークン認証・Nextcloud のチャンクアップロード・Synology DSM / Apache mod_dav 向けの Content-Range による再開可能なアップロード対応 / Folder: マウントした共有フォルダ・外付けディスクへの再開可能なコピー (コピー先のフォルダ自体は作成しない) / S3 互換ストレージ: Amazon S3・S3 Glacier・Cloudflare R2・Backblaze B2・Google Cloud Storage Archive）と、バックアップ先ごとのアップロード速度の上限 (`BandwidthLimiter`)・既存ファイルのサイズ確認 (`getRemoteFileSize()`)
    - `RecordingBackupTask.py`: 録画が完了した録画ファイルを、`config.yaml` の `backup.targets` の各バックアップ先へアップロードし、失敗時は間隔を空けて再試行するバックグラウンドタスク（バックアップ先ごとに並行して処理し、1 つのバックアップ先の中では `parallel_uploads` 個まで同時にアップロードする。`pause_while_recording` が有効なバックアップ先では録画中に新しいアップロードを始めず、`skip_existing` が有効なバックアップ先では同じサイズのファイルが既にあればアップロードせずに完了扱いにする）
  - `metadata/`: 録画番組データから番組情報などのメタデータを抽出・保存するための実装
    - `RecordedScanTask.py`: 録画フォルダの監視とメタデータの DB への同期を行うタスク
    - `MetadataAnalyzer.py`: 録画ファイルのメタデータを解析するクラス
    - `TSInfoAnalyzer.py`: 録画 TS ファイルや録画データ関連ファイルに含まれる番組情報を解析するクラス
    - `MMTSInfoAnalyzer.py`: BS4K/BS8K の MMT/TLV 録画ファイル (.mmts) から MMT-SI を解析し、録画メタデータを取得するクラス
    - `SeriesIndexer.py`: EPG の番組タイトルを確定的に解析し、録画番組を作品タイトル単位で Series へ関連付けるクラス
    - `ThumbnailGenerator.py`: プレイヤーのシークバー用タイル画像と、候補区間内で最も良い1枚の代表サムネイルを生成するクラス
    - `CMSectionsDetector.py`: 録画 TS ファイルに含まれる CM 区間を検出するクラス
    - `CMAnalyzer.py`: chapter_exe / logoframe / join_logo_scp を用いて CM 区間を解析するクラス（`thirdparty/CMAnalysis` の専用ランタイムを必要とし、未導入の環境では `CMSectionsDetector` が silencedetect による検出へフォールバックする）
  - `utils/`: ユーティリティ関数とヘルパー
    - `edcb/`: EDCB 連携用の API クライアント実装
    - `JikkyoClient.py`: ニコニコ実況・NX-Jikkyo 連携用の API クライアント実装
    - `BangumiClient.py`: 連携ユーザーの Bangumi 收藏一覧を候補プールとして、ローカルの Series・録画番組を Bangumi の条目・エピソードへ照合するクライアント実装
    - `AnimeSeason.py`: アニメの放送シーズン (3 か月) の期間とタグ (例: 2027年冬アニメ) を表すクラス
    - `SeasonalAnimeClient.py`: Bangumi の公開 API から放送シーズンごとのアニメの一覧と声優の情報を、AniList の公開 API から PV の YouTube 動画 ID を取得するクライアント実装（ログイン連携は不要。結果は 6 時間メモリ上にキャッシュする）
    - `TwitterGraphQLAPI.py`: Twitter API 連携用にリバースエンジニアリングして開発した API クライアント実装
    - `TwitterScrapeBrowser.py`: Twitter 連携で用いるヘッドレスブラウザのセットアップや低レベル操作を隠蔽するクラス
    - `BlueskyAPI.py`: Bluesky の AT Protocol API を扱うクライアント実装
    - `TSInformation.py`: 日本のテレビ放送で用いられている MPEG2-TS から情報を取得する際に役立つユーティリティ群
    - `TSKeyFrameSeeker.py`: TS 録画ファイルの再生開始位置を、プレイリスト上の相対時刻からキーフレーム単位で解決するユーティリティ
    - `MP4KeyFrameParser.py`: MP4 コンテナの moov 内テーブルからキーフレーム情報を読み取るユーティリティ
    - `OAuthCallbackResponse.py`: OAuth 認証のコールバック時にブラウザに情報を渡すために返す特殊なレスポンス
    - `DriveIOLimiter.py`: ドライブごとの同時実行数を制限するためのユーティリティクラス
    - `ProcessLimiter.py`: プロセスごとの同時実行数を制限するためのユーティリティクラス
    - `RecordingStatusProvider.py`: 録画バックエンドが把握している録画中ファイルパスの一覧を提供するクラス（追っかけ再生の対象判定に用いる）
    - `TelegramNotifier.py`: Telegram Bot 経由の録画完了通知送信クラス（サムネイル添付・HTML テンプレート展開・テスト通知対応）
    - `LogRotation.py`: JST 基準で日次ローテーションを行うログハンドラー（サーバーログ・アクセスログ共通）と、前日より前のアーカイブの gzip 圧縮・保持期限を過ぎたアーカイブや古いエンコーダーログの削除（圧縮中に強制終了されて残った `.compressing` は、起動時に `RecoverInterruptedArchiveLogs()` で回収する）
    - `FastAPITaskUtil.py`: FastAPI で定期実行タスクを定義するための `repeat_every` デコレーター（fastapi-utils から移植）
  - `app.py`: FastAPI アプリケーションやルーターの初期化・バックグラウンドタスクの定義
  - `config.py`: サーバー設定 (`config.yaml`) のロードとバリデーション・`ConfigFileWatcher` による config.yaml ホットリロード（`_ServerSettingsRecording` で録画終了マージン・ファイル名テンプレート・字幕/データ放送の録画のデフォルトを、`_ServerSettingsBackup` で録画ファイルのバックアップ先を管理）
  - `constants.py`: サーバー全体で用いられるグローバル定数
  - `logging.py`: ロギング設定
  - `schemas.py`: API リクエスト/レスポンス型に用いる Pydantic スキーマ
- `data/`: アプリケーションデータ用ディレクトリ
  - `database.sqlite`: SQLite データベースファイル
- `logs/`: アプリケーションログ用ディレクトリ
- `misc/`: メンテナンス・デバッグ用 Pythonスクリプト群
- `static/`: サーバー API によって提供される静的ファイル (Git 管理下にあり、放送局ロゴなどが含まれる)
- `thirdparty/`: FFmpeg や QSVEncC などのエンコーダーをはじめとした、ビルド済みのサードパーティー実行ファイル (Git 管理外で、`poetry run task update-thirdparty` で更新する)
  - 同梱の FFmpeg は、BS4K/BS8K の MMT/TLV 録画を直接読めるよう libaribtlv の demuxer (`-f libaribtlv`) を組み込んだビルド (`.github/workflows/build_thirdparty.yaml` の `build-ffmpeg` ジョブで作成)
- `pyproject.toml`: Python プロジェクト設定と依存関係 (Poetry)
- `KonomiTV.py`: KonomiTV サーバーのエントリーポイント
- `KonomiTV-Service.py`: Windows サービス管理スクリプト & Windows サービスのエントリーポイント

## アーキテクチャ上の設計判断と既知の制約

### ライブストリーミング (LiveStream / LiveEncodingTask) の協調動作

- `LiveStream.connect()` と `LiveEncodingTask.run()` は相互依存の関係にある。チャンネル切り替え時は `connect()` が旧タスクを `cancel()` し、`CancelledError` が `Controller()` 内で捕捉されてクリーンアップに到達する
- `EDCBTuner._isOwner()` チェックは二重操作を防ぐガードレールで、`handoff()` で所有権を移譲した後は旧ストリームからの `close()` / `disconnect()` はこのチェックで弾かれる
- Python 3.11 では `CancelledError` を捕捉するとキャンセルカウンターがデクリメントされ、以降の `await` は正常に動作する。`asyncio.wait()` はタスク状態を変更しないが、`asyncio.wait_for()` はタイムアウト時にタスクを再度 cancel するので挙動が異なる点に注意する
- より詳細な処理の流れは `server/app/streams/LiveEncodingTask.py` 内のコメントを参照すること

### 録画再生のシーク (VideoStream / VideoEncodingTask)

- 録画再生のシークは `server/app/streams/VideoStream.py` と `server/app/streams/VideoEncodingTask.py` が担当する。関連する実行時ログはライブ視聴と共通の `server/logs/KonomiTV-Server.log` に出力され、エンコーダー専用ログは存在しない
- `VideoStream.resolveSegmentSourcePosition()` は `segment_map` キャッシュ・TS シーク・MP4 キーフレームテーブルのどの経路でソース位置を解決したかと所要時間を必ずログに出す。この経路の切り分けが録画再生のシーク不具合調査の起点になるため、ログ出力を削らないこと
- `VideoEncodingTask` は入力側 TS のキーフレームを `TSKeyFrameCollector` (`server/app/utils/TSKeyFrameSeeker.py`) で収集する。エンコーダー出力側のキーフレームはこのキャッシュにおける有効な入力開始位置にはならない
- `segment_map` キャッシュは録画 ID ごとにバッチ化・直列化されており、ロックは `WeakValueDictionary[int, asyncio.Lock]` で保持する。これにより、再生中でない録画のロックオブジェクトは自然に解放される
- TS キーフレームキャッシュの経路と `TSKeyFrameSeeker.seek()` は同じ DTS 座標系 (`source_base_dts + playlist_start_seconds`) を使うため、両者は直接比較できる

### 録画フォルダスキャン (RecordedScanTask) の設計判断

- `RecordedScanTask.run()` は起動時の全件スキャン (`runBatchScan()`) と新規ファイルの監視 (`watchRecordedFolders()`) を `asyncio.gather()` で同時に実行しており、起動時スキャンが完了する前から新規録画の監視は動いている
- `runBatchScan()` は `folder.rglob('*')` で見つかった順にファイルを処理する。`processRecordedFile()` は `file_created_at` / `file_modified_at` / `file_size` が DB の既存レコードと一致すれば重い解析をスキップするため、再スキャンでも変化のないファイルは軽く処理される
- 過去に「起動時スキャンで全ファイルを先に収集し `st_ctime` でソートしてから新しい録画を優先処理する」という改善提案があったが、この方式は却下した。全件収集してからソートする実装は、最初の1件を処理し終えるまでに環境依存の固定 IO コストを必ず払うことになり、HDD・NAS・SMB など幅広いストレージ構成でこのコストが無視できない大きさになる。現状の「見つかった順に処理しつつ監視も並行させる」設計の方が、新規録画の反映を遅らせるリスクがなく安全

## コーディング規約

### 全般
- サービス名はコード・型・コメント・UI・文書のすべてで一貫して `Twitter` と表記する。`X` は `X Premium` などの正式な商品名、`x.com` などのホスト名、HTTP ヘッダー名のように原表記が技術的に必要な場合だけ使用する
- コードをざっくり斜め読みした際の可読性を高めるため、日本語のコメントを多めに記述する
- コードを変更する際、既存のコメントは、変更によりコメント内容がコードの記述と合わなくなった場合を除き、コメント量に関わらずそのまま保持する
- ログメッセージに関しては文字化けを避けるため、必ず英語で記述する
- それ以外のコーディングスタイルは、原則変更箇所周辺のコードスタイルに合わせる
- 不要な薄いラッパーや別名関数は作らず、責務のあるコンポーネントだけを追加する。
- コメントは冗長なくらいでちょうどよい。条件分岐・ループ・例外処理の直前にはその意図を書き、Python では `__init__()` で代入するインスタンス変数には「保持する情報」「参照されるメソッド」「前提条件」を必ずコメントとして記す。クラス Docstring には責務のみを記載し、引数説明は `__init__()` の Docstring に集約する
- Enum・Literal・Union 型の文字列表現は `tweet_capture_watermark_position: 'None' | 'TopLeft' | 'TopRight' | 'BottomLeft' | 'BottomRight';` のように基本的に UpperCamelCase で命名する必要がある
- 通常の Web サービスではないかなり特殊なソフトウェアなので、コンテキストとして分からないことがあれば別途 Readme.md を読むか、私に質問すること
- DB レコードの Pydantic / TypeScript 定義では、親となるレコード本体のスキーマを最上位に配置し、その下に子スキーマをフィールドの定義順に従って並べる
- JSON フィールドの値を生成する際は、辞書リテラル (`{}`) を直接書くのではなく、TypedDict のコンストラクタを使用して型構造を明示的に示す
- 画像の幅・高さ・総数・間隔など、視覚的に重要な情報を持つフィールドは定義の上部に集約し、重要度の高い順に配置することで一目で把握できるようにする
- 親スキーマから子スキーマへの並び順を徹底し、関連する子スキーマは親となる DB レコードスキーマの直下にまとめて配置する。可読性を損なうような配置変更は行わない
- TypeScript 側のスキーマ定義も Python 側と同じ順序を維持する。もし差分が発生する場合は、その理由をコメントで明記する

### Python コード
- **コードの編集後には、必ず `poetry run task lint` コマンドで、Ruff によるコードリンターと Pyright による型チェッカーを実行すること**
- 文字列にはシングルクォートを用いる (Docstring を除く)
- Python 3.11 の機能を使う (3.10 以下での動作は考慮不要)
- ビルトイン型を使用した Type Hint で実装する (from typing import List, Dict などは避ける)
- Pydantic モデル定義では必ず Annotated 記法を使う。`= Field()` 型の定義は行わずに全て Annotated 記法で定義すること
- 変数・インスタンス変数は snake_case で命名する
- 関数・クラス名は UpperCamelCase で命名する (例: `class VideoEncodingTask:`, `def GetClientURL():`)
  - FastAPI で定義するエンドポイントの関数名も UpperCamelCase で命名する必要がある
  - FastAPI で定義するエンドポイント名は、文法的に比較的正しくなるようパス名や操作を並び替えた上で、「〇〇API」の形で命名すること
    - 例: GET `/streams/live/{display_channel_id}/{quality}/mpegts` -> `LiveMPEGTSStreamAPI`
    - 例: PUT `/users/me` -> `UserUpdateAPI`
- クラスに生えたメソッド名は lowerCamelCase で命名する (例: `LiveStream.getONAirLiveStreams()`)
- 複数行のコレクションには末尾カンマを含める
- `getattr()` で型チェッカーを黙らせるのは禁止。参照する属性は型ヒントやプロパティできちんと公開し、どうしても `getattr()` が必要な場合は「その属性が必ず存在する根拠」を詳細にコメントする
- すべての Docstring には Args / Returns を明記し、コメントは処理のまとまりごとに必ず加えて「なぜそうするのか」「何を意図した値なのか」を丁寧に説明する。コードを読まなくてもコメントから処理の流れを追えるようにする
- このプロジェクトでは必ずロギングモジュールとして `import logging` の代わりに `from app import logging` を使うべき

### Vue / TypeScript コード

- **コードの編集後には、必ず `yarn lint; yarn typecheck` コマンドで、ESLint によるコードリンターと TypeScript による型チェッカーを実行すること**
- **`window.confirm()` / `window.alert()` などのブラウザ標準ダイアログは絶対に使用しないこと。Vuetify で既存 UI と一貫したダイアログを実装する。標準ダイアログで済ませるのは妥協・甘え・ボケナス実装であり、KonomiTV の UI として許容しない**
- 文字列にはシングルクォートを用いる
- 新規で実装する箇所に関しては Vue 3 Composition API パターンに従う
  - Vue.js 2 から移行した関係で Options API で書かれているコンポーネントがあるが、それらは Options API のまま維持する
- 新規で実装する Vue 3 Composition API のコンポーネントでは、原則として変数を lowerCamelCase で命名する
  - FastAPI サーバーでは snake_case で命名している関係で外部 API のフィールドは全てスネークケースになっているが、これはそのまま参照して良い
- TypeScript による型安全性を確保する
- コンポーネント属性は可能な限り1行に記述 (約100文字まで)
- 必ず day.js を utils/index.ts からインポートして使うこと！！！new Date() を絶対に使うな！！！
- クライアント側で新たに永続化したい値が出てきた場合、`localStorage.setItem` / `getItem` を直接呼ばず、必ず `client/src/stores/SettingsStore.ts` の `ILocalClientSettings` / `ILocalClientSettingsDefault` に集約する。SettingsStore は LocalStorage への永続化と、KonomiTV アカウントによるサーバー側設定との双方向同期を一手に引き受けており、独自キーを直書きするとこの同期の枠組みから外れてしまう
  - DB の連番 ID に依存する値 (`selected_twitter_panel_account` など) は環境が変わると意味を失うため、`ENVIRONMENT_SPECIFIC_SETTINGS_KEYS` に加えて同期無効にする
  - 他者の実装をレビューする際は `localStorage` / `sessionStorage` を grep し、この集約を迂回した直接アクセスが紛れ込んでいないか必ず確認する
  - なお、アクセストークン (`Utils.ts`)・データ放送 NVRAM エミュレーション (`DataBroadcasting.vue`)・DPlayer 側のキー (`Jikkyo.vue` の `dplayer-danmaku-*`) は、ユーザー設定ではなく認証状態・ハードウェアエミュレーション・サードパーティ側の永続化キーであるため、この集約ルールの対象外として既存のまま残っている

### CSS / SCSS スタイリング
- このプロジェクトで使用している色 (CSS 変数) などは `client/src/App.vue` や `client/src/plugins/vuetify.ts` に定義しているので、それを参照すること
- 新規に UI を実装する際は、すでに実装されている他のコンポーネントやページの大まかなデザインの方向性を踏襲すること
