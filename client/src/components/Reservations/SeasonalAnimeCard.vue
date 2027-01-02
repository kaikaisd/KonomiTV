<template>
    <div class="anime-card" v-intersect.once="onIntersect" :class="{
        'anime-card--selected': selected,
        'anime-card--selectable': selectable,
        'anime-card--booked': anime.reservation_condition_id !== null,
    }" @click="selectable && emit('update:selected', !selected)">
        <div class="anime-card__thumbnail">
            <!-- 画像の配信元が参照元のサイトによって表示を拒否することがあるため、リファラーは送らない -->
            <button v-if="anime.image_url && !isImageFailed" type="button" class="anime-card__thumbnail-button"
                :aria-label="`${anime.title} の画像を拡大`" @click.stop="emit('preview-image')">
                <img loading="lazy" decoding="async" referrerpolicy="no-referrer"
                    :src="anime.image_url" :alt="anime.title" @error="isImageFailed = true">
            </button>
            <Icon v-else icon="fluent:image-off-20-regular" width="36px" />
        </div>
        <div class="anime-card__content">
            <div class="anime-card__header">
                <div class="anime-card__title">{{ anime.title }}</div>
                <v-checkbox-btn v-if="selectable" class="anime-card__checkbox" color="primary" density="compact"
                    :model-value="selected" :aria-label="`${anime.title} を選択`" @click.stop
                    @update:model-value="(value) => emit('update:selected', value === true)" />
                <!-- 予約済みの作品は、選択できないことが分かるようにチェック済みのまま無効化して表示する -->
                <v-checkbox-btn v-else-if="anime.reservation_condition_id !== null" class="anime-card__checkbox" density="compact"
                    disabled :model-value="true" :aria-label="`${anime.title} は予約済み`" />
            </div>
            <div class="anime-card__meta">
                <span>{{ anime.air_date ? `${dayjs(anime.air_date).format('YYYY/MM/DD')} 放送開始` : '放送開始日未定' }}</span>
                <span v-if="anime.episode_count !== null">全 {{ anime.episode_count }} 話</span>
                <router-link v-if="anime.reservation_condition_id !== null" class="anime-card__booked" @click.stop
                    :to="`/reservations/conditions?rule=${anime.reservation_condition_id}`">
                    <Icon icon="fluent:checkmark-circle-16-filled" width="16px" />
                    予約済み (ルール #{{ anime.reservation_condition_id }})
                </router-link>
            </div>
            <div v-if="trailerStatus !== 'Loading'" class="anime-card__trailer">
                <button v-if="trailerStatus === 'Available'" type="button" class="anime-card__link" @click.stop="emit('preview-trailer')">
                    <Icon icon="fluent:play-circle-20-regular" width="17px" />
                    PV を見る
                </button>
                <!-- PV が見つからない作品は、YouTube で探せるようにする -->
                <a v-else class="anime-card__link" target="_blank" rel="noopener noreferrer" @click.stop
                    :href="`https://www.youtube.com/results?search_query=${encodeURIComponent(`${anime.title} PV`)}`">
                    <Icon icon="fluent:open-20-regular" width="17px" />
                    YouTube で PV を検索
                </a>
            </div>
            <div class="anime-card__casts">
                <span class="anime-card__label">CV</span>
                <span v-if="castStatus === 'Loading'">取得中…</span>
                <span v-else-if="castStatus === 'Failed'">
                    取得できませんでした。
                    <button type="button" class="anime-card__link" @click.stop="fetchCasts">再試行</button>
                </span>
                <span v-else-if="casts.length === 0">未発表</span>
                <span v-else>
                    <span v-for="(cast, index) in visibleCasts" :key="index" class="anime-card__cast">
                        {{ cast.voice_actor_names.join('、') }}<span class="anime-card__character"> ({{ cast.character_name }})</span>
                    </span>
                </span>
            </div>
            <div class="anime-card__introduction" :class="{ 'anime-card__introduction--expanded': isExpanded }">
                {{ anime.introduction || '紹介文はまだ登録されていません。' }}
            </div>
            <button v-if="canExpand" type="button" class="anime-card__link" @click.stop="isExpanded = !isExpanded">
                {{ isExpanded ? '折りたたむ' : '続きを読む' }}
            </button>
        </div>
    </div>
</template>
<script lang="ts" setup>

import { computed, ref } from 'vue';

import AnimeSeasons, { type ISeasonalAnime, type ISeasonalAnimeCast } from '@/services/AnimeSeasons';
import { dayjs } from '@/utils';

// 折りたたんでいるときに表示する声優の人数
const COLLAPSED_CAST_COUNT = 4;
// 紹介文がこの文字数を超える場合は、折りたたみ表示で途中までしか見えないとみなす
const COLLAPSED_INTRODUCTION_LENGTH = 90;

// Props
const props = defineProps<{
    // 表示するシーズンアニメ
    anime: ISeasonalAnime;
    // 予約対象として選択されているかどうか
    selected: boolean;
    // 予約対象として選択できるかどうか (予約済みの作品や、終了したシーズンの作品は選択できない)
    selectable: boolean;
    // PV の有無 (PV の一覧を取得している間は Loading)
    trailerStatus: 'Loading' | 'Available' | 'Unavailable';
}>();

// Emits
const emit = defineEmits<{
    (e: 'update:selected', selected: boolean): void;
    (e: 'preview-image'): void;
    (e: 'preview-trailer'): void;
}>();

const casts = ref<ISeasonalAnimeCast[]>([]);
const castStatus = ref<'Loading' | 'Loaded' | 'Failed'>('Loading');
const isExpanded = ref(false);
const isImageFailed = ref(false);

const visibleCasts = computed(() => isExpanded.value ? casts.value : casts.value.slice(0, COLLAPSED_CAST_COUNT));
const canExpand = computed(() => {
    return casts.value.length > COLLAPSED_CAST_COUNT ||
        props.anime.introduction.length > COLLAPSED_INTRODUCTION_LENGTH ||
        props.anime.introduction.split('\n').length > 3;
});

// 声優の情報を取得する
async function fetchCasts() {
    castStatus.value = 'Loading';
    const result = await AnimeSeasons.fetchCasts(props.anime.bangumi_subject_id);
    casts.value = result ?? [];
    castStatus.value = result !== null ? 'Loaded' : 'Failed';
}

// 声優の情報は作品ごとに取得する必要があるため、画面内に入った作品の分だけ取得する
function onIntersect(isIntersecting: boolean) {
    if (isIntersecting) {
        fetchCasts();
    }
}

</script>
<style lang="scss" scoped>

.anime-card {
    display: flex;
    gap: 14px;
    min-width: 0;
    padding: 12px;
    border-radius: 8px;
    background: rgb(var(--v-theme-background-lighten-1));
    transition: box-shadow 0.15s ease;

    &--selectable {
        cursor: pointer;
    }

    // 予約済みの作品は全体を薄く表示する (ルールへのリンクは操作できるため、薄くしない)
    &--booked &__thumbnail,
    &--booked &__title,
    &--booked &__casts,
    &--booked &__introduction {
        opacity: 0.5;
    }

    &--selected {
        box-shadow: 0 0 0 2px rgb(var(--v-theme-primary));
    }

    &__thumbnail {
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
        width: 120px;
        height: 170px;
        border-radius: 6px;
        background: rgb(var(--v-theme-background-lighten-2));
        color: rgb(var(--v-theme-text-darken-1));
        overflow: hidden;
        @include smartphone-vertical {
            width: 90px;
            height: 128px;
        }

        img {
            width: 100%;
            height: 100%;
            object-fit: cover;
        }
    }

    &__thumbnail-button {
        width: 100%;
        height: 100%;
        cursor: zoom-in;
    }

    &__content {
        flex: 1;
        min-width: 0;
        font-size: 0.82rem;
        line-height: 1.6;
    }

    &__header {
        display: flex;
        align-items: flex-start;
        gap: 8px;
    }

    &__title {
        flex: 1;
        min-width: 0;
        font-size: 1rem;
        font-weight: bold;
        line-height: 1.45;
        overflow-wrap: anywhere;
    }

    &__checkbox {
        flex: none;
        margin-top: -2px;
    }

    &__meta {
        display: flex;
        flex-wrap: wrap;
        gap: 2px 10px;
        margin-top: 2px;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__booked {
        display: inline-flex;
        align-items: center;
        gap: 3px;
        color: rgb(var(--v-theme-success));
        text-decoration: none;
    }

    &__trailer {
        margin-top: 4px;
    }

    &__casts {
        margin-top: 6px;
    }

    &__label {
        margin-right: 6px;
        font-weight: bold;
        color: rgb(var(--v-theme-primary));
    }

    &__cast:not(:last-child)::after {
        content: ' / ';
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__character {
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__introduction {
        display: -webkit-box;
        margin-top: 6px;
        white-space: pre-line;
        overflow: hidden;
        overflow-wrap: anywhere;
        -webkit-box-orient: vertical;
        -webkit-line-clamp: 3;

        &--expanded {
            display: block;
        }
    }

    &__link {
        color: rgb(var(--v-theme-primary));
        font-size: 0.82rem;
        text-decoration: none;
        cursor: pointer;

        svg {
            vertical-align: -3px;
        }
    }
}

</style>
