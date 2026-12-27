<template>
    <!-- ライブ視聴とビデオ視聴ではパネルの内容などが異なるため、再生モードが変わったときだけ視聴画面を作り直す -->
    <Watch v-if="playerStore.is_watching && playerStore.playback_target !== null"
        :key="playerStore.playback_target.playback_mode" :playback_mode="playerStore.playback_target.playback_mode" />
</template>
<script lang="ts" setup>

import { defineAsyncComponent } from 'vue';

import usePlayerStore from '@/stores/PlayerStore';

// 視聴画面のコンポーネントは大きいため、実際に視聴を始めるときに読み込む
const Watch = defineAsyncComponent(() => import('@/components/Watch/Watch.vue'));

const playerStore = usePlayerStore();

</script>
