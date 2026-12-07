<template>
    <v-dialog max-width="770" transition="slide-y-transition" :model-value="show" @update:model-value="$emit('update:show', $event)">
        <v-card class="video-info">
            <v-card-title class="px-5 pt-6 pb-3 d-flex align-center font-weight-bold" style="height: 60px;">
                <Icon icon="fluent:document-20-filled" height="26px" />
                <span class="ml-3">録画ファイル情報</span>
                <v-spacer></v-spacer>
                <div v-ripple class="d-flex align-center rounded-circle cursor-pointer px-2 py-2" @click="$emit('update:show', false)">
                    <Icon icon="fluent:dismiss-12-filled" width="23px" height="23px" />
                </div>
            </v-card-title>
            <div class="px-5 pb-6">
                <div class="text-subtitle-1 d-flex align-center font-weight-bold mt-2">
                    <Icon icon="fluent:video-clip-20-filled" width="24px" height="20px" />
                    <span class="ml-2">ファイル情報</span>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">ファイルパス</div>
                    <div class="video-info__item-value">{{program.recorded_video.file_path}}</div>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">ファイルサイズ</div>
                    <div class="video-info__item-value">{{Utils.formatBytes(program.recorded_video.file_size)}}</div>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">録画期間</div>
                    <div class="video-info__item-value">
                        {{ProgramUtils.getRecordingTime(program)}}
                    </div>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">最終更新日時</div>
                    <div class="video-info__item-value">
                        {{Utils.apply28HourClock(dayjs(program.recorded_video.file_modified_at).format('YYYY/MM/DD (dd) HH:mm:ss'))}}
                    </div>
                </div>
                <div class="text-subtitle-1 d-flex align-center font-weight-bold mt-3">
                    <Icon icon="fluent:pulse-20-filled" width="24px" height="20px" />
                    <span class="ml-2">録画品質</span>
                </div>
                <template v-if="hasPacketCounts">
                    <div class="video-info__item">
                        <div class="video-info__item-label">ドロップ</div>
                        <div class="video-info__item-value" :class="{'video-info__item-value--warning': (program.recorded_video.packet_drop_count ?? 0) > 0}">
                            {{formatCount(program.recorded_video.packet_drop_count)}}
                        </div>
                    </div>
                    <div class="video-info__item">
                        <div class="video-info__item-label">エラー</div>
                        <div class="video-info__item-value" :class="{'video-info__item-value--warning': (program.recorded_video.packet_error_count ?? 0) > 0}">
                            {{formatCount(program.recorded_video.packet_error_count)}}
                        </div>
                    </div>
                    <div class="video-info__item">
                        <div class="video-info__item-label">スクランブル</div>
                        <div class="video-info__item-value" :class="{'video-info__item-value--warning': (program.recorded_video.packet_scramble_count ?? 0) > 0}">
                            {{formatCount(program.recorded_video.packet_scramble_count)}}
                        </div>
                    </div>
                    <div class="video-info__item" v-if="(recordingErrors?.resync_skipped_bytes ?? 0) > 0">
                        <div class="video-info__item-label">同期外れ</div>
                        <div class="video-info__item-value video-info__item-value--warning">
                            {{Utils.formatBytes(recordingErrors!.resync_skipped_bytes!)}} を読み飛ばし
                        </div>
                    </div>
                    <!-- PID (ストリーム) ごとの内訳: どのストリームでドロップが発生したかを示す -->
                    <div class="video-info__item" v-if="recordingErrors !== null && recordingErrors.pids.length > 0">
                        <div class="video-info__item-label">ストリーム別</div>
                        <div class="video-info__item-value">
                            <div class="video-info__pid-table-wrapper">
                                <table class="video-info__pid-table">
                                    <thead>
                                        <tr>
                                            <th>PID</th>
                                            <th>種別</th>
                                            <th class="text-right">パケット数</th>
                                            <th class="text-right">ドロップ</th>
                                            <th class="text-right">スクランブル</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        <tr v-for="pid in recordingErrors.pids" :key="pid.pid"
                                            :class="{'video-info__pid-table-row--warning': pid.drop > 0 || pid.scramble > 0}">
                                            <td>0x{{pid.pid.toString(16).toUpperCase().padStart(4, '0')}}</td>
                                            <td>{{pid.description !== '' ? pid.description : '-'}}</td>
                                            <td class="text-right">{{pid.total.toLocaleString()}}</td>
                                            <td class="text-right">{{pid.drop.toLocaleString()}}</td>
                                            <td class="text-right">{{pid.scramble.toLocaleString()}}</td>
                                        </tr>
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    </div>
                    <div class="video-info__item" v-else-if="isLoadingRecordingErrors === true">
                        <div class="video-info__item-label">ストリーム別</div>
                        <div class="video-info__item-value">読み込み中...</div>
                    </div>
                </template>
                <div class="video-info__item" v-else>
                    <div class="video-info__item-label">ドロップ情報</div>
                    <div class="video-info__item-value">
                        なし (録画ファイルと同じフォルダに .err ファイルが見つかりませんでした)
                    </div>
                </div>
                <div class="text-subtitle-1 d-flex align-center font-weight-bold mt-3">
                    <Icon icon="fluent:video-20-filled" width="24px" height="20px" />
                    <span class="ml-2">映像情報</span>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">コーデック</div>
                    <div class="video-info__item-value">{{program.recorded_video.video_codec}} ({{program.recorded_video.video_codec_profile}})</div>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">解像度</div>
                    <div class="video-info__item-value">{{program.recorded_video.video_resolution_width}}×{{program.recorded_video.video_resolution_height}}</div>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">フレームレート</div>
                    <div class="video-info__item-value">{{program.recorded_video.video_frame_rate}} fps</div>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">スキャン方式</div>
                    <div class="video-info__item-value">{{program.recorded_video.video_scan_type}}</div>
                </div>
                <div class="text-subtitle-1 d-flex align-center font-weight-bold mt-3">
                    <Icon icon="fluent:speaker-2-20-filled" width="24px" height="20px" />
                    <span class="ml-2">音声情報（主音声）</span>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">コーデック</div>
                    <div class="video-info__item-value">{{program.recorded_video.primary_audio_codec}}</div>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">チャンネル</div>
                    <div class="video-info__item-value">{{program.recorded_video.primary_audio_channel}}</div>
                </div>
                <div class="video-info__item">
                    <div class="video-info__item-label">サンプリングレート</div>
                    <div class="video-info__item-value">{{program.recorded_video.primary_audio_sampling_rate ? `${program.recorded_video.primary_audio_sampling_rate / 1000}kHz` : '不明'}}</div>
                </div>

                <div v-if="program.recorded_video.secondary_audio_codec" class="text-subtitle-1 d-flex align-center font-weight-bold mt-3">
                    <Icon icon="fluent:speaker-2-20-filled" width="24px" height="20px" />
                    <span class="ml-2">音声情報（副音声）</span>
                </div>
                <template v-if="program.recorded_video.secondary_audio_codec">
                    <div class="video-info__item">
                        <div class="video-info__item-label">コーデック</div>
                        <div class="video-info__item-value">{{program.recorded_video.secondary_audio_codec}}</div>
                    </div>
                    <div class="video-info__item">
                        <div class="video-info__item-label">チャンネル</div>
                        <div class="video-info__item-value">{{program.recorded_video.secondary_audio_channel}}</div>
                    </div>
                    <div class="video-info__item">
                        <div class="video-info__item-label">サンプリングレート</div>
                        <div class="video-info__item-value">{{program.recorded_video.secondary_audio_sampling_rate ? `${program.recorded_video.secondary_audio_sampling_rate / 1000}kHz` : '不明'}}</div>
                    </div>
                </template>
            </div>
        </v-card>
    </v-dialog>
</template>
<script lang="ts" setup>

import { computed, ref, watch } from 'vue';

import Videos, { IRecordedProgram, IRecordingErrors } from '@/services/Videos';
import Utils, { ProgramUtils, dayjs } from '@/utils';

// Props
const props = defineProps<{
    program: IRecordedProgram;
    show: boolean;
}>();

// 録画時のドロップ・エラー・スクランブルの件数が記録されているか
// (.err ファイルがなかった録画では、いずれも null になっている)
const hasPacketCounts = computed(() => {
    const recordedVideo = props.program.recorded_video;
    return recordedVideo.packet_drop_count !== null ||
        recordedVideo.packet_error_count !== null ||
        recordedVideo.packet_scramble_count !== null;
});

// PID (ストリーム) ごとの内訳を含む、ドロップの詳細 (ダイアログを開いたときにサーバーから取得する)
const recordingErrors = ref<IRecordingErrors | null>(null);
// ドロップの詳細を取得中かどうか
const isLoadingRecordingErrors = ref(false);

// ダイアログが開かれたら、ドロップの詳細を取得する
// 録画番組ごとに内容が異なるため、開くたびに取得し直す (.err ファイルの読み取りは軽い処理)
watch(() => props.show, async (show) => {
    if (show === false || hasPacketCounts.value === false) {
        return;
    }
    recordingErrors.value = null;
    isLoadingRecordingErrors.value = true;
    recordingErrors.value = await Videos.fetchRecordingErrors(props.program.id);
    isLoadingRecordingErrors.value = false;
}, { immediate: true });

// 件数を表示用の文字列に整形する (記録されていない場合は「不明」)
const formatCount = (count: number | null): string => {
    return count === null ? '不明' : `${count.toLocaleString()} 件`;
};

// Emits
defineEmits<{
    (e: 'update:show', value: boolean): void;
}>();

</script>
<style lang="scss" scoped>

.video-info {
    &__item {
        display: flex;
        margin-top: 8px;

        &-label {
            flex-shrink: 0;
            width: 140px;
            color: rgb(var(--v-theme-text-darken-1));
            font-size: 14px;
        }

        &-value {
            flex-grow: 1;
            min-width: 0;
            font-size: 14px;
            word-break: break-word;

            &--warning {
                color: rgb(var(--v-theme-warning));
                font-weight: bold;
            }
        }
    }

    // PID (ストリーム) ごとの内訳の表 (スマートフォンでは横スクロールさせる)
    &__pid-table-wrapper {
        overflow-x: auto;
    }
    &__pid-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 13px;
        font-variant-numeric: tabular-nums;
        white-space: nowrap;

        th, td {
            padding: 4px 8px;
            border-bottom: 1px solid rgb(var(--v-theme-background-lighten-2));
        }
        th {
            color: rgb(var(--v-theme-text-darken-1));
            font-weight: normal;
            text-align: left;
        }
        th:first-child, td:first-child {
            padding-left: 0;
        }

        // ドロップ・スクランブルが発生したストリームの行を強調する
        &-row--warning td {
            color: rgb(var(--v-theme-warning));
            font-weight: bold;
        }
    }
}

</style>
