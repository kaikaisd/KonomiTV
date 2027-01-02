<template>
    <v-dialog :model-value="trailer !== null" max-width="960px" @update:model-value="emit('close')">
        <v-card v-if="trailer !== null">
            <div class="trailer-dialog__header">
                <div class="trailer-dialog__title">{{ trailer.title }}</div>
                <v-btn icon variant="text" size="small" aria-label="閉じる" @click="emit('close')">
                    <Icon icon="fluent:dismiss-20-regular" width="22px" />
                </v-btn>
            </div>
            <!-- YouTube は参照元が分からない埋め込みの再生を拒否するため、オリジンだけは送る -->
            <iframe class="trailer-dialog__player" allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
                referrerpolicy="strict-origin-when-cross-origin" :title="`${trailer.title} の PV`"
                :src="`https://www.youtube-nocookie.com/embed/${trailer.youtubeVideoId}?autoplay=1&playsinline=1&rel=0`" />
            <div class="trailer-dialog__footer">
                <span>再生できない場合は YouTube で開いてください。</span>
                <a class="trailer-dialog__link" target="_blank" rel="noopener noreferrer"
                    :href="`https://www.youtube.com/watch?v=${trailer.youtubeVideoId}`">YouTube で開く</a>
            </div>
        </v-card>
    </v-dialog>
</template>
<script lang="ts" setup>

// Props
defineProps<{
    // PV を再生する作品 (null の場合はダイアログを閉じ、再生も停止する)
    trailer: { title: string; youtubeVideoId: string } | null;
}>();

// Emits
const emit = defineEmits<{
    (e: 'close'): void;
}>();

</script>
<style lang="scss" scoped>

.trailer-dialog {
    &__header {
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 10px 10px 10px 16px;
    }

    &__title {
        flex: 1;
        min-width: 0;
        font-weight: bold;
        overflow-wrap: anywhere;
    }

    &__player {
        display: block;
        width: 100%;
        // 横向きのスマートフォンでも、映像全体が画面に収まるようにする
        max-height: calc(100vh - 170px);
        aspect-ratio: 16 / 9;
        border: none;
        background: black;
    }

    &__footer {
        display: flex;
        flex-wrap: wrap;
        gap: 4px 10px;
        padding: 12px 16px;
        font-size: 0.82rem;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__link {
        color: rgb(var(--v-theme-primary));
    }
}

</style>
