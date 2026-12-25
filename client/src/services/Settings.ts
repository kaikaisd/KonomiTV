
import APIClient from '@/services/APIClient';
import { getSyncableClientSettings, ITimeTableGenreColors, TimeTableSizeOption } from '@/stores/SettingsStore';


/**
 * ミュート対象のコメントのキーワードのインターフェイス
 */
export interface IMutedCommentKeywords {
    match: 'partial' | 'forward' | 'backward' | 'exact' | 'regex';
    pattern: string;
}

/**
 * サーバーに保存されるクライアント設定を表すインターフェース
 * サーバー側の app.config.ClientSettings で定義されているものと同じ
 */
export interface IClientSettings {
    last_synced_at: number;
    // showed_panel_last_time: 同期無効
    // selected_twitter_panel_account: 同期無効
    // twitter_panel_post_targets: 同期無効
    saved_twitter_hashtags: string[];
    mylist: {
        type: 'Series' | 'RecordedProgram';
        id: number;
        created_at: number;
    }[];
    watched_history: {
        video_id: number;
        last_playback_position: number;
        created_at: number;
        updated_at: number;
    }[];
    // lshaped_screen_crop_enabled: 同期無効
    // lshaped_screen_crop_zoom_level: 同期無効
    // lshaped_screen_crop_x_position: 同期無効
    // lshaped_screen_crop_y_position: 同期無効
    // lshaped_screen_crop_zoom_origin: 同期無効
    pinned_channel_ids: string[];
    timetable_channel_width: TimeTableSizeOption;
    timetable_hour_height: TimeTableSizeOption;
    timetable_hover_expand: boolean;
    timetable_dim_shopping_programs: boolean;
    timetable_genre_colors: ITimeTableGenreColors;
    show_player_background_image: boolean;
    use_pure_black_player_background: boolean;
    tv_channel_sort_by_jikkyo_force: boolean;
    tv_channel_up_down_buttons_reverse: boolean;
    tv_channel_selection_requires_alt_key: boolean;
    use_28hour_clock: boolean;
    show_original_broadcast_time_during_playback: boolean;
    panel_display_state: 'RestorePreviousState' | 'AlwaysDisplay' | 'AlwaysFold';
    tv_panel_active_tab: 'Program' | 'Channel' | 'Comment' | 'Twitter';
    video_panel_active_tab: 'RecordedProgram' | 'Series' | 'Comment' | 'Twitter';
    video_watched_history_max_count: number;
    video_auto_skip_cm: boolean;
    // video_recorded_program_list_layout: 同期無効
    // tv_streaming_quality: 同期無効
    // tv_streaming_quality_cellular: 同期無効
    // tv_data_saver_mode: 同期無効
    // tv_data_saver_mode_cellular: 同期無効
    // tv_low_latency_mode: 同期無効
    // tv_low_latency_mode_cellular: 同期無効
    // tv_24fps_mode: 同期無効
    // tv_24fps_mode_cellular: 同期無効
    // video_streaming_quality: 同期無効
    // video_streaming_quality_cellular: 同期無効
    // video_data_saver_mode: 同期無効
    // video_data_saver_mode_cellular: 同期無効
    // video_24fps_mode: 同期無効
    // video_24fps_mode_cellular: 同期無効
    caption_font: string;
    always_border_caption_text: boolean;
    specify_caption_opacity: boolean;
    caption_opacity: number;
    tv_show_superimpose: boolean;
    video_show_superimpose: boolean;
    // tv_show_data_broadcasting: 同期無効
    // enable_internet_access_from_data_broadcasting: 同期無効
    capture_save_mode: 'Browser' | 'UploadServer' | 'Both';
    capture_caption_mode: 'VideoOnly' | 'CompositingCaption' | 'Both';
    capture_filename_pattern: string;
    // capture_copy_to_clipboard: 同期無効
    // sync_settings: 同期無効
    prefer_posting_to_nicolive: boolean;
    comment_speed_rate: number;
    comment_font_size: number;
    close_comment_form_after_sending: boolean;
    mute_vulgar_comments: boolean;
    mute_abusive_discriminatory_prejudiced_comments: boolean;
    mute_big_size_comments: boolean;
    mute_fixed_comments: boolean;
    mute_colored_comments: boolean;
    mute_consecutive_same_characters_comments: boolean;
    mute_comment_keywords_normalize_alphanumeric_width_case: boolean;
    muted_comment_keywords: IMutedCommentKeywords[];
    muted_niconico_user_ids: string[];
    fold_panel_after_sending_tweet: boolean;
    reset_hashtag_when_program_switches: boolean;
    auto_add_watching_channel_hashtag: boolean;
    twitter_reply_thread_mode: 'PerHashtag' | 'PerDay' | 'Disabled';
    bluesky_reply_thread_mode: 'PerHashtag' | 'PerDay' | 'Disabled';
    twitter_active_tab: 'Search' | 'Timeline' | 'Capture';
    tweet_hashtag_position: 'Prepend' | 'Append' | 'PrependWithLineBreak' | 'AppendWithLineBreak';
    tweet_capture_watermark_position: 'None' | 'TopLeft' | 'TopRight' | 'BottomLeft' | 'BottomRight';
}

/**
 * サーバー設定を表すインターフェース
 * サーバー側の app.config.ServerSettings で定義されているものと同じ
 */
export interface IServerSettings {
    general: {
        backend: 'EDCB' | 'Mirakurun';
        always_receive_tv_from_mirakurun: boolean;
        edcb_url: string;
        mirakurun_url: string;
        encoder: 'FFmpeg' | 'QSVEncC' | 'NVEncC' | 'VCEEncC' | 'rkmppenc';
        program_update_interval: number;
        debug: boolean;
        debug_encoder: boolean;
    };
    server: {
        port: number;
        require_login: boolean;
        custom_https_certificate: string | null;
        custom_https_private_key: string | null;
    };
    tv: {
        preferred_terrestrial_region: string | null;
        max_alive_time: number;
        debug_mode_ts_path: string | null;
    };
    video: {
        recorded_folders: string[];
        exclude_scan_paths: string[];
    };
    capture: {
        upload_folders: string[];
    };
    notification: {
        telegram_notification_enabled: boolean;
        telegram_bot_token: string;
        telegram_chat_id: string;
        telegram_base_url: string;
        telegram_notification_template: string;
        telegram_silent_notification: boolean;
    };
    recording: {
        end_margin_seconds: number;
        filename_format: string;
        record_caption: boolean;
        record_data_broadcasting: boolean;
    };
    encoding: {
        output_directory: string;
        profiles: IEncodingProfile[];
        default_profile_name: string;
    };
    backup: {
        targets: IBackupTarget[];
        check_interval_minutes: number;
        cleanup_older_than_days: number;
    };
}

/** 録画ファイルのバックアップ・同期先 1 件分の設定 (サーバー側の ServerSettingsBackupTarget と同じ順序) */
export interface IBackupTarget {
    name: string;
    enabled: boolean;
    type: 'WebDAV' | 'Folder' | 'S3' | 'R2' | 'B2' | 'Glacier' | 'GCSArchive';
    remote_prefix: string;
    include_existing: boolean;
    parallel_uploads: number;
    pause_while_recording: boolean;
    max_upload_speed_mb: number;
    skip_existing: boolean;
    webdav_url: string;
    webdav_username: string;
    webdav_password: string;
    cloudflare_access_client_id: string;
    cloudflare_access_client_secret: string;
    webdav_extra_headers: {[key: string]: string};
    webdav_chunked_upload: 'None' | 'Nextcloud' | 'ContentRange';
    webdav_chunk_size_mb: number;
    folder_path: string;
    s3_endpoint_url: string;
    s3_region: string;
    s3_bucket: string;
    s3_access_key_id: string;
    s3_secret_access_key: string;
    s3_storage_class: string;
    // 以下はクライアント側でのみ使う項目 (サーバー側の ServerSettingsBackupTarget には存在しない)
    // 設定画面でバックアップ先の名前を変更した場合に、サーバーが保存済みの認証情報を探すための変更前の名前
    original_name?: string;
}

/**
 * サーバー設定取得 API が、保存済みのバックアップ先の認証情報 (パスワードなど) の代わりに返す値
 * この値のままサーバー設定更新 API に送り返すと、サーバーは保存済みの値をそのまま使う
 */
export const BACKUP_SECRET_PLACEHOLDER = '__KONOMITV_SAVED_SECRET__';

/**
 * 設定画面で新しく追加するバックアップ先の初期値を作る (サーバー側の ServerSettingsBackupTarget の既定値と同じ)
 * @param name バックアップ先の名前
 * @returns バックアップ先の設定
 */
export function createDefaultBackupTarget(name: string): IBackupTarget {
    return {
        name: name,
        enabled: true,
        type: 'WebDAV',
        remote_prefix: '',
        include_existing: false,
        parallel_uploads: 1,
        pause_while_recording: true,
        max_upload_speed_mb: 0,
        skip_existing: true,
        webdav_url: '',
        webdav_username: '',
        webdav_password: '',
        cloudflare_access_client_id: '',
        cloudflare_access_client_secret: '',
        webdav_extra_headers: {},
        webdav_chunked_upload: 'None',
        webdav_chunk_size_mb: 50,
        folder_path: '',
        s3_endpoint_url: '',
        s3_region: '',
        s3_bucket: '',
        s3_access_key_id: '',
        s3_secret_access_key: '',
        s3_storage_class: '',
    };
}

/**
 * エンコードプロファイルのインターフェイス
 * Amatsukaze のエンコードプロファイルに相当する
 */
export interface IEncodingProfile {
    name: string;
    encoder_type: 'FFmpeg' | 'QSVEncC' | 'NVEncC' | 'VCEEncC' | 'rkmppenc';
    output_format: 'MP4' | 'MKV' | 'WebM';
    video_codec: 'H.264' | 'H.265';
    quality_preset: string;
    video_bitrate: string;
    audio_bitrate: string;
    cm_processing: 'None' | 'Remove' | 'SeparateOutput';
    cm_video_bitrate: string;
}

/* サーバー設定を表すインターフェースのデフォルト値 */
export const IServerSettingsDefault: IServerSettings = {
    general: {
        backend: 'EDCB',
        always_receive_tv_from_mirakurun: false,
        edcb_url: 'tcp://127.0.0.1:4510/',
        mirakurun_url: 'http://127.0.0.1:40772/',
        encoder: 'FFmpeg',
        program_update_interval: 5.0,
        debug: false,
        debug_encoder: false,
    },
    server: {
        port: 7000,
        require_login: false,
        custom_https_certificate: null,
        custom_https_private_key: null,
    },
    tv: {
        preferred_terrestrial_region: null,
        max_alive_time: 10,
        debug_mode_ts_path: null,
    },
    video: {
        recorded_folders: [],
        exclude_scan_paths: [],
    },
    capture: {
        upload_folders: [],
    },
    notification: {
        telegram_notification_enabled: false,
        telegram_bot_token: '',
        telegram_chat_id: '',
        telegram_base_url: '',
        telegram_notification_template: '',
        telegram_silent_notification: false,
    },
    recording: {
        end_margin_seconds: 5,
        filename_format: '',
        record_caption: true,
        record_data_broadcasting: true,
    },
    encoding: {
        output_directory: '',
        profiles: [{
            name: 'デフォルト',
            encoder_type: 'FFmpeg',
            output_format: 'MP4',
            video_codec: 'H.264',
            quality_preset: 'medium',
            video_bitrate: '4000k',
            audio_bitrate: '192k',
            cm_processing: 'None',
            cm_video_bitrate: '',
        }],
        default_profile_name: 'デフォルト',
    },
    backup: {
        targets: [],
        check_interval_minutes: 10,
        cleanup_older_than_days: 90,
    },
};


class Settings {

    /**
     * クライアント設定を取得する
     * @return クライアント設定 (取得に失敗した場合は null)
     */
    static async fetchClientSettings(): Promise<IClientSettings | null> {

        // API リクエストを実行
        const response = await APIClient.get<IClientSettings>('/settings/client');

        // エラー処理 (基本起こらないはず & 実行できなくても後続の処理に影響しないため何もしない)
        if (response.type === 'error') {
            return null;
        }

        // クライアント側の IClientSettings とサーバー側の app.config.ClientSettings は、バージョン差などで微妙に並び替え順序などが異なることがある
        // ハッシュ化時の文字列比較を正しく行うため、厳密にクライアント側の IClientSettings と一致するように変換する
        return getSyncableClientSettings(response.data);
    }


    /**
     * クライアント設定を更新する
     * @param settings クライアント設定
     * @return 成功した場合は true
     */
    static async updateClientSettings(settings: IClientSettings): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.put<IClientSettings>('/settings/client', settings);

        // 設定同期は再生や画面操作を妨げない補助処理なので、通信失敗や更新競合は次回の同期へ委ねる
        if (response.type === 'error') {
            console.warn('Failed to update client settings on server. Skip syncing.');
            return false;
        }

        return true;
    }


    /**
     * サーバー設定を取得する
     * @return サーバー設定 (取得に失敗した場合は null)
     */
    static async fetchServerSettings(): Promise<IServerSettings | null> {

        // API リクエストを実行
        const response = await APIClient.get<IServerSettings>('/settings/server');

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, 'サーバー設定を取得できませんでした。');
                    break;
            }
            return null;
        }

        return response.data;
    }

    /**
     * Telegram 通知テンプレートを検証し、サンプルデータでのプレビューテキストを返す
     * @param template 検証するテンプレート文字列
     * @return プレビューテキスト (検証に失敗した場合は null)
     */
    static async validateTelegramTemplate(template: string): Promise<string | null> {

        // API リクエストを実行
        const response = await APIClient.post<{preview: string}>('/settings/notification/validate-template', {template});

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, 'テンプレートの検証に失敗しました。変数名や書式を確認してください。');
                    break;
            }
            return null;
        }

        return response.data.preview;
    }

    /**
     * Telegram テスト通知を送信する
     * @return 成功した場合は true
     */
    static async sendTestTelegramNotification(): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.post<{detail: string}>('/settings/notification/test');

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, 'テスト通知の送信に失敗しました。Bot トークンとチャット ID を確認してください。');
                    break;
            }
            return false;
        }

        return true;
    }

    /**
     * サーバー設定を更新する
     * @param settings サーバー設定
     * @return 成功した場合は true
     */
    static async updateServerSettings(settings: IServerSettings): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.put<IServerSettings>('/settings/server', settings);

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, 'サーバー設定を更新できませんでした。');
                    break;
            }
            return false;
        }

        return true;
    }
}

export default Settings;
