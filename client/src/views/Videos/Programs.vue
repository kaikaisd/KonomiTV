<template>
    <div class="route-container">
        <HeaderBar />
        <main>
            <Navigation />
            <div class="recorded-programs-container-wrapper">
                <SPHeaderBar />
                <div class="recorded-programs-container">
                    <Breadcrumbs :crumbs="[
                        { name: 'ホーム', path: '/' },
                        { name: 'ビデオをみる', path: '/videos/' },
                        { name: '録画番組一覧', path: '/videos/programs', disabled: true },
                    ]" />

                    <!-- 週間カレンダーへのリンクカード -->
                    <v-card class="recorded-programs-container__kanban-card mb-4" elevation="1"
                        @click="$router.push('/videos/week')" style="cursor: pointer;">
                        <v-card-text class="recorded-programs-container__kanban-card-content">
                            <Icon icon="fluent:calendar-week-numbers-20-regular" width="26px"
                                class="recorded-programs-container__kanban-card-icon" />
                            <div class="recorded-programs-container__kanban-card-text">
                                <div class="recorded-programs-container__kanban-card-title">週間カレンダー</div>
                                <div class="recorded-programs-container__kanban-card-sub">
                                    録画番組を週ごとのカンバンカレンダーで確認できます。
                                </div>
                            </div>
                            <Icon icon="fluent:chevron-right-20-regular" width="20px"
                                class="recorded-programs-container__kanban-card-arrow" />
                        </v-card-text>
                    </v-card>

                    <!-- 録画番組リスト -->
                    <RecordedProgramList
                        title="録画番組一覧"
                        :programs="programs"
                        :total="total_programs"
                        :page="current_page"
                        :sortOrder="sort_order"
                        :isLoading="is_loading"
                        :showBackButton="true"
                        :showEmptyMessage="!is_loading"
                        @update:page="updatePage"
                        @update:sortOrder="updateSortOrder($event as SortOrder)" />
                </div>
            </div>
        </main>
    </div>
</template>
<script lang="ts" setup>

import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import Breadcrumbs from '@/components/Breadcrumbs.vue';
import HeaderBar from '@/components/HeaderBar.vue';
import Navigation from '@/components/Navigation.vue';
import SPHeaderBar from '@/components/SPHeaderBar.vue';
import RecordedProgramList from '@/components/Videos/RecordedProgramList.vue';
import { getRecordedProgramListPageSize, IRecordedProgram, SortOrder } from '@/services/Videos';
import Videos from '@/services/Videos';
import useSettingsStore from '@/stores/SettingsStore';
import useUserStore from '@/stores/UserStore';

// ルーター
const route = useRoute();
const router = useRouter();

// 録画番組のリスト
const programs = ref<IRecordedProgram[]>([]);
const total_programs = ref(0);
const is_loading = ref(true);

// 現在のページ番号
const current_page = ref(1);

// 並び順
const sort_order = ref<'desc' | 'asc'>('desc');

// 録画番組を取得
const fetchPrograms = async () => {
    const result = await Videos.fetchVideos(sort_order.value, current_page.value, null, null, null, null, page_size.value);
    if (result) {
        programs.value = result.recorded_programs;
        total_programs.value = result.total;
    }
    is_loading.value = false;
};

// ページを更新
const updatePage = async (page: number) => {
    current_page.value = page;
    is_loading.value = true;
    await router.replace({
        query: {
            ...route.query,
            page: page.toString(),
        },
    });
};

// 設定
const settingsStore = useSettingsStore();

// 録画番組リストの表示形式 (4 列 × 3 行のカードグリッドなど) に応じた 1 ページあたりの件数
const page_size = computed(() => getRecordedProgramListPageSize(settingsStore.settings.video_recorded_program_list_layout));

// 表示形式が変わって 1 ページあたりの件数が変わったら、1 ページ目から取得し直す
// (件数が変わるとページ番号の意味も変わるため、表示中のページ番号は維持しない)
watch(page_size, async () => {
    if (current_page.value !== 1) {
        await updatePage(1);
    } else {
        is_loading.value = true;
        await fetchPrograms();
    }
});

// 並び順を更新
const updateSortOrder = async (order: 'desc' | 'asc') => {
    sort_order.value = order;
    current_page.value = 1;  // ページを1に戻す
    is_loading.value = true;
    await router.replace({
        query: {
            ...route.query,
            order,
            page: '1',
        },
    });
};

// クエリパラメータが変更されたら録画番組を再取得
watch(() => route.query, async (newQuery) => {
    // ページ番号を同期
    if (newQuery.page) {
        current_page.value = parseInt(newQuery.page as string);
    }
    // ソート順を同期
    if (newQuery.order) {
        sort_order.value = newQuery.order as 'desc' | 'asc';
    }
    await fetchPrograms();
}, { deep: true });

// 開始時に実行
onMounted(async () => {
    // 事前にログイン状態を同期（トークンがあればユーザー情報を取得）
    const userStore = useUserStore();
    await userStore.fetchUser();

    // クエリパラメータから初期値を設定
    if (route.query.page) {
        current_page.value = parseInt(route.query.page as string);
    }
    if (route.query.order) {
        sort_order.value = route.query.order as 'desc' | 'asc';
    }

    // 録画番組を取得
    await fetchPrograms();
});

</script>
<style lang="scss" scoped>

.recorded-programs-container-wrapper {
    display: flex;
    flex-direction: column;
    width: 100%;
    min-width: 0;  // サイドナビゲーション横のフレックス子要素を親幅内で縮め、タブレット縦画面でのはみ出しを防ぐ
}

.recorded-programs-container {
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    padding: 20px;
    margin: 0 auto;
    min-width: 0;
    max-width: 1000px;
    @include smartphone-horizontal {
        padding: 16px 20px !important;
    }
    @include smartphone-horizontal-short {
        padding: 16px 16px !important;
    }
    @include smartphone-vertical {
        padding: 16px 8px !important;
        padding-top: 8px !important;
    }

    // 週間カレンダーリンクカード
    &__kanban-card {
        background: rgb(var(--v-theme-background-lighten-2)) !important;

        &-content {
            display: flex;
            align-items: center;
            gap: 14px;
            padding: 12px 16px !important;
        }

        &-icon {
            flex-shrink: 0;
            color: rgb(var(--v-theme-primary));
        }

        &-text {
            flex: 1;
            min-width: 0;
        }

        &-title {
            font-size: 0.9rem;
            font-weight: bold;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }

        &-sub {
            font-size: 0.78rem;
            color: rgb(var(--v-theme-text-darken-1));
            margin-top: 2px;
            white-space: normal;
            overflow-wrap: break-word;
            word-break: break-all;
        }

        &-arrow {
            flex-shrink: 0;
            color: rgb(var(--v-theme-text-darken-1));
        }
    }
}

</style>
