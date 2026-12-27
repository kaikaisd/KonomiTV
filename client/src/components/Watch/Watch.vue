<template>
    <div class="watch-shell" :class="{
            'watch-shell--expanded': playerStore.is_expanded,
            'watch-shell--mini': playerStore.is_mini_player,
            'watch-shell--document-pip': playerStore.is_document_pip,
        }">
        <main class="watch-container" :class="{
                'watch-container--mini': playerStore.is_mini_player,
                'watch-container--control-display': playerStore.is_control_display,
                'watch-container--panel-display': Utils.isSmartphoneVertical() || Utils.isTabletVertical() ? true :
                    playerStore.is_data_broadcasting_display ? playerStore.is_data_broadcasting_panel_display :
                        playerStore.is_panel_display,
                'watch-container--fullscreen': playerStore.is_fullscreen,
                'watch-container--document-pip': playerStore.is_document_pip,
                'watch-container--video': playback_mode === 'Video',
            }">
            <WatchNavigation />
            <div class="watch-content"
                 @mousemove="setControlDisplayTimer"
                 @touchmove="setControlDisplayTimer"
                 @click="setControlDisplayTimer">
                <WatchHeader :playback_mode="playback_mode" />
                <WatchPlayer :playback_mode="playback_mode" />
            </div>
            <MiniPlayer v-if="playerStore.is_mini_player" :playback_mode="playback_mode" />
            <WatchPanel :playback_mode="playback_mode" />
        </main>
        <KeyboardShortcutList :playback_mode="playback_mode" />
        <LShapedScreenCropSettings />
    </div>
</template>
<script lang="ts">

import { mapStores } from 'pinia';
import { defineComponent, PropType } from 'vue';

import WatchHeader from '@/components/Watch/Header.vue';
import KeyboardShortcutList from '@/components/Watch/KeyboardShortcutList.vue';
import LShapedScreenCropSettings from '@/components/Watch/LShapedScreenCropSettings.vue';
import MiniPlayer from '@/components/Watch/MiniPlayer.vue';
import WatchNavigation from '@/components/Watch/Navigation.vue';
import WatchPanel from '@/components/Watch/Panel.vue';
import WatchPlayer from '@/components/Watch/Player.vue';
import { applyThemeMode } from '@/plugins/vuetify';
import usePlayerStore from '@/stores/PlayerStore';
import useSettingsStore from '@/stores/SettingsStore';
import Utils from '@/utils';

// ライブ視聴・ビデオ視聴共通の視聴画面
// ルートのコンポーネントではなく WatchShell.vue から表示され、ミニプレイヤーの表示中も破棄されずに残り続ける
// 視聴の開始・終了は PlaybackSessionController が管理する
export default defineComponent({
    name: 'Watch',
    components: {
        KeyboardShortcutList,
        LShapedScreenCropSettings,
        MiniPlayer,
        WatchHeader,
        WatchNavigation,
        WatchPanel,
        WatchPlayer,
    },
    props: {
        playback_mode: {
            type: String as PropType<'Live' | 'Video'>,
            required: true,
        },
    },
    data() {
        return {
            // ユーティリティをテンプレートで使えるように
            Utils: Object.freeze(Utils),
        };
    },
    computed: {
        ...mapStores(usePlayerStore, useSettingsStore),
    },
    watch: {
        // 前回視聴画面を開いた際にパネルが表示されていたかどうかを随時保存する
        'playerStore.is_panel_display': {
            handler() {
                this.settingsStore.settings.showed_panel_last_time = this.playerStore.is_panel_display;
            }
        },
        // 通常の視聴画面とミニプレイヤーが切り替わったとき
        'playerStore.is_expanded': {
            handler() {
                this.applyPresentation();
            }
        },
    },
    // 開始時に実行
    created() {

        this.applyPresentation();

        // Virtual Keyboard API に対応している場合は、仮想キーボードが表示されたり閉じられたときのイベントを登録
        if ('virtualKeyboard' in navigator) {
            navigator.virtualKeyboard.ongeometrychange = (event) => {
                if (event.target.boundingRect.width === 0 && event.target.boundingRect.height === 0) {
                    this.playerStore.is_virtual_keyboard_display = false;
                } else {
                    // ミニプレイヤーの表示中に他のページで仮想キーボードが開かれても、視聴画面のレイアウトには反映しない
                    this.playerStore.is_virtual_keyboard_display = this.playerStore.is_expanded;
                }
            };
        }
    },
    // 終了前に実行
    beforeUnmount() {

        // 視聴画面を離れる際に、ユーザーが設定しているテーマモードに戻す
        applyThemeMode(this.settingsStore.settings.theme_mode);

        // 仮想キーボード周りの操作をブラウザに戻す
        if ('virtualKeyboard' in navigator) {
            navigator.virtualKeyboard.overlaysContent = false;
            navigator.virtualKeyboard.ongeometrychange = null;
        }
    },
    methods: {

        // 通常の視聴画面とミニプレイヤーのどちらで表示しているかに応じて、ページ全体に影響する設定を切り替える
        applyPresentation() {
            // 通常の視聴画面では常にダークテーマを使用する (動画視聴時はダークテーマの方が見やすいため)
            // ミニプレイヤーの表示中は他のページを閲覧しているため、ユーザーが設定しているテーマモードに戻す
            applyThemeMode(this.playerStore.is_expanded === true ? 'Dark' : this.settingsStore.settings.theme_mode);
            // Virtual Keyboard API に対応している場合は、仮想キーボード周りの操作を自力で行うことをブラウザに伝える
            // 通常の視聴画面のみ
            if ('virtualKeyboard' in navigator) {
                navigator.virtualKeyboard.overlaysContent = this.playerStore.is_expanded;
            }
        },

        // プレイヤーの操作に合わせてコントロール UI を表示する
        setControlDisplayTimer(event: Event) {
            // ミニプレイヤーの表示中は専用の操作ボタンを使うため、DPlayer のコントロール UI は表示しない
            if (this.playerStore.is_mini_player === true) {
                return;
            }
            this.playerStore.event_emitter.emit('SetControlDisplayTimer', {event: event, is_player_region_event: true});
        },
    }
});

</script>
<style lang="scss">

// 上書きしたいスタイル

// コントロール表示時
.watch-container.watch-container--control-display {
    .watch-player__dplayer {
        .dplayer-controller-mask, .dplayer-controller {
            opacity: 1 !important;
            visibility: visible !important;
            .dplayer-comment-box {
                left: calc(68px + 20px);
                @include tablet-vertical {
                    left: calc(0px + 16px);
                }
                @include smartphone-horizontal {
                    left: calc(0px + 16px);
                }
                @include smartphone-vertical {
                    left: calc(0px + 16px);
                }
            }
        }
        .dplayer-notice {
            left: calc(68px + 30px);
            bottom: 62px;
            @include tablet-vertical {
                left: calc(0px + 16px);
                bottom: 62px !important;
            }
            @include smartphone-horizontal {
                left: calc(0px + 16px);
            }
            @include smartphone-vertical {
                left: calc(0px + 16px);
                bottom: 62px !important;
            }
        }
        .dplayer-info-panel {
            top: 82px;
            left: calc(68px + 30px);
            @include tablet-horizontal {
                left: calc(0px + 16px);
            }
            @include smartphone-horizontal {
                left: calc(0px + 16px);
            }
            @include smartphone-vertical {
                left: calc(0px + 16px);
            }
        }
        .dplayer-comment-setting-box {
            left: calc(68px + 20px);
            @include tablet-vertical {
                left: calc(0px + 16px);
            }
            @include smartphone-horizontal {
                left: calc(0px + 16px);
            }
            @include smartphone-vertical {
                left: calc(0px + 16px);
            }
        }
        .dplayer-mobile .dplayer-mobile-icon-wrap {
            opacity: 0.7 !important;
            visibility: visible !important;
        }
    }
}

// コントロール非表示時
.watch-container:not(.watch-container--control-display) {
    .watch-player__dplayer {
        .dplayer-danmaku {
            max-height: 100% !important;
            aspect-ratio: 16 / 9 !important;
        }
        .dplayer-notice {
            bottom: 20px !important;
        }
    }
}

// 非フルスクリーン時
.watch-container:not(.watch-container--fullscreen) {
    .watch-player__dplayer.dplayer-mobile {
        .dplayer-setting-box {
            @include smartphone-vertical {
                // スマホ縦画面かつ非フルスクリーン時のみ、設定パネルを画面下部にオーバーレイ配置
                position: fixed;
                left: 0px !important;
                right: 0px !important;
                bottom: env(safe-area-inset-bottom) !important;  // iPhone X 以降の Home Indicator の高さ分
                width: 100% !important;
                height: 100% !important;
                background: rgb(var(--v-theme-background));
                transform: translateY(40%) !important;
                z-index: 100 !important;
            }
            &.dplayer-setting-box-open {
                transform: translateY(0%) !important;
            }
        }
    }
}
// フルスクリーン時
.watch-container.watch-container--fullscreen {
    .watch-player__dplayer {
        .dplayer-controller {
            padding-left: 20px !important;
        }
        &.dplayer-mobile .dplayer-controller {
            padding-left: 30px !important;
            @include tablet-vertical {
                padding-left: 16px !important;
            }
            @include smartphone-horizontal {
                padding-left: 16px !important;
            }
            @include smartphone-vertical {
                padding-left: 16px !important;
            }
        }
        .dplayer-comment-box, .dplayer-comment-setting-box {
            left: 20px !important;
            @include tablet-vertical {
                left: 16px !important;
            }
            @include smartphone-horizontal {
                left: 16px !important;
            }
            @include smartphone-vertical {
                left: 16px !important;
            }
        }
    }
    .watch-header__back-icon {
        display: none !important;
    }
}

// フルスクリーン時 + コントロール表示時
.watch-container.watch-container--fullscreen.watch-container--control-display {
    .watch-player__dplayer {
        .dplayer-notice, .dplayer-info-panel {
            left: 30px !important;
            @include tablet-vertical {
                left: 16px !important;
            }
            @include smartphone-horizontal {
                left: 16px !important;
            }
            @include smartphone-vertical {
                left: 16px !important;
            }
        }
    }
}

// Document Picture-in-Picture 時
.watch-container.watch-container--document-pip {
    // ナビゲーションを強制表示
    .watch-navigation {
        opacity: 1 !important;
        visibility: visible !important;
    }
}

// ライブ視聴で追っかけ再生のシークバー (ChasePlaybackBar) を表示している + コントロール表示時のみ適用されるスタイル
// 通知がシークバーと重ならないよう、シークバーの上に表示する
.watch-container.watch-container--control-display .watch-player:has(> .chase-bar) {
    .watch-player__dplayer .dplayer-notice {
        bottom: 100px !important;
        @include smartphone-vertical {
            bottom: 88px !important;
        }
    }
}

// ビデオ視聴時 + コントロール表示時のみ適用されるスタイル
.watch-container.watch-container--video.watch-container--control-display {
    .watch-player__dplayer {
        .dplayer-notice {
            bottom: 74px !important;
        }
        &.dplayer-mobile .dplayer-notice {
            bottom: 71px !important;
            @include smartphone-vertical {
                bottom: 50px !important;
            }
        }
    }
}

// ビデオ視聴時 + フルスクリーン時のみ適用されるスタイル
.watch-container.watch-container--video.watch-container--fullscreen {
    .watch-player__dplayer {
        .dplayer-bar-wrap {
            width: calc(100% - (18px * 2)) !important;
        }
        &.dplayer-mobile .dplayer-bar-wrap {
            width: calc(100% - (30px * 2));
            @include tablet-horizontal {
                width: calc(100% - (30px * 2)) !important;
            }
            @include tablet-vertical {
                width: calc(100% - (18px * 2)) !important;
            }
            @include smartphone-horizontal {
                width: calc(100% - (18px * 2)) !important;
            }
            @include smartphone-vertical {
                width: calc(100% - (18px * 2)) !important;
            }
        }
    }
}

// Document Picture-in-Picture 時の「ピクチャー イン ピクチャーを再生しています」のテキスト
.watch-container {
    .playing-in-pip {
        display: flex;
        flex-direction: column;
        gap: 20px;
        align-items: center;
        justify-content: center;
        width: 100%;
        color: rgb(var(--v-theme-text-darken-1));
        font-size: 24px;
        padding: 20px;
        @include smartphone-vertical {
            aspect-ratio: 16 / 9;
        }

        &__close-button {
            padding: 12px 16px;
            border-radius: 8px;
            font-size: 15px;
            background: rgb(var(--v-theme-background-lighten-1));
            transition: background-color 0.15s;
            cursor: pointer;

            &:hover {
                background: rgb(var(--v-theme-background-lighten-2));
            }
        }
    }
}

// ミニプレイヤー表示時
// DPlayer の要素はそのままに、操作 UI だけを隠して MiniPlayer.vue の操作ボタンに置き換える
.watch-container.watch-container--mini {
    .watch-player__dplayer {
        // コメント (弾幕) はミニプレイヤーでも表示する
        // DPlayer がコンテナの幅からフォントサイズを計算して CSS 変数で指定するため、ここで font-size は上書きしない
        .dplayer-controller,
        .dplayer-controller-mask,
        .dplayer-notice,
        .dplayer-info-panel,
        .dplayer-comment-box,
        .dplayer-comment-setting-box,
        .dplayer-setting-box,
        .dplayer-bezel,
        .dplayer-mobile-icon-wrap {
            display: none !important;
        }
    }
    .watch-player__button, .watch-player__dplayer-setting-cover {
        display: none !important;
    }
    .watch-player__background-logo {
        height: 18px !important;
        right: 16px !important;
        bottom: 14px !important;
    }
}

</style>
<style lang="scss" scoped>

// 視聴画面全体のコンテナ
// どのページを表示していても App.vue の直下にあり、通常の視聴画面とミニプレイヤーは CSS だけで切り替える
.watch-shell {
    position: fixed;
    overflow: hidden;
}

// 通常の視聴画面: 画面全体に表示する
.watch-shell--expanded {
    top: 0;
    left: 0;
    width: 100%;
    height: 100vh;
    height: 100dvh;
    border-bottom: env(safe-area-inset-bottom) solid rgb(var(--v-theme-background));  // Home Indicator 分浮かせる余白の背景色
    background: rgb(var(--v-theme-black));
    z-index: 50;  // ヘッダー (z-index: 40) より手前に表示する
    // タブレット横画面・スマホ横画面のみ Home Indicator 分浮かせる余白の背景色を rgb(var(--v-theme-black)) にする
    // 映像の左右の黒い余白と背景色を合わせる
    @include tablet-horizontal {
        border-bottom: env(safe-area-inset-bottom) solid rgb(var(--v-theme-black));
    }
    @include smartphone-horizontal {
        border-bottom: env(safe-area-inset-bottom) solid rgb(var(--v-theme-black));
    }
}

// ミニプレイヤー: 画面右下に縮小して表示する
.watch-shell--mini {
    right: 24px;
    bottom: 24px;
    width: 400px;
    background: rgb(var(--v-theme-background-lighten-1));
    border-radius: 8px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4), 0 2px 8px rgba(0, 0, 0, 0.3);
    z-index: 1000;  // ダイアログ (z-index: 2400) よりは奥に表示する
    transition: box-shadow 0.2s ease;

    &:hover {
        box-shadow: 0 12px 32px rgba(0, 0, 0, 0.5), 0 4px 12px rgba(0, 0, 0, 0.4);
    }

    @include smartphone-horizontal {
        width: 320px;
        right: 16px;
        bottom: 16px;
    }
    @include smartphone-vertical {
        width: calc(100% - 24px);
        right: 12px;
        bottom: calc(env(safe-area-inset-bottom) + 64px);  // ボトムナビゲーションバーの上
    }

    // Document Picture-in-Picture ウインドウで再生している間は、ミニプレイヤーに映像がないため非表示にする
    &.watch-shell--document-pip {
        display: none;
    }
}

.watch-container {
    display: flex;
    width: calc(100% + 352px);  // パネルの幅分はみ出す
    height: 100%;
    transition: width 0.4s cubic-bezier(0.26, 0.68, 0.55, 0.99);
    @include tablet-vertical {
        flex-direction: column;
        width: 100%;
    }
    @include smartphone-horizontal {
        width: calc(100% + 310px); // パネルの幅分はみ出す
    }
    @include smartphone-vertical {
        flex-direction: column;
        width: 100%;
    }

    // コントロール表示時
    &.watch-container--control-display {
        .watch-content {
            cursor: auto !important;
        }
        .watch-navigation, .watch-header {
            opacity: 1 !important;
            visibility: visible !important;
        }
        // :deep() で子コンポーネントにも CSS が効くようにする
        // ref: https://qiita.com/buntafujikawa/items/b1703a2a4344fd326fe0
        .watch-player :deep() {
            .watch-player__button {
                opacity: 1 !important;
                visibility: visible !important;
            }
        }
    }

    // パネル表示時
    &.watch-container--panel-display {
        width: 100%;  // 画面幅に収めるように

        // パネルアイコンをハイライト
        .switch-button-panel .switch-button-icon {
            color: rgb(var(--v-theme-primary));
        }

        // タッチデバイスのみ、content-visibility: visible で明示的にパネルを描画する
        .watch-panel {
            @media (hover: none) {
                content-visibility: auto;
            }
        }
    }
    @include tablet-vertical {
        width: 100%;
        .watch-panel {
            @media (hover: none) {
                content-visibility: auto;
            }
        }
    }
    @include smartphone-vertical {
        width: 100%;
        .watch-panel {
            @media (hover: none) {
                content-visibility: auto;
            }
        }
    }

    // フルスクリーン時
    &.watch-container--fullscreen {

        // ナビゲーションを非表示
        .watch-navigation {
            display: none;
        }
        // ナビゲーションの分の余白を削除
        .watch-content {
            .watch-header {
                padding-left: 30px;
                @include tablet-vertical {
                    padding-left: 16px;
                }
                @include smartphone-horizontal {
                    padding-left: 16px;
                }
                @include smartphone-horizontal {
                    padding-left: 16px;
                }
            }
        }
    }

    .watch-content {
        display: flex;
        position: relative;
        width: 100%;
        cursor: none;
        @include smartphone-vertical {
            z-index: 5;  // スマホ縦画面のみ、シークバーのつまみを少しはみ出るように配置する
        }
    }

    // ミニプレイヤー表示時
    // ナビゲーション・ヘッダー・パネルは DOM を残したまま隠し、映像の領域だけを 16:9 で表示する
    &.watch-container--mini {
        flex-direction: column;
        width: 100%;
        height: auto;
        transition: none;  // パネルの開閉用のアニメーションで、映像の大きさが遅れて変わらないようにする
        .watch-navigation, .watch-header, .watch-panel {
            display: none;
        }
        .watch-content {
            flex-shrink: 0;
            aspect-ratio: 16 / 9;
            background: rgb(var(--v-theme-black));
            overflow: hidden;
        }
    }
}

</style>