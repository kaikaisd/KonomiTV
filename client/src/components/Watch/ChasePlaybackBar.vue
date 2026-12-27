<template>
    <!-- ライブ視聴中のチャンネルで番組を録画しているときだけ、録画の始まりから現在までのシークバーを表示する -->
    <!-- シークバーの位置をクリックすると、録画中の番組の追っかけ再生にその位置から切り替える -->
    <div v-if="recordingProgram !== null" class="chase-bar" :class="{'chase-bar--display': playerStore.is_control_display}"
        @mousemove="playerStore.event_emitter.emit('SetControlDisplayTimer', {event: $event})"
        @click.stop>
        <div class="chase-bar__header">
            <span class="chase-bar__recording-dot"></span>
            <span class="chase-bar__label">録画中</span>
            <span class="chase-bar__title">{{ recordingProgram.title }}</span>
            <span class="chase-bar__time">{{ startTimeLabel }} 〜</span>
            <v-spacer />
            <button v-ripple class="chase-bar__button" @click="startChasePlayback(null)">
                <Icon icon="fluent:previous-16-filled" width="15px" />
                <span class="ml-1">最初から追っかけ再生</span>
            </button>
        </div>
        <div class="chase-bar__track" ref="track"
            @mousemove="updateHover" @mouseleave="hoverRatio = null" @click="seekFromEvent">
            <!-- 録画済みの範囲 (録画の始まりから現在まで) -->
            <div class="chase-bar__recorded" :style="{width: `${recordedRatio * 100}%`}"></div>
            <!-- マウスを乗せている位置 -->
            <div v-if="hoverRatio !== null" class="chase-bar__hover" :style="{left: `${hoverRatio * 100}%`}">
                <div class="chase-bar__hover-label">{{ hoverLabel }}</div>
            </div>
            <!-- 現在 (ライブ) の位置 -->
            <div class="chase-bar__live" :style="{left: `${recordedRatio * 100}%`}"></div>
        </div>
    </div>
</template>
<script setup lang="ts">

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

import Videos, { IRecordedProgram, isChasePlaybackProgram } from '@/services/Videos';
import useChannelsStore from '@/stores/ChannelsStore';
import usePlayerStore from '@/stores/PlayerStore';
import { dayjs } from '@/utils';

const channelsStore = useChannelsStore();
const playerStore = usePlayerStore();
const router = useRouter();

// 視聴中のチャンネルで録画中の番組 (録画していない場合は null)
const recordingProgram = ref<IRecordedProgram | null>(null);
// シークバーの DOM 要素 (クリック・マウス位置の計算に使う)
const track = ref<HTMLDivElement | null>(null);
// マウスを乗せているシークバー上の位置 (0〜1, 乗せていない場合は null)
const hoverRatio = ref<number | null>(null);
// 録画済みの範囲を進めるための現在時刻 (1 秒ごとに更新する)
const now = ref(dayjs());

// 録画中の番組を確認する間隔 (ミリ秒)
// 録画は番組の切り替わりに合わせて始まるため、番組情報の更新と同じくらいの間隔で確認すれば十分
const RECORDING_CHECK_INTERVAL_MS = 30 * 1000;
let recordingCheckTimerId: number | null = null;
let clockTimerId: number | null = null;

// 録画ファイルの先頭に当たる時刻
// 追っかけ再生の再生位置 0 秒は録画ファイルの先頭のため、ここからの経過秒数がそのまま再生位置になる
// 録画開始時刻が分からない場合は、番組開始時刻から録画開始マージンを引いた時刻とみなす
const recordingStartTime = computed(() => {
    const program = recordingProgram.value;
    if (program === null) return null;
    if (program.recorded_video.recording_start_time !== null) {
        return dayjs(program.recorded_video.recording_start_time);
    }
    return dayjs(program.start_time).subtract(program.recording_start_margin, 'second');
});

// 録画が終わる予定の時刻 (番組終了時刻 + 録画終了マージン)
const recordingEndTime = computed(() => {
    const program = recordingProgram.value;
    if (program === null) return null;
    return dayjs(program.end_time).add(program.recording_end_margin, 'second');
});

// シークバー全体 (録画の始まりから終わる予定まで) のうち、録画済みの割合
const recordedRatio = computed(() => {
    if (recordingStartTime.value === null || recordingEndTime.value === null) return 0;
    const total = recordingEndTime.value.diff(recordingStartTime.value);
    if (total <= 0) return 1;
    return Math.min(Math.max(now.value.diff(recordingStartTime.value) / total, 0), 1);
});

// 録画を始めた時刻の表示
const startTimeLabel = computed(() => recordingStartTime.value?.format('HH:mm') ?? '');

// マウスを乗せている位置の時刻と、現在からどれだけ前かの表示
const hoverLabel = computed(() => {
    if (hoverRatio.value === null || recordingStartTime.value === null || recordingEndTime.value === null) return '';
    const total = recordingEndTime.value.diff(recordingStartTime.value);
    const time = recordingStartTime.value.add(total * Math.min(hoverRatio.value, recordedRatio.value), 'millisecond');
    const minutesAgo = Math.floor(now.value.diff(time) / 60000);
    return `${time.format('HH:mm:ss')}${minutesAgo >= 1 ? ` (${minutesAgo} 分前)` : ' (ライブ)'}`;
});

/**
 * 視聴中のチャンネルで録画中の番組を取得する
 * 録画中の番組が複数ある場合 (番組の切り替わり直後など) は、録画を始めたのが最も新しいものを使う
 */
async function fetchRecordingProgram() {
    const channelId = channelsStore.channel.current.id;
    // チャンネル情報の取得前 (ダミーの ID) は問い合わせない
    if (channelId === '' || channelId.startsWith('NID0-')) {
        recordingProgram.value = null;
        return;
    }
    const result = await Videos.fetchVideos('desc', 1, null, channelId, null, 'Recording', 5);
    // 取得している間に別のチャンネルへ切り替えた場合は、古い結果を使わない
    if (channelsStore.channel.current.id !== channelId) return;
    const candidates = (result?.recorded_programs ?? [])
        .filter((program) => isChasePlaybackProgram(program) && dayjs(program.start_time).isBefore(dayjs().add(1, 'minute')));
    recordingProgram.value = candidates[0] ?? null;
}

// マウスの位置から、シークバー上の位置 (0〜1) を求める
function getRatioFromEvent(event: MouseEvent): number | null {
    if (track.value === null) return null;
    const rect = track.value.getBoundingClientRect();
    if (rect.width === 0) return null;
    return Math.min(Math.max((event.clientX - rect.left) / rect.width, 0), 1);
}

function updateHover(event: MouseEvent) {
    hoverRatio.value = getRatioFromEvent(event);
}

/**
 * 録画中の番組の追っかけ再生を開始する
 * @param seekSeconds 再生を始める位置 (録画ファイルの先頭からの秒数, null の場合は視聴履歴の位置または番組の最初から)
 */
function startChasePlayback(seekSeconds: number | null) {
    const program = recordingProgram.value;
    if (program === null) return;
    const query = seekSeconds !== null ? {t: Math.floor(seekSeconds).toString()} : undefined;
    router.push({path: `/videos/watch/${program.id}`, query});
}

// シークバーのクリックした位置から追っかけ再生を始める
// 録画済みの範囲より右 (まだ放送されていない時間) をクリックした場合は、ライブのまま何もしない
function seekFromEvent(event: MouseEvent) {
    const ratio = getRatioFromEvent(event);
    if (ratio === null || recordingStartTime.value === null || recordingEndTime.value === null) return;
    if (ratio >= recordedRatio.value) return;
    const total = recordingEndTime.value.diff(recordingStartTime.value) / 1000;
    // HLS のセグメントが作られていない末尾付近へ飛ばないよう、現在より 10 秒以上前に限る
    const recordedSeconds = now.value.diff(recordingStartTime.value) / 1000;
    startChasePlayback(Math.min(total * ratio, Math.max(recordedSeconds - 10, 0)));
}

// チャンネルを切り替えたら、そのチャンネルで録画中の番組を取得し直す
watch(() => channelsStore.channel.current.id, () => {
    recordingProgram.value = null;
    fetchRecordingProgram();
});

onMounted(() => {
    fetchRecordingProgram();
    recordingCheckTimerId = window.setInterval(fetchRecordingProgram, RECORDING_CHECK_INTERVAL_MS);
    clockTimerId = window.setInterval(() => {
        now.value = dayjs();
        // 録画が終わる予定の時刻を過ぎたら、次の確認を待たずに隠す (録画が延長された場合は次の確認で再表示される)
        if (recordingEndTime.value !== null && now.value.isAfter(recordingEndTime.value)) {
            recordingProgram.value = null;
        }
    }, 1000);
});

onBeforeUnmount(() => {
    if (recordingCheckTimerId !== null) window.clearInterval(recordingCheckTimerId);
    if (clockTimerId !== null) window.clearInterval(clockTimerId);
});

</script>
<style lang="scss" scoped>

// DPlayer のシークバー (ライブ視聴時は非表示) と同じ位置・幅に表示する
.chase-bar {
    position: absolute;
    left: calc(68px + 18px);
    right: 18px;
    bottom: 54px;
    z-index: 5;
    opacity: 0;
    visibility: hidden;
    transition: opacity 0.3s ease, visibility 0.3s ease;
    @include tablet-vertical {
        left: 18px;
    }
    @include smartphone-horizontal {
        left: 18px;
    }
    @include smartphone-vertical {
        left: 12px;
        right: 12px;
        bottom: 46px;
    }

    &--display {
        opacity: 1;
        visibility: visible;
    }

    &__header {
        display: flex;
        align-items: center;
        gap: 6px;
        margin-bottom: 6px;
        font-size: 12.5px;
        color: rgb(var(--v-theme-text));
        text-shadow: 0 0 4px rgba(0, 0, 0, 0.8);
        white-space: nowrap;
    }

    &__recording-dot {
        flex-shrink: 0;
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: rgb(var(--v-theme-error));
    }

    &__label {
        flex-shrink: 0;
        font-weight: bold;
    }

    &__title {
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        @include smartphone-vertical {
            display: none;
        }
    }

    &__time {
        flex-shrink: 0;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__button {
        display: flex;
        align-items: center;
        flex-shrink: 0;
        padding: 3px 10px;
        border-radius: 12px;
        font-size: 12px;
        color: rgb(var(--v-theme-text));
        background: rgba(0, 0, 0, 0.45);
    }

    &__track {
        position: relative;
        height: 6px;
        border-radius: 3px;
        background: rgba(255, 255, 255, 0.25);
        cursor: pointer;

        // クリックしやすいよう、見た目より上下に広い範囲で反応させる
        &::before {
            content: '';
            position: absolute;
            top: -8px;
            bottom: -8px;
            left: 0;
            right: 0;
        }
    }

    &__recorded {
        position: absolute;
        top: 0;
        left: 0;
        bottom: 0;
        border-radius: 3px;
        background: rgb(var(--v-theme-primary));
        pointer-events: none;
    }

    &__live {
        position: absolute;
        top: 50%;
        width: 12px;
        height: 12px;
        border-radius: 50%;
        background: rgb(var(--v-theme-error));
        transform: translate(-50%, -50%);
        pointer-events: none;
    }

    &__hover {
        position: absolute;
        top: 0;
        bottom: 0;
        width: 2px;
        background: rgb(var(--v-theme-text));
        transform: translateX(-50%);
        pointer-events: none;
    }

    &__hover-label {
        position: absolute;
        // シークバーの上の見出し (録画中・番組名) と重ならないよう、見出しより上に表示する
        bottom: 32px;
        left: 50%;
        padding: 2px 6px;
        border-radius: 4px;
        font-size: 12px;
        color: rgb(var(--v-theme-text));
        background: rgba(0, 0, 0, 0.75);
        transform: translateX(-50%);
        white-space: nowrap;
    }
}

</style>
