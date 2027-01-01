<template>
    <div class="route-container">
        <HeaderBar />
        <main>
            <Navigation />
            <div class="conditions-wrapper">
                <SPHeaderBar />
                <div class="conditions-container">
                    <Breadcrumbs :crumbs="[
                        { name: 'ホーム', path: '/' },
                        { name: '録画予約', path: '/reservations/' },
                        { name: '自動予約ルール', path: '/reservations/conditions', disabled: true },
                    ]" />

                    <!-- 録画予約一覧へのリンクカード (録画予約一覧の「自動予約ルール」カードと対になる) -->
                    <v-card class="conditions-container__link-card mb-4" elevation="1"
                        @click="$router.push('/reservations/all')" style="cursor: pointer;">
                        <v-card-text class="conditions-container__link-card-content">
                            <Icon icon="fluent:timer-20-regular" width="26px" class="conditions-container__link-card-icon" />
                            <div class="conditions-container__link-card-text">
                                <div class="conditions-container__link-card-title">録画予約一覧</div>
                                <div class="conditions-container__link-card-sub">
                                    自動予約ルールから追加された録画予約には、録画予約一覧で「ルール #ID」のタグが付きます。
                                </div>
                            </div>
                            <Icon icon="fluent:chevron-right-20-regular" width="20px" class="conditions-container__link-card-arrow" />
                        </v-card-text>
                    </v-card>

                    <!-- ヘッダー行 -->
                    <div class="conditions-container__header">
                        <h2 class="conditions-container__section-title">自動予約ルール</h2>
                        <div class="conditions-container__header-actions">
                            <v-btn v-if="canShowRelatedReservations" variant="tonal" to="/reservations/anime-seasons">
                                <Icon icon="fluent:calendar-star-20-regular" width="20px" class="mr-1" />
                                シーズンアニメから追加
                            </v-btn>
                            <v-btn color="primary" variant="flat" @click="openAddDialog">
                                <Icon icon="fluent:add-20-regular" width="20px" class="mr-1" />
                                ルールを追加
                            </v-btn>
                        </div>
                    </div>

                    <!-- ルールリスト -->
                    <div v-if="isLoading" class="conditions-container__loading">
                        <v-progress-circular indeterminate color="primary" />
                    </div>
                    <div v-else-if="conditions.length === 0" class="conditions-container__empty">
                        <Icon icon="fluent:tag-20-regular" width="64px" class="conditions-container__empty-icon" />
                        <div class="conditions-container__empty-message">自動予約ルールがまだありません。</div>
                        <div class="conditions-container__empty-sub">
                            キーワードを指定してルールを追加すると、条件に一致する番組が自動的に予約されます。
                        </div>
                        <v-btn color="primary" prepend-icon="fluent:add-20-regular" class="mt-4" @click="openAddDialog">
                            最初のルールを追加
                        </v-btn>
                    </div>
                    <template v-else>
                        <!-- 有効なルール・無効なルール -->
                        <section v-for="section in visibleSections" :key="section.key" class="conditions-section">
                            <div class="conditions-section__title">
                                {{ section.title }}
                                <span class="conditions-section__count">{{ section.conditions.length }} 件</span>
                                <template v-if="section.key === 'disabled'">
                                    <v-spacer />
                                    <v-btn size="small" variant="tonal" :loading="isArchivingDisabled" @click="archiveDisabledConditions">
                                        <Icon icon="fluent:archive-20-regular" width="18px" class="mr-1" />
                                        1クリックアーカイブ
                                    </v-btn>
                                </template>
                            </div>
                            <div v-if="section.conditions.length === 0" class="conditions-section__empty">
                                {{ section.emptyMessage }}
                            </div>
                            <div class="conditions-section__list">
                                <ReservationConditionCard v-for="condition in section.conditions" :key="condition.id"
                                    :condition="condition"
                                    :reservations="relatedReservations.get(condition.id) ?? []"
                                    :can-show-reservations="canShowRelatedReservations"
                                    :expanded="expandedConditionIds.has(condition.id)"
                                    :busy="busyConditionIds.has(condition.id)"
                                    :highlighted="highlightedConditionId === condition.id"
                                    @update:expanded="(expanded) => setExpanded(condition.id, expanded)"
                                    @toggle-enabled="toggleEnabled"
                                    @edit="openEditDialog"
                                    @archive="archiveCondition"
                                    @unarchive="unarchiveCondition"
                                    @delete="confirmDelete"
                                    @click-reservation="openReservationDetail"
                                    @reservation-deleted="handleReservationDeleted" />
                            </div>
                        </section>

                        <!-- アーカイブしたルール (普段は折りたたんでおく) -->
                        <section v-if="archivedConditions.length > 0" class="conditions-section">
                            <div v-ripple class="conditions-section__title conditions-section__title--toggle"
                                @click="isArchiveExpanded = !isArchiveExpanded">
                                <Icon icon="fluent:archive-20-regular" width="20px" class="mr-1" />
                                アーカイブ
                                <span class="conditions-section__count">{{ archivedConditions.length }} 件</span>
                                <v-spacer />
                                <Icon icon="fluent:chevron-down-20-regular" width="22px"
                                    class="conditions-section__chevron"
                                    :class="{ 'conditions-section__chevron--expanded': isArchiveExpanded }" />
                            </div>
                            <div class="conditions-section__description">
                                無効にしたルールをアーカイブすると、ここにまとめて表示されます。ルールを有効に戻すと、アーカイブも自動的に解除されます。<br>
                                シーズンアニメ一覧から追加したルールは、シーズンが終わって番組表から番組がなくなると、自動でここに移動します。
                            </div>
                            <v-expand-transition>
                                <div v-if="isArchiveExpanded" class="conditions-section__list">
                                    <!-- シーズンアニメのルールは、放送シーズンのタグごとのフォルダに分けて表示する -->
                                    <div v-for="folder in archiveFolders" :key="folder.tag" class="archive-folder">
                                        <div v-ripple class="archive-folder__header" @click="toggleArchiveFolder(folder.tag)">
                                            <Icon :icon="expandedArchiveTags.has(folder.tag) ? 'fluent:folder-open-20-regular' : 'fluent:folder-20-regular'"
                                                width="20px" class="archive-folder__icon" />
                                            {{ folder.tag }}
                                            <span class="conditions-section__count">{{ folder.conditions.length }} 件</span>
                                            <v-spacer />
                                            <Icon icon="fluent:chevron-down-20-regular" width="20px" class="conditions-section__chevron"
                                                :class="{ 'conditions-section__chevron--expanded': expandedArchiveTags.has(folder.tag) }" />
                                        </div>
                                        <v-expand-transition>
                                            <div v-if="expandedArchiveTags.has(folder.tag)" class="archive-folder__list">
                                                <ReservationConditionCard v-for="condition in folder.conditions" :key="condition.id"
                                                    :condition="condition"
                                                    :reservations="relatedReservations.get(condition.id) ?? []"
                                                    :can-show-reservations="canShowRelatedReservations"
                                                    :expanded="expandedConditionIds.has(condition.id)"
                                                    :busy="busyConditionIds.has(condition.id)"
                                                    :highlighted="highlightedConditionId === condition.id"
                                                    @update:expanded="(expanded) => setExpanded(condition.id, expanded)"
                                                    @toggle-enabled="toggleEnabled"
                                                    @edit="openEditDialog"
                                                    @archive="archiveCondition"
                                                    @unarchive="unarchiveCondition"
                                                    @delete="confirmDelete"
                                                    @click-reservation="openReservationDetail"
                                                    @reservation-deleted="handleReservationDeleted" />
                                            </div>
                                        </v-expand-transition>
                                    </div>
                                </div>
                            </v-expand-transition>
                        </section>
                    </template>
                </div>
            </div>
        </main>

        <!-- 追加/編集ダイアログ -->
        <ReservationConditionEditDialog
            v-model="isEditDialogOpen"
            :condition="editingCondition"
            @saved="onSaved" />

        <!-- 録画予約詳細ドロワー (ルール内の予約をクリックしたときに使用) -->
        <ReservationDetailDrawer
            v-model="isReservationDrawerOpen"
            :reservation="selectedReservation"
            @deleted="handleReservationDeleted"
            @updated="handleReservationUpdated" />

        <!-- 削除確認ダイアログ -->
        <v-dialog v-model="isDeleteDialogOpen" max-width="420px">
            <v-card>
                <v-card-title>ルールを削除しますか？</v-card-title>
                <v-card-text>
                    <span v-if="deletingCondition?.program_search_condition.keyword">
                        キーワード「{{ deletingCondition.program_search_condition.keyword }}」のルール (ID: {{ deletingCondition.id }}) を削除します。
                    </span>
                    <span v-else>
                        ルール (ID: {{ deletingCondition?.id }}) を削除します。
                    </span>
                    <br />
                    このルールに紐づく保留中の予約もキャンセルされます。<br />
                    ルールを残しておきたい場合は、無効にしてアーカイブすることもできます。
                </v-card-text>
                <v-card-actions>
                    <v-spacer />
                    <v-btn variant="text" :disabled="isDeleting" @click="isDeleteDialogOpen = false">
                        キャンセル
                    </v-btn>
                    <v-btn variant="flat" color="error" :loading="isDeleting" @click="executeDelete">
                        削除する
                    </v-btn>
                </v-card-actions>
            </v-card>
        </v-dialog>

    </div>
</template>

<script lang="ts" setup>

import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';

import Breadcrumbs from '@/components/Breadcrumbs.vue';
import HeaderBar from '@/components/HeaderBar.vue';
import Navigation from '@/components/Navigation.vue';
import ReservationConditionCard from '@/components/Reservations/ReservationConditionCard.vue';
import ReservationConditionEditDialog from '@/components/Reservations/ReservationConditionEditDialog.vue';
import ReservationDetailDrawer from '@/components/Reservations/ReservationDetailDrawer.vue';
import SPHeaderBar from '@/components/SPHeaderBar.vue';
import Message from '@/message';
import ReservationConditions, { type IReservationCondition } from '@/services/ReservationConditions';
import Reservations, { type IReservation } from '@/services/Reservations';
import useServerSettingsStore from '@/stores/ServerSettingsStore';
import { dayjs } from '@/utils';

const route = useRoute();
const serverSettingsStore = useServerSettingsStore();

// ルール一覧
const conditions = ref<IReservationCondition[]>([]);
// 録画予約一覧 (各ルールから追加された予約をルールごとに表示するために使う)
const reservations = ref<IReservation[]>([]);
const isLoading = ref(true);

// 自動更新用の interval ID を保持
const autoRefreshInterval = ref<number | null>(null);
const AUTO_REFRESH_INTERVAL = 30 * 1000;  // 30秒

// 録画予約の一覧を展開しているルールの ID
const expandedConditionIds = ref<Set<number>>(new Set());
// 有効・無効の切り替えやアーカイブの処理中のルールの ID
const busyConditionIds = ref<Set<number>>(new Set());
// URL の ?rule= で指定され、強調表示するルールの ID
const highlightedConditionId = ref<number | null>(null);
// アーカイブしたルールの一覧を展開しているかどうか
const isArchiveExpanded = ref(false);
// 展開しているアーカイブ内のフォルダのタグ
const expandedArchiveTags = ref<Set<string>>(new Set());
// 無効なルールの一括アーカイブの処理中かどうか
const isArchivingDisabled = ref(false);

// 追加/編集ダイアログ
const isEditDialogOpen = ref(false);
const editingCondition = ref<IReservationCondition | null>(null);

// 録画予約詳細ドロワー
const isReservationDrawerOpen = ref(false);
const selectedReservation = ref<IReservation | null>(null);

// 削除確認ダイアログ
const isDeleteDialogOpen = ref(false);
const deletingCondition = ref<IReservationCondition | null>(null);
const isDeleting = ref(false);

// ルールごとの録画予約を表示できるかどうか
// どのルールから追加された予約かが分かるのは Mirakurun バックエンドのみ (EDCB の予約にはその情報がない)
const canShowRelatedReservations = computed(() => {
    return serverSettingsStore.is_loaded === true && serverSettingsStore.server_settings.general.backend === 'Mirakurun';
});

// ルール ID ごとの録画予約 (番組開始時刻順)
const relatedReservations = computed(() => {
    const map = new Map<number, IReservation[]>();
    for (const reservation of reservations.value) {
        if (reservation.reservation_condition_id === null) continue;
        const list = map.get(reservation.reservation_condition_id) ?? [];
        list.push(reservation);
        map.set(reservation.reservation_condition_id, list);
    }
    for (const list of map.values()) {
        list.sort((a, b) => dayjs(a.program.start_time).valueOf() - dayjs(b.program.start_time).valueOf());
    }
    return map;
});

// アーカイブしていないルールを、有効・無効のセクションに分けて表示する
const visibleSections = computed(() => {
    const activeConditions = conditions.value.filter(condition => !condition.is_archived);
    return [
        {
            key: 'enabled',
            title: '有効なルール',
            emptyMessage: '有効なルールはありません。',
            conditions: activeConditions.filter(condition => condition.program_search_condition.is_enabled),
        },
        {
            key: 'disabled',
            title: '無効なルール',
            emptyMessage: '無効なルールはありません。',
            conditions: activeConditions.filter(condition => !condition.program_search_condition.is_enabled),
        },
    ].filter(section => section.key === 'enabled' || section.conditions.length > 0);
});

// アーカイブしたルール
const archivedConditions = computed(() => conditions.value.filter(condition => condition.is_archived));

// シーズンアニメ以外のルールを入れるフォルダの名前
const OTHER_ARCHIVE_TAG = 'その他のルール';

// ルールがアーカイブ内のどのフォルダに入るかを取得する
function getArchiveTag(condition: IReservationCondition): string {
    return condition.seasonal_anime?.tag ?? OTHER_ARCHIVE_TAG;
}

// アーカイブしたルールを、放送シーズンのタグごとのフォルダにまとめる (新しいシーズンから順に並べ、その他は最後に置く)
const archiveFolders = computed(() => {
    const seasonOrder = { Winter: 0, Spring: 1, Summer: 2, Autumn: 3 };
    const folders = new Map<string, { tag: string; order: number; conditions: IReservationCondition[] }>();
    for (const condition of archivedConditions.value) {
        const tag = getArchiveTag(condition);
        const anime = condition.seasonal_anime;
        const folder = folders.get(tag) ?? {
            tag,
            order: anime !== null ? anime.year * 4 + seasonOrder[anime.season] : -1,
            conditions: [],
        };
        folder.conditions.push(condition);
        folders.set(tag, folder);
    }
    return [...folders.values()].sort((a, b) => b.order - a.order);
});

// アーカイブ内のフォルダの展開状態を切り替える
function toggleArchiveFolder(tag: string) {
    const next = new Set(expandedArchiveTags.value);
    if (next.delete(tag) === false) {
        next.add(tag);
    }
    expandedArchiveTags.value = next;
}

// ルール一覧と録画予約一覧をまとめて取得する
async function fetchAll() {
    const [conditionsResult, reservationsResult] = await Promise.all([
        ReservationConditions.fetchReservationConditions(),
        Reservations.fetchReservations(),
    ]);
    if (conditionsResult) {
        conditions.value = conditionsResult.reservation_conditions;
    }
    if (reservationsResult) {
        reservations.value = reservationsResult.reservations;
    }
    isLoading.value = false;
}

// 1 件のルールを最新の状態に置き換える
function replaceCondition(updated: IReservationCondition) {
    const index = conditions.value.findIndex(condition => condition.id === updated.id);
    if (index !== -1) {
        conditions.value[index] = updated;
    }
}

// 処理中のルールとして印を付けて処理を実行する (二重操作を防ぐ)
async function runWithBusy(conditionId: number, task: () => Promise<void>) {
    if (busyConditionIds.value.has(conditionId)) return;
    busyConditionIds.value = new Set([...busyConditionIds.value, conditionId]);
    try {
        await task();
    } finally {
        const next = new Set(busyConditionIds.value);
        next.delete(conditionId);
        busyConditionIds.value = next;
    }
}

// 録画予約の一覧の展開状態を切り替える
function setExpanded(conditionId: number, expanded: boolean) {
    const next = new Set(expandedConditionIds.value);
    if (expanded) {
        next.add(conditionId);
    } else {
        next.delete(conditionId);
    }
    expandedConditionIds.value = next;
}

// ルールの有効・無効を切り替える
async function toggleEnabled(condition: IReservationCondition, isEnabled: boolean) {
    await runWithBusy(condition.id, async () => {
        const updated = await ReservationConditions.updateReservationCondition(
            condition.id,
            { ...condition.program_search_condition, is_enabled: isEnabled },
            condition.record_settings,
        );
        if (updated === null) return;
        replaceCondition(updated);
        if (isEnabled) {
            Message.success(condition.is_archived ? 'ルールを有効にし、アーカイブを解除しました。' : 'ルールを有効にしました。');
        } else {
            Message.success('ルールを無効にしました。不要になったルールはアーカイブできます。');
        }
        // ルールの有効・無効に応じて録画予約が追加・キャンセルされるため、予約一覧も取り直す
        const reservationsResult = await Reservations.fetchReservations();
        if (reservationsResult) {
            reservations.value = reservationsResult.reservations;
        }
    });
}

// 無効なルールをアーカイブする
async function archiveCondition(condition: IReservationCondition) {
    await runWithBusy(condition.id, async () => {
        const updated = await ReservationConditions.archiveReservationCondition(condition.id);
        if (updated === null) return;
        replaceCondition(updated);
        Message.success('ルールをアーカイブしました。');
    });
}

// 無効なルールをすべてまとめてアーカイブする
// 検索条件や録画設定は変わらず、いつでもアーカイブを解除できるため、確認ダイアログは表示しない
async function archiveDisabledConditions() {
    if (isArchivingDisabled.value) return;
    isArchivingDisabled.value = true;
    try {
        const previousCount = archivedConditions.value.length;
        const result = await ReservationConditions.archiveDisabledReservationConditions();
        if (result === null) return;
        conditions.value = result.reservation_conditions;
        Message.success(`無効なルールを ${archivedConditions.value.length - previousCount} 件アーカイブしました。`);
    } finally {
        isArchivingDisabled.value = false;
    }
}

// ルールのアーカイブを解除する (ルールは無効のまま)
async function unarchiveCondition(condition: IReservationCondition) {
    await runWithBusy(condition.id, async () => {
        const updated = await ReservationConditions.unarchiveReservationCondition(condition.id);
        if (updated === null) return;
        replaceCondition(updated);
        Message.success('ルールのアーカイブを解除しました。');
    });
}

// 追加ダイアログを開く
function openAddDialog() {
    editingCondition.value = null;
    isEditDialogOpen.value = true;
}

// 編集ダイアログを開く
function openEditDialog(condition: IReservationCondition) {
    editingCondition.value = condition;
    isEditDialogOpen.value = true;
}

// 録画予約詳細ドロワーを開く
function openReservationDetail(reservation: IReservation) {
    selectedReservation.value = reservation;
    isReservationDrawerOpen.value = true;
}

// 録画予約が削除されたときは、予約一覧から取り除いた上でルールの予約数を取り直す
async function handleReservationDeleted(reservationId: number) {
    reservations.value = reservations.value.filter(reservation => reservation.id !== reservationId);
    if (selectedReservation.value?.id === reservationId) {
        isReservationDrawerOpen.value = false;
    }
    await fetchAll();
}

// 録画予約詳細ドロワーで予約が更新されたときは、一覧の予約を置き換える
function handleReservationUpdated(updated: IReservation) {
    const index = reservations.value.findIndex(reservation => reservation.id === updated.id);
    if (index !== -1) {
        reservations.value[index] = updated;
    }
    selectedReservation.value = updated;
}

// 削除確認ダイアログを開く
function confirmDelete(condition: IReservationCondition) {
    deletingCondition.value = condition;
    isDeleteDialogOpen.value = true;
}

// 削除を実行する
async function executeDelete() {
    if (!deletingCondition.value) return;
    isDeleting.value = true;
    try {
        const success = await ReservationConditions.deleteReservationCondition(deletingCondition.value.id);
        if (success) {
            Message.success('自動予約ルールを削除しました。');
            isDeleteDialogOpen.value = false;
            deletingCondition.value = null;
            await fetchAll();
        }
    } finally {
        isDeleting.value = false;
    }
}

// 保存後の処理 (追加/更新ダイアログから呼ばれる)
async function onSaved() {
    await fetchAll();
}

// URL の ?rule= で指定されたルールを展開・強調表示し、画面内までスクロールする
// 録画予約一覧の「ルール #ID」タグから遷移してきたときに使われる
async function focusConditionFromQuery() {
    const conditionId = parseInt(String(route.query.rule ?? ''), 10);
    if (!Number.isFinite(conditionId)) return;
    const condition = conditions.value.find(item => item.id === conditionId);
    if (condition === undefined) return;
    highlightedConditionId.value = conditionId;
    setExpanded(conditionId, true);
    if (condition.is_archived) {
        isArchiveExpanded.value = true;
        expandedArchiveTags.value = new Set([...expandedArchiveTags.value, getArchiveTag(condition)]);
    }
    await nextTick();
    document.getElementById(`reservation-condition-${conditionId}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

// 自動更新を開始する
function startAutoRefresh() {
    if (autoRefreshInterval.value === null) {
        autoRefreshInterval.value = window.setInterval(fetchAll, AUTO_REFRESH_INTERVAL);
    }
}

// 自動更新を停止する
function stopAutoRefresh() {
    if (autoRefreshInterval.value !== null) {
        clearInterval(autoRefreshInterval.value);
        autoRefreshInterval.value = null;
    }
}

// 同じページのまま別のルールのタグから遷移してきた場合にも追従する
watch(() => route.query.rule, () => { focusConditionFromQuery(); });

onMounted(async () => {
    await Promise.all([serverSettingsStore.fetchServerSettingsOnce(), fetchAll()]);
    await focusConditionFromQuery();
    startAutoRefresh();
});
onUnmounted(() => { stopAutoRefresh(); });

</script>

<style lang="scss" scoped>

.conditions-wrapper {
    display: flex;
    flex-direction: column;
    width: 100%;
    min-width: 0;
}

// 録画予約一覧 (/reservations/all) と同じ幅・余白で表示する
.conditions-container {
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    padding: 20px;
    margin: 0 auto;
    min-width: 0;
    max-width: 1200px;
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

    // 録画予約一覧へのリンクカード
    &__link-card {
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

    &__header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        padding-top: 4px;
        padding-bottom: 12px;
        @include smartphone-vertical {
            padding-left: 8px;
            padding-bottom: 8px;
        }
    }

    &__header-actions {
        display: flex;
        flex-wrap: wrap;
        justify-content: flex-end;
        gap: 8px;
    }

    // セクションタイトル (録画予約一覧の「週間カレンダー」と同じ見た目)
    &__section-title {
        font-size: 20px;
        font-weight: 700;
        @include smartphone-vertical {
            font-size: 18px;
        }
    }

    &__loading {
        display: flex;
        justify-content: center;
        padding: 60px 0;
    }

    &__empty {
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        padding: 60px 20px;
        text-align: center;
    }

    &__empty-icon {
        color: rgb(var(--v-theme-text-darken-1));
        opacity: 0.4;
        margin-bottom: 16px;
    }

    &__empty-message {
        font-size: 1.05rem;
        font-weight: bold;
        color: rgb(var(--v-theme-text));
        margin-bottom: 8px;
    }

    &__empty-sub {
        font-size: 0.875rem;
        color: rgb(var(--v-theme-text-darken-1));
        max-width: 400px;
    }
}

.conditions-section {
    margin-bottom: 24px;

    &__title {
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 6px 4px;
        font-size: 1rem;
        font-weight: bold;

        &--toggle {
            border-radius: 6px;
            cursor: pointer;
            user-select: none;
        }
    }

    &__count {
        font-size: 0.85rem;
        font-weight: normal;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__chevron {
        color: rgb(var(--v-theme-text-darken-1));
        transition: transform 0.2s ease;

        &--expanded {
            transform: rotate(180deg);
        }
    }

    &__description {
        padding: 0 4px 8px;
        font-size: 0.8rem;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__empty {
        padding: 16px 4px;
        font-size: 0.85rem;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__list {
        display: flex;
        flex-direction: column;
        gap: 12px;
        padding-top: 6px;
    }
}

// アーカイブ内のフォルダ
.archive-folder {
    border-radius: 8px;
    border: 1px solid rgb(var(--v-theme-background-lighten-2));
    overflow: hidden;

    &__header {
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 10px 12px;
        font-size: 0.95rem;
        font-weight: bold;
        cursor: pointer;
        user-select: none;
    }

    &__icon {
        color: rgb(var(--v-theme-primary));
    }

    &__list {
        display: flex;
        flex-direction: column;
        gap: 12px;
        padding: 4px 8px 8px;
    }
}

</style>
