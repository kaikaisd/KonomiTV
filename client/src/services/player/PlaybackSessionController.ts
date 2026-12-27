
import { nextTick } from 'vue';

import type PlayerController from '@/services/player/PlayerController';
import type { RouteLocationNormalizedLoaded, Router } from 'vue-router';

import OfflineVideos from '@/services/OfflineVideos';
import Videos from '@/services/Videos';
import useChannelsStore from '@/stores/ChannelsStore';
import usePlayerStore, { PlaybackTarget, PlayerPresentation } from '@/stores/PlayerStore';
import Utils, { dayjs } from '@/utils';


/**
 * 視聴画面のルーティングから独立して、再生セッション (PlayerController と付随するタイマー) のライフサイクルを管理するクラス
 *
 * 視聴画面の DOM は App.vue 直下の WatchShell.vue が常に同じ場所に保持し、通常の視聴画面とミニプレイヤーの切り替えは CSS だけで行う
 * DPlayer の DOM 要素を別のコンテナへ移動したり視聴画面を作り直したりすると、.watch-player の ResizeObserver や
 * コメントリスト・リモコンなど、各 PlayerManager が初期化時に取得した要素への参照がすべて無効になってしまうため
 *
 * HonomiTV (https://github.com/makeding/HonomiTV, MIT License) の PlaybackSessionController の設計を参考にしている
 */
class PlaybackSessionController {

    // 現在の再生セッションの PlayerController (まだ初期化されていない・視聴していないときは null)
    private player_controller: PlayerController | null = null;

    // 以前の PlayerController の破棄処理
    // 新旧の PlayerController が同じ DOM と PlayerStore を同時に操作しないよう、新しく初期化する前に必ず完了を待つ
    private player_destruction: Promise<void> = Promise.resolve();

    // 再生セッションの世代番号
    // 初期化の途中で別の番組に切り替えられたり視聴を終了したりした場合に、古い初期化処理を中断するために使う
    private session_generation = 0;

    // 再生セッションに付随するタイマーの ID のリスト (チャンネル情報の定期更新・ザッピング時の待機)
    // setInterval(), setTimeout() の返り値を登録し、再生セッションの終了時にまとめて止める
    private timer_ids: number[] = [];

    // attachRouter() で渡された Vue Router のインスタンス
    private router: Router | null = null;


    /**
     * 視聴画面のルートへの遷移・離脱に合わせて、再生セッションを開始・終了するイベントを登録する
     * 最初のページ遷移から検知できるよう、main.ts で app.use(router) の前に一度だけ呼び出す
     * @param router Vue Router のインスタンス
     */
    public attachRouter(router: Router): void {
        this.router = router;
        router.afterEach((to, from, failure) => {
            const player_store = usePlayerStore();

            // 遷移が中断されたときは何も切り替えない
            if (failure) {
                player_store.is_minimizing = false;
                return;
            }

            // 視聴画面を開いた、または視聴画面の中で別の番組に切り替えた
            if (this.isWatchRoute(to) === true) {
                // 直接 URL を開いた場合は from が初期値 (matched が空) になるため、戻り先として記録しない
                if (this.isWatchRoute(from) === false && from.matched.length > 0) {
                    player_store.last_browse_path = from.fullPath;
                }
                this.openFromRoute(to);
                return;
            }

            // 視聴画面から他のページに移動した
            if (this.isWatchRoute(from) === true && player_store.is_watching === true) {
                if (player_store.is_minimizing === true) {
                    // ミニプレイヤーに縮小するための遷移なら、再生を続けたまま表示だけを切り替える
                    player_store.is_minimizing = false;
                    this.setPresentation('Mini');
                } else {
                    // それ以外の遷移では再生を終了する
                    // さもなければ、ブラウザがリロードされるまでバックグラウンドで永遠に再生され続けてしまう
                    this.stop();
                }
            }
        });
    }


    /**
     * 視聴画面をミニプレイヤーに縮小し、視聴画面を開く前に表示していたページに戻る
     */
    public async minimize(): Promise<void> {
        const player_store = usePlayerStore();
        if (this.router === null || player_store.is_expanded === false || player_store.playback_target === null) {
            return;
        }

        // フルスクリーンのまま他のページに移動しないよう、先に解除する
        if (document.fullscreenElement !== null) {
            await document.exitFullscreen().catch(() => undefined);
        }

        // 視聴画面でしか操作できないパネルやダイアログは閉じておく
        this.player_controller?.hideSettingPanel();
        player_store.shortcut_key_modal = false;
        player_store.lshaped_screen_crop_settings_modal = false;
        player_store.twitter_zoom_capture_modal = false;

        // 実際の表示の切り替えは、遷移が完了したタイミングで afterEach() のイベントハンドラーが行う
        const home_path = player_store.playback_target.playback_mode === 'Live' ? '/tv/' : '/videos/';
        player_store.is_minimizing = true;
        try {
            await this.router.push(player_store.last_browse_path ?? home_path);
        } finally {
            player_store.is_minimizing = false;
        }
    }


    /**
     * ミニプレイヤーから通常の視聴画面に戻る
     * 遷移後に openFromRoute() が同じ番組を再生中だと判定し、再生を続けたまま表示だけを切り替える
     */
    public async expand(): Promise<void> {
        const target = usePlayerStore().playback_target;
        if (this.router === null || target === null) {
            return;
        }
        if (target.playback_mode === 'Live') {
            await this.router.push({path: `/tv/watch/${target.display_channel_id}`});
        } else {
            await this.router.push({
                path: `/videos/watch/${target.video_id}`,
                query: target.is_offline === true ? {source: 'offline'} : undefined,
            });
        }
    }


    /**
     * ライブ視聴中のチャンネルを切り替える
     * ミニプレイヤーの表示中は、閲覧しているページとミニプレイヤーの表示を維持したままチャンネルだけを切り替える
     * @param display_channel_id 切り替え先のチャンネル ID
     */
    public async switchLiveChannel(display_channel_id: string): Promise<void> {
        if (usePlayerStore().is_mini_player === true) {
            await this.openTarget({playback_mode: 'Live', display_channel_id}, 'Mini', null);
        } else {
            await this.router?.push({path: `/tv/watch/${display_channel_id}`});
        }
    }


    /**
     * 再生/一時停止を切り替える (ミニプレイヤーの操作ボタンから使う)
     */
    public togglePlayPause(): void {
        this.player_controller?.togglePlayPause();
    }


    /**
     * 再生セッションを終了し、視聴画面またはミニプレイヤーを閉じる
     */
    public stop(): void {
        // 視聴履歴の最終位置は破棄処理の最初に PlayerStore の録画番組情報を参照して記録されるため、必ず状態をリセットする前に破棄を始める
        this.destroySession();
        // 視聴を終了したので、チャンネル ID を gr000 (ダミー値) に戻す
        useChannelsStore().display_channel_id = 'gr000';
        usePlayerStore().stopWatching();
    }


    /**
     * 視聴画面のルートかどうかを判定する
     * @param route 判定するルート
     * @returns 視聴画面のルートなら true
     */
    private isWatchRoute(route: RouteLocationNormalizedLoaded): boolean {
        return route.name === 'TV Watch' || route.name === 'Videos Watch';
    }


    /**
     * 視聴画面のルートのパラメータから再生対象を読み取り、通常の視聴画面で再生する
     * @param route 視聴画面のルート
     */
    private async openFromRoute(route: RouteLocationNormalizedLoaded): Promise<void> {

        // ライブ視聴
        if (route.name === 'TV Watch') {
            await this.openTarget({
                playback_mode: 'Live',
                display_channel_id: route.params.display_channel_id as string,
            }, 'Expanded', null);
            return;
        }

        // ビデオ視聴: URL 上の録画番組 ID が不正なら 404 ページにリダイレクトする
        const video_id_text = route.params.video_id;
        if (typeof video_id_text !== 'string' || /^[1-9]\d*$/.test(video_id_text) === false) {
            // 別の番組をミニプレイヤーで再生中だった場合も、視聴画面を開こうとした時点で終了する
            this.stop();
            await this.router?.push({path: '/not-found/'});
            return;
        }

        // URL の ?t= で再生を始める位置 (秒) が指定されている場合は、視聴履歴の位置よりそちらを優先する
        // ライブ視聴画面の追っかけ再生のシークバーから、クリックした位置で録画中の番組を開く際に使う
        const seek_seconds_text = route.query.t;
        const seek_seconds = typeof seek_seconds_text === 'string' && /^\d+(\.\d+)?$/.test(seek_seconds_text) ?
            Number(seek_seconds_text) : null;
        await this.openTarget({
            playback_mode: 'Video',
            video_id: Number(video_id_text),
            is_offline: route.query.source === 'offline',
        }, 'Expanded', seek_seconds);
    }


    /**
     * 指定された対象の再生を始める
     * すでに同じ対象を再生しているときは、PlayerController を作り直さずに表示形態だけを切り替える
     * @param target 再生する対象
     * @param presentation 視聴画面の表示形態
     * @param seek_seconds 再生を始める位置 (秒) (ビデオ視聴のみ・指定しない場合は null)
     */
    private async openTarget(target: PlaybackTarget, presentation: PlayerPresentation, seek_seconds: number | null): Promise<void> {
        const channels_store = useChannelsStore();
        const player_store = usePlayerStore();

        // すでに同じ対象を再生している場合
        if (player_store.is_watching === true && this.isSameTarget(player_store.playback_target, target) === true) {
            this.setPresentation(presentation);
            if (seek_seconds !== null) {
                player_store.event_emitter.emit('SeekRequest', {playback_position: seek_seconds});
            }
            return;
        }

        // 前の再生セッションを破棄する
        // ザッピング中かどうかは KeyboardShortcutManager の破棄処理でも参照されるため、破棄を始めた後に下ろす必要がある
        const is_zapping = player_store.is_zapping;
        this.destroySession();
        const generation = this.session_generation;
        player_store.is_zapping = false;

        // 同じ再生モードのまま番組を切り替える場合は、パネルの表示状態などを引き継ぐために PlayerStore をリセットしない
        const is_same_playback_mode = player_store.is_watching === true &&
            player_store.playback_target?.playback_mode === target.playback_mode;
        if (is_same_playback_mode === true) {
            player_store.playback_target = target;
        } else {
            player_store.startWatching(target);
        }
        this.setPresentation(presentation);
        channels_store.display_channel_id = target.playback_mode === 'Live' ? target.display_channel_id : 'gr000';

        // ザッピング（「前/次のチャンネル」ボタン or 上下キーショートカット）によるチャンネル移動時のみ、
        // 0.5秒だけ待ってから新しい再生セッションを初期化する
        // 連続してチャンネルを切り替えた際に毎回再生処理を開始しないように猶予を設ける
        if (is_same_playback_mode === true && is_zapping === true) {
            await Utils.sleep(0.5);
        }
        await this.player_destruction;
        if (generation !== this.session_generation) {
            return;
        }

        if (target.playback_mode === 'Live') {
            await this.initLiveSession(generation);
        } else {
            await this.initVideoSession(target, generation, seek_seconds);
        }
    }


    /**
     * ライブ視聴の再生セッションを初期化する
     * @param generation この初期化処理を始めた時点の再生セッションの世代番号
     */
    private async initLiveSession(generation: number): Promise<void> {
        const channels_store = useChannelsStore();

        // チャンネル情報の定期更新タイマーを開始
        // ミニプレイヤーの表示中も番組が切り替わったらタイトルを更新する必要があるため、再生セッションが終わるまで動かし続ける
        // 00秒になるまで待ってから実行し、以降は 30 秒おきに更新する
        this.timer_ids.push(window.setTimeout(() => {
            channels_store.update(true);
            this.timer_ids.push(window.setInterval(() => channels_store.update(true), 30 * 1000));
        }, (60 - dayjs().second()) * 1000));

        // チャンネル情報を更新 (初回)
        await channels_store.update();
        if (generation !== this.session_generation) {
            return;
        }

        // もしこの時点でチャンネル名が「チャンネル情報取得エラー」の場合、
        // URL で指定された display_channel_id に紐づくチャンネル情報がないことを示しているので、404 ページにリダイレクト
        if (channels_store.channel.current.name === 'チャンネル情報取得エラー') {
            await Utils.sleep(3);  // 3秒待機
            if (generation === this.session_generation) {
                await this.router?.push({path: '/not-found/'});
            }
            return;
        }

        // PlayerController を初期化
        await this.initPlayerController('Live', generation, null);
    }


    /**
     * ビデオ視聴の再生セッションを初期化する
     * @param target 再生する録画番組
     * @param generation この初期化処理を始めた時点の再生セッションの世代番号
     * @param seek_seconds 再生を始める位置 (秒) (指定しない場合は null)
     */
    private async initVideoSession(
        target: Extract<PlaybackTarget, {playback_mode: 'Video'}>,
        generation: number,
        seek_seconds: number | null,
    ): Promise<void> {
        const player_store = usePlayerStore();

        // オフライン保存ページから開いた場合は保存時点の番組情報を使い、通常再生の通信失敗時だけ保存版へ切り替える
        let offline_video = target.is_offline === true ? await OfflineVideos.getVideo(target.video_id) : null;
        let recorded_program = offline_video?.program ?? await Videos.fetchVideo(target.video_id);
        if (recorded_program === null && offline_video === null) {
            offline_video = await OfflineVideos.getVideo(target.video_id);
            recorded_program = offline_video?.program ?? null;
        }
        // 番組情報を取得している間に別の番組へ切り替えられた場合は、取得した番組情報を反映しない
        if (generation !== this.session_generation) {
            return;
        }
        if (recorded_program === null) {
            await this.router?.push({path: '/not-found/'});
            return;
        }
        player_store.recorded_program = recorded_program;
        player_store.is_offline_playback = offline_video !== null;
        player_store.offline_video = offline_video;

        // PlayerController を初期化
        await this.initPlayerController('Video', generation, seek_seconds);
    }


    /**
     * 視聴画面の DOM が表示されるのを待ってから、PlayerController を初期化する
     * @param playback_mode 再生モード (Live: ライブ視聴, Video: ビデオ視聴)
     * @param generation この初期化処理を始めた時点の再生セッションの世代番号
     * @param seek_seconds 再生を始める位置 (秒) (指定しない場合は null)
     */
    private async initPlayerController(
        playback_mode: 'Live' | 'Video',
        generation: number,
        seek_seconds: number | null,
    ): Promise<void> {

        // PlayerController は再生に使うライブラリをすべて含んでいて大きいため、実際に視聴を始めるときに読み込む
        const { default: PlayerControllerClass } = await import('@/services/player/PlayerController');

        // WatchShell.vue は視聴画面のコンポーネントを非同期に読み込むため、DPlayer を配置する要素が現れるまで待つ
        await nextTick();
        while (document.querySelector('.watch-player__dplayer') === null && generation === this.session_generation) {
            await Utils.sleep(0.01);
        }
        if (generation !== this.session_generation) {
            return;
        }

        this.player_controller = new PlayerControllerClass(playback_mode);
        await this.player_controller.init({default_quality: null, playback_rate: null, seek_seconds: seek_seconds});
    }


    /**
     * 現在の再生セッションの PlayerController の破棄を始め、付随するタイマーをすべて止める
     * 破棄の完了は待たない (新しく初期化する側で this.player_destruction の完了を待つ)
     */
    private destroySession(): void {

        // 進行中の初期化処理があれば中断させる
        this.session_generation++;

        // clearInterval() と clearTimeout() は中身共通なので、まとめて止めて問題ない
        for (const timer_id of this.timer_ids) {
            window.clearInterval(timer_id);
        }
        this.timer_ids = [];

        // PlayerStore の状態が書き換えられる前の値を使って破棄できるよう、destroy() は必ず同期的に呼び出す
        if (this.player_controller !== null) {
            const destruction = this.player_controller.destroy();
            this.player_controller = null;
            this.player_destruction = Promise.all([this.player_destruction, destruction]).then(() => undefined, (error) => {
                // 破棄に失敗しても、次の番組の再生は始められるようにする
                console.error('[PlaybackSessionController] Failed to destroy PlayerController:', error);
            });
        }
    }


    /**
     * 視聴画面の表示形態を切り替える
     * @param presentation 切り替え後の表示形態
     */
    private setPresentation(presentation: PlayerPresentation): void {
        const player_store = usePlayerStore();
        if (player_store.presentation === presentation) {
            return;
        }
        player_store.presentation = presentation;
        // 新しい大きさが DOM に反映された後に、コメントを新しい大きさで描画し直させる
        nextTick(() => this.player_controller?.relayoutAfterContainerResize());
    }


    /**
     * 2つの再生対象が同じ番組・チャンネルを指しているかどうかを判定する
     * @param current 現在の再生対象
     * @param next 比較する再生対象
     * @returns 同じ番組・チャンネルなら true
     */
    private isSameTarget(current: PlaybackTarget | null, next: PlaybackTarget): boolean {
        if (current?.playback_mode === 'Live' && next.playback_mode === 'Live') {
            return current.display_channel_id === next.display_channel_id;
        }
        // オフライン保存ページから開いたかどうかは区別しない (再生中の番組を別のページから開いたときも再生を続けるため)
        if (current?.playback_mode === 'Video' && next.playback_mode === 'Video') {
            return current.video_id === next.video_id;
        }
        return false;
    }
}

// アプリ全体で常に1つの再生セッションだけを管理するため、シングルトンとして公開する
export default new PlaybackSessionController();
