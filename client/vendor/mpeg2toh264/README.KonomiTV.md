# mpeg2toh264 (同梱版)

このディレクトリは [soraneoumi/mpeg2toh264](https://github.com/soraneoumi/mpeg2toh264) のコミット
`ee8e1da59d76f17fc540a9440ceb0e83bddfa02d` (rebuild dist) のビルド済みパッケージを、そのまま同梱したものです。

- 上流リポジトリが GitHub から取得できなくなり (`codeload.github.com` が 404 を返す)、`yarn install --frozen-lockfile` が失敗するようになったため、
  `client/package.json` の依存関係を `file:vendor/mpeg2toh264` に切り替えて、KonomiTV のリポジトリ内から解決するようにしています。
- 同梱しているのは KonomiTV が利用する `mpeg2toh264/player` と `mpeg2toh264/yadif` のビルド済みファイル (`packages/*/dist`) と、
  各パッケージのライセンス・README のみです。ルートの `package.json` は、ビルド用の scripts・workspaces・devDependencies を取り除き、
  `exports` などのパッケージ解決に必要な項目だけを残しています。それ以外のファイルは上流のものから一切変更していません。
- ライセンス: ルートと `packages/player` は MIT License、`packages/yadif` は FFmpeg の yadif に由来するため LGPL-2.1-or-later です
  (各ディレクトリの LICENSE を参照)。
- 上流が再び取得できるようになった場合や、別のフォークへ移行する場合は、`client/package.json` の依存関係を `github:` 形式に戻し、
  このディレクトリを削除してください。
