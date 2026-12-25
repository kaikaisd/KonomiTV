
import { readFileSync } from 'node:fs';
import { fileURLToPath, URL } from 'node:url';

import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vite';
import { comlink } from 'vite-plugin-comlink';
import { VitePWA } from 'vite-plugin-pwa';
import vuetify, { transformAssetUrls } from 'vite-plugin-vuetify';

import { patchARIBVFSWorkerSource } from './vite.arib-vfs-worker.mts';

// BS4K/BS8K の ARIB HTML5 データ放送で用いる、libaribhtml5 同梱の VFS Service Worker
// /data-broadcast/ をスコープとして登録するため、開発サーバーでもビルド成果物でも /data-broadcast/arib-vfs-sw.js として提供する
const aribVfsWorkerPath = fileURLToPath(new URL('./node_modules/libaribhtml5/dist/sdk/arib-vfs-sw.js', import.meta.url));
const loadARIBVFSWorkerSource = () => patchARIBVFSWorkerSource(readFileSync(aribVfsWorkerPath, 'utf-8'));
const aribVfsWorkerPlugin = {
    name: 'konomitv-arib-vfs-worker',
    configureServer(server: {middlewares: {use: (path: string, handler: (request: unknown, response: any) => void) => void}}) {
        server.middlewares.use('/data-broadcast/arib-vfs-sw.js', (_request, response) => {
            response.statusCode = 200;
            response.setHeader('Content-Type', 'text/javascript; charset=utf-8');
            response.end(loadARIBVFSWorkerSource());
        });
    },
    generateBundle(this: {emitFile: (asset: {type: 'asset'; fileName: string; source: string | Uint8Array}) => void}) {
        this.emitFile({
            type: 'asset',
            fileName: 'data-broadcast/arib-vfs-sw.js',
            source: loadARIBVFSWorkerSource(),
        });
    },
};


// Vite の設定
// https://vitejs.dev/config/
// クライアントに埋め込む KonomiTV のバージョン
// yarn v1 が設定する npm_package_version は、package.json の version を semver として正規化した値になる
// "0.14.10.mirakurun" のような semver ではないバージョンは "0.14.1-0.mirakurun" に書き換えられてしまうため、package.json を直接読む
const konomiTVVersion: string = JSON.parse(readFileSync(fileURLToPath(new URL('./package.json', import.meta.url)), 'utf-8')).version;

export default defineConfig({
    // バージョン情報をビルド時に埋め込む
    // ref: https://stackoverflow.com/a/68093777/17124142
    define: {
        'process.env': {},  // これがないと assert がエラーになる
        'import.meta.env.KONOMITV_VERSION': JSON.stringify(konomiTVVersion),
    },
    // ビルドの設定
    build: {
        chunkSizeWarningLimit: 3 * 1024 * 1024,  // 3MB に緩和
        rollupOptions: {
            output: {
                assetFileNames: (assetInfo) => {
                    // フォントファイルのみ、ハッシュを付けずに assets/fonts/ に出力する
                    if (['.ttf', '.eot', '.woff', '.woff2'].some((ext) => assetInfo.name?.endsWith(ext))) {
                        return 'assets/fonts/[name][extname]';
                    }
                    return 'assets/[name].[hash][extname]';
                },
            },
        },
    },
    resolve: {
        alias: {'@': fileURLToPath(new URL('./src', import.meta.url))},
        extensions: ['.js', '.json', '.jsx', '.mjs', '.ts', '.tsx', '.vue'],
    },
    // mpeg2toh264 は配布済みの Worker を import.meta.url から解決するため、依存関係の事前バンドルから除外する
    // エントリーポイントだけを .vite/deps/ へ移動すると相対 URL の起点が変わり、同梱 Worker を取得できなくなる
    optimizeDeps: {
        exclude: [
            'mpeg2toh264/player',
            'mpeg2toh264/yadif',
        ],
    },
    // SASS / SCSS の設定
    css: {
        preprocessorOptions: {
            scss: {
                // 共通の mixin を読み込む
                // ref: https://qiita.com/nanohanabuttobasu/items/f73ed978cc10d8bcaa59
                additionalData: '@import "@/styles/mixin.scss";',
            },
        },
    },
    // 開発用サーバーの設定
    server: {
        host: '0.0.0.0',
        port: 7011,
        strictPort: true,
        allowedHosts: true,
        proxy: {
            // データ放送 iframe は CSP で同一 origin に閉じ込めるため、VFS Worker からの外部文書取得は
            // 開発サーバーでも同一 origin の /api を経由させる (それ以外の API リクエストは従来通り :7000 を直接叩く)
            '/api': {
                // Akebi HTTPS Server を経由せず、内部の HTTP サーバー (127.0.0.77:7010) へ直接転送する
                target: 'http://127.0.0.77:7010',
                changeOrigin: true,
            },
        },
    },
    preview: {
        host: '0.0.0.0',
        port: 7011,
        strictPort: true,
        allowedHosts: true,
    },
    // プラグインの設定
    plugins: [
        aribVfsWorkerPlugin,
        comlink(),
        vue({
            template: {
                transformAssetUrls: transformAssetUrls,
            },
        }),
        // https://github.com/vuetifyjs/vuetify-loader/tree/master/packages/vite-plugin#readme
        vuetify({
            autoImport: true,
            styles: {
                configFile: 'src/styles/settings.scss',
            }
        }),
        // ref: https://vite-pwa-org.netlify.app/guide/
        VitePWA({
            // Service Worker の登録方法
            strategies: 'injectManifest',
            srcDir: 'src',
            filename: 'sw.ts',
            registerType: 'prompt',  // PWA の更新前にユーザーに確認する
            injectRegister: 'auto',
            // PWA のキャッシュに含めるファイル
            includeAssets: [
                'assets/**',
            ],
            // manifest.json の内容
            manifest: {
                name: 'KonomiTV',
                short_name: 'KonomiTV',
                start_url: '.',
                display: 'standalone',
                theme_color: '#0D0807',
                background_color: '#1E1310',
                lang: 'ja',
                icons: [
                    {
                        src: '/assets/images/icons/icon-192px.png',
                        sizes: '192x192',
                        type: 'image/png',
                    },
                    {
                        src: '/assets/images/icons/icon-512px.png',
                        sizes: '512x512',
                        type: 'image/png',
                    },
                    {
                        src: '/assets/images/icons/icon-maskable-192px.png',
                        sizes: '192x192',
                        type: 'image/png',
                        purpose: 'maskable',
                    },
                    {
                        src: '/assets/images/icons/icon-maskable-512px.png',
                        sizes: '512x512',
                        type: 'image/png',
                        purpose: 'maskable',
                    }
                ]
            },
            // 独自 Service Worker へ注入する事前キャッシュの設定
            // upstream が strategies: 'injectManifest' へ移行したため、旧 generateSW 向けの workbox 設定はここへ集約している。
            // navigateFallbackDenylist (/api, /cdn-cgi) と cleanupOutdatedCaches は src/sw.ts 側で同等の処理を行っている。
            injectManifest: {
                // キャッシュするファイルの最大サイズ
                maximumFileSizeToCacheInBytes: 1024 * 1024 * 15,  // 15MB
                // manifest.webmanifest を precache の対象から除外する
                // Cloudflare Access 環境では SW インストール時の precache フェーズで
                // manifest.webmanifest が CF Access にブロックされ CORS エラーになる。
                // workbox はこの失敗を受けて SW インストールをリトライし続けるため
                // manifest 取得の CORS エラーが無限ループになる。
                // precache から外すことでブラウザが manifest を直接取得するようになり、
                // ループを防止できる (manifest の内容は公開情報のため除外しても問題ない)。
                globIgnores: ['**/manifest.webmanifest'],
            },
        }),
    ],
    // Web Worker 上のプラグインの設定
    worker: {
        plugins: () => [
            comlink(),
        ]
    }
});
