
import Hls, { BufferController, FragmentTracker } from 'hls.js';


/**
 * hls.js のバッファコントローラーを拡張し、サーバーサイドイベントと連携してバッファ範囲を管理するクラス
 * 大元の hls.js の実装がほとんど private なのでやむを得ず @ts-ignore を多用している
 * biim の pseudo.html の実装を KonomiTV 向けに移植したもの
 * ref: https://github.com/tsukumijima/biim/blob/main/pseudo.html
 */
// @ts-ignore
class CustomBufferController extends BufferController {

    // 録画中の追っかけ再生で、プレイリスト末尾の何秒手前に到達したら manifest を能動的に再読み込みするか
    // hls.js の EVENT playlist の定期更新だけに任せると、末尾付近で次のセグメントの出現を待つ間に再生が止まりやすい
    private static readonly RECORDING_CHASE_PLAYBACK_EDGE_BUFFER_SECONDS = 15;

    // 追っかけ再生中に manifest を能動的に再読み込みする最小間隔 (ミリ秒)
    private static readonly RECORDING_CHASE_PLAYBACK_RELOAD_INTERVAL_MS = 1000;

    // バッファフラッシュ時のイベントハンドラー（独自）
    private onCustomBufferFlushingHandler: () => void;

    // 追っかけ再生中の再生位置更新時のイベントハンドラー（独自）
    private onRecordingChaseTimeUpdateHandler: () => void;

    // バッファフラッシュを抑制するフラグ
    private dontFlush: boolean = false;

    // SSE の EventSource インスタンス
    private sse: EventSource | null = null;

    // サーバーからのバッファ範囲情報
    private serverBufferingRange: { begin: number, end: number } | null = null;

    // 録画中の録画番組を再生している (追っかけ再生) かどうか
    // PlayerController が追っかけ再生時のみ playlist URL に付与する recording=1 クエリから判定する
    private isRecordingChasePlayback: boolean = false;

    // 最後に manifest を能動的に再読み込みした時刻 (performance.now() の値)
    private lastManifestReloadedAt: number = 0;


    constructor(hls: Hls, fragmentTracker: FragmentTracker) {
        super(hls, fragmentTracker);
        this.onCustomBufferFlushingHandler = this.onCustomBufferFlushing.bind(this);
        this.onRecordingChaseTimeUpdateHandler = this.onRecordingChaseTimeUpdate.bind(this);
        this.dontFlush = false;
    }


    /**
     * バッファリセット時のイベントハンドラー（上書き）
     */
    protected onBufferReset(): void {
        if (this.dontFlush) {
            this.dontFlush = false;
            return;
        }
        // 親クラスの onBufferReset を呼び出す
        // @ts-ignore
        super.onBufferReset();
    }


    /**
     * メディアアタッチ時のイベントハンドラー（上書き）
     */
    protected onMediaAttaching(event: any, data: any): void {
        // 親クラスの onMediaAttaching を呼び出す
        // @ts-ignore
        super.onMediaAttaching(event, data);
        // HLS インスタンスと HTMLMediaElement を取得
        // @ts-ignore
        const hls: Hls = this.hls;
        // @ts-ignore
        const media: HTMLMediaElement = this.media;
        // seeking イベントのリスナーを登録
        media.addEventListener('seeking', this.onCustomBufferFlushingHandler);
        // 追っかけ再生時のみ、再生位置の更新ごとにプレイリスト末尾への接近を監視する
        this.isRecordingChasePlayback = new URL(hls.url!).searchParams.get('recording') === '1';
        if (this.isRecordingChasePlayback === true) {
            media.addEventListener('timeupdate', this.onRecordingChaseTimeUpdateHandler);
        }
        // SSE の接続を開始
        this.sse = new EventSource(hls.url!.replace('playlist', 'buffer'));
        this.sse.addEventListener('buffer_range_update', (event) => {
            this.serverBufferingRange = JSON.parse(event.data);
            console.log('[CustomBufferController] Updated Server Buffering Range:', this.serverBufferingRange);
        });
    }


    /**
     * メディアデタッチ時のイベントハンドラー（上書き）
     */
    protected onMediaDetaching(): void {
        // HTMLMediaElement を取得
        // @ts-ignore
        const media: HTMLMediaElement = this.media;
        // seeking / timeupdate イベントのリスナーを削除
        media.removeEventListener('seeking', this.onCustomBufferFlushingHandler);
        media.removeEventListener('timeupdate', this.onRecordingChaseTimeUpdateHandler);
        // SSE の接続を終了
        if (this.sse) {
            this.sse.close();
            this.sse = null;
        }
        // 親クラスの onMediaDetaching を呼び出す
        // @ts-ignore
        super.onMediaDetaching();
    }


    /**
     * バッファフラッシュ時のイベントハンドラー（独自）
     */
    private onCustomBufferFlushing(): void {
        // HLS インスタンスと HTMLMediaElement を取得
        // @ts-ignore
        const hls: Hls = this.hls;
        // @ts-ignore
        const media: HTMLMediaElement = this.media;
        if (!media) return;

        // シーク位置がバッファの範囲内かチェック
        let isInBufferedRange = false;
        let isAtEnd = false;
        const duration = media.duration;

        // クライアント側のバッファ範囲をチェック
        for (let i = 0; i < media.buffered.length; i++) {
            if (media.currentTime >= media.buffered.start(i) &&
                media.currentTime <= media.buffered.end(i)) {
                isInBufferedRange = true;
                break;
            }
        }
        // サーバー側のバッファ範囲をチェック
        if (this.serverBufferingRange &&
            media.currentTime >= this.serverBufferingRange.begin &&
            media.currentTime <= this.serverBufferingRange.end) {
            isInBufferedRange = true;
        }
        // 再生が終了しているかチェック
        if (media.currentTime >= duration - 0.5) {  // 0.5秒の余裕を持たせる
            isAtEnd = true;
        }

        // バッファ範囲外かつ再生終了でない場合のみフラッシュとマニフェストの再読み込みを実行
        console.log('[CustomBufferController] Server Buffering Range:', this.serverBufferingRange, 'Current Time:', media.currentTime);
        if (!isInBufferedRange && !isAtEnd) {
            console.log('[CustomBufferController] Flushing Buffer...');
            hls.trigger(Hls.Events.BUFFER_FLUSHING, {
                startOffset: 0,
                endOffset: Number.POSITIVE_INFINITY,
                type: null,
            });
            this.dontFlush = true;
            // マニフェストの再読み込み
            this.reloadManifest(hls);
        }
    }


    /**
     * 追っかけ再生中の再生位置更新時のイベントハンドラー（独自）
     * 録画中の録画ファイルは時間とともに伸びるため、プレイリスト末尾に近づいたら manifest を能動的に再読み込みし、
     * サーバー側で伸ばされた最新のセグメントを早めに取り込む
     */
    private onRecordingChaseTimeUpdate(): void {
        // HLS インスタンスと HTMLMediaElement を取得
        // @ts-ignore
        const hls: Hls = this.hls;
        // @ts-ignore
        const media: HTMLMediaElement = this.media;
        if (!media || this.isRecordingChasePlayback === false) return;

        // プレイリスト末尾 (= 現時点で再生可能な範囲の終端) までの残り時間が少なくなった場合のみ再読み込みする
        const duration = media.duration;
        if (Number.isFinite(duration) === false ||
            duration - media.currentTime > CustomBufferController.RECORDING_CHASE_PLAYBACK_EDGE_BUFFER_SECONDS) {
            return;
        }

        // timeupdate は 1 秒に数回発火するため、再読み込みが連続しないよう間引く
        const now = performance.now();
        if (now - this.lastManifestReloadedAt < CustomBufferController.RECORDING_CHASE_PLAYBACK_RELOAD_INTERVAL_MS) {
            return;
        }
        this.lastManifestReloadedAt = now;
        this.reloadManifest(hls);
    }


    /**
     * HLS manifest をキャッシュ避け付きで再読み込みする
     * @param hls hls.js のインスタンス
     */
    private reloadManifest(hls: Hls): void {
        // URL のクエリパラメータを解析し、cache_key を更新または追加
        // キャッシュキーは UUID の - で区切って一番左側のみを使う
        const url = new URL(hls.url!);
        url.searchParams.set('cache_key', crypto.randomUUID().split('-')[0]);
        hls.trigger(Hls.Events.MANIFEST_LOADING, {
            url: url.toString()
        });
    }
}

export default CustomBufferController;
