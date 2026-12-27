<template>
    <!-- 映像エリアに重ねるオーバーレイ: クリックで通常の視聴画面に戻る -->
    <div class="mini-player__overlay" @click="playbackSession.expand()">
        <Icon icon="fluent:arrow-maximize-20-filled" width="28px" />
    </div>
    <!-- 情報バー: チャンネルロゴ・タイトル・コントロールボタン -->
    <div class="mini-player__info">
        <img v-if="playback_mode === 'Live'" class="mini-player__logo"
            :src="`${Utils.api_base_url}/channels/${channelsStore.channel.current.id}/logo`"
            @click="playbackSession.expand()">
        <span class="mini-player__title" @click="playbackSession.expand()" v-html="title"></span>
        <div class="mini-player__controls">
            <!-- 再生/一時停止ボタン -->
            <button class="mini-player__button" @click="playbackSession.togglePlayPause()"
                v-ftooltip.top="playerStore.is_video_paused ? '再生' : '一時停止'">
                <Icon :icon="playerStore.is_video_paused ? 'fluent:play-20-filled' : 'fluent:pause-20-filled'" width="22px" />
            </button>
            <!-- 閉じるボタン -->
            <button class="mini-player__button" @click="playbackSession.stop()" v-ftooltip.top="'閉じる'">
                <Icon icon="fluent:dismiss-20-filled" width="22px" />
            </button>
        </div>
    </div>
</template>
<script lang="ts" setup>

import { computed } from 'vue';

import playbackSession from '@/services/player/PlaybackSessionController';
import useChannelsStore from '@/stores/ChannelsStore';
import usePlayerStore from '@/stores/PlayerStore';
import Utils, { ProgramUtils } from '@/utils';

// ミニプレイヤーの操作 UI
// 映像そのものは Watch.vue がプレイヤーを縮小して表示しているため、ここではその上に重ねるオーバーレイと情報バーだけを表示する
const props = defineProps<{
    playback_mode: 'Live' | 'Video';
}>();

const channelsStore = useChannelsStore();
const playerStore = usePlayerStore();

// 再生中の番組のタイトル (ライブ視聴中に番組が切り替わったときは、チャンネル情報の更新に合わせて変わる)
const title = computed(() => ProgramUtils.decorateProgramInfo(
    props.playback_mode === 'Live' ? channelsStore.channel.current.program_present : playerStore.recorded_program, 'title',
));

</script>
<style lang="scss" scoped>

// ホバー時のオーバーレイ (最大化アイコン)
.mini-player__overlay {
    display: flex;
    align-items: center;
    justify-content: center;
    position: absolute;
    top: 0;
    left: 0;
    width: 100%;
    aspect-ratio: 16 / 9;
    background: rgba(0, 0, 0, 0.35);
    color: rgb(255, 255, 255);
    opacity: 0;
    transition: opacity 0.2s ease;
    z-index: 10;  // データ放送や字幕を含む、プレイヤー内のすべての要素より手前に表示する
    cursor: pointer;

    // タッチデバイスで hover を無効にする
    @media (hover: hover) {
        &:hover {
            opacity: 1;
        }
    }
}

.mini-player__info {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 8px 8px 12px;
}

.mini-player__logo {
    flex-shrink: 0;
    width: 44px;
    height: 26px;
    border-radius: 4px;
    background: linear-gradient(150deg, rgb(var(--v-theme-gray)), rgb(var(--v-theme-background-lighten-2)));
    object-fit: cover;
    cursor: pointer;
    user-select: none;
}

.mini-player__title {
    flex: 1;
    font-size: 13px;
    font-weight: 500;
    line-height: 1.4;
    color: rgb(var(--v-theme-text));
    cursor: pointer;
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;

    &:hover {
        color: rgb(var(--v-theme-primary));
    }
}

.mini-player__controls {
    display: flex;
    align-items: center;
    gap: 2px;
    flex-shrink: 0;
}

.mini-player__button {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    border: none;
    border-radius: 50%;
    background: transparent;
    color: rgb(var(--v-theme-text));
    cursor: pointer;
    transition: background-color 0.15s ease;

    &:hover {
        background: rgba(var(--v-theme-text), 0.1);
    }
}

</style>
