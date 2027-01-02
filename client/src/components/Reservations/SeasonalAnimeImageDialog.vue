<template>
    <v-dialog :model-value="anime !== null" width="auto" max-width="92vw" @update:model-value="emit('close')">
        <v-card v-if="anime !== null" class="image-dialog">
            <div class="image-dialog__header">
                <div class="image-dialog__title">{{ anime.title }}</div>
                <v-btn icon variant="text" size="small" aria-label="閉じる" @click="emit('close')">
                    <Icon icon="fluent:dismiss-20-regular" width="22px" />
                </v-btn>
            </div>
            <!-- 画像の配信元が参照元のサイトによって表示を拒否することがあるため、リファラーは送らない -->
            <img class="image-dialog__image" referrerpolicy="no-referrer" :src="anime.image_url ?? ''" :alt="anime.title">
        </v-card>
    </v-dialog>
</template>
<script lang="ts" setup>

import { type ISeasonalAnime } from '@/services/AnimeSeasons';

// Props
defineProps<{
    // 画像を拡大表示する作品 (null の場合はダイアログを閉じる)
    anime: ISeasonalAnime | null;
}>();

// Emits
const emit = defineEmits<{
    (e: 'close'): void;
}>();

</script>
<style lang="scss" scoped>

.image-dialog {
    &__header {
        display: flex;
        align-items: center;
        gap: 8px;
        // 長い作品名によって、ダイアログが画像より横に広がらないようにする
        width: 0;
        min-width: 100%;
        padding: 10px 10px 10px 16px;
    }

    &__title {
        flex: 1;
        min-width: 0;
        font-weight: bold;
        overflow-wrap: anywhere;
    }

    &__image {
        display: block;
        min-width: min(300px, 80vw);
        max-width: 100%;
        // ダイアログの余白と作品名を除いた高さに収め、スクロールせずに画像全体が見えるようにする
        max-height: calc(100vh - 160px);
        max-height: calc(100dvh - 160px);
        object-fit: contain;
    }
}

</style>
