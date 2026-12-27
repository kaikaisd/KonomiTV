<template>
    <!-- 視聴画面の本体は App.vue 直下の WatchShell.vue が表示するため、ここでは背景だけを表示する -->
    <div class="watch-route"></div>
</template>
<script lang="ts" setup>

// ビデオ視聴画面のルート
// 再生の開始・終了は、ルートの変化を検知した PlaybackSessionController が行う
// 視聴画面の本体の読み込みを待ってからページが切り替わるよう、WatchShell.vue が使うコンポーネントをここでも読み込んでおく
import '@/components/Watch/Watch.vue';

</script>
<style lang="scss" scoped>

.watch-route {
    width: 100%;
    height: 100vh;
    height: 100dvh;
    background: rgb(var(--v-theme-black));
}

</style>
