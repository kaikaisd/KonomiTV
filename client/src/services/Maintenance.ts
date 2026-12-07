
import { fetchEventSource } from '@microsoft/fetch-event-source';

import Message from '@/message';
import APIClient from '@/services/APIClient';
import Utils from '@/utils';


/** 「今すぐバックアップ」で削除できる、バックアップ済みの古い録画番組の一覧を表すインターフェース */
export interface IRecordingBackupCleanupCandidates {
    /** 削除の対象とする、番組の放送開始からの経過日数 (この日数より前に放送された番組が対象) */
    older_than_days: number;
    /** 対象の録画番組の件数 */
    total: number;
    /** 対象の録画ファイルの合計サイズ (バイト) */
    total_file_size: number;
    /** 対象の録画番組 (放送開始日時の古い順) */
    recorded_programs: IRecordingBackupCleanupCandidate[];
}

/** 削除できるバックアップ済みの録画番組を表すインターフェース */
export interface IRecordingBackupCleanupCandidate {
    /** 録画番組の ID */
    id: number;
    /** 番組タイトル */
    title: string;
    /** 番組の放送開始日時 */
    start_time: string;
    /** 録画ファイルのパス */
    file_path: string;
    /** 録画ファイルのサイズ (バイト) */
    file_size: number;
}

/** 「今すぐバックアップ」の実行結果を表すインターフェース */
export interface IRecordingBackupRunResult {
    /** 削除した録画番組の件数 */
    deleted_count: number;
    /** 削除した録画ファイルの合計サイズ (バイト) */
    deleted_file_size: number;
    /** 削除に失敗した、または削除の条件を満たさなくなっていたため削除しなかった録画番組の件数 */
    skipped_count: number;
}


class Maintenance {

    /**
     * サーバーログまたはアクセスログをリアルタイムに取得する
     * @param log_type ログの種類 ('server' または 'access')
     * @param initial_callback 初回接続時にログ行を受け取るコールバック関数
     * @param callback ログ行を受け取るコールバック関数
     * @returns リクエストを中止するための AbortController
     */
    static streamLogs(
        log_type: 'server' | 'access',
        initial_callback: (log_lines: string[]) => void,
        callback: (log_line: string) => void,
    ): AbortController | null {

        // リクエストを中止するための AbortController
        const abort_controller = new AbortController();

        // アクセストークンを取得
        const access_token = Utils.getAccessToken();
        if (access_token === null) {
            Message.error('サーバーログの表示には管理者権限が必要です。\n管理者アカウントでログインし直してください。');
            return null;
        }

        // EventStream の受信を開始する
        fetchEventSource(`${Utils.api_base_url}/maintenance/logs/${log_type}`, {
            method: 'GET',
            signal: abort_controller.signal,
            // 認証ヘッダーを設定
            headers: {
                'Authorization': `Bearer ${access_token}`,
                'X-KonomiTV-Version': Utils.version,
            },
            // ブラウザタブが非アクティブな時も接続を維持する
            openWhenHidden: true,
            // EventStream からメッセージを受け取った時のイベント
            onmessage: (event) => {
                if (event.event === 'initial_log_update') {
                    initial_callback(JSON.parse(event.data));
                } else if (event.event === 'log_update') {
                    callback(JSON.parse(event.data));
                }
            },
            // エラー発生時の処理
            onerror: (error) => {
                console.error('Log stream error:', error);
                // 認証エラーなどの場合は再接続を試みない
                if (error instanceof Response && (error.status === 401 || error.status === 403)) {
                    Message.error('サーバーログの表示には管理者権限が必要です。\n管理者アカウントでログインし直してください。');
                    abort_controller.abort();
                    return;
                }
                // その他のエラーは再接続を試みる
                return;
            }
        });

        return abort_controller;
    }


    /**
     * データベースを更新する
     */
    static async updateDatabase(): Promise<void> {

        // API リクエストを実行
        const response = await APIClient.post('/maintenance/update-database');

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, 'データベースを更新できませんでした。');
                    break;
            }
        }
    }


    /**
     * 録画フォルダの一括スキャンを開始する
     * @returns タスクの実行に成功した場合は true、失敗した場合は false
     */
    static async runBatchScan(): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.post('/maintenance/run-batch-scan', undefined, {
            // 最大1日以上かかるのでタイムアウトを1日に設定
            timeout: 24 * 60 * 60 * 1000,
        });

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                case 'Batch scan of recording folders is already running':
                    APIClient.showGenericError(response, '録画フォルダの一括スキャンは既に実行中です。');
                    break;
                default:
                    APIClient.showGenericError(response, '録画フォルダの一括スキャンを開始できませんでした。');
                    break;
            }
            return false;
        }

        return true;
    }


    /**
     * バックグラウンド解析タスクを開始する
     * @returns タスクの実行に成功した場合は true、失敗した場合は false
     */
    static async startBackgroundAnalysis(): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.post('/maintenance/run-background-analysis', undefined, {
            // 最大1日以上かかるのでタイムアウトを1日に設定
            timeout: 24 * 60 * 60 * 1000,
        });

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                case 'Background analysis task is already running':
                    APIClient.showGenericError(response, 'バックグラウンド解析タスクは既に実行中です。');
                    break;
                default:
                    APIClient.showGenericError(response, 'バックグラウンド解析タスクを開始できませんでした。');
                    break;
            }
            return false;
        }

        return true;
    }


    /**
     * 「今すぐバックアップ」で削除できる、バックアップ済みの古い録画番組の一覧を取得する
     * (放送開始から config.yaml の backup.cleanup_older_than_days 日以上経ち、有効なすべてのバックアップ先へのアップロードが完了した録画番組)
     * @returns 削除できる録画番組の一覧 (取得に失敗した場合は null)
     */
    static async fetchRecordingBackupCleanupCandidates(): Promise<IRecordingBackupCleanupCandidates | null> {

        // API リクエストを実行
        const response = await APIClient.get<IRecordingBackupCleanupCandidates>('/maintenance/recording-backups/cleanup-candidates');

        // エラー処理
        if (response.type === 'error') {
            APIClient.showGenericError(response, 'バックアップ済みの録画番組の一覧を取得できませんでした。');
            return null;
        }

        return response.data;
    }


    /**
     * 次回の定期実行を待たずに、録画ファイルのバックアップを直ちに実行させる
     * (アップロードに失敗した録画ファイルも再試行の対象に含める)
     * サーバー側では実行を要求するだけで、アップロードの完了は待たない
     * @param delete_video_ids 同時に削除する、バックアップ済みの古い録画番組の ID (確認ダイアログで削除を承認したもの)
     * @returns 実行結果 (失敗した場合は null)
     */
    static async runRecordingBackup(delete_video_ids: number[] = []): Promise<IRecordingBackupRunResult | null> {

        // API リクエストを実行
        // 多数の録画ファイルを削除する場合に備え、タイムアウトを長めにする
        const response = await APIClient.post<IRecordingBackupRunResult>('/maintenance/recording-backups/run', {
            delete_video_ids: delete_video_ids,
        }, {
            timeout: 10 * 60 * 1000,
        });

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                case 'No backup targets are enabled':
                    APIClient.showGenericError(response, '有効なバックアップ先がありません。config.yaml の backup.targets を設定してください。');
                    break;
                case 'Recording backup task is not running':
                    APIClient.showGenericError(response, 'バックアップタスクが起動していません。少し待ってから再度お試しください。');
                    break;
                default:
                    APIClient.showGenericError(response, '録画ファイルのバックアップを開始できませんでした。');
                    break;
            }
            return null;
        }

        return response.data;
    }


    /**
     * サーバーを再起動する
     */
    static async restartServer(): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.post('/maintenance/restart');

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, 'サーバーを再起動できませんでした。');
                    break;
            }
            return false;
        }

        return true;
    }


    /**
     * サーバーをシャットダウンする
     */
    static async shutdownServer(): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.post('/maintenance/shutdown');

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, 'サーバーをシャットダウンできませんでした。');
                    break;
            }
            return false;
        }

        return true;
    }
}

export default Maintenance;
