<template>
    <v-dialog :model-value="modelValue" max-width="760px" scrollable :persistent="isSaving"
        @update:model-value="(value) => emit('update:modelValue', value)">
        <v-card>
            <v-card-title class="pt-5 px-5">{{ items.length }} 作品の自動予約ルールを作成</v-card-title>
            <v-card-text class="px-5">
                <div class="booking-dialog__description">
                    番組名に検索キーワードを含むアニメが自動的に録画予約されます。番組名と一致しないときは、キーワードを短くしてみてください。<br>
                    ルールはシーズンが終わって番組表から番組がなくなると、自動で「{{ tag }}」のフォルダにアーカイブされます。
                </div>
                <v-autocomplete v-model="selectedChannels" :items="channelItems" item-title="name" item-value="key"
                    class="mt-4" label="録画するチャンネル (未選択の場合はすべて)" color="primary" variant="outlined" density="compact"
                    multiple chips closable-chips clearable hide-details :loading="isChannelsLoading" />
                <div class="booking-dialog__hint">
                    同じ作品が複数のチャンネルで放送される場合、チャンネルを選ばないとすべて録画されます。
                </div>
                <div v-for="item in items" :key="item.anime.bangumi_subject_id" class="booking-dialog__item">
                    <div class="booking-dialog__item-title">{{ item.anime.title }}</div>
                    <v-text-field v-model="item.keyword" label="検索キーワード" color="primary" variant="outlined" density="compact"
                        hide-details="auto" :rules="[(value) => value.trim() !== '' || '検索キーワードを入力してください。']"
                        @update:model-value="schedulePreview(item)" />
                    <div class="booking-dialog__preview">
                        <template v-if="item.keyword.trim() === ''"></template>
                        <template v-else-if="item.matches === null">番組表を確認中…</template>
                        <template v-else-if="item.matches.length === 0">
                            番組表に一致する番組はまだありません。放送が近づくと自動で予約されます。
                        </template>
                        <template v-else>
                            {{ item.matches.length }} 件の番組に一致: {{ item.matches[0].title }}
                            ({{ dayjs(item.matches[0].start_time).format('M/D HH:mm') }})
                        </template>
                    </div>
                </div>
            </v-card-text>
            <v-card-actions class="px-5 pb-4">
                <v-spacer />
                <v-btn variant="text" :disabled="isSaving" @click="emit('update:modelValue', false)">キャンセル</v-btn>
                <v-btn color="primary" variant="flat" :loading="isSaving" :disabled="!canSave" @click="save">予約する</v-btn>
            </v-card-actions>
        </v-card>
    </v-dialog>
</template>
<script lang="ts" setup>

import { computed, onUnmounted, ref, watch } from 'vue';

import AnimeSeasons, { type AnimeSeasonName, type ISeasonalAnime, type ISeasonalAnimes } from '@/services/AnimeSeasons';
import Channels from '@/services/Channels';
import Programs, { type IProgram, type IProgramSearchConditionService } from '@/services/Programs';
import Reservations from '@/services/Reservations';
import { dayjs } from '@/utils';

interface IBookingItem {
    anime: ISeasonalAnime;
    keyword: string;
    // 現在の番組表で一致した番組 (確認中は null)
    matches: IProgram[] | null;
    // キーワードの入力が落ち着くのを待つタイマーの ID
    timer: number | null;
    // 最後に行った確認の番号 (古い確認の結果で上書きしないために使う)
    revision: number;
}

// Props
const props = defineProps<{
    // ダイアログの開閉状態
    modelValue: boolean;
    year: number;
    season: AnimeSeasonName;
    // アーカイブの分類に使うタグ
    tag: string;
    // 予約する作品
    animes: ISeasonalAnime[];
}>();

// Emits
const emit = defineEmits<{
    (e: 'update:modelValue', value: boolean): void;
    (e: 'saved', result: ISeasonalAnimes): void;
}>();

const items = ref<IBookingItem[]>([]);
const isSaving = ref(false);

const channelItems = ref<{ key: string; name: string; range: IProgramSearchConditionService }[]>([]);
const selectedChannels = ref<string[]>([]);
const isChannelsLoading = ref(false);

const canSave = computed(() => items.value.length > 0 && items.value.every(item => item.keyword.trim() !== ''));

// 選択したチャンネルを検索条件の形式に変換する (未選択の場合は全チャンネルを表す null)
const serviceRanges = computed(() => {
    const ranges = channelItems.value.filter(item => selectedChannels.value.includes(item.key)).map(item => item.range);
    return ranges.length > 0 ? ranges : null;
});

// 実際に作成されるルールと同じ条件で、現在の番組表に一致する番組を確認する
async function updatePreview(item: IBookingItem) {
    const revision = ++item.revision;
    item.matches = null;
    if (item.keyword.trim() === '') return;
    const result = await Programs.searchPrograms({
        is_enabled: true,
        keyword: item.keyword.trim(),
        exclude_keyword: '',
        note: '',
        is_title_only: true,
        is_case_sensitive: false,
        is_fuzzy_search_enabled: false,
        is_regex_search_enabled: false,
        service_ranges: serviceRanges.value,
        genre_ranges: [{ major: 'アニメ・特撮', middle: '' }],
        is_exclude_genre_ranges: false,
        date_ranges: null,
        is_exclude_date_ranges: false,
        duration_range_min: null,
        duration_range_max: null,
        broadcast_type: 'All',
        duplicate_title_check_scope: 'None',
        duplicate_title_check_period_days: 6,
    });
    if (item.revision === revision) {
        item.matches = result?.programs ?? [];
    }
}

// 1 文字入力するごとに検索しないよう、入力が落ち着いてから番組表を確認する
function schedulePreview(item: IBookingItem) {
    clearTimer(item);
    item.matches = null;
    item.timer = window.setTimeout(() => updatePreview(item), 500);
}

function clearTimer(item: IBookingItem) {
    if (item.timer !== null) {
        window.clearTimeout(item.timer);
        item.timer = null;
    }
}

// すべての作品について番組表を確認する (サーバーに負荷を掛けないよう 1 件ずつ行う)
let previewAllRevision = 0;
async function updateAllPreviews() {
    const revision = ++previewAllRevision;
    for (const item of items.value) {
        if (revision !== previewAllRevision || !props.modelValue) return;
        clearTimer(item);
        await updatePreview(item);
    }
}

// チャンネルの一覧を取得する (初回のみ)
async function fetchChannels() {
    if (channelItems.value.length > 0) return;
    isChannelsLoading.value = true;
    const result = await Channels.fetchAllChannels();
    isChannelsLoading.value = false;
    if (result === null) return;
    channelItems.value = Object.values(result).flat().filter(channel => !channel.is_radiochannel).map(channel => ({
        key: channel.id,
        name: `${channel.name} (${channel.type})`,
        range: {
            network_id: channel.network_id,
            transport_stream_id: channel.transport_stream_id ?? 0,
            service_id: channel.service_id,
        },
    }));
}

// ダイアログが開いたら、選択された作品の一覧で内容を初期化する
watch(() => props.modelValue, (opened) => {
    items.value.forEach(clearTimer);
    if (!opened) return;
    items.value = props.animes.map(anime => ({ anime, keyword: anime.keyword, matches: null, timer: null, revision: 0 }));
    fetchChannels();
    updateAllPreviews();
});

// チャンネルを絞り込むと一致する番組も変わるため、確認し直す
watch(selectedChannels, () => { updateAllPreviews(); });

// 自動予約ルールをまとめて作成する
async function save() {
    isSaving.value = true;
    try {
        const result = await AnimeSeasons.registerRules(props.year, props.season, {
            animes: items.value.map(item => ({
                bangumi_subject_id: item.anime.bangumi_subject_id,
                keyword: item.keyword.trim(),
            })),
            service_ranges: serviceRanges.value,
            record_settings: await Reservations.fetchDefaultRecordSettings(),
        });
        if (result === null) return;
        emit('saved', result);
        emit('update:modelValue', false);
    } finally {
        isSaving.value = false;
    }
}

onUnmounted(() => { items.value.forEach(clearTimer); });

</script>
<style lang="scss" scoped>

.booking-dialog {
    &__description, &__hint, &__preview {
        font-size: 0.8rem;
        line-height: 1.6;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__hint {
        margin-top: 6px;
    }

    &__item {
        margin-top: 18px;
    }

    &__item-title {
        margin-bottom: 8px;
        font-weight: bold;
    }

    &__preview {
        min-height: 1.6em;
        margin-top: 4px;
    }
}

</style>
