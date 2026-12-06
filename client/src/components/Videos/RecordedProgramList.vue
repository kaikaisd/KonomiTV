<template>
    <div class="recorded-program-list" :class="{'recorded-program-list--show-sort': !hideSort}">
        <div class="recorded-program-list__header" v-if="!hideHeader">
            <h2 class="recorded-program-list__title">
                <div v-if="showBackButton" v-ripple class="recorded-program-list__title-back" @click="$router.back()">
                    <Icon icon="fluent:chevron-left-12-filled" width="27px" />
                </div>
                <span class="recorded-program-list__title-text">{{title}}</span>
                <div class="recorded-program-list__title-count" v-if="!showMoreButton">
                    <template v-if="isSearching">
                        <Icon icon="line-md:loading-twotone-loop" class="mr-1 spin" width="20px" height="20px" />
                        <span>検索中...</span>
                    </template>
                    <template v-else>{{displayTotal}}件</template>
                </div>
            </h2>
            <div class="recorded-program-list__actions" :class="{'recorded-program-list__actions--mylist': forMylist}">
                <!-- リスト/カードグリッド切り替えボタン -->
                <v-btn-toggle v-if="!hideViewToggle" v-model="view_mode" mandatory density="compact"
                    class="recorded-program-list__view-toggle mr-2" color="primary" rounded="lg">
                    <v-btn value="list" size="small" v-ftooltip="'リスト表示'">
                        <Icon icon="fluent:apps-list-20-regular" width="18px" height="18px" />
                    </v-btn>
                    <v-btn value="card" size="small" v-ftooltip="'カードグリッド表示'">
                        <Icon icon="fluent:grid-20-regular" width="18px" height="18px" />
                    </v-btn>
                    <v-btn value="card4x3" size="small" v-ftooltip="'カードグリッド表示 (4 × 3)'">
                        <Icon icon="fluent:table-20-regular" width="18px" height="18px" />
                    </v-btn>
                </v-btn-toggle>
                <v-select v-if="!hideSort"
                    v-model="sort_order"
                    :items="forMylist ? [
                        { title: '追加が新しい順', value: 'mylist_added_desc' },
                        { title: '追加が古い順', value: 'mylist_added_asc' },
                        { title: '録画が新しい順', value: 'recorded_desc' },
                        { title: '録画が古い順', value: 'recorded_asc' },
                    ] : [
                        { title: '新しい順', value: 'desc' },
                        { title: '古い順', value: 'asc' },
                    ]"
                    item-title="title"
                    item-value="value"
                    class="recorded-program-list__sort"
                    color="primary"
                    bg-color="background-lighten-1"
                    variant="solo"
                    density="comfortable"
                    hide-details
                    @update:model-value="$emit('update:sortOrder', $event)">
                </v-select>
                <v-btn v-if="showMoreButton"
                    variant="text"
                    class="recorded-program-list__more"
                    @click="$emit('more')">
                    <span class="text-primary">もっと見る</span>
                    <Icon icon="fluent:chevron-right-12-regular" width="18px" class="ml-1 text-text-darken-1" style="margin: 0px -4px;" />
                </v-btn>
            </div>
        </div>
        <slot name="after-header"></slot>
        <div class="recorded-program-list__grid"
            :class="{
                'recorded-program-list__grid--loading': isLoading || isSearching,
                'recorded-program-list__grid--empty': displayTotal === 0 && showEmptyMessage,
                'recorded-program-list__grid--searching': isSearching,
                'recorded-program-list__grid--card': view_mode !== 'list',
                'recorded-program-list__grid--card-4x3': view_mode === 'card4x3',
            }">
            <div class="recorded-program-list__empty"
                :class="{
                    'recorded-program-list__empty--show': displayTotal === 0 && showEmptyMessage && !isSearching,
                }">
                <div class="recorded-program-list__empty-content">
                    <Icon class="recorded-program-list__empty-icon" :icon="emptyIcon" width="54px" height="54px" />
                    <!-- 空メッセージは外部文字列をテキストとして表示し、改行は固定の <br> 要素として構造的に描画する -->
                    <!-- 検索 query などの外部文字列が HTML として解釈される反射型 XSS を防ぐため、v-html は使わない -->
                    <h2>
                        <template v-for="(line, index) in emptyMessageLines" :key="index">
                            <br v-if="index > 0" class="d-sm-none">
                            {{ line }}
                        </template>
                    </h2>
                    <div class="recorded-program-list__empty-submessage"
                        v-if="emptySubMessage">
                        <template v-for="(line, index) in emptySubMessageLines" :key="index">
                            <br v-if="index > 0" class="d-sm-none">
                            {{ line }}
                        </template>
                    </div>
                </div>
            </div>
            <div class="recorded-program-list__grid-content">
                <RecordedProgram v-for="program in displayPrograms" :key="program.id" :program="program"
                    :forMylist="forMylist" :forWatchedHistory="forWatchedHistory" :forSeries="forSeries" :seriesId="seriesId"
                    :cardView="view_mode !== 'list'" :forOffline="forOffline"
                    :offlineVideo="offlineVideos?.find(video => video.video_id === program.id) ?? null"
                    :offlineDownloadJob="getOfflineDownloadJob(program.id)"
                    @deleted="handleProgramDeleted" @removedFromSeries="handleProgramRemovedFromSeries"
                    @cancelOfflineJob="jobID => $emit('cancelOfflineJob', jobID)"
                    @dismissOfflineJob="jobID => $emit('dismissOfflineJob', jobID)" />
            </div>
        </div>
        <div class="recorded-program-list__pagination" v-if="!hidePagination && displayTotal > 0">
            <v-pagination
                v-model="current_page"
                active-color="primary"
                density="comfortable"
                :length="Math.ceil(displayTotal / page_size)"
                :total-visible="Utils.isSmartphoneVertical() ? 5 : 7"
                @update:model-value="$emit('update:page', $event)">
            </v-pagination>
        </div>
    </div>
</template>
<script lang="ts" setup>

import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

import type { IOfflineDownloadJob, IOfflineVideo } from '@/services/OfflineVideos';

import RecordedProgram from '@/components/Videos/RecordedProgram.vue';
import { getRecordedProgramListPageSize, type IRecordedProgram, MylistSortOrder, SortOrder } from '@/services/Videos';
import useSettingsStore from '@/stores/SettingsStore';
import Utils from '@/utils';

// 以前のバージョンで、リスト/カードグリッドの表示形式を localStorage に直接保存していたキー
// 表示形式は SettingsStore の video_recorded_program_list_layout に移行したため、初回表示時に一度だけ引き継いで削除する
const LEGACY_VIEW_MODE_STORAGE_KEY = 'recorded-program-list-view-mode';

const router = useRouter();

// Props
const props = withDefaults(defineProps<{
    title: string;
    programs: IRecordedProgram[];
    total: number;
    page?: number;
    sortOrder?: SortOrder | MylistSortOrder;
    hideHeader?: boolean;
    hideSort?: boolean;
    hidePagination?: boolean;
    showMoreButton?: boolean;
    showBackButton?: boolean;
    showEmptyMessage?: boolean;
    hideViewToggle?: boolean;
    emptyIcon?: string;
    // 空メッセージは外部文字列をテキストとして表示するため HTML は受け取らない
    // 改行を入れたい場合は配列で行を渡し、行間へ固定の <br> 要素を挿入する
    emptyMessage?: string | string[];
    emptySubMessage?: string | string[];
    isLoading?: boolean;
    isSearching?: boolean;
    forMylist?: boolean;
    forWatchedHistory?: boolean;
    forSeries?: boolean;
    seriesId?: number;
    forOffline?: boolean;
    offlineVideos?: IOfflineVideo[];
    offlineJobs?: IOfflineDownloadJob[];
}>(), {
    page: 1,
    sortOrder: 'desc',
    hideHeader: false,
    hideSort: false,
    hidePagination: false,
    showMoreButton: false,
    showBackButton: false,
    showEmptyMessage: true,
    hideViewToggle: false,
    emptyIcon: 'fluent:search-20-regular',
    emptyMessage: '録画番組が見つかりませんでした。',
    emptySubMessage: () => ['サーバー設定で録画フォルダのパスを', '正しく設定できているか確認してください。'],
    isLoading: false,
    isSearching: false,
    forMylist: false,
    forWatchedHistory: false,
    forSeries: false,
    seriesId: 0,
    forOffline: false,
    offlineVideos: undefined,
    offlineJobs: undefined,
});

// Emits
const emit = defineEmits<{
    (e: 'update:page', page: number): void;
    (e: 'update:sortOrder', order: SortOrder | MylistSortOrder): void;
    (e: 'more'): void;
    (e: 'removedFromSeries', id: number): void;
    (e: 'cancelOfflineJob', jobID: string): void;
    (e: 'dismissOfflineJob', jobID: string): void;
}>();

// 現在のページ番号
const current_page = ref(props.page);

// 並び順
const sort_order = ref<SortOrder | MylistSortOrder>(props.sortOrder);

// 設定
const settingsStore = useSettingsStore();

// 以前のバージョンで localStorage に直接保存していたカードグリッド表示の設定を、SettingsStore へ一度だけ引き継ぐ
// (ユーザー設定の永続化は SettingsStore に集約するルールのため、旧キーは引き継ぎ後に削除する)
try {
    if (localStorage.getItem(LEGACY_VIEW_MODE_STORAGE_KEY) === 'card' &&
        settingsStore.settings.video_recorded_program_list_layout === 'List') {
        settingsStore.settings.video_recorded_program_list_layout = 'Card';
    }
    localStorage.removeItem(LEGACY_VIEW_MODE_STORAGE_KEY);
} catch {
    // localStorage が使えない環境では引き継がない
}

// リスト/カードグリッド表示モード (SettingsStore の video_recorded_program_list_layout と相互に変換する)
// v-btn-toggle の値は既存のボタンに合わせて小文字で扱う
const view_mode = computed<'list' | 'card' | 'card4x3'>({
    get: () => {
        const layout = settingsStore.settings.video_recorded_program_list_layout;
        return layout === 'Card4x3' ? 'card4x3' : layout === 'Card' ? 'card' : 'list';
    },
    set: (mode) => {
        settingsStore.settings.video_recorded_program_list_layout = mode === 'card4x3' ? 'Card4x3' : mode === 'card' ? 'Card' : 'List';
    },
});

// 1 ページあたりの件数 (4 列 × 3 行のカードグリッド表示では 12 件、それ以外は 30 件)
// ページ数の計算に使う。実際の取得件数は、各ビューが同じ値を API に渡して揃えている
const page_size = computed(() => getRecordedProgramListPageSize(settingsStore.settings.video_recorded_program_list_layout));

// 内部で管理するプログラムリスト
const displayPrograms = ref<IRecordedProgram[]>([...props.programs]);
// 内部で管理する合計数
const displayTotal = ref<number>(props.total);

// 空メッセージの行配列 (文字列で渡された場合は 1 行として扱い、行間へ固定の <br> 要素を挿入する)
// テキスト補間で表示するため、検索 query などの外部文字列が HTML として解釈されない
const emptyMessageLines = computed<string[]>(() => Array.isArray(props.emptyMessage) ? props.emptyMessage : [props.emptyMessage]);
const emptySubMessageLines = computed<string[]>(() => Array.isArray(props.emptySubMessage) ? props.emptySubMessage : [props.emptySubMessage]);

// props の page が変更されたら current_page を更新
watch(() => props.page, (newPage) => {
    current_page.value = newPage;
});

// props の sortOrder が変更されたら sort_order を更新
watch(() => props.sortOrder, (newOrder) => {
    sort_order.value = newOrder;
});

// props の programs が変更されたら displayPrograms を更新
watch(() => props.programs, (newPrograms) => {
    displayPrograms.value = [...newPrograms];
});

// props の total が変更されたら displayTotal を更新
watch(() => props.total, (newTotal) => {
    displayTotal.value = newTotal;
});

// 録画ファイルが削除された時の処理
const handleProgramDeleted = (id: number) => {
    // 内部のプログラムリストから削除されたプログラムを除外
    displayPrograms.value = displayPrograms.value.filter(program => program.id !== id);
    // 合計数を1減らす
    displayTotal.value--;
};

// シリーズから除外された時の処理
const handleProgramRemovedFromSeries = (id: number) => {
    // 内部のプログラムリストから除外されたプログラムを除去
    displayPrograms.value = displayPrograms.value.filter(program => program.id !== id);
    // 合計数を1減らす
    displayTotal.value--;
    // 親コンポーネントにイベントを伝播
    emit('removedFromSeries', id);
};

/** 一覧に表示する保存ジョブを取得する */
const getOfflineDownloadJob = (videoID: number): IOfflineDownloadJob | null => {
    return props.offlineJobs?.find(job =>
        job.video_id === videoID && ['Waiting', 'Downloading', 'Finalizing', 'Failed'].includes(job.state),
    ) ?? null;
};

</script>
<style lang="scss" scoped>

.recorded-program-list {
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    min-width: 0;  // 親ページ側が縮んだとき、録画番組リスト自身も横幅を押し広げないようにする
    max-width: 100%;

    &--show-sort {
        .recorded-program-list__grid {
            @include smartphone-vertical {
                margin-top: 3px;
            }
        }
    }

    &__header {
        display: flex;
        align-items: center;
        min-width: 0;  // タイトルと操作ボタンの合計幅が狭い画面で親を押し広げないようにする
        @include smartphone-vertical {
            padding: 0px 8px;
        }
    }

    &__title {
        display: flex;
        align-items: center;
        position: relative;
        min-width: 0;  // 長い検索語や一覧名は省略表示へ倒し、右側の操作ボタンを画面内に残す
        font-size: 24px;
        font-weight: 700;
        padding-top: 8px;
        padding-bottom: 20px;
        @include smartphone-vertical {
            font-size: 22px;
            padding-bottom: 16px;
        }

        &-back {
            display: none;
            position: absolute;
            left: -8px;
            padding: 6px;
            border-radius: 50%;
            color: rgb(var(--v-theme-text));
            cursor: pointer;
            @include smartphone-vertical {
                display: flex;
            }

            & + .recorded-program-list__title-text {
                @include smartphone-vertical {
                    margin-left: 32px;
                }
            }
        }

        &-count {
            display: flex;
            align-items: center;
            flex-shrink: 0;
            padding-top: 8px;
            margin-left: 12px;
            font-size: 14px;
            font-weight: 400;
            color: rgb(var(--v-theme-text-darken-1));

            .spin {
                animation: spin 1.15s linear infinite;
            }

            @keyframes spin {
                from {
                    transform: rotate(0deg);
                }
                to {
                    transform: rotate(360deg);
                }
            }
        }

        &-text {
            min-width: 0;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }
    }

    &__actions {
        display: flex;
        align-items: center;
        flex-shrink: 0;
        margin-left: auto;
        :deep(.v-field) {
            padding-right: 4px !important;
        }
        :deep(.v-field__input) {
            padding-left: 12px !important;
            padding-right: 0px !important;
        }

        .v-select {
            width: 103px;
            margin-left: 12px;
        }
        &--mylist {
            .v-select {
                width: 143px;
            }
        }
    }

    &__view-toggle {
        :deep(.v-btn) {
            height: 34px !important;
            min-width: 34px !important;
            padding: 0 8px !important;
        }
    }

    &__sort {
        :deep(.v-field__input) {
            font-size: 14px !important;
            padding-top: 6px !important;
            padding-bottom: 6px !important;
            min-height: unset !important;
        }
    }

    &__more {
        margin-bottom: 12px;
        padding: 0px 10px;
        font-size: 15px;
        letter-spacing: 0.05em;
        @include smartphone-vertical {
            margin-bottom: 6px;
        }
    }

    &__grid {
        display: flex;
        flex-direction: column;
        position: relative;
        width: 100%;
        min-width: 0;  // 仮想スクローラー領域も親幅に追従させ、内部カードの最小幅で膨らまないようにする
        max-width: 100%;
        background: rgb(var(--v-theme-background-lighten-1));
        border-radius: 8px;
        overflow: hidden;

        &--loading {
            .recorded-program-list__grid-content {
                visibility: hidden;
                opacity: 0;
            }
        }
        &--empty {
            height: 100%;
            min-height: 200px;
        }
        &--searching {
            height: 100%;
        }

        .recorded-program-list__grid-content {
            height: 100%;
            transition: visibility 0.2s ease, opacity 0.2s ease;
        }

        :deep(.recorded-program) {
            // 最後の項目以外の下にボーダーを追加
            &:not(:last-child) > .recorded-program__container {
                border-bottom: 1px solid rgb(var(--v-theme-background-lighten-2));
            }
        }

        // カードグリッドビュー：CSS Grid で複数列レイアウト
        &--card {
            background: transparent;
            border-radius: 0;
            overflow: visible;

            .recorded-program-list__grid-content {
                display: grid;
                grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
                gap: 10px;
                @include tablet-vertical {
                    grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
                    gap: 8px;
                }
                @include smartphone-horizontal {
                    grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
                    gap: 8px;
                }
                @include smartphone-vertical {
                    grid-template-columns: repeat(2, 1fr);
                    gap: 6px;
                }
            }

            :deep(.recorded-program) {
                border-radius: 8px;
                overflow: hidden;
                background: rgb(var(--v-theme-background-lighten-1));

                &:not(:last-child) > .recorded-program__container {
                    border-bottom: none;
                }
            }
        }

        // 4 列 × 3 行のカードグリッドビュー：画面幅にかかわらず 4 列で表示する
        // 1 ページの件数 (12 件) と合わせて、ちょうど 4 × 3 のマス目になる
        &--card-4x3 {
            .recorded-program-list__grid-content {
                grid-template-columns: repeat(4, minmax(0, 1fr));
                @include tablet-vertical {
                    grid-template-columns: repeat(4, minmax(0, 1fr));
                }
                @include smartphone-horizontal {
                    grid-template-columns: repeat(4, minmax(0, 1fr));
                }
                // 縦向きのスマートフォンでは 4 列だとカードが小さくなりすぎるため、2 列 × 6 行で表示する
                @include smartphone-vertical {
                    grid-template-columns: repeat(2, minmax(0, 1fr));
                }
            }
        }
    }

    &__pagination {
        display: flex;
        justify-content: center;
        margin-top: 24px;
        @include smartphone-vertical {
            margin-top: 20px;
        }
    }

    &__empty {
        position: absolute;
        top: 0;
        left: 0;
        width: 100%;
        height: 100%;
        display: flex;
        justify-content: center;
        align-items: center;
        padding-top: 28px;
        padding-left: 12px;
        padding-right: 12px;
        padding-bottom: 40px;
        flex-grow: 1;
        visibility: hidden;
        opacity: 0;
        transition: visibility 0.2s ease, opacity 0.2s ease;

        &--show {
            visibility: visible;
            opacity: 1;
        }

        &-content {
            text-align: center;

            .recorded-program-list__empty-icon {
                color: rgb(var(--v-theme-text-darken-1));
            }

            h2 {
                font-size: 21px;
                @include tablet-vertical {
                    font-size: 19px !important;
                }
                @include smartphone-horizontal {
                    font-size: 19px !important;
                }
                @include smartphone-horizontal-short {
                    font-size: 19px !important;
                }
                @include smartphone-vertical {
                    font-size: 19px !important;
                    text-align: center;
                }
            }

            .recorded-program-list__empty-submessage {
                margin-top: 8px;
                color: rgb(var(--v-theme-text-darken-1));
                font-size: 15px;
                @include tablet-vertical {
                    font-size: 13px !important;
                    text-align: center;
                }
                @include smartphone-horizontal {
                    font-size: 13px !important;
                    text-align: center;
                }
                @include smartphone-vertical {
                    font-size: 13px !important;
                    text-align: center;
                    margin-top: 7px !important;
                    line-height: 1.65;
                }
            }
        }
    }
}

</style>
