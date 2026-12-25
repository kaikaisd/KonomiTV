
import asyncio
import concurrent.futures
import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import Annotated, Any, Literal, cast

import httpx
import psutil
import ruamel.yaml
import ruamel.yaml.scalarstring
from pydantic import (
    BaseModel,
    DirectoryPath,
    Field,
    FilePath,
    PositiveFloat,
    PositiveInt,
    UrlConstraints,
    ValidationError,
    ValidationInfo,
    confloat,
    field_validator,
)
from pydantic_core import Url

from app.constants import (
    API_REQUEST_HEADERS,
    BASE_DIR,
    LIBRARY_PATH,
)
from app.utils.TSInformation import TerrestrialRegion


# クライアント設定を表す Pydantic モデル (クライアント設定同期用 API で利用)
# デバイス間で同期するとかえって面倒なことになりそうな設定は除外されている
# 詳細は client/src/services/Settings.ts と client/src/stores/SettingsStore.ts を参照

class ClientSettings(BaseModel):
    last_synced_at: Annotated[float, PositiveFloat] = 0.0
    # showed_panel_last_time: 同期無効
    # selected_twitter_panel_account: 同期無効
    # twitter_panel_post_targets: 同期無効
    saved_twitter_hashtags: list[str] = []
    mylist: list[dict[str, Any]] = []
    watched_history: list[dict[str, Any]] = []
    # lshaped_screen_crop_enabled: 同期無効
    # lshaped_screen_crop_zoom_level: 同期無効
    # lshaped_screen_crop_x_position: 同期無効
    # lshaped_screen_crop_y_position: 同期無効
    # lshaped_screen_crop_zoom_origin: 同期無効
    pinned_channel_ids: list[str] = []
    timetable_channel_width: Literal['Wide', 'Normal', 'Narrow'] = 'Normal'
    timetable_hour_height: Literal['Wide', 'Normal', 'Narrow'] = 'Normal'
    timetable_hover_expand: bool = False
    timetable_dim_shopping_programs: bool = True
    # 番組表のジャンル別のハイライト色
    # キーはジャンル名 (大分類)、値はハイライトカラー
    # クライアント側の ILocalClientSettingsDefault.timetable_genre_colors と一致させる必要がある
    timetable_genre_colors: dict[str, Literal['White', 'Pink', 'Red', 'Orange', 'Yellow', 'Lime', 'Teal', 'Cyan', 'Blue', 'Ochre', 'Brown']] = {
        'ニュース・報道': 'White',
        '情報・ワイドショー': 'White',
        'ドキュメンタリー・教養': 'Blue',
        'スポーツ': 'Cyan',
        'ドラマ': 'Pink',
        'アニメ・特撮': 'Yellow',
        'バラエティ': 'Lime',
        '音楽': 'Orange',
        '映画': 'Brown',
        '劇場・公演': 'Ochre',
        '趣味・教育': 'Teal',
        '福祉': 'White',
        'その他': 'White',
    }
    show_player_background_image: bool = True
    use_pure_black_player_background: bool = False
    tv_channel_sort_by_jikkyo_force: bool = False
    tv_channel_up_down_buttons_reverse: bool = False
    tv_channel_selection_requires_alt_key: bool = False
    use_28hour_clock: bool = False
    show_original_broadcast_time_during_playback: bool = False
    panel_display_state: Literal['RestorePreviousState', 'AlwaysDisplay', 'AlwaysFold'] = 'RestorePreviousState'
    tv_panel_active_tab: Literal['Program', 'Channel', 'Comment', 'Twitter'] = 'Program'
    video_panel_active_tab: Literal['RecordedProgram', 'Series', 'Comment', 'Twitter'] = 'RecordedProgram'
    video_watched_history_max_count: Annotated[int, PositiveInt] = 50
    video_auto_skip_cm: bool = False
    # video_recorded_program_list_layout: 同期無効
    # tv_streaming_quality: 同期無効
    # tv_streaming_quality_cellular: 同期無効
    # tv_data_saver_mode: 同期無効
    # tv_data_saver_mode_cellular: 同期無効
    # tv_low_latency_mode: 同期無効
    # tv_low_latency_mode_cellular: 同期無効
    # tv_24fps_mode: 同期無効
    # tv_24fps_mode_cellular: 同期無効
    # video_streaming_quality: 同期無効
    # video_streaming_quality_cellular: 同期無効
    # video_data_saver_mode: 同期無効
    # video_data_saver_mode_cellular: 同期無効
    # video_24fps_mode: 同期無効
    # video_24fps_mode_cellular: 同期無効
    caption_font: str = 'Windows TV MaruGothic'
    always_border_caption_text: bool = True
    specify_caption_opacity: bool = False
    caption_opacity: Annotated[float, confloat(ge=0.0, le=1.0)] = 1.0
    tv_show_superimpose: bool = True
    video_show_superimpose: bool = False
    # tv_show_data_broadcasting: 同期無効
    # enable_internet_access_from_data_broadcasting: 同期無効
    capture_save_mode: Literal['Browser', 'UploadServer', 'Both'] = 'UploadServer'
    capture_caption_mode: Literal['VideoOnly', 'CompositingCaption', 'Both'] = 'Both'
    capture_filename_pattern: str = 'Capture_%date%-%time%'
    # capture_copy_to_clipboard: 同期無効
    # sync_settings: 同期無効
    prefer_posting_to_nicolive: bool = True
    comment_speed_rate: Annotated[float, PositiveFloat] = 1.0
    comment_font_size: Annotated[int, PositiveInt] = 34
    close_comment_form_after_sending: bool = True
    mute_vulgar_comments: bool = True
    mute_abusive_discriminatory_prejudiced_comments: bool = True
    mute_big_size_comments: bool = True
    mute_fixed_comments: bool = False
    mute_colored_comments: bool = False
    mute_consecutive_same_characters_comments: bool = False
    mute_comment_keywords_normalize_alphanumeric_width_case: bool = True
    muted_comment_keywords: list[dict[str, str]] = []
    muted_niconico_user_ids: list[str] = []
    fold_panel_after_sending_tweet: bool = False
    reset_hashtag_when_program_switches: bool = True
    auto_add_watching_channel_hashtag: bool = True
    twitter_reply_thread_mode: Literal['PerHashtag', 'PerDay', 'Disabled'] = 'PerHashtag'
    bluesky_reply_thread_mode: Literal['PerHashtag', 'PerDay', 'Disabled'] = 'Disabled'
    twitter_active_tab: Literal['Search', 'Timeline', 'Capture'] = 'Capture'
    tweet_hashtag_position: Literal['Prepend', 'Append', 'PrependWithLineBreak', 'AppendWithLineBreak'] = 'Append'
    tweet_capture_watermark_position: Literal['None', 'TopLeft', 'TopRight', 'BottomLeft', 'BottomRight'] = 'None'


# サーバー設定を表す Pydantic モデル
# config.yaml のバリデーションは設定データをこの Pydantic モデルに通すことで行う

class _ServerSettingsGeneral(BaseModel):
    backend: Literal['EDCB', 'Mirakurun'] = 'EDCB'
    always_receive_tv_from_mirakurun: bool = False
    edcb_url: Annotated[Url, UrlConstraints(allowed_schemes=['tcp'])] = Url('tcp://127.0.0.1:4510/')
    mirakurun_url: Annotated[Url, UrlConstraints(allowed_schemes=['http', 'https'])] = Url('http://127.0.0.1:40772/')
    encoder: Literal['FFmpeg', 'QSVEncC', 'NVEncC', 'VCEEncC', 'rkmppenc'] = 'FFmpeg'
    program_update_interval: Annotated[float, confloat(ge=0.1)] = 5.0
    debug: bool = False
    debug_encoder: bool = False

    @field_validator('edcb_url')
    def validate_edcb_url(cls, edcb_url: Url, info: ValidationInfo) -> Url:
        # URL を末尾のスラッシュありに統一
        edcb_url = Url(str(edcb_url).rstrip('/') + '/')
        # バリデーションをスキップする場合はここで終了
        if type(info.context) is dict and info.context.get('bypass_validation') is True:
            return edcb_url
        # EDCB バックエンドの接続確認
        if info.data.get('backend') == 'EDCB':
            # 循環参照を避けるために遅延インポート
            from app.utils.edcb.EDCBUtil import EDCBUtil
            # edcb_url を明示的に指定
            ## edcb_url を省略すると内部で再帰的に LoadConfig() が呼ばれてしまい RecursionError が発生する
            edcb_host = EDCBUtil.getEDCBHost(edcb_url)
            edcb_port = EDCBUtil.getEDCBPort(edcb_url)
            # ホスト名またはポートが指定されていない
            if ((edcb_host is None) or (edcb_port is None and edcb_host != 'edcb-namedpipe')):
                raise ValueError(
                    'URL 内にホスト名またはポートが指定されていません。\n'
                    'EDCB の URL を間違えている可能性があります。'
                )
            # 現在の EpgTimerSrv の動作ステータスを取得できるか試してみる
            ## RecursionError 回避のために edcb_url を明示的に指定
            ## ThreadPoolExecutor 上で実行し、自動リロードモード時に発生するイベントループ周りの謎エラーを回避する
            with concurrent.futures.ThreadPoolExecutor(1) as executor:
                result = executor.submit(asyncio.run, EDCBUtil.getEDCBStatus(edcb_url)).result()
            if result == 'Unknown':
                raise ValueError(
                    f'EDCB ({edcb_url}) にアクセスできませんでした。\n'
                    'EDCB が起動していないか、URL を間違えている可能性があります。'
                )
            from app import logging
            logging.info(f'Backend: EDCB ({edcb_url}) Status: {result}')
        return edcb_url

    @field_validator('mirakurun_url')
    def validate_mirakurun_url(cls, mirakurun_url: Url, info: ValidationInfo) -> Url:
        # URL を末尾のスラッシュありに統一
        ## HTTP/HTTPS URL では Pydantic の Url インスタンスが自動的に末尾のスラッシュを付けてしまうようだが、
        ## 挙動が変わらないとも限らないので、一応明示的に付けておく
        mirakurun_url = Url(str(mirakurun_url).rstrip('/') + '/')
        # バリデーションをスキップする場合はここで終了
        if type(info.context) is dict and info.context.get('bypass_validation') is True:
            return mirakurun_url
        # Mirakurun バックエンドの接続確認
        if info.data.get('backend') == 'Mirakurun' or info.data.get('always_receive_tv_from_mirakurun') is True:
            # 試しにリクエストを送り、200 (OK) が返ってきたときだけ有効な URL とみなす
            try:
                response = httpx.get(
                    # Mirakurun API は http://127.0.0.1:40772//api/tuners のような二重スラッシュを許容しないので、
                    # mirakurun_url の末尾のスラッシュを削除してから endpoint を追加する必要がある
                    ## 従来は /api/version にアクセスしていたが、Mirakurun 4.0.0-beta.5 以下のバージョンには
                    ## API 実行時に録画中のストリームがドロップする重大なバグがあるため、他のエンドポイントを使うようにした
                    ## ref: https://github.com/Chinachu/Mirakurun/commit/27fccf9cd9dd08e56614dabf2ceb1b27a6096f0e
                    url = str(mirakurun_url).rstrip('/') + '/api/tuners',
                    headers = API_REQUEST_HEADERS,
                    timeout = 20,  # 久々のアクセスだとなぜか時間がかかることがあるため、ここだけタイムアウトを長めに設定
                )
                # レスポンスヘッダーの Server から Mirakurun か mirakc かを判定
                server_header = response.headers.get('server', '').lower()
                if 'mirakc' in server_header:
                    mirakurun_or_mirakc = 'mirakc'
                    # Server ヘッダーからバージョン情報を抽出 (例: mirakc/3.4.4)
                    version_info = server_header.split('/')[-1] if '/' in server_header else 'unknown'
                else:
                    mirakurun_or_mirakc = 'Mirakurun'
                    # Server ヘッダーからバージョン情報を抽出 (例: Mirakurun/3.9.0-rc.4)
                    version_info = server_header.split('/')[-1] if '/' in server_header else 'unknown'
            except (httpx.NetworkError, httpx.TimeoutException):
                raise ValueError(
                    f'Mirakurun / mirakc ({mirakurun_url}) にアクセスできませんでした。\n'
                    'Mirakurun / mirakc が起動していないか、URL を間違えている可能性があります。'
                )
            try:
                response_json = response.json()
                if response.status_code != 200 or not isinstance(response_json, list) or version_info == 'unknown':
                    raise ValueError()
            except Exception:
                raise ValueError(
                    f'{mirakurun_url} は {mirakurun_or_mirakc} の URL ではありません。\n'
                    f'{mirakurun_or_mirakc} の URL を間違えている可能性があります。'
                )
            from app import logging
            logging.info(f'Backend: {mirakurun_or_mirakc} {version_info} ({mirakurun_url})')
            if info.data.get('always_receive_tv_from_mirakurun') is True:
                logging.info(f'Always receive TV from {mirakurun_or_mirakc}.')
        return mirakurun_url

    @field_validator('encoder')
    def validate_encoder(cls, encoder: str, info: ValidationInfo) -> str:
        # バリデーションをスキップする場合はここで終了
        if type(info.context) is dict and info.context.get('bypass_validation') is True:
            return encoder
        from app import logging
        current_arch = platform.machine()
        # x64 なのにエンコーダーとして rkmppenc が指定されている場合
        if current_arch in ['AMD64', 'x86_64'] and encoder == 'rkmppenc':
            raise ValueError(
                'x64 アーキテクチャでは rkmppenc は使用できません。\n'
                '利用するエンコーダーを FFmpeg・QSVEncC・NVEncC・VCEEncC のいずれかに変更してください。'
            )
        # arm64 なのにエンコーダーとして QSVEncC・NVEncC・VCEEncC が指定されている場合
        if current_arch == 'aarch64' and encoder in ['QSVEncC', 'NVEncC', 'VCEEncC']:
            raise ValueError(
                'arm64 アーキテクチャでは QSVEncC・NVEncC・VCEEncC は使用できません。\n'
                '利用するエンコーダーを FFmpeg・rkmppenc のいずれかに変更してください。'
            )
        # HWEncC が指定されているときのみ、--check-hw でハードウェアエンコーダーが利用できるかをチェック
        ## もし利用可能なら標準出力に "H.264/AVC" という文字列が出力されるので、それで判定する
        if encoder != 'FFmpeg':
            result = subprocess.run(
                [LIBRARY_PATH[encoder], '--check-hw'],
                stdout = subprocess.PIPE,
                stderr = subprocess.DEVNULL,
            )
            result_stdout = result.stdout.decode('utf-8')
            result_stdout = '\n'.join([line for line in result_stdout.split('\n') if 'reader:' not in line])
            if 'unavailable.' in result_stdout:
                raise ValueError(
                    f'お使いの環境では {encoder} がサポートされていないため、KonomiTV を起動できません。\n'
                    f'別のエンコーダーを選択するか、{encoder} の動作環境を整備してください。'
                )
            # H.265/HEVC に対応していない環境では、通信節約モードが利用できない旨を出力する
            if 'H.265/HEVC' not in result_stdout:
                logging.warning(f'お使いの環境では {encoder} での H.265/HEVC エンコードがサポートされていないため、通信節約モードは利用できません。')
        # エンコーダーのバージョン情報を取得する
        ## バージョン情報は出力の1行目にある
        result = subprocess.run(
            [LIBRARY_PATH[encoder], '--version'],
            stdout = subprocess.PIPE,
            stderr = subprocess.STDOUT,
        )
        encoder_version = result.stdout.decode('utf-8').split('\n')[0]
        ## Copyright (FFmpeg) と by rigaya (HWEncC) 以降の文字列を削除
        encoder_version = re.sub(r' Copyright.*$', '', encoder_version)
        encoder_version = re.sub(r' by rigaya.*$', '', encoder_version)
        encoder_version = encoder_version.replace('ffmpeg', 'FFmpeg').strip()
        logging.info(f'Encoder: {encoder_version}')
        return encoder

class _ServerSettingsServer(BaseModel):
    port: PositiveInt = 7000
    require_login: bool = False
    custom_https_certificate: FilePath | None = None
    custom_https_private_key: FilePath | None = None

    @field_validator('port')
    def validate_port(cls, port: int, info: ValidationInfo) -> int:
        # バリデーションをスキップする場合はここで終了
        if type(info.context) is dict and info.context.get('bypass_validation') is True:
            return port
        # リッスンするポート番号が 1024 ~ 65525 の間に収まっているかをチェック
        if port < 1024 or port > 65525:
            raise ValueError(
                'ポート番号の設定が不正なため、KonomiTV を起動できません。\n'
                '設定したポート番号が 1024 ~ 65525 (65535 ではない) の間に収まっているかを確認してください。'
            )
        # 使用中のポートを取得
        # ref: https://qiita.com/skokado/items/6e76762c68866d73570b
        current_process = psutil.Process()
        used_ports: list[int] = []
        for conn in psutil.net_connections():
            if conn.status == 'LISTEN':
                if conn.pid is None:
                    continue
                # 自分自身のプロセスは除外
                ## サーバーの起動中に再度バリデーションが実行された際に、ポートが使用中と判定されてしまうのを防ぐためのもの
                ## 自動リロードモードでの reloader process や Akebi は KonomiTV サーバーの子プロセスになるので、
                ## プロセスの親プロセスの PID が一致するかもチェックする
                try:
                    process = psutil.Process(conn.pid)
                    if ((process.pid == current_process.pid) or
                        (process.pid == current_process.ppid()) or
                        (process.ppid() == current_process.pid) or
                        (process.ppid() == current_process.ppid())):
                        continue
                except Exception:
                    pass
                # 使用中のポートに追加
                if conn.laddr is not None:
                    used_ports.append(cast(Any, conn.laddr).port)
        # リッスンポートと同じポートが使われていたら、エラーを表示する
        # Akebi HTTPS Server のリッスンポートと Uvicorn のリッスンポートの両方をチェック
        if port in used_ports:
            raise ValueError(
                f'ポート {port} は他のプロセスで使われているため、KonomiTV を起動できません。\n'
                f'重複して KonomiTV を起動していないか、他のソフトでポート {port} を使っていないかを確認してください。'
            )
        if (port + 10) in used_ports:
            raise ValueError(
                f'ポート {port + 10} ({port} + 10) は他のプロセスで使われているため、KonomiTV を起動できません。\n'
                f'重複して KonomiTV を起動していないか、他のソフトでポート {port + 10} を使っていないかを確認してください。'
            )
        return port

class _ServerSettingsTV(BaseModel):
    preferred_terrestrial_region: TerrestrialRegion | None = None
    max_alive_time: PositiveInt = 10
    debug_mode_ts_path: FilePath | None = None

class _ServerSettingsVideo(BaseModel):
    recorded_folders: list[DirectoryPath] = []
    exclude_scan_paths: list[str] = []
    # BS4K/BS8K (MMT/TLV) の録画ファイルでも CM 区間を解析するか
    ## 4K 映像のデコードを伴い非常に高負荷なため、既定では無効にしている
    enable_mmt_tlv_cm_analysis: bool = False

class _ServerSettingsCapture(BaseModel):
    upload_folders: list[DirectoryPath] = []

class _ServerSettingsNotification(BaseModel):
    # Telegram 通知機能の有効/無効フラグ
    telegram_notification_enabled: bool = False
    # Telegram Bot トークン (@BotFather で取得)
    telegram_bot_token: str = ''
    # 送信先のチャット ID またはチャンネル名 (例: -1001234567890, @mychannel)
    telegram_chat_id: str = ''
    # KonomiTV の公開ベース URL (再生ボタンの URL 生成に使用。空文字列の場合はボタンを省略)
    telegram_base_url: str = ''
    # カスタム通知テンプレート (空文字列の場合はデフォルトの MarkdownV2 形式を使用)
    # 使用可能な変数: {title} {channel} {date} {start_time} {end_time} {duration}(分付き) {description} {file_size}
    telegram_notification_template: str = ''
    # 通知をサイレント (通知音なし) で送信するかどうか
    telegram_silent_notification: bool = False

class _ServerSettingsRecording(BaseModel):
    # 録画終了時に番組終了時刻へ加算するマージン (秒)
    # 番組の公式終了時刻後もこの秒数だけ録画を継続する。末尾の音声・映像切れを防ぐために推奨。
    # 0 を設定すると番組終了時刻ちょうどに録画を停止する。最大 300 秒。
    end_margin_seconds: Annotated[int, Field(ge=0, le=300)] = 5
    # 録画ファイル名のテンプレート (拡張子 .m2ts は自動付与される)
    # 使用可能な変数: {TITLE} {YEAR} {MONTH} {DAY} {HOUR} {MIN} {SEC} {CHANNEL}
    # 空文字列の場合は {TITLE}_{YEAR}{MONTH}{DAY}_{HOUR}{MIN}{SEC}_{CHANNEL} 相当のデフォルト形式を使用する
    filename_format: str = ''
    # 録画予約の「字幕データ」「データ放送」が「デフォルト設定を使う」のときに、それぞれ録画するかどうか
    # false にすると、録画時に該当するストリームを取り除き PMT を書き換えて保存する (録画ファイルのサイズを削減できる)
    # データ放送を取り除いた録画ファイルでは、録画番組の再生時にデータ放送を表示できなくなる
    record_caption: bool = True
    record_data_broadcasting: bool = True

class _EncodingProfile(BaseModel):
    """
    エンコードプロファイルを表す Pydantic モデル。
    各プロファイルはエンコーダーの種別・コーデック・ビットレート・CM カット設定などを保持する。
    Amatsukaze のエンコードプロファイルに相当する。
    """
    # プロファイル名 (UI 上で選択肢として表示される)
    name: str = 'デフォルト'
    # エンコーダーの種別
    encoder_type: Literal['FFmpeg', 'QSVEncC', 'NVEncC', 'VCEEncC', 'rkmppenc'] = 'FFmpeg'
    # 出力コンテナ形式
    # MP4: 汎用性が最も高い (moov atom を先頭に配置してストリーミング再生対応)
    # MKV: 多くのコーデックと字幕トラックに対応、障害耐性が高い
    # WebM: Web ブラウザでのネイティブ再生向け (VP9/AV1 + Opus)
    output_format: Literal['MP4', 'MKV', 'WebM'] = 'MP4'
    # 出力映像コーデック
    video_codec: Literal['H.264', 'H.265'] = 'H.264'
    # エンコーダー固有のプリセット名 (例: 'medium', 'fast', 'slow')
    quality_preset: str = 'medium'
    # 映像ビットレート (例: '4000k')
    video_bitrate: str = '4000k'
    # 音声ビットレート (例: '192k')
    audio_bitrate: str = '192k'
    # CM 区間の処理モード
    # None: CM 区間をそのままエンコードする (CM 除去なし)
    # Remove: CM 区間を除去して本編のみ出力する
    # SeparateOutput: CM と本編を別々のファイルに分離出力する
    cm_processing: Literal['None', 'Remove', 'SeparateOutput'] = 'None'
    # CM 区間に適用する映像ビットレート (SeparateOutput 時に CM ファイルに適用)
    # 空文字列の場合は映像ビットレート (video_bitrate) と同じ値が使われる
    cm_video_bitrate: str = ''

class _ServerSettingsEncoding(BaseModel):
    # エンコード済みファイルの出力先ディレクトリ
    # 空文字列の場合はソースファイルと同じディレクトリに出力する
    output_directory: str = ''
    # エンコードプロファイルのリスト
    # ユーザーはプロファイルを追加・編集・削除でき、エンコードキュー追加時に選択できる
    profiles: list[_EncodingProfile] = [_EncodingProfile()]
    # デフォルトで使用するプロファイル名
    default_profile_name: str = 'デフォルト'

class ServerSettingsBackupTarget(BaseModel):
    """
    録画ファイルのバックアップ・同期先 1 件分の設定。
    type によって使う項目が異なり、WebDAV では webdav_*、Folder では folder_path、それ以外 (S3 互換ストレージ) では s3_* を使う。
    """
    # バックアップ先の名前 (バックアップ状況の記録に使うため、バックアップ先ごとに一意にする)
    name: str
    # このバックアップ先へのバックアップを行うかどうか
    enabled: bool = True
    # バックアップ先の種類
    # WebDAV: WebDAV サーバー (Cloudflare Access のサービストークン認証に対応)
    # S3: Amazon S3 / R2: Cloudflare R2 / B2: Backblaze B2 / Glacier: Amazon S3 Glacier (ストレージクラス GLACIER)
    # GCSArchive: Google Cloud Storage の Archive ストレージクラス (HMAC キーで S3 互換 API を利用)
    # Folder: サーバーからアクセスできるフォルダ (マウントした NAS の共有フォルダ・外付けディスクなど) にコピーする
    type: Literal['WebDAV', 'Folder', 'S3', 'R2', 'B2', 'Glacier', 'GCSArchive']
    # バックアップ先での保存先フォルダ (S3 互換ストレージではキーのプレフィックス)
    # 録画フォルダからの相対パスを保ったまま、このフォルダの下に保存する
    remote_prefix: str = ''
    # このバックアップ先を追加する前からあった録画もバックアップするかどうか
    # false の場合、バックアップ先を初めて有効にした時点以降に録画が完了したものだけをバックアップする
    include_existing: bool = False

    # ---------- アップロードの進め方 (すべての type で共通) ----------
    # このバックアップ先へ同時にアップロードする録画ファイルの数
    ## 遅延の大きい回線 (遠隔地の NAS・クラウドストレージ) では、複数のファイルを同時に送ると回線を使い切りやすくなる
    ## 同じ LAN 内の NAS では、1 つのファイルでも回線を使い切れることが多く、同時に送るとかえって HDD のシークが増えて遅くなる
    parallel_uploads: Annotated[int, Field(ge=1, le=8)] = 1
    # 録画中は新しいファイルのアップロードを始めずに待つかどうか
    ## 録画ファイルの保存先と同じディスクから大量に読み出すと、録画中の番組にドロップが発生することがあるため
    ## アップロード中のファイルはそのまま最後まで送る
    pause_while_recording: bool = True
    # このバックアップ先へのアップロード速度の上限 (MB/s, 0 の場合は無制限)
    ## parallel_uploads が 2 以上の場合も、同時に送るファイル全体での上限になる
    max_upload_speed_mb: Annotated[float, Field(ge=0, le=10000)] = 0
    # バックアップ先に同じサイズのファイルが既にある場合は、アップロードせずにバックアップ済みとして扱うかどうか
    ## バックアップ先を追加し直した場合や、データベースを作り直した場合に、既にあるファイルを送り直さないようにする
    skip_existing: bool = True

    # ---------- WebDAV ----------
    # WebDAV のフォルダの URL (例: https://dav.example.com/recordings/)
    webdav_url: str = ''
    # Basic 認証のユーザー名とパスワード (不要な場合は空文字列)
    webdav_username: str = ''
    webdav_password: str = ''
    # Cloudflare Access のサービストークン (Client ID / Client Secret)
    # Cloudflare Access で保護された WebDAV サーバーに、CF-Access-Client-Id / CF-Access-Client-Secret ヘッダーで認証する
    cloudflare_access_client_id: str = ''
    cloudflare_access_client_secret: str = ''
    # すべてのリクエストに追加する任意の HTTP ヘッダー (例: {"Authorization": "Bearer xxxx"})
    webdav_extra_headers: dict[str, str] = {}
    # 大きなファイルを分割してアップロードする方式
    # None: 1 回の PUT でアップロードする
    # Nextcloud: Nextcloud / ownCloud のチャンクアップロード (v2) で分割してアップロードする
    #   Cloudflare 経由のリクエストは本文サイズの上限 (Free / Pro プランでは 100MB) があるため、
    #   Cloudflare を経由する場合は Nextcloud 方式でチャンクサイズを上限より小さくする必要がある
    # ContentRange: Content-Range 付きの PUT で一時ファイルに分割して書き足し、最後に MOVE で本来のファイル名に変更する
    #   通信が途中で切れても、次回はサーバー上に残ったデータの続きからアップロードを再開できる
    #   Synology DSM の WebDAV Server や Apache (mod_dav) など、Content-Range 付きの PUT に対応したサーバーで利用できる
    webdav_chunked_upload: Literal['None', 'Nextcloud', 'ContentRange'] = 'None'
    # Nextcloud / ContentRange 方式のチャンクサイズ (MB)
    webdav_chunk_size_mb: Annotated[int, Field(ge=5, le=4096)] = 50

    # ---------- Folder ----------
    # コピー先のフォルダのパス (例: /mnt/nas/recordings, D:\Backup, \\NAS\recordings)
    ## このフォルダ自体は自動では作成しない (NAS の共有フォルダがマウントされていないときに、ローカルディスクへ書き込んでしまわないようにする)
    ## remote_prefix を指定した場合は、このフォルダの下のサブフォルダに保存する
    folder_path: str = ''

    # ---------- S3 互換ストレージ ----------
    # エンドポイントの URL (空文字列の場合は type ごとの既定値を使う。R2 / B2 では必須)
    # R2: https://<アカウント ID>.r2.cloudflarestorage.com / B2: https://s3.<リージョン>.backblazeb2.com
    # GCSArchive: https://storage.googleapis.com (既定値)
    s3_endpoint_url: str = ''
    # リージョン (空文字列の場合は type ごとの既定値を使う。S3 / Glacier では必須)
    s3_region: str = ''
    # バケット名
    s3_bucket: str = ''
    # アクセスキー ID とシークレットアクセスキー (GCSArchive では HMAC キー)
    s3_access_key_id: str = ''
    s3_secret_access_key: str = ''
    # ストレージクラス (空文字列の場合は type ごとの既定値を使う)
    # Glacier の既定値は GLACIER、GCSArchive の既定値は ARCHIVE。それ以外はバケットの既定値に従う
    # Glacier でさらに安価な DEEP_ARCHIVE を使う場合などに指定する
    s3_storage_class: str = ''

class _ServerSettingsBackup(BaseModel):
    # 録画ファイルのバックアップ・同期先のリスト (空の場合はバックアップを行わない)
    # 録画が完了した (メタデータ解析が終わった) 録画ファイルを、各バックアップ先へ 1 つずつ順にアップロードする
    # バックアップ先からファイルを削除することはない
    targets: list[ServerSettingsBackupTarget] = []
    # バックアップが必要な録画ファイルを確認する間隔 (分)
    check_interval_minutes: Annotated[int, Field(ge=1, le=1440)] = 10
    # 設定画面の「今すぐバックアップ」で削除できる録画の、放送からの経過日数
    # この日数以上前に放送され、有効なすべてのバックアップ先へのバックアップが完了した録画ファイルを、確認ダイアログで承認した上で削除できる
    cleanup_older_than_days: Annotated[int, Field(ge=1, le=36500)] = 90

    @field_validator('targets')
    @classmethod
    def validate_unique_target_names(cls, targets: list[ServerSettingsBackupTarget]) -> list[ServerSettingsBackupTarget]:
        """
        バックアップ先の名前が重複していないことを確認する。
        名前はバックアップ状況の記録に使うため、重複するとどのバックアップ先にアップロード済みかを判別できなくなる。

        Args:
            targets (list[ServerSettingsBackupTarget]): バックアップ先のリスト

        Returns:
            list[ServerSettingsBackupTarget]: バックアップ先のリスト (そのまま)
        """
        names = [target.name for target in targets]
        duplicated_names = sorted({name for name in names if names.count(name) > 1})
        if len(duplicated_names) > 0:
            raise ValueError(f'backup.targets[].name must be unique. Duplicated: {", ".join(duplicated_names)}')
        return targets

class ServerSettings(BaseModel):
    general: _ServerSettingsGeneral = _ServerSettingsGeneral()
    server: _ServerSettingsServer = _ServerSettingsServer()
    tv: _ServerSettingsTV = _ServerSettingsTV()
    video: _ServerSettingsVideo = _ServerSettingsVideo()
    capture: _ServerSettingsCapture = _ServerSettingsCapture()
    notification: _ServerSettingsNotification = _ServerSettingsNotification()
    recording: _ServerSettingsRecording = _ServerSettingsRecording()
    encoding: _ServerSettingsEncoding = _ServerSettingsEncoding()
    backup: _ServerSettingsBackup = _ServerSettingsBackup()


# サーバー設定データと読み込み・保存用の関数
# _CONFIG には config.yaml から読み込んだ KonomiTV サーバーの設定データが保持される
# _CONFIG には直接アクセスせず、Config() 関数を通してアクセスする

_CONFIG: ServerSettings | None = None
_CONFIG_YAML_PATH = BASE_DIR.parent / 'config.yaml'
_DOCKER_PATH_PREFIX = '/host-rootfs'


def LoadConfig(bypass_validation: bool = False) -> ServerSettings:
    """
    config.yaml からサーバー設定データのロードとバリデーションを行い、グローバル変数に格納する
    基本 KonomiTV サーバー起動時に一度だけ呼び出されるが、自動リロードモードやマルチプロセス実行時にも呼び出される
    いずれの場合でも、1プロセス内で複数回呼び出されることはない

    Args:
        bypass_validation (bool): バリデーションをスキップするかどうか

    Raises:
        SystemExit: 設定ファイルが配置されていなかったり、設定内容が不正な場合はサーバーを起動できないため、プロセスを終了する

    Returns:
        ServerSettings: 読み込んだサーバー設定データ
    """

    def MergeConfigWithDefaults(config_dict: dict[str, Any]) -> dict[str, Any]:
        """
        config.yaml の読み込み結果をデフォルト設定とマージする

        Args:
            config_dict (dict[str, Any]): config.yaml から読み込んだ設定データ

        Returns:
            dict[str, Any]: デフォルト設定とマージ済みの設定データ
        """

        def merge_dicts(base_dict: dict[str, Any], override_dict: dict[str, Any]) -> dict[str, Any]:
            merged_dict = dict(base_dict)
            for key, value in override_dict.items():
                if (
                    key in merged_dict
                    and isinstance(merged_dict[key], dict)
                    and isinstance(value, dict)
                ):
                    merged_dict[key] = merge_dicts(merged_dict[key], value)
                else:
                    merged_dict[key] = value
            return merged_dict

        default_config_dict = ServerSettings().model_dump(mode='json')
        return merge_dicts(default_config_dict, config_dict)

    global _CONFIG, _CONFIG_YAML_PATH, _DOCKER_PATH_PREFIX
    assert _CONFIG is None, 'LoadConfig() has already been called.'

    # 循環参照を避けるために遅延インポート
    from app import logging
    from app.utils import GetPlatformEnvironment

    # 設定ファイルが配置されていない場合、エラーを表示して終了する
    if Path.exists(_CONFIG_YAML_PATH) is False:
        logging.error('設定ファイルが配置されていないため、KonomiTV を起動できません。')
        logging.error('config.example.yaml を config.yaml にコピーし、お使いの環境に合わせて編集してください。')
        sys.exit(1)

    # 設定ファイルからサーバー設定をロードする
    try:
        with open(_CONFIG_YAML_PATH, encoding='utf-8') as file:
            config_raw = ruamel.yaml.YAML().load(file)
            if config_raw is None:
                logging.error('設定ファイルが空のため、KonomiTV を起動できません。')
                logging.error('config.example.yaml を config.yaml にコピーし、お使いの環境に合わせて編集してください。')
                sys.exit(1)
        config_dict: dict[str, dict[str, Any]] = dict(config_raw)
    except Exception as error:
        logging.error('設定ファイルのロード中にエラーが発生したため、KonomiTV を起動できません。')
        logging.error(f'{type(error).__name__}: {error}')
        sys.exit(1)

    try:
        # config.yaml に存在しない設定値はデフォルト値で補完する
        config_dict = MergeConfigWithDefaults(config_dict)

        # Docker 上で実行されているとき、サーバー設定のうちパス指定の項目に Docker 環境向けの Prefix (/host-rootfs) を付ける
        ## /host-rootfs (docker-compose.yaml で定義) を通してホストマシンのファイルシステムにアクセスできる
        if GetPlatformEnvironment() == 'Linux-Docker':
            config_dict['video']['recorded_folders'] = [_DOCKER_PATH_PREFIX + folder for folder in config_dict['video']['recorded_folders']]
            if 'exclude_scan_paths' in config_dict['video']:
                # 空文字や空白だけのパスは無視する
                ## 空文字が Docker 用 Prefix に変換されると、全パスが除外対象になってしまうため
                exclude_scan_paths = [
                    pattern.strip()
                    for pattern in config_dict['video']['exclude_scan_paths']
                    if type(pattern) is str and pattern.strip() != ''
                ]
                config_dict['video']['exclude_scan_paths'] = [
                    _DOCKER_PATH_PREFIX + pattern
                    for pattern in exclude_scan_paths
                ]
            config_dict['capture']['upload_folders'] = [_DOCKER_PATH_PREFIX + folder for folder in config_dict['capture']['upload_folders']]
            if type(config_dict['tv']['debug_mode_ts_path']) is str:
                config_dict['tv']['debug_mode_ts_path'] = _DOCKER_PATH_PREFIX + config_dict['tv']['debug_mode_ts_path']
    except Exception:
        pass  # config.yaml の記述が不正な場合は何もしない（どっちみち後のバリデーション処理で弾かれる）

    # サーバー設定のバリデーションを実行
    if bypass_validation is False:
        try:
            _CONFIG = ServerSettings.model_validate(config_dict, context={'bypass_validation': False})
            logging.debug('Server settings loaded.')
        except ValidationError as error:

            # エラーのうちどれか一つでもカスタムバリデーターからのエラーだった場合、エラーメッセージを表示して終了する
            ## カスタムバリデーターからのエラーメッセージかどうかは ctx に error が含まれているかどうかで判定する
            custom_error = False
            for error_message in error.errors():
                if 'ctx' in error_message and 'error' in error_message['ctx'] and type(error_message['ctx']['error']) is str:
                    custom_error = True
                    for message in error_message['ctx']['error'].split('\n'):
                        logging.error(message)
            if custom_error is True:
                sys.exit(1)

            # それ以外のバリデーションエラー
            logging.error('設定内容が不正なため、KonomiTV を起動できません。')
            logging.error('以下のエラーメッセージを参考に、config.yaml の記述が正しいかを確認してください。')
            logging.error(error)
            sys.exit(1)
    else:
        _CONFIG = ServerSettings.model_validate(config_dict, context={'bypass_validation': True})
        # logging.debug('Server settings loaded (bypassed validation).')

    return _CONFIG


def _convertToRuamelValue(value: Any) -> Any:
    """
    Python のプリミティブ値を ruamel.yaml に適した型に変換する
    辞書は CommentedMap に、文字列は SingleQuotedScalarString に変換し、
    それ以外の型 (int, float, bool, None) はそのまま返す

    Args:
        value (Any): 変換する値

    Returns:
        Any: ruamel.yaml に適した型に変換された値
    """

    if isinstance(value, dict):
        # 辞書の場合は CommentedMap に変換し、各値も再帰的に変換する
        commented_map = ruamel.yaml.CommentedMap()
        for k, v in value.items():
            commented_map[k] = _convertToRuamelValue(v)
        return commented_map
    elif isinstance(value, list):
        # リストの場合は CommentedSeq に変換し、各要素も再帰的に変換する
        commented_seq = ruamel.yaml.CommentedSeq()
        for item in value:
            commented_seq.append(_convertToRuamelValue(item))
        return commented_seq
    elif isinstance(value, str):
        # 文字列の場合はシングルクォートで囲まれるように変換する
        return ruamel.yaml.scalarstring.SingleQuotedScalarString(value)
    else:
        # int, float, bool, None などはそのまま返す
        return value


def SaveConfig(config: ServerSettings) -> None:
    """
    変更されたサーバー設定データを、コメントやフォーマットを保持した形で config.yaml に書き込む
    この関数は _CONFIG を更新しないため、設定変更を反映するにはサーバーを再起動する必要がある
    (仮に _CONFIG を更新するよう実装しても、すでに Config() から取得した値を使って実行されている処理は更新できない)

    Args:
        config (ServerSettings): 変更されたサーバー設定データ
    """

    global _CONFIG_YAML_PATH, _DOCKER_PATH_PREFIX

    # 循環参照を避けるために遅延インポート
    from app.utils import GetPlatformEnvironment

    # ServerSettings の Pydantic モデルを辞書に変換
    config_dict = config.model_dump(mode='json')

    # Docker 上で実行されているとき、サーバー設定のうちパス指定の項目に付与されている Docker 環境向けの Prefix (/host-rootfs) を外す
    ## LoadConfig() で実行されている処理と逆の処理を行う
    if GetPlatformEnvironment() == 'Linux-Docker':
        config_dict['video']['recorded_folders'] = [str(folder).replace(_DOCKER_PATH_PREFIX, '') for folder in config_dict['video']['recorded_folders']]
        config_dict['video']['exclude_scan_paths'] = [str(pattern).replace(_DOCKER_PATH_PREFIX, '') for pattern in config_dict['video']['exclude_scan_paths']]
        config_dict['capture']['upload_folders'] = [str(folder).replace(_DOCKER_PATH_PREFIX, '') for folder in config_dict['capture']['upload_folders']]
        if type(config_dict['tv']['debug_mode_ts_path']) is str or config_dict['tv']['debug_mode_ts_path'] is Path:
            config_dict['tv']['debug_mode_ts_path'] = str(config_dict['tv']['debug_mode_ts_path']).replace(_DOCKER_PATH_PREFIX, '')

    # config.yaml の内容をロード
    yaml = ruamel.yaml.YAML()
    yaml.default_flow_style = None  # None を使うと、スカラー以外のものはブロックスタイルになる
    yaml.preserve_quotes = True
    # yaml.width を大きく設定して文字列値が自動折り返しされないようにする
    # デフォルト (80) や小さい値だと filename_format などの長い文字列がシングルクォートスカラーとして
    # 複数行に折り返され、読み戻し時に折り返し位置にスペースが挿入されて値が破損する
    # (YAML 仕様上、単一引用符スカラーの改行はスペースに畳み込まれるため)
    # recorded_folders などのフローシーケンスの整形は transform 関数側で行うため、width は無関係
    yaml.width = 4096
    # mapping=4: 辞書キーのインデント幅 (encoding: → output_directory: など)
    # sequence=6: シーケンス要素のコンテンツインデント幅 (profiles: → name: のインデント量)
    # offset=4: シーケンスのダッシュ "-" のオフセット (profiles: から "-" までのスペース数)
    # sequence=offset=4 だと "- " の2文字分により後続キーとの位置が合わず過剰なインデントになるため、
    # sequence=offset+2=6 とすることで "- " 直後のキーと後続行のキーの位置が一致する
    yaml.indent(mapping=4, sequence=6, offset=4)
    try:
        with open(_CONFIG_YAML_PATH, encoding='utf-8') as file:
            config_raw = yaml.load(file)
    except Exception as error:
        # 回復不可能
        raise RuntimeError(f'Failed to load config.yaml: {error}')

    # config.yaml の内容を更新して保存
    # コメントやフォーマットを保持して保存するために更新方法を工夫している
    for key in config_dict:
        # config.yaml 側に存在しないセクションがある場合は新規で作成する
        if key not in config_raw or config_raw[key] is None:
            config_raw[key] = ruamel.yaml.CommentedMap()
        for sub_key in config_dict[key]:
            # config.yaml 側に存在しないキーがある場合は新規で作成する
            if sub_key not in config_raw[key]:
                if type(config_dict[key][sub_key]) is list:
                    config_raw[key][sub_key] = ruamel.yaml.CommentedSeq()
                else:
                    config_raw[key][sub_key] = None
            # リストを更新する場合は clear() と extend() を使う
            # リストの各要素が辞書 (エンコードプロファイルなど) の場合は CommentedMap に変換し、
            # 文字列の場合は SingleQuotedScalarString に変換する
            if type(config_dict[key][sub_key]) is list:
                if type(config_raw[key][sub_key]) is ruamel.yaml.CommentedSeq:
                    config_raw[key][sub_key].clear()
                    for item in config_dict[key][sub_key]:
                        config_raw[key][sub_key].append(_convertToRuamelValue(item))
                else:
                    config_raw[key][sub_key] = ruamel.yaml.CommentedSeq(
                        [_convertToRuamelValue(item) for item in config_dict[key][sub_key]]
                    )
            # 文字列は明示的に SingleQuotedScalarString に変換する
            elif type(config_dict[key][sub_key]) is str:
                config_raw[key][sub_key] = ruamel.yaml.scalarstring.SingleQuotedScalarString(config_dict[key][sub_key])
            else:
                config_raw[key][sub_key] = config_dict[key][sub_key]

    # None を null として出力するようにする
    yaml.Representer.add_representer(type(None), lambda self, data: self.represent_scalar('tag:yaml.org,2002:null', 'null'))  # type: ignore

    # 配列の末尾の "']" を "',\n    ]" に変換する transform 関数を定義
    # 基本的に recorded_folders 用 (ruamel.yaml がフロースタイルの改行などを保持できないための苦肉の策)
    def transform(value: str) -> str:
        return value.replace("']", "',\n    ]")

    with open(_CONFIG_YAML_PATH, mode='w', encoding='utf-8') as file:
        yaml.dump(config_raw, file, transform=transform)

    # ディスク保存が完了した後、インメモリの _CONFIG を更新する
    # これにより、通知テンプレートなどの設定がサーバー再起動なしに Config() 経由で即時反映される
    # (仮に _CONFIG を更新しても、すでに Config() から取得した値を使って実行されている処理は更新できないが、
    #  録画完了通知のように動的に Config() を参照する処理には有効)
    global _CONFIG
    _CONFIG = config


def Config() -> ServerSettings:
    """
    LoadConfig() でグローバル変数に格納したサーバー設定データを取得する
    この関数は、LoadConfig() を実行した後に呼び出さなければならない

    Returns:
        ServerSettings: サーバー設定データ
    """

    global _CONFIG
    assert _CONFIG is not None, 'Server settings have not been initialized.'
    return _CONFIG


def ReadCurrentConfig() -> ServerSettings:
    """
    config.yaml から最新のサーバー設定データを読み込んで返す。
    LoadConfig() と異なり _CONFIG を変更せず、何度でも呼び出すことができる。
    主に SaveConfig() で保存された設定をサーバー再起動なしに取得するために使用する。
    バリデーションはスキップするため、形式チェックは行われない点に注意。

    Returns:
        ServerSettings: config.yaml から読み込んだ最新のサーバー設定データ
    """

    global _CONFIG_YAML_PATH

    try:
        with open(_CONFIG_YAML_PATH, encoding='utf-8') as file:
            config_raw = ruamel.yaml.YAML().load(file) or {}
        config_dict: dict[str, Any] = dict(config_raw)
        # bypass_validation=True を渡すことで EDCB/Mirakurun 接続確認などの重いバリデーションをスキップする
        # ServerSettings() を直接呼ぶと bypass_validation コンテキストなしでバリデーターが実行され、
        # EDCB が起動していない環境などで ValidationError が発生して Config() フォールバックに陥るため、
        # model_validate に context を渡す形式を使う
        # Pydantic は config_dict にないフィールドを自動的にモデルのデフォルト値で補完する
        return ServerSettings.model_validate(config_dict, context={'bypass_validation': True})
    except Exception:
        # ファイル読み込み失敗時はインメモリの設定にフォールバック
        return Config()


class ConfigFileWatcher:
    """
    config.yaml の変更を watchfiles で監視し、変更を検出したら _CONFIG をホットリロードするバックグラウンドタスク。
    SaveConfig() による UI 経由の保存だけでなく、手動での config.yaml 直接編集にも対応する。
    RecordedScanTask と同じ start()/stop()/run() パターンで実装されており、app.py の startup/shutdown ハンドラに登録する。
    """

    def __init__(self) -> None:
        # タスクが実行中かどうかのフラグ
        self._is_running: bool = False
        # asyncio タスクの参照 (GC されないよう保持する)
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """
        バックグラウンドでファイル監視タスクを起動する。
        すでに起動中の場合は何もしない。
        """
        if self._is_running:
            return
        self._is_running = True
        # fire-and-forget でバックグラウンド実行する
        self._task = asyncio.create_task(self.run())

    async def stop(self) -> None:
        """
        ファイル監視タスクをキャンセルして終了を待つ。
        """
        self._is_running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def run(self) -> None:
        """
        config.yaml を watchfiles で監視し、変更があれば _CONFIG を再読み込みする。
        SaveConfig() がディスクへ書き込んだときもこのウォッチャーが発火するが、
        その場合も ReadCurrentConfig() の結果は SaveConfig() が設定した値と同じになるため無害。
        """

        # 循環参照を避けるために遅延インポート
        from watchfiles import Change, awatch

        from app import logging

        try:
            async for changes in awatch(str(_CONFIG_YAML_PATH)):
                if not self._is_running:
                    break
                # modified または added の場合だけリロードする (deleted は無視)
                if any(ct in (Change.modified, Change.added) for ct, _ in changes):
                    new_config = ReadCurrentConfig()
                    global _CONFIG
                    _CONFIG = new_config
                    logging.info('Config hot-reloaded from config.yaml.')
        except asyncio.CancelledError:
            pass
        except Exception:
            logging.error('ConfigFileWatcher stopped unexpectedly.', exc_info=True)


def GetServerPort() -> int:
    """
    サーバーのポート番号を返す (KonomiTV-Service.py でポート番号を取得するために使用)
    KonomiTV-Service.py ではバリデーションは行いたくないので、Pydantic には通さずに config.yaml から直接ロードする

    Returns:
        int: サーバーのポート番号
    """

    try:

        # 設定ファイルからサーバー設定をロードし、ポート番号だけを返す
        with open(_CONFIG_YAML_PATH, encoding='utf-8') as file:
            config_dict: dict[str, dict[str, Any]] = dict(ruamel.yaml.YAML().load(file))
        return config_dict['server']['port']

    # 処理中にエラーが発生した (config.yaml が存在しない・フォーマットが不正など) 場合は、デフォルトのポート番号を返す
    except Exception:
        return 7000
