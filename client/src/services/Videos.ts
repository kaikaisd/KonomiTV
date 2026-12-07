
import APIClient from  '@/services/APIClient';
import { IChannel } from '@/services/Channels';
import { CommentUtils, dayjs } from '@/utils';

/** ソート順序を表す型 */
export type SortOrder = 'desc' | 'asc';

/** マイリストのソート順序を表す型 */
export type MylistSortOrder = 'mylist_added_desc' | 'mylist_added_asc' | 'recorded_desc' | 'recorded_asc';

/** 録画ファイル情報を表すインターフェース */
export interface IRecordedVideo {
    id: number;
    status: 'Recording' | 'Recorded' | 'AnalysisFailed';
    file_path: string;
    file_hash: string;
    file_size: number;
    file_created_at: string;
    file_modified_at: string;
    recording_start_time: string | null;
    recording_end_time: string | null;
    duration: number;
    container_format: 'MPEG-TS' | 'MPEG-4' | 'MMT/TLV';
    video_codec: 'MPEG-2' | 'H.264' | 'H.265';
    video_codec_profile: 'High' | 'High 10' | 'Main' | 'Main 10' | 'Baseline' | 'Constrained Baseline';
    video_scan_type: 'Interlaced' | 'Progressive';
    video_frame_rate: number;
    video_resolution_width: number;
    video_resolution_height: number;
    has_video_stream_changes: boolean;
    packet_drop_count: number | null;
    packet_error_count: number | null;
    packet_scramble_count: number | null;
    primary_audio_codec: 'AAC-LC';
    primary_audio_channel: 'Monaural' | 'Stereo' | '3ch' | '4ch' | '5ch' | '5.1ch' | '6.1ch' | '7.1ch' | '10.2ch' | '22.2ch';
    primary_audio_sampling_rate: number;
    secondary_audio_codec: 'AAC-LC' | null;
    secondary_audio_channel: 'Monaural' | 'Stereo' | '3ch' | '4ch' | '5ch' | '5.1ch' | '6.1ch' | '7.1ch' | '10.2ch' | '22.2ch' | null;
    secondary_audio_sampling_rate: number | null;
    cm_sections: { start_time: number; end_time: number; }[] | null;
    thumbnail_info: IThumbnailInfo | null;
    created_at: string;
    updated_at: string;
}

/** サムネイル情報を表すインターフェース */
export interface IThumbnailInfo {
    version: number;
    representative: IThumbnailImageInfo;
    tile: IThumbnailTileInfo;
}

/** 代表サムネイル情報を表すインターフェース */
export interface IThumbnailImageInfo {
    format: 'WebP';
    width: number;
    height: number;
}

/** サムネイルタイル情報を表すインターフェース */
export interface IThumbnailTileInfo {
    format: 'WebP';
    image_width: number;
    image_height: number;
    tile_width: number;
    tile_height: number;
    total_tiles: number;
    column_count: number;
    row_count: number;
    interval_sec: number;
}

/** 録画ファイル情報を表すインターフェースのデフォルト値 */
export const IRecordedVideoDefault: IRecordedVideo = {
    id: -1,
    status: 'Recorded',
    file_path: '',
    file_hash: '',
    file_size: 0,
    file_created_at: '2000-01-01T00:00:00+09:00',
    file_modified_at: '2000-01-01T00:00:00+09:00',
    recording_start_time: null,
    recording_end_time: null,
    duration: 0,
    container_format: 'MPEG-TS',
    video_codec: 'MPEG-2',
    video_codec_profile: 'High',
    video_scan_type: 'Interlaced',
    video_frame_rate: 29.97,
    video_resolution_width: 1440,
    video_resolution_height: 1080,
    has_video_stream_changes: false,
    packet_drop_count: null,
    packet_error_count: null,
    packet_scramble_count: null,
    primary_audio_codec: 'AAC-LC',
    primary_audio_channel: 'Stereo',
    primary_audio_sampling_rate: 48000,
    secondary_audio_codec: null,
    secondary_audio_channel: null,
    secondary_audio_sampling_rate: null,
    cm_sections: null,
    thumbnail_info: null,
    created_at: '2000-01-01T00:00:00+09:00',
    updated_at: '2000-01-01T00:00:00+09:00',
};

/** 録画番組情報を表すインターフェース */
export interface IRecordedProgram {
    id: number;
    recorded_video: IRecordedVideo;
    recording_start_margin: number;
    recording_end_margin: number;
    is_partially_recorded: boolean;
    channel: IChannel | null;
    network_id: number | null;
    service_id: number | null;
    event_id: number | null;
    series_id: number | null;
    series_broadcast_period_id: number | null;
    title: string;
    series_title: string | null;
    episode_number: string | null;
    subtitle: string | null;
    description: string;
    detail: { [key: string]: string };
    start_time: string;
    end_time: string;
    duration: number;
    is_free: boolean;
    genres: { major: string; middle: string; }[];
    primary_audio_type: string;
    primary_audio_language: string;
    secondary_audio_type: string | null;
    secondary_audio_language: string | null;
    created_at: string;
    updated_at: string;
}

/** 録画番組情報を表すインターフェースのデフォルト値 */
export const IRecordedProgramDefault: IRecordedProgram = {
    id: -1,
    recorded_video: IRecordedVideoDefault,
    recording_start_margin: 0,
    recording_end_margin: 0,
    is_partially_recorded: false,
    channel: null,
    network_id: null,
    service_id: null,
    event_id: null,
    series_id: null,
    series_broadcast_period_id: null,
    title: '取得中…',
    series_title: null,
    episode_number: null,
    subtitle: null,
    description: '取得中…',
    detail: {},
    start_time: '2000-01-01T00:00:00+09:00',
    end_time: '2000-01-01T00:00:00+09:00',
    duration: 0,
    is_free: true,
    genres: [],
    primary_audio_type: '2/0モード(ステレオ)',
    primary_audio_language: '日本語',
    secondary_audio_type: null,
    secondary_audio_language: null,
    created_at: '2000-01-01T00:00:00+09:00',
    updated_at: '2000-01-01T00:00:00+09:00',
};

/**
 * 録画が終了しているはずの時刻を過ぎても status が Recording のまま残っている録画を、
 * 追っかけ再生の対象から外すための猶予時間 (ミリ秒)
 * 録画プロセスが異常終了した場合などに status が更新されないまま残ることがあるため
 */
const CHASE_PLAYBACK_STALE_GRACE_MS = 5 * 60 * 1000;

/**
 * 指定された録画番組が追っかけ再生の対象かどうかを判定する
 * @param program 判定対象の録画番組
 * @returns 追っかけ再生の対象なら true
 */
export const isChasePlaybackProgram = (program: IRecordedProgram): boolean => {
    if (program.recorded_video.status !== 'Recording') {
        return false;
    }
    const end_time = dayjs(program.end_time);
    if (end_time.isValid() === false) {
        return true;
    }
    return end_time.valueOf() + CHASE_PLAYBACK_STALE_GRACE_MS >= dayjs().valueOf();
};

/**
 * 録画時にドロップ・エラー・スクランブルが発生した録画番組かどうかを判定する
 * 録画ファイルに対応する .err ファイルから読み取った値に基づき、不明 (.err ファイルなし) の場合は false を返す
 * @param program 録画番組
 * @returns ドロップ・エラー・スクランブルのいずれかが 1 以上なら true
 */
export const hasRecordingPacketErrors = (program: IRecordedProgram): boolean => {
    const recorded_video = program.recorded_video;
    return (recorded_video.packet_drop_count ?? 0) > 0 ||
        (recorded_video.packet_error_count ?? 0) > 0 ||
        (recorded_video.packet_scramble_count ?? 0) > 0;
};

/**
 * 録画時のドロップ・エラー・スクランブルの件数を、警告表示用の文字列に整形する
 * @param program 録画番組
 * @returns 例: "ドロップ 12 件 / スクランブル 3 件" (いずれも 0 件または不明の項目は含めない)
 */
export const formatRecordingPacketErrors = (program: IRecordedProgram): string => {
    const recorded_video = program.recorded_video;
    const parts: string[] = [];
    if ((recorded_video.packet_drop_count ?? 0) > 0) {
        parts.push(`ドロップ ${recorded_video.packet_drop_count!.toLocaleString()} 件`);
    }
    if ((recorded_video.packet_error_count ?? 0) > 0) {
        parts.push(`エラー ${recorded_video.packet_error_count!.toLocaleString()} 件`);
    }
    if ((recorded_video.packet_scramble_count ?? 0) > 0) {
        parts.push(`スクランブル ${recorded_video.packet_scramble_count!.toLocaleString()} 件`);
    }
    return parts.join(' / ');
};

/**
 * 録画番組リストの表示形式に応じた、1 ページあたりの録画番組の件数を返す
 * 4 列 × 3 行のカードグリッド表示では、ちょうど画面を埋める 12 件ずつ表示する
 * @param layout 録画番組リストの表示形式 (設定の video_recorded_program_list_layout)
 * @returns 1 ページあたりの件数
 */
export const getRecordedProgramListPageSize = (layout: 'List' | 'Card' | 'Card4x3'): number => {
    return layout === 'Card4x3' ? 12 : 30;
};

/** 1つの録画 TS ファイルに多重化されている、選択可能なチャンネル情報を表すインターフェース */
export interface IRecordedVideoAvailableChannel {
    service_id: number;
    channel_name: string;
    network_id: number;
    transport_stream_id: number | null;
    channel_type: string;
}

/** 録画番組情報リストを表すインターフェース */
export interface IRecordedPrograms {
    total: number;
    recorded_programs: IRecordedProgram[];
}

/** 録画時のドロップ・エラー・スクランブルの詳細を表すインターフェース (録画ファイルと同じフォルダの .err ファイルから取得する) */
export interface IRecordingErrors {
    /** .err ファイルが見つかり、読み取れたかどうか (false の場合、以降の値はすべて 0 / null / 空になる) */
    has_error_log: boolean;
    /** 全 PID のドロップ数の合計 */
    drop_count: number;
    /** 全 PID のエラーパケット数の合計 (EDCB の .err には記録されないため、不明な場合は null) */
    error_count: number | null;
    /** 全 PID のスクランブルパケット数の合計 */
    scramble_count: number;
    /** 同期バイトを見失って読み飛ばしたバイト数 (KonomiTV が出力した .err 以外では null) */
    resync_skipped_bytes: number | null;
    /** PID ごとの内訳 (PID の昇順) */
    pids: IRecordingErrorsPID[];
}

/** 録画時のドロップ・スクランブルの PID ごとの内訳を表すインターフェース */
export interface IRecordingErrorsPID {
    /** PID */
    pid: number;
    /** 受信したパケットの総数 */
    total: number;
    /** 連続性指標の不連続から検出したドロップ数 */
    drop: number;
    /** スクランブルが解除されていなかったパケット数 */
    scramble: number;
    /** ストリームの説明 (例: "MPEG2 VIDEO", "ECM"。記録されていない場合は空文字列) */
    description: string;
}

/** ディスクごとのストレージ使用状況を表すインターフェース */
export interface IFolderStorageInfo {
    /** 同一ディスク上にある録画フォルダのパス一覧 */
    paths: string[];
    /** ディスクの合計容量 (バイト) */
    total_bytes: number;
    /** ディスクの使用済み容量 (バイト) */
    used_bytes: number;
    /** ディスクの空き容量 (バイト) */
    free_bytes: number;
}

/** 録画ストレージ情報を表すインターフェース */
export interface IStorageInfo {
    /** 録画フォルダのディスクごとのストレージ使用状況 */
    folders: IFolderStorageInfo[];
}

/** 過去ログコメントを表すインターフェース */
export interface IJikkyoComment {
    time: number;
    type: 'top' | 'right' | 'bottom';
    size: 'big' | 'medium' | 'small';
    color: string;
    author: string;
    text: string;
}

/** 過去ログコメントのリストを表すインターフェース */
export interface IJikkyoComments {
    is_success: boolean;
    comments: IJikkyoComment[];
    detail: string;
}


class Videos {

    /**
     * 録画番組一覧を取得する
     * @param order ソート順序 ('desc' or 'asc' or 'ids')
     * @param page ページ番号
     * @param ids 録画番組の ID のリスト
     * @param channel_id チャンネル ID (指定時は同一チャンネルの録画番組に絞り込む)
     * @param genre ジャンル名 (指定時は指定されたジャンルを含む録画番組に絞り込む)
     * @param status 録画ファイルの状態 (指定時はその状態の録画番組のみを返す)
     * @param page_size 1 ページあたりの件数 (null の場合はサーバーの既定値 30 件)
     * @returns 録画番組一覧情報 or 録画番組一覧情報の取得に失敗した場合は null
     */
    static async fetchVideos(order: 'desc' | 'asc' | 'ids' = 'desc', page: number = 1, ids: number[] | null = null,
        channel_id: string | null = null, genre: string | null = null,
        status: IRecordedVideo['status'] | null = null, page_size: number | null = null): Promise<IRecordedPrograms | null> {

        // API リクエストを実行
        const response = await APIClient.get<IRecordedPrograms>('/videos', {
            params: {
                order,
                page,
                ids,
                channel_id,
                genre,
                status,
                page_size,
            },
            // 録画番組の ID のリストを FastAPI が受け付ける &ids=1&ids=2&ids=3&... の形式にエンコードする
            // ref: https://github.com/axios/axios/issues/5058#issuecomment-1272107602
            paramsSerializer: {
                indexes: null,
            },
        });

        // エラー処理
        if (response.type === 'error') {
            APIClient.showGenericError(response, '録画番組一覧を取得できませんでした。');
            return null;
        }

        return response.data;
    }


    /**
     * 録画番組を検索する
     * @param query 検索キーワード
     * @param order ソート順序 ('desc' or 'asc')
     * @param page ページ番号
     * @param page_size 1 ページあたりの件数 (null の場合はサーバーの既定値 30 件)
     * @returns 検索結果の録画番組一覧情報 or 検索に失敗した場合は null
     */
    static async searchVideos(query: string, order: 'desc' | 'asc' = 'desc', page: number = 1,
        page_size: number | null = null): Promise<IRecordedPrograms | null> {

        // API リクエストを実行
        const response = await APIClient.get<IRecordedPrograms>('/videos/search', {
            params: {
                query,
                order,
                page,
                page_size,
            },
        });

        // エラー処理
        if (response.type === 'error') {
            APIClient.showGenericError(response, '録画番組の検索に失敗しました。');
            return null;
        }

        return response.data;
    }


    /**
     * 録画番組情報を取得する
     * @param video_id 録画番組の ID
     * @returns 録画番組情報 or 録画番組情報の取得に失敗した場合は null
     */
    /**
     * 指定されたシリーズに属する録画番組一覧を取得する
     * @param series_id シリーズ ID
     * @param series_broadcast_period_id シリーズ放送期間 ID (指定時は同一放送期間に絞り込む)
     * @param order ソート順序 ('desc' or 'asc')
     * @param page ページ番号
     * @returns 録画番組一覧情報 or 取得に失敗した場合は null
     */
    static async fetchVideosBySeries(
        series_id: number,
        series_broadcast_period_id: number | null = null,
        order: 'desc' | 'asc' = 'desc',
        page: number = 1,
    ): Promise<IRecordedPrograms | null> {

        // 本家はシリーズ専用のエンドポイントを別途用意しているが、
        // こちらは録画番組一覧 API のサーバー側絞り込みを使い、同じクエリを再利用している
        const response = await APIClient.get<IRecordedPrograms>('/videos', {
            params: {
                order,
                page,
                series_id,
                series_broadcast_period_id,
            },
        });

        if (response.type === 'error') {
            APIClient.showGenericError(response, 'シリーズの録画番組を取得できませんでした。');
            return null;
        }

        return response.data;
    }


    static async fetchVideo(video_id: number): Promise<IRecordedProgram | null> {

        // API リクエストを実行
        const response = await APIClient.get<IRecordedProgram>(`/videos/${video_id}`);

        // エラー処理
        if (response.type === 'error') {
            APIClient.showGenericError(response, '録画番組情報を取得できませんでした。');
            return null;
        }

        return response.data;
    }


    /**
     * 録画時のドロップ・エラー・スクランブルの詳細 (PID ごとの内訳を含む) を取得する
     * @param video_id 録画番組の ID
     * @returns ドロップの詳細 (取得に失敗した場合は null)
     */
    static async fetchRecordingErrors(video_id: number): Promise<IRecordingErrors | null> {

        // API リクエストを実行
        const response = await APIClient.get<IRecordingErrors>(`/videos/${video_id}/recording-errors`);

        // エラー処理
        if (response.type === 'error') {
            APIClient.showGenericError(response, '録画時のドロップの詳細を取得できませんでした。');
            return null;
        }

        return response.data;
    }


    /**
     * 録画番組の放送中に投稿されたニコニコ実況の過去ログコメントを取得する
     * @param video_id 録画番組の ID
     * @returns 過去ログコメントのリスト
     */
    static async fetchVideoJikkyoComments(video_id: number): Promise<IJikkyoComments> {

        // API リクエストを実行
        const response = await APIClient.get<IJikkyoComments>(`/videos/${video_id}/jikkyo`);

        // エラー処理
        if (response.type === 'error') {
            APIClient.showGenericError(response, '過去ログコメントを取得できませんでした。');
            return {
                is_success: false,
                comments: [],
                detail: '過去ログコメントを取得できませんでした。',
            };
        }

        // ミュート対象のコメントを除外して返す
        response.data.comments = response.data.comments.filter((comment) => {
            return CommentUtils.isMutedComment(comment.text, comment.author, comment.color, comment.type, comment.size) === false;
        });
        return response.data;
    }


    /**
     * 録画番組の TS ファイルに含まれる、選択可能なチャンネル一覧を取得する
     * マルチ編成や CS 放送など、1つの TS ファイルに複数チャンネルが多重化されている場合に利用する
     * @param video_id 録画番組の ID
     * @returns 選択可能なチャンネル一覧 or 取得に失敗した場合は null
     */
    static async fetchVideoAvailableChannels(video_id: number): Promise<IRecordedVideoAvailableChannel[] | null> {

        // API リクエストを実行
        const response = await APIClient.get<IRecordedVideoAvailableChannel[]>(`/videos/${video_id}/available-channels`);

        // エラー処理
        if (response.type === 'error') {
            APIClient.showGenericError(response, '選択可能なチャンネル一覧を取得できませんでした。');
            return null;
        }

        return response.data;
    }


    /**
     * 録画番組のメタデータを再解析する
     * @param video_id 録画番組の ID
     * @param selected_service_id 解析対象として使用する service_id (複数チャンネルを含む TS ファイルでのみ指定する)
     * @returns メタデータ再解析に成功した場合は true
     */
    static async reanalyzeVideo(video_id: number, selected_service_id?: number): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.post(`/videos/${video_id}/reanalyze`, undefined, {
            params: selected_service_id !== undefined ? { selected_service_id } : undefined,
            // 数分以上かかるのでタイムアウトを 10 分に設定
            timeout: 10 * 60 * 1000,
        });

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, 'メタデータの再解析に失敗しました。');
                    break;
            }
            return false;
        }

        return true;
    }


    /**
     * 録画番組のサムネイルを再生成する
     * @param video_id 録画番組の ID
     * @returns サムネイルの再生成に成功した場合は true
     */
    static async regenerateThumbnail(video_id: number): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.post(`/videos/${video_id}/thumbnail/regenerate`, undefined, {
            // 数分以上かかるのでタイムアウトを 30 分に設定
            timeout: 30 * 60 * 1000,
        });

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, 'サムネイルの再生成に失敗しました。');
                    break;
            }
            return false;
        }

        return true;
    }

    /**
     * 録画フォルダのストレージ使用状況を取得する
     * @returns ディスクごとのストレージ使用状況 or 取得に失敗した場合は null
     */
    static async fetchStorageInfo(): Promise<IStorageInfo | null> {
        const response = await APIClient.get<IStorageInfo>('/videos/storage');
        if (response.type === 'error') return null;
        return response.data;
    }


    /**
     * 録画番組を削除する
     * @param video_id 録画番組の ID
     * @returns 削除に成功した場合は true
     */
    static async deleteVideo(video_id: number): Promise<boolean> {

        // API リクエストを実行
        const response = await APIClient.delete(`/videos/${video_id}`);

        // エラー処理
        if (response.type === 'error') {
            switch (response.data.detail) {
                default:
                    APIClient.showGenericError(response, '録画ファイルの削除に失敗しました。');
                    break;
            }
            return false;
        }

        return true;
    }
}

export default Videos;
