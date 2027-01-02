<template>
    <v-dialog :model-value="modelValue" max-width="760px" scrollable :persistent="isSaving"
        @update:model-value="(value) => emit('update:modelValue', value)">
        <v-card>
            <v-card-title class="pt-5 px-5">{{ items.length }} 作品の自動予約ルールを作成</v-card-title>
            <v-card-text class="px-5">
                <div class="booking-dialog__description">
                    番組名に検索キーワードを含むアニメが自動的に録画予約されます。番組名と一致しないときは、キーワードを短くしてみてください。<br>
                    「すべて」以外を選ぶと、第 1 話が最も早く放送されるチャンネルだけを録画します。<br>
                    ルールはシーズンが終わって番組表から番組がなくなると、自動で「{{ tag }}」のフォルダにアーカイブされます。
                </div>
                <v-autocomplete v-model="selectedChannels" :items="channelItems" item-title="name" item-value="key"
                    class="mt-4" label="録画するチャンネルの候補 (未選択の場合はすべて)" color="primary" variant="outlined" density="compact"
                    multiple chips closable-chips clearable hide-details :loading="isChannelsLoading" />
                <div v-if="items.length > 1" class="booking-dialog__bulk">
                    <span class="booking-dialog__bulk-label">全作品の放送種別をまとめて変更:</span>
                    <v-btn v-for="option in channelTypeOptions" :key="option.value" size="small" variant="tonal"
                        @click="items.forEach(item => item.channelType = option.value)">
                        {{ option.label }}
                    </v-btn>
                </div>
                <div v-for="item in items" :key="item.anime.bangumi_subject_id" class="booking-dialog__item">
                    <div class="booking-dialog__item-title">{{ item.anime.title }}</div>
                    <v-text-field v-model="item.keyword" label="検索キーワード" color="primary" variant="outlined" density="compact"
                        hide-details="auto" :rules="[(value) => value.trim() !== '' || '検索キーワードを入力してください。']"
                        @update:model-value="schedulePreview(item)" />
                    <!-- 放送種別ごとに、最初の放送の日時を添えて表示する -->
                    <v-chip-group v-model="item.channelType" mandatory column color="primary" class="booking-dialog__channel-types">
                        <v-chip v-for="option in channelTypeOptions" :key="option.value" :value="option.value" size="small">
                            {{ option.label }}
                            <template v-if="option.value !== 'Auto' && findBroadcast(item, option.value) !== null">
                                {{ formatStartTime(findBroadcast(item, option.value)!) }}
                            </template>
                        </v-chip>
                    </v-chip-group>
                    <div class="booking-dialog__preview">{{ getPreviewText(item) }}</div>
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

import AnimeSeasons, {
    type AnimeSeasonName,
    type ISeasonalAnime,
    type ISeasonalAnimeBroadcast,
    type ISeasonalAnimes,
    type SeasonalAnimeChannelType,
} from '@/services/AnimeSeasons';
import Channels, { type ChannelType } from '@/services/Channels';
import { type IProgramSearchConditionService } from '@/services/Programs';
import Reservations from '@/services/Reservations';
import Utils, { dayjs } from '@/utils';

interface IBookingItem {
    anime: ISeasonalAnime;
    keyword: string;
    // 録画する放送種別
    channelType: SeasonalAnimeChannelType;
    // 番組表の確認状況
    status: 'Loading' | 'Loaded' | 'Failed';
    // 現在の番組表に載っている、放送種別ごとの最初の放送 (放送の早い順)
    broadcasts: ISeasonalAnimeBroadcast[];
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

const channelItems = ref<{ key: string; name: string; type: ChannelType; range: IProgramSearchConditionService }[]>([]);
const selectedChannels = ref<string[]>([]);
const isChannelsLoading = ref(false);

const canSave = computed(() => items.value.length > 0 && items.value.every(item => item.keyword.trim() !== ''));

// 選択したチャンネルを検索条件の形式に変換する (未選択の場合は全チャンネルを表す null)
const serviceRanges = computed(() => {
    const ranges = channelItems.value.filter(item => selectedChannels.value.includes(item.key)).map(item => item.range);
    return ranges.length > 0 ? ranges : null;
});

// 選択できる放送種別 (候補のチャンネルに含まれない放送種別は表示しない)
const channelTypeOptions = computed(() => {
    const candidates = channelItems.value.filter(item => {
        return selectedChannels.value.length === 0 || selectedChannels.value.includes(item.key);
    });
    const options: { value: SeasonalAnimeChannelType; label: string }[] = [
        { value: 'Auto', label: '自動 (最速)' },
        { value: 'GR', label: '地上波' },
        { value: 'BS', label: 'BS' },
        { value: 'CS', label: 'CS' },
        { value: 'All', label: 'すべて' },
    ];
    return options.filter(option => {
        return option.value === 'Auto' || option.value === 'All' || candidates.some(item => item.type === option.value);
    });
});

// 指定した放送種別で最初に録画される放送を取得する (番組表に載っていない場合は null)
function findBroadcast(item: IBookingItem, channelType: SeasonalAnimeChannelType): ISeasonalAnimeBroadcast | null {
    if (channelType === 'All') return null;
    // 放送の早い順に並んでいるため、自動の場合は先頭の放送になる
    return item.broadcasts.find(broadcast => channelType === 'Auto' || broadcast.channel_type === channelType) ?? null;
}

function formatStartTime(broadcast: ISeasonalAnimeBroadcast): string {
    return Utils.apply28HourClock(dayjs(broadcast.start_time).format('MM/DD HH:mm'));
}

// 現在の番組表から分かる、実際に録画される内容の説明を取得する
function getPreviewText(item: IBookingItem): string {
    if (item.keyword.trim() === '') return '';
    if (item.status === 'Loading') return '番組表を確認中…';
    if (item.status === 'Failed') return '番組表を確認できませんでした。';
    if (item.channelType === 'All') {
        return '一致する番組を、放送されるすべてのチャンネルで録画します。';
    }
    const broadcast = findBroadcast(item, item.channelType);
    if (broadcast === null) {
        return '番組表にまだ放送が載っていません。載った時点で、最初に放送されるチャンネルを自動で選びます。';
    }
    const episode = broadcast.is_first_episode ? '第 1 話' : '最初の放送';
    return `${broadcast.channel_name} で録画します (${episode}: ${formatStartTime(broadcast)}「${broadcast.program_title}」)`;
}

// 実際に作成されるルールと同じ条件で、最初の放送を番組表から検索する
async function updatePreview(item: IBookingItem) {
    const revision = ++item.revision;
    item.status = 'Loading';
    item.broadcasts = [];
    if (item.keyword.trim() === '') return;
    const result = await AnimeSeasons.fetchBroadcasts(
        props.year, props.season, item.anime.bangumi_subject_id, item.keyword.trim(), serviceRanges.value);
    if (item.revision === revision) {
        item.status = result !== null ? 'Loaded' : 'Failed';
        item.broadcasts = result ?? [];
    }
}

// 1 文字入力するごとに検索しないよう、入力が落ち着いてから番組表を確認する
function schedulePreview(item: IBookingItem) {
    clearTimer(item);
    item.status = 'Loading';
    item.broadcasts = [];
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
        type: channel.type,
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
    items.value = props.animes.map(anime => ({
        anime,
        keyword: anime.keyword,
        channelType: 'Auto',
        status: 'Loading',
        broadcasts: [],
        timer: null,
        revision: 0,
    }));
    fetchChannels();
    updateAllPreviews();
});

// チャンネルを絞り込むと最初の放送も変わるため、確認し直す
watch(selectedChannels, () => {
    // 選択中の放送種別が候補からなくなった場合は、自動に戻す
    for (const item of items.value) {
        if (!channelTypeOptions.value.some(option => option.value === item.channelType)) {
            item.channelType = 'Auto';
        }
    }
    updateAllPreviews();
});

// 自動予約ルールをまとめて作成する
async function save() {
    isSaving.value = true;
    try {
        const result = await AnimeSeasons.registerRules(props.year, props.season, {
            animes: items.value.map(item => ({
                bangumi_subject_id: item.anime.bangumi_subject_id,
                keyword: item.keyword.trim(),
                channel_type: item.channelType,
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
    &__description, &__preview, &__bulk-label {
        font-size: 0.8rem;
        line-height: 1.6;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__bulk {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: 12px;
    }

    &__channel-types {
        margin-top: 4px;
        padding: 0;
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
