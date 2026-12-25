<template>
    <div class="backup-target">
        <!-- 基本設定 -->
        <div class="backup-target__row">
            <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details="auto"
                label="名前" :density="density" :rules="[nameRule]" v-model="target.name">
            </v-text-field>
            <v-select class="backup-target__field" color="primary" variant="outlined" hide-details
                label="種類" :density="density" :items="TYPE_ITEMS" v-model="target.type">
            </v-select>
        </div>
        <div class="backup-target__hint">{{ typeDescription }}</div>

        <!-- 種類ごとの接続先の設定 -->
        <template v-if="target.type === 'WebDAV'">
            <v-text-field class="backup-target__field mt-4" color="primary" variant="outlined" hide-details
                label="WebDAV のフォルダの URL" placeholder="https://nas.example.com:5006/recordings/" :density="density"
                v-model="target.webdav_url">
            </v-text-field>
            <div class="backup-target__row mt-3">
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                    label="ユーザー名 (Basic 認証)" autocomplete="off" :density="density" v-model="target.webdav_username">
                </v-text-field>
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details="auto"
                    label="パスワード" type="password" autocomplete="new-password" clearable :density="density"
                    :hint="secretHint(target.webdav_password)" persistent-hint
                    v-model="target.webdav_password" @click:clear="target.webdav_password = ''">
                </v-text-field>
            </div>
            <div class="backup-target__row mt-3">
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                    label="Cloudflare Access の Client ID" autocomplete="off" :density="density"
                    v-model="target.cloudflare_access_client_id">
                </v-text-field>
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details="auto"
                    label="Cloudflare Access の Client Secret" type="password" autocomplete="new-password" clearable
                    :density="density" :hint="secretHint(target.cloudflare_access_client_secret)" persistent-hint
                    v-model="target.cloudflare_access_client_secret" @click:clear="target.cloudflare_access_client_secret = ''">
                </v-text-field>
            </div>
            <div class="backup-target__row mt-3">
                <v-select class="backup-target__field" color="primary" variant="outlined" hide-details
                    label="大きなファイルの送り方" :density="density" :items="CHUNKED_UPLOAD_ITEMS"
                    v-model="target.webdav_chunked_upload">
                </v-select>
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                    label="分割するサイズ (MB)" type="number" min="5" max="4096" :density="density"
                    :disabled="target.webdav_chunked_upload === 'None'" v-model.number="target.webdav_chunk_size_mb">
                </v-text-field>
            </div>
            <div class="backup-target__hint">
                Synology DSM の WebDAV Server や Apache では「Content-Range (再開可能)」がおすすめです。
                Cloudflare を経由する場合は、分割するサイズを 100MB 未満にしてください。
            </div>
            <!-- 任意の HTTP ヘッダー -->
            <div class="backup-target__subheading mt-4">追加の HTTP ヘッダー</div>
            <div class="backup-target__row mt-2" v-for="(header, index) in headers" :key="index">
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                    label="ヘッダー名" placeholder="Authorization" autocomplete="off" :density="density"
                    :model-value="header.name" @update:model-value="(value) => updateHeader(index, value, header.value)">
                </v-text-field>
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details="auto"
                    label="値" type="password" autocomplete="new-password" :density="density"
                    :hint="secretHint(header.value)" persistent-hint
                    :model-value="header.value" @update:model-value="(value) => updateHeader(index, header.name, value)">
                </v-text-field>
                <v-btn class="backup-target__icon-button" icon variant="text" size="small" @click="removeHeader(index)">
                    <Icon icon="fluent:dismiss-20-regular" width="20px" />
                </v-btn>
            </div>
            <v-btn class="mt-2" color="background-lighten-2" variant="flat" size="small" @click="addHeader()">
                <Icon icon="fluent:add-12-filled" height="15px" />
                <span class="ml-1">ヘッダーを追加</span>
            </v-btn>
        </template>

        <template v-else-if="target.type === 'Folder'">
            <v-text-field class="backup-target__field mt-4" color="primary" variant="outlined" hide-details
                label="コピー先のフォルダの絶対パス" placeholder="/mnt/nas/recordings または \\NAS\recordings" :density="density"
                v-model="target.folder_path">
            </v-text-field>
            <div class="backup-target__hint">
                KonomiTV サーバーからアクセスできるフォルダ (マウントした NAS の共有フォルダ・外付けディスクなど) を指定します。
                このフォルダが見つからない場合 (共有フォルダがマウントされていない場合など) は、ローカルディスクに書き込まないよう、コピーせずに失敗として扱います。
                中断したコピーは、次回は続きから再開します。
            </div>
        </template>

        <template v-else>
            <div class="backup-target__row mt-4">
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                    label="バケット名" :density="density" v-model="target.s3_bucket">
                </v-text-field>
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                    label="ストレージクラス (空欄で既定値)" :placeholder="storageClassPlaceholder" :density="density"
                    v-model="target.s3_storage_class">
                </v-text-field>
            </div>
            <div class="backup-target__row mt-3">
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                    :label="endpointLabel" :placeholder="endpointPlaceholder" :density="density" v-model="target.s3_endpoint_url">
                </v-text-field>
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                    :label="regionLabel" placeholder="ap-northeast-1" :density="density" v-model="target.s3_region">
                </v-text-field>
            </div>
            <div class="backup-target__row mt-3">
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                    :label="target.type === 'GCSArchive' ? 'HMAC アクセスキー' : 'アクセスキー ID'" autocomplete="off"
                    :density="density" v-model="target.s3_access_key_id">
                </v-text-field>
                <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details="auto"
                    :label="target.type === 'GCSArchive' ? 'HMAC シークレット' : 'シークレットアクセスキー'" type="password"
                    autocomplete="new-password" clearable :density="density"
                    :hint="secretHint(target.s3_secret_access_key)" persistent-hint
                    v-model="target.s3_secret_access_key" @click:clear="target.s3_secret_access_key = ''">
                </v-text-field>
            </div>
        </template>

        <!-- 保存先とアップロードの進め方 (すべての種類で共通) -->
        <v-text-field class="backup-target__field mt-4" color="primary" variant="outlined" hide-details
            label="保存先のサブフォルダ (空欄で直下)" placeholder="KonomiTV" :density="density" v-model="target.remote_prefix">
        </v-text-field>
        <div class="backup-target__hint">録画フォルダからの相対パス (フォルダ構成) を保ったまま、このフォルダの下に保存します。</div>

        <div class="backup-target__row mt-4">
            <v-select class="backup-target__field" color="primary" variant="outlined" hide-details
                label="同時にアップロードするファイル数" :density="density" :items="PARALLEL_UPLOAD_ITEMS"
                v-model="target.parallel_uploads">
            </v-select>
            <v-text-field class="backup-target__field" color="primary" variant="outlined" hide-details
                label="速度の上限 (MB/s, 0 で無制限)" type="number" min="0" step="0.5" :density="density"
                v-model.number="target.max_upload_speed_mb">
            </v-text-field>
        </div>
        <div class="backup-target__hint">
            遠隔地の NAS やクラウドストレージでは 2〜3 にすると速くなることがあります。
            同じ LAN 内の NAS では 1 のままの方が、HDD のシークが増えずに速いことが多いです。
            速度の上限は、同時にアップロードするすべてのファイルの合計に対して適用されます。
        </div>

        <div class="backup-target__switches mt-3">
            <v-switch color="primary" density="compact" hide-details v-model="target.pause_while_recording"
                label="録画中は新しいファイルのアップロードを始めない">
            </v-switch>
            <v-switch color="primary" density="compact" hide-details v-model="target.skip_existing"
                label="同じサイズのファイルが既にある場合はアップロードしない">
            </v-switch>
            <v-switch color="primary" density="compact" hide-details v-model="target.include_existing"
                label="このバックアップ先を追加する前の録画もバックアップする">
            </v-switch>
        </div>
        <div class="backup-target__hint">
            録画中に録画ファイルの保存先から大量に読み出すと、録画中の番組にドロップが発生することがあるため、
            「録画中は新しいファイルのアップロードを始めない」は有効のままにすることをおすすめします (アップロード中のファイルは最後まで送ります)。
        </div>
    </div>
</template>
<script lang="ts" setup>

import { computed } from 'vue';

import { BACKUP_SECRET_PLACEHOLDER, type IBackupTarget } from '@/services/Settings';

// 編集するバックアップ先の設定 (親コンポーネントの配列の要素をそのまま編集する)
const target = defineModel<IBackupTarget>({ required: true });

// Props
const props = defineProps<{
    // 同じ設定画面にある他のバックアップ先の名前 (名前の重複チェックに使う)
    otherNames: string[];
    // フォームを詰めて表示するかどうか
    dense: boolean;
}>();

const density = computed(() => props.dense ? 'compact' : 'default');

// バックアップ先の種類の選択肢
const TYPE_ITEMS: { title: string; value: IBackupTarget['type'] }[] = [
    { title: 'WebDAV (Synology NAS など)', value: 'WebDAV' },
    { title: 'フォルダ (マウントした共有フォルダ・外付けディスク)', value: 'Folder' },
    { title: 'Amazon S3', value: 'S3' },
    { title: 'Amazon S3 Glacier', value: 'Glacier' },
    { title: 'Cloudflare R2', value: 'R2' },
    { title: 'Backblaze B2', value: 'B2' },
    { title: 'Google Cloud Storage (Archive)', value: 'GCSArchive' },
];

// WebDAV の大きなファイルの送り方の選択肢
const CHUNKED_UPLOAD_ITEMS: { title: string; value: IBackupTarget['webdav_chunked_upload'] }[] = [
    { title: '分割しない (1 回の PUT)', value: 'None' },
    { title: 'Content-Range (再開可能)', value: 'ContentRange' },
    { title: 'Nextcloud チャンクアップロード', value: 'Nextcloud' },
];

// 同時にアップロードするファイル数の選択肢 (サーバー側の上限は 8)
const PARALLEL_UPLOAD_ITEMS = [1, 2, 3, 4, 5, 6, 7, 8];

// 種類ごとの説明
const typeDescription = computed(() => {
    switch (target.value.type) {
        case 'WebDAV': return 'WebDAV サーバーへアップロードします。Cloudflare Access のサービストークン認証にも対応しています。';
        case 'Folder': return 'KonomiTV サーバーから見えるフォルダへコピーします。同じ LAN 内の NAS では最も手軽で高速です。';
        case 'Glacier': return '取り出しに時間と費用がかかる、長期保存向けのストレージクラス (既定: GLACIER) で保存します。';
        case 'GCSArchive': return 'Google Cloud Storage の Archive ストレージクラスで保存します。HMAC キーが必要です。';
        default: return 'S3 互換 API でアップロードします。大きなファイルは自動的に分割して送ります。';
    }
});

// S3 互換ストレージの各項目のラベルと例
const endpointLabel = computed(() => ['R2', 'B2'].includes(target.value.type) ? 'エンドポイントの URL (必須)' : 'エンドポイントの URL (空欄で既定値)');
const endpointPlaceholder = computed(() => {
    switch (target.value.type) {
        case 'R2': return 'https://<アカウント ID>.r2.cloudflarestorage.com';
        case 'B2': return 'https://s3.us-west-004.backblazeb2.com';
        case 'GCSArchive': return 'https://storage.googleapis.com';
        default: return '';
    }
});
const regionLabel = computed(() => ['S3', 'Glacier'].includes(target.value.type) ? 'リージョン (必須)' : 'リージョン (空欄で既定値)');
const storageClassPlaceholder = computed(() => {
    switch (target.value.type) {
        case 'Glacier': return 'GLACIER';
        case 'GCSArchive': return 'ARCHIVE';
        default: return '';
    }
});

// 名前の入力チェック (空欄と重複を防ぐ)
function nameRule(value: string): true | string {
    if (value.trim() === '') return '名前を入力してください。';
    if (props.otherNames.includes(value)) return '他のバックアップ先と同じ名前は使えません。';
    return true;
}

// 保存済みの認証情報の場合は、その旨を入力欄の下に表示する
function secretHint(value: string): string {
    return value === BACKUP_SECRET_PLACEHOLDER ? '保存済み (変更する場合のみ入力してください)' : '';
}

// 追加の HTTP ヘッダーを、入力欄で扱いやすい配列の形で表す
const headers = computed(() => Object.entries(target.value.webdav_extra_headers).map(([name, value]) => ({ name, value })));

// 配列の形で編集したヘッダーを、設定のオブジェクトに書き戻す (入力欄の順序を保つ)
function writeHeaders(list: { name: string; value: string }[]) {
    const next: { [key: string]: string } = {};
    for (const header of list) {
        next[header.name] = header.value;
    }
    target.value.webdav_extra_headers = next;
}

function updateHeader(index: number, name: string, value: string) {
    const list = headers.value.slice();
    list[index] = { name, value };
    writeHeaders(list);
}

function addHeader() {
    // 空のヘッダー名が既にある場合は、同じキーで上書きされないよう追加しない
    if (headers.value.some((header) => header.name === '')) return;
    writeHeaders([...headers.value, { name: '', value: '' }]);
}

function removeHeader(index: number) {
    writeHeaders(headers.value.filter((_, headerIndex) => headerIndex !== index));
}

</script>
<style lang="scss" scoped>

.backup-target {
    &__row {
        display: flex;
        align-items: flex-start;
        gap: 12px;
        @include smartphone-vertical {
            flex-direction: column;
            align-items: stretch;
        }
    }

    &__field {
        flex: 1;
        min-width: 0;
    }

    &__icon-button {
        flex-shrink: 0;
        margin-top: 8px;
    }

    &__subheading {
        font-size: 14px;
        font-weight: bold;
    }

    &__hint {
        margin-top: 6px;
        font-size: 12.5px;
        line-height: 1.6;
        color: rgb(var(--v-theme-text-darken-1));
    }

    &__switches {
        display: flex;
        flex-direction: column;
    }
}

</style>
