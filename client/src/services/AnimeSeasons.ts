
import APIClient from '@/services/APIClient';
import { type IProgramSearchConditionService } from '@/services/Programs';
import { type IRecordSettings } from '@/services/Reservations';


/** 放送シーズン (3 か月ごと) */
export type AnimeSeasonName = 'Winter' | 'Spring' | 'Summer' | 'Autumn';

/** 放送シーズン (3 か月) ごとのアニメの一覧 */
export interface ISeasonalAnimes {
    total: number;
    year: number;
    season: AnimeSeasonName;
    // アーカイブの分類に使うタグ (例: 2027年冬アニメ)
    tag: string;
    start_date: string;
    end_date: string;
    // シーズンが既に終了しているかどうか (終了したシーズンの作品は予約できない)
    is_ended: boolean;
    animes: ISeasonalAnime[];
}

/** シーズンアニメ */
export interface ISeasonalAnime {
    bangumi_subject_id: number;
    title: string;
    image_url: string | null;
    introduction: string;
    air_date: string | null;
    episode_count: number | null;
    // 作品名から生成した、EPG の番組名に一致しやすい検索キーワード
    keyword: string;
    // この作品から既に作成されているキーワード自動予約条件の ID
    reservation_condition_id: number | null;
}

/** シーズンアニメの登場人物と声優の一覧 */
export interface ISeasonalAnimeCasts {
    casts: ISeasonalAnimeCast[];
}

/** シーズンアニメの登場人物と声優 */
export interface ISeasonalAnimeCast {
    character_name: string;
    voice_actor_names: string[];
}

/** シーズンアニメからキーワード自動予約条件をまとめて作成するリクエスト */
export interface ISeasonalAnimeRulesRegisterRequest {
    animes: { bangumi_subject_id: number; keyword: string; }[];
    service_ranges: IProgramSearchConditionService[] | null;
    record_settings: IRecordSettings;
}


/**
 * シーズンアニメに関する API 操作を提供するクラス
 */
class AnimeSeasons {

    /**
     * 指定した放送シーズンのアニメの一覧を取得する
     * @param year 放送年
     * @param season 放送シーズン
     * @returns シーズンアニメの一覧、取得失敗時は null
     */
    static async fetchSeasonalAnimes(year: number, season: AnimeSeasonName): Promise<ISeasonalAnimes | null> {
        // Bangumi から複数ページに分けて取得するため、通常の API よりも長く待つ
        const response = await APIClient.get<ISeasonalAnimes>(`/recording/anime-seasons/${year}/${season}`, { timeout: 120 * 1000 });

        if (response.type === 'error') {
            switch (response.data.detail) {
                case 'This API is only available when the backend is Mirakurun':
                    APIClient.showGenericError(response, 'シーズンアニメの予約は Mirakurun バックエンド選択時のみ利用できます。');
                    break;
                default:
                    APIClient.showGenericError(response, 'シーズンアニメの一覧を取得できませんでした。');
                    break;
            }
            return null;
        }

        return response.data;
    }

    /**
     * 指定した作品の登場人物と声優の一覧を取得する
     * @param bangumi_subject_id Bangumi の条目 ID
     * @returns 登場人物と声優の一覧、取得失敗時は null
     */
    static async fetchCasts(bangumi_subject_id: number): Promise<ISeasonalAnimeCast[] | null> {
        const response = await APIClient.get<ISeasonalAnimeCasts>(
            `/recording/anime-seasons/subjects/${bangumi_subject_id}/casts`, { timeout: 120 * 1000 });

        // 作品ごとに取得するため、ここでエラーを表示すると同じ通知が大量に並んでしまう
        // 取得に失敗したことは、それぞれの作品の中に表示する
        if (response.type === 'error') {
            return null;
        }

        return response.data.casts;
    }

    /**
     * 選択したシーズンアニメのキーワード自動予約条件をまとめて作成する
     * @param year 放送年
     * @param season 放送シーズン
     * @param request 予約する作品と録画設定
     * @returns 予約状況を反映したシーズンアニメの一覧、失敗した場合は null
     */
    static async registerRules(
        year: number,
        season: AnimeSeasonName,
        request: ISeasonalAnimeRulesRegisterRequest,
    ): Promise<ISeasonalAnimes | null> {
        const response = await APIClient.post<ISeasonalAnimes>(`/recording/anime-seasons/${year}/${season}/rules`, request);

        if (response.type === 'error') {
            switch (response.data.detail) {
                case 'Specified anime season has already ended':
                    APIClient.showGenericError(response, '既に終了したシーズンのアニメは予約できません。');
                    break;
                default:
                    APIClient.showGenericError(response, 'シーズンアニメの予約に失敗しました。');
                    break;
            }
            return null;
        }

        return response.data;
    }
}

export default AnimeSeasons;
