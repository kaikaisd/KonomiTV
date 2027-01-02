<template>
    <div class="condition-card" :id="`reservation-condition-${condition.id}`" :class="{
        'condition-card--disabled': !condition.program_search_condition.is_enabled,
        'condition-card--highlighted': highlighted,
    }">
        <div class="condition-card__container">
            <!-- 左側：有効・無効スイッチ (録画予約一覧の各予約と同じ配置) -->
            <div class="condition-card__controls">
                <v-switch
                    :model-value="condition.program_search_condition.is_enabled"
                    color="primary"
                    density="compact"
                    hide-details
                    :disabled="busy"
                    @update:model-value="(value) => emit('toggleEnabled', condition, value === true)"
                ></v-switch>
                <div class="condition-card__controls-label">
                    {{ condition.program_search_condition.is_enabled ? '有効' : '無効' }}
                </div>
            </div>

            <!-- シーズンアニメの作品画像 -->
            <img v-if="condition.seasonal_anime?.image_url" class="condition-card__thumbnail" loading="lazy" decoding="async"
                referrerpolicy="no-referrer" :src="condition.seasonal_anime.image_url" :alt="condition.seasonal_anime.title">

            <!-- 中央：ルールの情報 -->
            <div class="condition-card__main">
                <div class="condition-card__header-row">
                    <!-- キーワード -->
                    <div class="condition-card__keyword">
                        <Icon icon="fluent:search-20-regular" width="16px" class="condition-card__keyword-icon" />
                        <span v-if="condition.program_search_condition.keyword">
                            {{ condition.program_search_condition.keyword }}
                        </span>
                        <span v-else class="condition-card__keyword--empty">(キーワード指定なし・全番組対象)</span>
                    </div>
                    <div class="condition-card__badges">
                        <v-chip v-if="condition.seasonal_anime !== null" color="secondary" size="small" variant="tonal">
                            {{ condition.seasonal_anime.tag }}
                        </v-chip>
                        <v-chip v-if="condition.seasonal_anime?.is_channel_selection_pending" size="small" variant="tonal"
                            v-ftooltip="'番組表に最初の放送が載ると、録画するチャンネルが自動で決まります'">
                            チャンネル自動選択待ち
                        </v-chip>
                        <v-chip v-if="condition.is_archived" size="small" variant="tonal">
                            <Icon icon="fluent:archive-16-regular" width="14px" class="mr-1" />
                            アーカイブ済み
                        </v-chip>
                        <v-chip color="primary" size="small" variant="tonal">
                            <Icon icon="fluent:tag-16-filled" width="14px" class="mr-1" />
                            ルール #{{ condition.id }}
                        </v-chip>
                    </div>
                </div>
                <!-- メモ -->
                <div v-if="condition.program_search_condition.note" class="condition-card__note">
                    <Icon icon="fluent:note-20-regular" width="14px" class="condition-card__note-icon" />
                    {{ condition.program_search_condition.note }}
                </div>
                <!-- 検索条件サマリ -->
                <div class="condition-card__tags">
                    <v-chip v-if="condition.program_search_condition.is_title_only"
                        size="x-small" variant="outlined">番組名のみ</v-chip>
                    <v-chip v-if="condition.program_search_condition.is_regex_search_enabled"
                        size="x-small" variant="outlined">正規表現</v-chip>
                    <v-chip v-if="condition.program_search_condition.broadcast_type !== 'All'" size="x-small" variant="outlined">
                        {{ condition.program_search_condition.broadcast_type === 'FreeOnly' ? '無料のみ' : '有料のみ' }}
                    </v-chip>
                    <v-chip v-if="condition.program_search_condition.duplicate_title_check_scope !== 'None'"
                        size="x-small" variant="outlined">重複チェック</v-chip>
                </div>
            </div>

            <!-- 右側：操作ボタン -->
            <div class="condition-card__actions">
                <v-btn icon variant="text" size="small" v-ftooltip.top="'編集'" @click="emit('edit', condition)">
                    <Icon icon="fluent:edit-20-regular" width="20px" />
                </v-btn>
                <!-- アーカイブは無効なルールでのみ行える (有効に戻すと自動的にアーカイブも解除される) -->
                <v-btn v-if="condition.is_archived" icon variant="text" size="small" :disabled="busy"
                    v-ftooltip.top="'アーカイブを解除'" @click="emit('unarchive', condition)">
                    <Icon icon="fluent:archive-arrow-back-20-regular" width="20px" />
                </v-btn>
                <v-btn v-else-if="!condition.program_search_condition.is_enabled" icon variant="text" size="small" :disabled="busy"
                    v-ftooltip.top="'アーカイブ'" @click="emit('archive', condition)">
                    <Icon icon="fluent:archive-20-regular" width="20px" />
                </v-btn>
                <v-btn icon variant="text" size="small" color="error" v-ftooltip.top="'削除'" @click="emit('delete', condition)">
                    <Icon icon="fluent:delete-20-regular" width="20px" />
                </v-btn>
            </div>
        </div>

        <!-- 下側：このルールから追加された録画予約 (録画予約一覧と同じ表示) -->
        <div class="condition-card__related">
            <div v-ripple class="condition-card__related-header"
                :class="{ 'condition-card__related-header--static': !canShowReservations }"
                @click="canShowReservations && emit('update:expanded', !expanded)">
                <Icon icon="fluent:timer-16-regular" width="16px" class="condition-card__related-icon" />
                <span class="condition-card__related-title">このルールの録画予約</span>
                <span class="condition-card__related-count">{{ condition.reservation_count }} 件</span>
                <v-spacer />
                <Icon v-if="canShowReservations" icon="fluent:chevron-down-20-regular" width="20px"
                    class="condition-card__related-chevron"
                    :class="{ 'condition-card__related-chevron--expanded': expanded }" />
            </div>
            <v-expand-transition>
                <div v-if="canShowReservations && expanded" class="condition-card__related-list">
                    <div v-if="reservations.length === 0" class="condition-card__related-empty">
                        {{ condition.program_search_condition.is_enabled ?
                            'このルールに一致する番組の録画予約はまだありません。' :
                            'ルールが無効のため、録画予約は追加されません。' }}
                    </div>
                    <Reservation v-for="reservation in reservations" :key="reservation.id"
                        :reservation="reservation"
                        :hide-condition-tag="true"
                        @click="(clicked) => emit('clickReservation', clicked)"
                        @deleted="(reservation_id) => emit('reservationDeleted', reservation_id)" />
                </div>
            </v-expand-transition>
        </div>
    </div>
</template>
<script lang="ts" setup>

import Reservation from '@/components/Reservations/Reservation.vue';
import { type IReservationCondition } from '@/services/ReservationConditions';
import { type IReservation } from '@/services/Reservations';

// Props
defineProps<{
    // 表示するキーワード自動予約ルール
    condition: IReservationCondition;
    // このルールから追加された録画予約 (番組開始時刻順)
    reservations: IReservation[];
    // 録画予約の一覧を表示できるかどうか
    // EDCB バックエンドの予約にはどのルールから追加されたかの情報がないため、件数のみ表示する
    canShowReservations: boolean;
    // 録画予約の一覧を展開しているかどうか
    expanded: boolean;
    // ルールの更新処理中かどうか (スイッチやアーカイブボタンを無効化する)
    busy: boolean;
    // URL で指定されたルールを強調表示するかどうか
    highlighted: boolean;
}>();

// Emits
const emit = defineEmits<{
    (e: 'toggleEnabled', condition: IReservationCondition, is_enabled: boolean): void;
    (e: 'edit', condition: IReservationCondition): void;
    (e: 'archive', condition: IReservationCondition): void;
    (e: 'unarchive', condition: IReservationCondition): void;
    (e: 'delete', condition: IReservationCondition): void;
    (e: 'update:expanded', expanded: boolean): void;
    (e: 'clickReservation', reservation: IReservation): void;
    (e: 'reservationDeleted', reservation_id: number): void;
}>();

</script>
<style lang="scss" scoped>

.condition-card {
    border-radius: 8px;
    background: rgb(var(--v-theme-background-lighten-1));
    transition: background-color 0.15s ease, box-shadow 0.3s ease;
    overflow: hidden;

    &--disabled {
        .condition-card__main {
            opacity: 0.6;
        }
    }

    &--highlighted {
        box-shadow: 0 0 0 2px rgb(var(--v-theme-primary));
    }

    &__container {
        display: flex;
        align-items: flex-start;
        gap: 12px;
        padding: 14px 12px 12px 16px;
        @include smartphone-vertical {
            gap: 8px;
            padding: 12px 8px 10px 10px;
        }
    }

    &__controls {
        display: flex;
        flex-direction: column;
        align-items: center;
        flex-shrink: 0;
        width: 52px;

        :deep(.v-switch) {
            flex: none;
        }

        &-label {
            font-size: 11px;
            color: rgb(var(--v-theme-text-darken-1));
            margin-top: -4px;
        }
    }

    &__thumbnail {
        flex-shrink: 0;
        width: 48px;
        height: 68px;
        border-radius: 4px;
        object-fit: cover;
    }

    &__main {
        flex: 1;
        min-width: 0;
        padding-top: 4px;
    }

    &__header-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px 10px;
        margin-bottom: 4px;
    }

    &__keyword {
        display: flex;
        align-items: center;
        gap: 6px;
        min-width: 0;
        font-size: 1rem;
        font-weight: bold;
        overflow-wrap: anywhere;

        &--empty {
            font-weight: normal;
            font-style: italic;
            color: rgb(var(--v-theme-text-darken-1));
        }
    }

    &__keyword-icon {
        flex-shrink: 0;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__badges {
        display: flex;
        flex-wrap: wrap;
        gap: 4px;
    }

    &__note {
        display: flex;
        align-items: center;
        gap: 4px;
        font-size: 0.85rem;
        color: rgb(var(--v-theme-text-darken-1));
        margin-bottom: 4px;
    }

    &__note-icon {
        flex-shrink: 0;
    }

    &__tags {
        display: flex;
        flex-wrap: wrap;
        gap: 4px;
        margin-top: 4px;
    }

    &__actions {
        display: flex;
        align-items: center;
        gap: 2px;
        flex-shrink: 0;
        @include smartphone-vertical {
            flex-direction: column;
        }
    }

    &__related {
        border-top: 1px solid rgb(var(--v-theme-background-lighten-2));
    }

    &__related-header {
        display: flex;
        align-items: center;
        gap: 6px;
        padding: 8px 16px;
        font-size: 0.85rem;
        cursor: pointer;
        user-select: none;

        &--static {
            cursor: default;
        }
    }

    &__related-icon {
        color: rgb(var(--v-theme-primary));
    }

    &__related-title {
        font-weight: bold;
    }

    &__related-count {
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__related-chevron {
        color: rgb(var(--v-theme-text-darken-1));
        transition: transform 0.2s ease;

        &--expanded {
            transform: rotate(180deg);
        }
    }

    &__related-list {
        display: flex;
        flex-direction: column;
        gap: 8px;
        padding: 10px 12px 12px;
        background: rgb(var(--v-theme-background));
        @include smartphone-vertical {
            padding: 8px 6px;
        }

        // 録画予約一覧と同じ見た目の予約を、ルールのカードの中で区切って見せる
        :deep(.reservation) {
            border-radius: 6px;
        }
    }

    &__related-empty {
        padding: 12px 4px;
        font-size: 0.85rem;
        color: rgb(var(--v-theme-text-darken-1));
        text-align: center;
    }
}

</style>
