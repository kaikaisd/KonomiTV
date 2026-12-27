<template>
    <Watch :playback_mode="'Video'" />
</template>
<script lang="ts">

import { mapStores } from 'pinia';
import { defineComponent } from 'vue';

import Watch from '@/components/Watch/Watch.vue';
import OfflineVideos from '@/services/OfflineVideos';
import PlayerController from '@/services/player/PlayerController';
import Videos from '@/services/Videos';
import usePlayerStore, { getActivePlayerController, setActivePlayerController } from '@/stores/PlayerStore';
import useSettingsStore from '@/stores/SettingsStore';

export default defineComponent({
    name: 'Video-Watch',
    components: {
        Watch,
    },
    data() {
        return {
            // ミニプレイヤーからの復帰中かどうか
            // created() で判定し、mounted() で DOM 操作を行うために保持する
            is_restoring_from_mini_player: false,
        };
    },
    computed: {
        ...mapStores(usePlayerStore, useSettingsStore),
    },
    // 開始時に実行
    created() {

        // 下記以外の視聴画面の開始処理は Watch コンポーネントの方で自動的に行われる

        // ミニプレイヤーからの復帰かどうかを判定する
        // ミニプレイヤーで同じ録画番組を再生中であれば、PlayerController を破棄せずにそのまま引き継ぐ
        const existing_controller = getActivePlayerController();
        const mini_player_state = this.playerStore.mini_player_state;
        if (existing_controller && this.playerStore.is_mini_player && mini_player_state &&
            mini_player_state.playback_mode === 'Video' &&
            mini_player_state.video_id === parseFloat(this.$route.params.video_id as string)) {

            // ミニプレイヤーから復帰: フラグを立てて mounted() で DOM 操作を行う
            // created() 時点では Watch コンポーネントの DOM がまだ存在しないため、
            // DPlayer の DOM 要素を視聴画面に戻す操作は mounted() まで遅延させる必要がある
            this.is_restoring_from_mini_player = true;
            return;
        }

        // ミニプレイヤーが別の番組または別のモードで再生中の場合は、先にミニプレイヤーを閉じる
        if (this.playerStore.is_mini_player) {
            this.playerStore.closeMiniPlayer();
        }

        // 再生セッションを初期化
        this.init();
    },
    // DOM がマウントされた後に実行
    mounted() {
        // ミニプレイヤーからの復帰時: DOM が準備できたので DPlayer の DOM 要素を視聴画面に戻す
        if (this.is_restoring_from_mini_player) {
            this.playerStore.restoreFromMiniPlayer();
            this.is_restoring_from_mini_player = false;
        }
    },
    // チャンネル切り替え時に実行
    // コンポーネント（インスタンス）は再利用される
    // ref: https://v3.router.vuejs.org/ja/guide/advanced/navigation-guards.html#%E3%83%AB%E3%83%BC%E3%83%88%E5%8D%98%E4%BD%8D%E3%82%AB%E3%82%99%E3%83%BC%E3%83%88%E3%82%99
    beforeRouteUpdate(to, from, next) {

        // 前の再生セッションを破棄して終了し、完了を待ってから再度初期化する
        const destroy_promise = this.destroy();
        destroy_promise.then(() => this.init());

        // 次のルートに置き換え
        next();
    },
    // 終了前に実行
    beforeUnmount() {

        // ミニプレイヤーモードに移行中の場合は、PlayerController を破棄せずに保持する
        // DPlayer の DOM 要素は既に minimizePlayer() で永続コンテナに退避済みなので、ここでは破棄しない
        if (this.playerStore.is_mini_player) {
            return;
        }

        // destroy() を実行
        // 別のページへ遷移するため、DPlayer のインスタンスを確実に破棄する
        // さもなければ、ブラウザがリロードされるまでバックグラウンドで永遠に再生され続けてしまう
        this.destroy();

        // 上記以外の視聴画面の終了処理は Watch コンポーネントの方で自動的に行われる
    },
    methods: {

        // 再生セッションを初期化する
        async init() {

            // URL 上の録画番組 ID が未定義なら実行しない (フェイルセーフ)
            // 基本あり得ないはずだが、念のため
            if (this.$route.params.video_id === undefined) {
                this.$router.push({path: '/not-found/'});
                return;
            }

            const video_id_text = this.$route.params.video_id;
            if (typeof video_id_text !== 'string' || /^[1-9]\d*$/.test(video_id_text) === false) {
                this.$router.push({path: '/not-found/'});
                return;
            }
            const video_id = Number(video_id_text);

            // オフライン保存ページから開いた場合は保存時点の番組情報を使い、通常再生の通信失敗時だけ保存版へ切り替える
            let offline_video = this.$route.query.source === 'offline' ? await OfflineVideos.getVideo(video_id) : null;
            let recorded_program = offline_video?.program ?? await Videos.fetchVideo(video_id);
            if (recorded_program === null && offline_video === null) {
                offline_video = await OfflineVideos.getVideo(video_id);
                recorded_program = offline_video?.program ?? null;
            }
            if (recorded_program === null) {
                this.$router.push({path: '/not-found/'});
                return;
            }
            this.playerStore.recorded_program = recorded_program;
            this.playerStore.is_offline_playback = offline_video !== null;
            this.playerStore.offline_video = offline_video;

            // URL の ?t= で再生を始める位置 (秒) が指定されている場合は、視聴履歴の位置よりそちらを優先する
            // ライブ視聴画面の追っかけ再生のシークバーから、クリックした位置で録画中の番組を開く際に使う
            const seek_seconds_text = this.$route.query.t;
            const seek_seconds = typeof seek_seconds_text === 'string' && /^\d+(\.\d+)?$/.test(seek_seconds_text) ?
                Number(seek_seconds_text) : null;

            // PlayerController を初期化し、グローバル参照にも設定する
            const controller = new PlayerController('Video');
            setActivePlayerController(controller);
            await controller.init({default_quality: null, playback_rate: null, seek_seconds: seek_seconds});
        },

        // 再生セッションを破棄する
        // 再生する録画番組を切り替える際にも実行される
        async destroy() {

            // PlayerController を破棄
            const controller = getActivePlayerController();
            if (controller !== null) {
                await controller.destroy();
                setActivePlayerController(null);
            }
        }
    }
});

</script>
