<template>
    <div class="route-container">
        <HeaderBar />
        <main>
            <Navigation />
            <div class="anime-seasons-wrapper">
                <SPHeaderBar />
                <div class="anime-seasons">
                    <Breadcrumbs :crumbs="[
                        { name: 'ホーム', path: '/' },
                        { name: '録画予約', path: '/reservations/' },
                        { name: '自動予約ルール', path: '/reservations/conditions' },
                        { name: 'シーズンアニメ', path: '/reservations/anime-seasons', disabled: true },
                    ]" />
                    <div class="anime-seasons__header">
                        <v-btn icon variant="text" size="small" aria-label="前のシーズン" @click="moveSeason(-1)">
                            <Icon icon="fluent:chevron-left-20-regular" width="22px" />
                        </v-btn>
                        <div class="anime-seasons__heading">
                            <h2 class="anime-seasons__title">{{ seasonLabel }}</h2>
                            <div class="anime-seasons__period">{{ periodLabel }}</div>
                        </div>
                        <v-btn icon variant="text" size="small" aria-label="次のシーズン" @click="moveSeason(1)">
                            <Icon icon="fluent:chevron-right-20-regular" width="22px" />
                        </v-btn>
                        <v-spacer />
                        <v-text-field v-model="searchQuery" class="anime-seasons__search" placeholder="作品名で絞り込む"
                            color="primary" variant="outlined" density="compact" hide-details clearable />
                    </div>
                    <div class="anime-seasons__description">
                        録画したい作品を選ぶと、作品ごとに自動予約ルールを作成します。作品情報は Bangumi (bgm.tv) から、PV は AniList (anilist.co) から取得しています。
                    </div>

                    <div v-if="isLoading" class="anime-seasons__message">
                        <v-progress-circular indeterminate color="primary" />
                    </div>
                    <div v-else-if="seasonalAnimes === null" class="anime-seasons__message">
                        <div>シーズンアニメの一覧を取得できませんでした。</div>
                        <v-btn color="primary" variant="flat" class="mt-4" @click="fetchSeasonalAnimes">再試行</v-btn>
                    </div>
                    <div v-else-if="filteredAnimes.length === 0" class="anime-seasons__message">
                        {{ seasonalAnimes.total === 0 ? 'このシーズンの作品はまだ登録されていません。' : '一致する作品はありません。' }}
                    </div>
                    <template v-else>
                        <div v-if="seasonalAnimes.is_ended" class="anime-seasons__notice">
                            このシーズンは終了しているため、作品を予約することはできません。
                        </div>
                        <!-- まだ予約していない作品を先に表示し、予約済みの作品は別のグループに分ける -->
                        <section v-for="group in animeGroups" :key="group.key" class="anime-seasons__group">
                            <h3 class="anime-seasons__group-title">
                                {{ group.title }}
                                <span class="anime-seasons__group-count">{{ group.animes.length }} 作品</span>
                            </h3>
                            <div class="anime-seasons__list">
                                <SeasonalAnimeCard v-for="anime in group.animes" :key="anime.bangumi_subject_id"
                                    :anime="anime"
                                    :selected="selectedIds.has(anime.bangumi_subject_id)"
                                    :selectable="!seasonalAnimes.is_ended && anime.reservation_condition_id === null"
                                    :trailer-status="getTrailerStatus(anime)"
                                    @preview-image="imagePreviewAnime = anime" @preview-trailer="openTrailer(anime)"
                                    @update:selected="(selected) => setSelected(anime.bangumi_subject_id, selected)" />
                            </div>
                        </section>
                    </template>

                    <!-- 選択中の作品数と予約ボタン (スクロールしても常に画面の下部に表示する) -->
                    <div v-if="selectedAnimes.length > 0" class="anime-seasons__actions">
                        <span class="anime-seasons__selected-count">{{ selectedAnimes.length }} 作品を選択中</span>
                        <v-spacer />
                        <v-btn variant="text" @click="selectedIds = new Set()">選択を解除</v-btn>
                        <v-btn color="primary" variant="flat" @click="isBookingDialogOpen = true">予約に進む</v-btn>
                    </div>
                </div>
            </div>
        </main>
        <SeasonalAnimeBookingDialog v-model="isBookingDialogOpen" :year="current.year" :season="current.season"
            :tag="seasonLabel" :animes="selectedAnimes" @saved="onSaved" />
        <SeasonalAnimeImageDialog :anime="imagePreviewAnime" @close="imagePreviewAnime = null" />
        <SeasonalAnimeTrailerDialog :trailer="previewTrailer" @close="previewTrailer = null" />
    </div>
</template>
<script lang="ts" setup>

import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import Breadcrumbs from '@/components/Breadcrumbs.vue';
import HeaderBar from '@/components/HeaderBar.vue';
import Navigation from '@/components/Navigation.vue';
import SeasonalAnimeBookingDialog from '@/components/Reservations/SeasonalAnimeBookingDialog.vue';
import SeasonalAnimeCard from '@/components/Reservations/SeasonalAnimeCard.vue';
import SeasonalAnimeImageDialog from '@/components/Reservations/SeasonalAnimeImageDialog.vue';
import SeasonalAnimeTrailerDialog from '@/components/Reservations/SeasonalAnimeTrailerDialog.vue';
import SPHeaderBar from '@/components/SPHeaderBar.vue';
import Message from '@/message';
import AnimeSeasons, { type AnimeSeasonName, type ISeasonalAnime, type ISeasonalAnimes } from '@/services/AnimeSeasons';
import { dayjs } from '@/utils';

// 放送シーズン (年始から順に並べる)
const SEASONS: { name: AnimeSeasonName; label: string }[] = [
    { name: 'Winter', label: '冬' },
    { name: 'Spring', label: '春' },
    { name: 'Summer', label: '夏' },
    { name: 'Autumn', label: '秋' },
];

const route = useRoute();
const router = useRouter();

const seasonalAnimes = ref<ISeasonalAnimes | null>(null);
const isLoading = ref(true);
const searchQuery = ref<string | null>('');
const selectedIds = ref<Set<number>>(new Set());
const isBookingDialogOpen = ref(false);

// 作品ごとの PV の YouTube 動画 ID (取得中は null)
const trailers = ref<Map<number, string> | null>(null);
// 画像を拡大表示している作品と、再生中の PV (表示していない場合は null)
const imagePreviewAnime = ref<ISeasonalAnime | null>(null);
const previewTrailer = ref<{ title: string; youtubeVideoId: string } | null>(null);

// 表示中のシーズン
// 再読み込みしたりルールの画面から戻ったりしても同じシーズンを表示できるよう、URL のクエリで管理する
const current = computed<{ year: number; season: AnimeSeasonName }>(() => {
    const year = parseInt(String(route.query.year ?? ''), 10);
    const season = SEASONS.find(item => item.name === route.query.season);
    if (year >= 2000 && year <= 2100 && season !== undefined) {
        return { year, season: season.name };
    }
    // 指定がない場合は現在のシーズンを表示する
    return { year: dayjs().year(), season: SEASONS[Math.floor(dayjs().month() / 3)].name };
});
const currentSeasonIndex = computed(() => SEASONS.findIndex(item => item.name === current.value.season));
const seasonLabel = computed(() => `${current.value.year}年${SEASONS[currentSeasonIndex.value].label}アニメ`);
const periodLabel = computed(() => `${currentSeasonIndex.value * 3 + 1}月 〜 ${currentSeasonIndex.value * 3 + 3}月`);

const filteredAnimes = computed(() => {
    const query = (searchQuery.value ?? '').trim().toLowerCase();
    return (seasonalAnimes.value?.animes ?? []).filter(anime => anime.title.toLowerCase().includes(query));
});

// 作品を予約済みかどうかで分ける (作品がないグループは表示しない)
const animeGroups = computed(() => [
    {
        key: 'NotBooked',
        title: '未予約の作品',
        animes: filteredAnimes.value.filter(anime => anime.reservation_condition_id === null),
    },
    {
        key: 'Booked',
        title: '予約済みの作品',
        animes: filteredAnimes.value.filter(anime => anime.reservation_condition_id !== null),
    },
].filter(group => group.animes.length > 0));

// 絞り込みで隠れている作品も含めて、選択中のすべての作品を取得する
const selectedAnimes = computed(() => {
    return (seasonalAnimes.value?.animes ?? []).filter(anime => selectedIds.value.has(anime.bangumi_subject_id));
});

function setSelected(id: number, selected: boolean) {
    const next = new Set(selectedIds.value);
    if (selected) {
        next.add(id);
    } else {
        next.delete(id);
    }
    selectedIds.value = next;
}

// 前後のシーズンに移動する
function moveSeason(offset: number) {
    const index = current.value.year * 4 + currentSeasonIndex.value + offset;
    router.replace({ query: { year: Math.floor(index / 4), season: SEASONS[index % 4].name } });
}

// 表示中のシーズンのアニメを取得する
async function fetchSeasonalAnimes() {
    const target = current.value;
    isLoading.value = true;
    trailers.value = null;
    const result = await AnimeSeasons.fetchSeasonalAnimes(target.year, target.season);
    // 取得中に別のシーズンへ移動していた場合は、古い結果を表示しない
    if (target.year !== current.value.year || target.season !== current.value.season) return;
    seasonalAnimes.value = result;
    isLoading.value = false;
    // PV の照合にはサーバー側でも一覧が必要なため、一覧がキャッシュされた後に取得する
    if (result !== null) {
        fetchTrailers();
    }
}

// 表示中のシーズンの PV を取得する (一覧の表示を待たせないよう、一覧とは別に取得する)
async function fetchTrailers() {
    const target = current.value;
    const result = await AnimeSeasons.fetchTrailers(target.year, target.season);
    if (target.year !== current.value.year || target.season !== current.value.season) return;
    // 取得できなかった場合は、すべての作品で PV が見つからなかったものとして扱う
    trailers.value = new Map((result ?? []).map(trailer => [trailer.bangumi_subject_id, trailer.youtube_video_id]));
}

function getTrailerStatus(anime: ISeasonalAnime): 'Loading' | 'Available' | 'Unavailable' {
    if (trailers.value === null) return 'Loading';
    return trailers.value.has(anime.bangumi_subject_id) ? 'Available' : 'Unavailable';
}

function openTrailer(anime: ISeasonalAnime) {
    const youtubeVideoId = trailers.value?.get(anime.bangumi_subject_id);
    if (youtubeVideoId !== undefined) {
        previewTrailer.value = { title: anime.title, youtubeVideoId };
    }
}

// 自動予約ルールの作成後に、予約状況を反映する
function onSaved(result: ISeasonalAnimes) {
    Message.success(`${selectedIds.value.size} 作品の自動予約ルールを作成しました。`);
    seasonalAnimes.value = result;
    selectedIds.value = new Set();
}

// シーズンが変わったら、選択を解除して取得し直す
watch(() => `${current.value.year}-${current.value.season}`, () => {
    // 別のページへ移動する際にもクエリが変わるため、このページを表示しているときだけ取得する
    if (route.path.startsWith('/reservations/anime-seasons') === false) return;
    selectedIds.value = new Set();
    searchQuery.value = '';
    fetchSeasonalAnimes();
}, { immediate: true });

</script>
<style lang="scss" scoped>

.anime-seasons-wrapper {
    display: flex;
    flex-direction: column;
    width: 100%;
    min-width: 0;
}

// 自動予約ルールのページと同じ幅・余白で表示する
.anime-seasons {
    display: flex;
    flex-direction: column;
    width: 100%;
    padding: 20px;
    margin: 0 auto;
    min-width: 0;
    max-width: 1200px;
    @include smartphone-horizontal {
        padding: 16px 20px !important;
    }
    @include smartphone-vertical {
        padding: 8px 8px 20px !important;
    }

    &__header {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
    }

    &__heading {
        min-width: 150px;
        text-align: center;
    }

    &__title {
        font-size: 20px;
        font-weight: 700;
    }

    &__period {
        font-size: 0.8rem;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__search {
        max-width: 280px;
        min-width: 200px;
        @include smartphone-vertical {
            max-width: none;
            flex-basis: 100%;
        }
    }

    &__description {
        margin: 10px 0 14px;
        font-size: 0.8rem;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__notice {
        margin-bottom: 12px;
        padding: 10px 14px;
        border-radius: 8px;
        font-size: 0.85rem;
        background: rgb(var(--v-theme-background-lighten-2));
    }

    &__message {
        display: flex;
        flex-direction: column;
        align-items: center;
        padding: 60px 20px;
        text-align: center;
    }

    &__group:not(:last-child) {
        margin-bottom: 24px;
    }

    &__group-title {
        margin-bottom: 10px;
        font-size: 1rem;
        font-weight: bold;
    }

    &__group-count {
        margin-left: 4px;
        font-size: 0.85rem;
        font-weight: normal;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__list {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 12px;
        @media (max-width: 1000px) {
            grid-template-columns: minmax(0, 1fr);
        }
    }

    &__actions {
        position: sticky;
        bottom: 16px;
        z-index: 5;
        display: flex;
        align-items: center;
        gap: 8px;
        margin-top: 16px;
        padding: 10px 14px;
        border-radius: 8px;
        background: rgb(var(--v-theme-background-lighten-2));
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
        // 下部ナビゲーションに隠れないようにする
        @include smartphone-vertical {
            bottom: calc(64px + env(safe-area-inset-bottom));
        }
    }

    &__selected-count {
        font-size: 0.9rem;
        font-weight: bold;
    }
}

</style>
