
# Type Hints を指定できるように
# ref: https://stackoverflow.com/a/33533514/17124142
from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, RootModel, StringConstraints, computed_field
from tortoise.contrib.pydantic import PydanticModel
from typing_extensions import TypedDict

from app.utils.TSInformation import TerrestrialRegion


# 以下に定義する型定義は、必ず以下の例のように、「親モデル」->「子モデル」の順に記述すること！
# from __future__ import annotations をインポートしているので前方参照について気にする必要はない
## 悪い例: ThumbnailImageInfo -> ThumbnailTileInfo -> ThumbnailInfo -> KeyFrame -> CMSection -> RecordedVideo
## 良い例: RecordedVideo -> KeyFrame -> CMSection -> ThumbnailInfo -> ThumbnailImageInfo -> ThumbnailTileInfo

# モデルとモデルに関連する API レスポンスの構造を表す Pydantic モデル
## この Pydantic モデルに含まれていないカラムは、API レスポンス返却時に自動で除外される (パスワードなど)
## 以前は pydantic_model_creator() で自動生成していたが、だんだん実態と合わなくなってきたため手動で定義している
## PydanticModel を使うところがポイント (BaseModel だとバリデーションエラーが発生する)

# ***** チャンネル *****

class Channel(PydanticModel):
    # デフォルト値は録画番組からメタデータを取得する処理向け
    id: str
    display_channel_id: str
    network_id: int
    service_id: int
    transport_stream_id: int | None
    remocon_id: int
    channel_number: str
    type: Literal['GR', 'BS', 'CS', 'CATV', 'SKY', 'BS4K']
    name: str
    # terrestrial_regions: network_id から算出した地デジチャンネルの地域名のリスト (デバッグ用)
    # 広域放送局の場合は複数の地域名が含まれる
    # 地デジ以外のチャンネルまたは地域が特定できない場合は None
    terrestrial_regions: list[TerrestrialRegion] | None = None
    jikkyo_force: int | None = None
    is_subchannel: bool = False
    is_radiochannel: bool = False
    is_watchable: bool = False

class LiveChannel(Channel):
    # 以下はすべて動的に生成される TV ライブストリーミング用の追加カラム
    is_display: bool
    viewer_count: int
    program_present: Program | None
    program_following: Program | None

class LiveChannels(BaseModel):
    GR: list[LiveChannel]
    BS: list[LiveChannel]
    CS: list[LiveChannel]
    CATV: list[LiveChannel]
    SKY: list[LiveChannel]
    BS4K: list[LiveChannel]

# ***** 放送中/放送予定の番組 *****

class Program(PydanticModel):
    id: str
    channel_id: str
    network_id: int
    service_id: int
    event_id: int
    title: str
    description: str
    detail: dict[str, str]
    start_time: datetime
    end_time: datetime
    duration: float
    is_free: bool
    genres: list[Genre]
    video_type: str | None
    video_codec: str | None
    video_resolution: str | None
    primary_audio_type: str
    primary_audio_language: str
    primary_audio_sampling_rate: str
    secondary_audio_type: str | None
    secondary_audio_language: str | None
    secondary_audio_sampling_rate: str | None

class Programs(BaseModel):
    total: int
    programs: list[Program]

class Genre(TypedDict):
    major: str
    middle: str

# ***** 番組表 *****

class TimeTable(BaseModel):
    # チャンネルごとの番組リスト
    channels: list[TimeTableChannel]
    # 番組データの有効範囲 (日付セレクター用)
    date_range: TimeTableDateRange

class TimeTableDateRange(BaseModel):
    # 番組データの最も早い日時
    earliest: datetime
    # 番組データの最も遅い日時
    latest: datetime

class TimeTableChannel(BaseModel):
    # チャンネル情報
    channel: Channel
    # 番組リスト
    programs: list[TimeTableProgram]
    # サブチャンネルのリスト (8時間ルールに該当しないサブチャンネルのみ)
    ## 同一 TS 内のサブチャンネルが1日あたり8時間以上放送されている場合、
    ## そのサブチャンネルは独立したチャンネル列として表示され、このフィールドには含まれない
    subchannels: list[TimeTableSubchannel] | None = None

class TimeTableSubchannel(BaseModel):
    # サブチャンネルのチャンネル情報
    channel: Channel
    # サブチャンネルの番組リスト
    programs: list[TimeTableProgram]

class TimeTableProgram(Program):
    # 予約情報 (EDCB バックエンド時かつ予約がある場合のみ設定)
    reservation: TimeTableProgramReservation | None = None

class TimeTableProgramReservation(BaseModel):
    # 録画予約 ID
    id: int
    # 予約状態: 予約済み / 録画中 / 無効
    status: Literal['Reserved', 'Recording', 'Disabled']
    # 実際に録画可能かどうか: 全編録画可能 / チューナー不足のため部分的にのみ録画可能 (一部録画できない) / チューナー不足のため全編録画不可能
    # ref: https://github.com/xtne6f/EDCB/blob/work-plus-s-240212/Common/CommonDef.h#L32-L34
    # ref: https://github.com/xtne6f/EDCB/blob/work-plus-s-240212/Common/StructDef.h#L62
    recording_availability: Literal['Full', 'Partial', 'Unavailable']

# ***** 録画ファイル *****

class RecordedVideo(PydanticModel):
    # デフォルト値は録画番組からメタデータを取得する処理向け
    id: int = -1  # メタデータ取得時は ID が定まらないため -1 を設定
    status: Literal['Recording', 'Recorded', 'AnalysisFailed']
    file_path: str
    file_hash: str
    file_size: int
    file_created_at: datetime
    file_modified_at: datetime
    recording_start_time: datetime | None
    recording_end_time: datetime | None
    duration: float
    container_format: Literal['MPEG-TS', 'MPEG-4', 'MMT/TLV']
    video_codec: Literal['MPEG-2', 'H.264', 'H.265']
    video_codec_profile: Literal['High', 'High 10', 'Main', 'Main 10', 'Baseline', 'Constrained Baseline']
    video_scan_type: Literal['Interlaced', 'Progressive']
    video_frame_rate: float
    video_resolution_width: int
    video_resolution_height: int
    has_video_stream_changes: bool = False
    packet_drop_count: int | None = None
    packet_error_count: int | None = None
    packet_scramble_count: int | None = None
    primary_audio_codec: Literal['AAC-LC']
    primary_audio_channel: Literal['Monaural', 'Stereo', '3ch', '4ch', '5ch', '5.1ch', '6.1ch', '7.1ch', '10.2ch', '22.2ch']
    primary_audio_sampling_rate: int
    secondary_audio_codec: Literal['AAC-LC'] | None = None
    secondary_audio_channel: Literal['Monaural', 'Stereo', '3ch', '4ch', '5ch', '5.1ch', '6.1ch', '7.1ch', '10.2ch', '22.2ch'] | None = None
    secondary_audio_sampling_rate: int | None = None
    cm_sections: list[CMSection] | None = None
    thumbnail_info: ThumbnailInfo | None = None
    created_at: datetime
    updated_at: datetime

class KeyFrame(TypedDict):
    offset: int
    dts: int

class SegmentMapEntry(TypedDict):
    sequence_index: int
    source_file_position: int
    source_start_dts: int

class CMSection(TypedDict):
    start_time: float
    end_time: float

class ThumbnailInfo(TypedDict):
    version: int
    representative: ThumbnailImageInfo
    tile: ThumbnailTileInfo

class ThumbnailImageInfo(TypedDict):
    format: Literal['WebP']
    width: int
    height: int

class ThumbnailTileInfo(TypedDict):
    format: Literal['WebP']
    image_width: int
    image_height: int
    tile_width: int
    tile_height: int
    total_tiles: int
    column_count: int
    row_count: int
    interval_sec: float

# ***** 録画番組 *****

class RecordedProgram(PydanticModel):
    # デフォルト値は録画番組からメタデータを取得する処理向け
    id: int = -1  # メタデータ取得時は ID が定まらないため -1 を設定
    recorded_video: RecordedVideo
    recording_start_margin: float = 0.0  # 取得できなかった場合のデフォルト値
    recording_end_margin: float = 0.0  # 取得できなかった場合のデフォルト値
    is_partially_recorded: bool = False
    channel: Channel | None = None  # MPEG-TS 形式かつ SDT の解析に成功した場合のみセット
    network_id: int | None = None  # MPEG-TS 形式かつ SDT の解析に成功した場合のみセット
    service_id: int | None = None  # MPEG-TS 形式かつ SDT の解析に成功した場合のみセット
    event_id: int | None = None  # MPEG-TS 形式かつ EIT の解析に成功した場合のみセット
    series_id: int | None = None  # 番組タイトル解析に成功し、かつシリーズが存在する場合のみセット
    series_broadcast_period_id: int | None = None  # 番組タイトル解析に成功し、かつシリーズが存在する場合のみセット
    title: str
    series_title: str | None = None  # 番組タイトル解析に成功した場合のみセット
    episode_number: str | None = None  # 番組タイトル解析に成功した場合のみセット
    subtitle: str | None = None  # 番組タイトル解析に成功した場合のみセット
    bangumi_subject_id: int | None = None  # Bangumi 条目との照合に成功した場合のみセット
    bangumi_episode_id: int | None = None  # Bangumi エピソードとの照合に成功した場合のみセット
    is_series_manually_edited: bool = False  # 手動でシリーズ割り当てを編集した場合に True
    description: str = '番組概要を取得できませんでした。'
    detail: dict[str, str] = {}
    start_time: datetime
    end_time: datetime
    duration: float
    is_free: bool = True
    genres: list[Genre] = []
    primary_audio_type: str = '2/0モード(ステレオ)'
    primary_audio_language: str = '日本語'
    secondary_audio_type: str | None = None
    secondary_audio_language: str | None = None
    created_at: datetime
    updated_at: datetime

class RecordedVideoAvailableChannel(BaseModel):
    """ 1つの録画 TS ファイルに多重化されている、選択可能なチャンネル情報 """
    service_id: int
    channel_name: str
    network_id: int
    transport_stream_id: int | None
    channel_type: str

class RecordedPrograms(BaseModel):
    total: int
    recorded_programs: list[RecordedProgram]

# 録画時のドロップ・エラー・スクランブルの詳細 (録画ファイルと同じフォルダの .err ファイルから取得する)
class RecordingErrors(BaseModel):
    # .err ファイルが見つかり、読み取れたかどうか (False の場合、以降の値はすべて 0 / None / 空になる)
    has_error_log: bool
    # 全 PID のドロップ数の合計
    drop_count: int
    # 全 PID のエラーパケット数の合計 (EDCB の .err には記録されないため、不明な場合は None)
    error_count: int | None
    # 全 PID のスクランブルパケット数の合計
    scramble_count: int
    # 同期バイトを見失って読み飛ばしたバイト数 (KonomiTV が出力した .err 以外では None)
    resync_skipped_bytes: int | None
    # PID ごとの内訳 (PID の昇順)
    pids: list[RecordingErrorsPID]

class RecordingErrorsPID(BaseModel):
    # PID
    pid: int
    # 受信したパケットの総数
    total: int
    # 連続性指標の不連続から検出したドロップ数
    drop: int
    # スクランブルが解除されていなかったパケット数
    scramble: int
    # ストリームの説明 (例: "MPEG2 VIDEO", "ECM"。記録されていない場合は空文字列)
    description: str

class OfflineVideoStreamMetadata(BaseModel):
    # 保存対象の録画番組 ID
    video_id: int
    # DB 再構築後に同じ ID の別録画と取り違えないための録画ファイルハッシュ
    file_hash: str
    # -10bit や -24fps を含む実際の API 画質名 (ex: 720p-hevc-10bit-24fps)
    quality: str
    # 保存容量の見積もりとプレイリスト生成に使う録画時間
    duration_seconds: float

# ***** ストレージ情報 *****

class FolderStorageInfo(BaseModel):
    # 同一ディスク上にある録画フォルダのパス一覧 (複数フォルダが同じディスクに存在する場合にまとめて表示するため)
    paths: list[str]
    # ディスクの合計容量 (バイト)
    total_bytes: int
    # ディスクの使用済み容量 (バイト)
    used_bytes: int
    # ディスクの空き容量 (バイト)
    free_bytes: int

class StorageInfo(BaseModel):
    # 録画フォルダのディスクごとのストレージ使用状況 (同一ディスク上のフォルダはまとめて 1 エントリ)
    folders: list[FolderStorageInfo]

# ***** シリーズ *****

class SeriesSummary(PydanticModel):
    id: int
    title: str
    description: str
    genres: list[Genre]
    thumbnail_recorded_program_ids: list[int]
    channel_ids: list[str]
    official_website_url: str | None
    bangumi_subject_id: int | None
    bangumi_subject_name: str | None
    bangumi_subject_name_cn: str | None
    bangumi_subject_summary: str | None
    bangumi_subject_image_url: str | None
    recorded_programs_count: int
    created_at: datetime
    updated_at: datetime

class SeriesSummaryList(BaseModel):
    total: int
    series_list: list[SeriesSummary]

class SeriesListPosition(BaseModel):
    page: int

class OnAirSeries(BaseModel):
    id: int
    title: str
    thumbnail_recorded_program_ids: list[int]
    channel_ids: list[str]
    recorded_episodes_count: int
    missing_episodes_count: int
    partially_recorded_episodes_count: int
    weekday: Annotated[int, Field(ge=0, le=6)]
    broadcast_time: str
    latest_broadcast_at: datetime

class OnAirSeriesList(BaseModel):
    series_list: list[OnAirSeries]

class Series(PydanticModel):
    id: int
    title: str
    description: str
    genres: list[Genre]
    bangumi_subject_id: int | None
    bangumi_subject_name: str | None
    bangumi_subject_name_cn: str | None
    bangumi_subject_summary: str | None
    bangumi_subject_image_url: str | None
    broadcast_periods: list[SeriesBroadcastPeriod]
    created_at: datetime
    updated_at: datetime

class SeriesList(BaseModel):
    total: int
    series_list: list[Series]

class SeriesBroadcastPeriod(PydanticModel):
    channel: Channel
    start_date: date
    end_date: date
    recorded_programs: list[RecordedProgram]

class SeriesUpdateRequest(BaseModel):
    """ シリーズ更新リクエスト """
    title: Annotated[str, Field(description='変更後のシリーズタイトル。')]

class SeriesCreateRequest(BaseModel):
    """ シリーズ作成リクエスト """
    title: Annotated[str, Field(description='シリーズのタイトル。')]

# ***** ユーザー *****

class User(PydanticModel):
    id: int
    name: str
    is_admin: bool
    niconico_user_id: int | None
    niconico_user_name: str | None
    niconico_user_premium: bool | None
    bangumi_user_id: int | None
    bangumi_user_name: str | None
    bangumi_user_nickname: str | None
    bangumi_user_avatar_url: str | None
    twitter_accounts: list[TwitterAccount]  # 追加カラム
    bluesky_accounts: list[BlueskyAccount]  # 追加カラム
    account_links: list[AccountLink]  # 追加カラム
    created_at: datetime
    updated_at: datetime

class AccountLink(PydanticModel):
    id: int
    twitter_account: TwitterAccount
    bluesky_account: BlueskyAccount
    created_at: datetime
    updated_at: datetime

class Users(RootModel[list[User]]):
    pass

# ***** 視聴履歴 *****

class WatchedHistory(BaseModel):
    items: list[WatchedHistoryItem]

class WatchedHistoryItem(BaseModel):
    video_id: int
    last_playback_position: Annotated[float, Field(ge=0)]
    created_at: Annotated[float, Field(gt=0)]
    updated_at: Annotated[float, Field(gt=0)]

# ***** 端末ペアリング (OAuth 2.0 Device Authorization Grant 相当) *****

class DeviceAuthCreateRequest(BaseModel):
    device_name: Annotated[str, Field(min_length=1, max_length=100)]

class DeviceAuthRequest(BaseModel):
    device_code: str
    user_code: str
    verification_url: str
    expires_in: int
    interval: int

class DeviceAuthApprovalRequest(BaseModel):
    user_code: Annotated[str, Field(min_length=8, max_length=8)]

class DeviceAuthTokenRequest(BaseModel):
    device_code: Annotated[str, Field(min_length=32, max_length=100)]

# ***** Twitter / Bluesky 連携 *****

class TwitterAccount(PydanticModel):
    id: int
    name: str
    screen_name: str
    icon_url: str
    created_at: datetime
    updated_at: datetime

class BlueskyAccount(PydanticModel):
    id: int
    did: str
    handle: str
    name: str
    icon_url: str
    created_at: datetime
    updated_at: datetime

# ***** キャプチャ *****

class Captures(BaseModel):
    """キャプチャ一覧レスポンスを表すスキーマ"""
    # キャプチャの総数
    total: int
    # キャプチャのリスト (ページネーション適用後)
    captures: list[Capture]

class Capture(BaseModel):
    """キャプチャ画像のメタデータを表すスキーマ"""
    # ファイル名 (拡張子含む)
    filename: str
    # ファイルサイズ (バイト)
    file_size: int
    # ファイルの最終更新日時 (= キャプチャ撮影日時の近似値)
    file_modified_at: datetime
    # MIME タイプ (image/jpeg or image/png)
    mime_type: Literal['image/jpeg', 'image/png']
    # 画像の幅 (ピクセル)
    image_width: int
    # 画像の高さ (ピクセル)
    image_height: int
    # EXIF XPComment から抽出したキャプチャメタデータ (EXIF がない場合は None)
    capture_metadata: CaptureMetadata | None = None

class CaptureMetadata(BaseModel):
    """EXIF XPComment に格納されたキャプチャメタデータのスキーマ (クライアント側の ICaptureExifData に対応)"""
    # キャプチャの撮影時刻 (ISO8601 フォーマット)
    captured_at: str
    # 番組開始時刻から換算したキャプチャ位置 (秒)
    captured_playback_position: float
    # チャンネルの network_id
    network_id: int
    # チャンネルの service_id
    service_id: int
    # 番組の event_id
    event_id: int
    # 番組名
    title: str
    # 番組概要
    description: str
    # 番組開始時刻 (ISO8601 フォーマット)
    start_time: str
    # 番組終了時刻 (ISO8601 フォーマット)
    end_time: str
    # 番組長 (秒)
    duration: float
    # 字幕のテキスト (字幕が表示されていなかった場合は None)
    caption_text: str | None = None
    # キャプチャに字幕が合成されているかどうか
    is_caption_composited: bool
    # キャプチャにコメントが合成されているかどうか
    is_comment_composited: bool

# ***** キャプチャフォルダ *****

class CaptureFolders(BaseModel):
    """キャプチャフォルダ一覧レスポンスを表すスキーマ"""
    # フォルダの総数
    total: int
    # フォルダのリスト
    folders: list[CaptureFolder]

class CaptureFolder(BaseModel):
    """キャプチャフォルダ情報を表すスキーマ"""
    # フォルダ ID
    id: int
    # フォルダ名
    name: str
    # フォルダの表示順序
    sort_order: int
    # フォルダ内のキャプチャ数 (動的に算出)
    capture_count: int = 0
    # 作成日時
    created_at: datetime
    # 更新日時
    updated_at: datetime

class CaptureFolderCreateRequest(BaseModel):
    """キャプチャフォルダ作成リクエストを表すスキーマ"""
    # フォルダ名
    name: str

class CaptureFolderUpdateRequest(BaseModel):
    """キャプチャフォルダ更新リクエストを表すスキーマ"""
    # フォルダ名 (変更する場合のみ指定)
    name: str | None = None
    # 表示順序 (変更する場合のみ指定)
    sort_order: int | None = None

class CaptureBookmarkRequest(BaseModel):
    """キャプチャブックマーク追加/削除リクエストを表すスキーマ"""
    # 対象のキャプチャ画像のファイル名リスト (複数一括操作に対応)
    filenames: list[str]

# モデルに関連しない API リクエストの構造を表す Pydantic モデル
## リクエストボティの JSON 構造と一致する

# ***** 録画予約 *****

# 録画予約を追加する
class ReservationAddRequest(BaseModel):
    # 録画予約を追加する番組の ID (NID32736-SID1024-EID65535 の形式)
    program_id: str
    # 録画設定
    record_settings: RecordSettings
    # DB に番組が存在しない場合に使う補助番組情報
    program: ReservationAddProgram | None = None

# 録画予約追加時に補助入力として渡す番組情報
## DB に未反映で EIT[p/f] にのみ番組情報が存在する番組を予約できるようにするため、
## EDCB への予約投入に必要な最小項目だけを定義している
class ReservationAddProgram(BaseModel):
    # 録画予約を追加する番組の ID (NID32736-SID1024-EID65535 の形式)
    id: str
    # 録画予約を追加する番組のチャンネル ID
    channel_id: str
    # ネットワーク ID (ONID)
    network_id: int
    # サービス ID (SID)
    service_id: int
    # イベント ID (EID)
    event_id: int
    # 番組名
    title: str
    # 番組開始時刻
    start_time: datetime
    # 番組の長さ (秒)
    duration: float

# 録画予約を変更する
class ReservationUpdateRequest(BaseModel):
    # 録画設定
    record_settings: RecordSettings

# キーワード自動予約条件を追加する
class ReservationConditionAddRequest(BaseModel):
    # 番組検索条件
    program_search_condition: ProgramSearchCondition
    # 録画設定
    record_settings: RecordSettings

# キーワード自動予約条件を変更する
## 内容は ReservationConditionAddRequest と同じ (録画予約 ID はパスパラメータから取得するため不要)
class ReservationConditionUpdateRequest(BaseModel):
    # 番組検索条件
    program_search_condition: ProgramSearchCondition
    # 録画設定
    record_settings: RecordSettings

# シーズンアニメからキーワード自動予約条件をまとめて作成する
class SeasonalAnimeRulesRegisterRequest(BaseModel):
    # 予約する作品
    animes: Annotated[list[SeasonalAnimeRuleRegisterItem], Field(min_length=1)]
    # 録画するチャンネルの候補のリスト (全作品に共通) / None の場合は全てのチャンネルが候補
    service_ranges: list[ProgramSearchConditionService] | None = None
    # 録画設定 (全作品に共通)
    record_settings: RecordSettings

# キーワード自動予約条件を作成するシーズンアニメ
class SeasonalAnimeRuleRegisterItem(BaseModel):
    # Bangumi の条目 ID
    bangumi_subject_id: int
    # 検索キーワード
    ## 空のキーワードはすべてのアニメに一致してしまうため許可しない
    keyword: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    # 録画する放送種別
    ## All 以外の場合は、その放送種別 (Auto は地上波・BS・CS など) の中で最初に放送されるチャンネルだけを録画する
    channel_type: Literal['Auto', 'GR', 'BS', 'CS', 'All'] = 'Auto'

# シーズンアニメの最初の放送を番組表から検索するリクエスト
class SeasonalAnimeBroadcastsSearchRequest(BaseModel):
    # Bangumi の条目 ID
    bangumi_subject_id: int
    # 検索キーワード
    keyword: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    # 録画するチャンネルの候補のリスト / None の場合は全てのチャンネルが候補
    service_ranges: list[ProgramSearchConditionService] | None = None

# ***** ユーザー *****

class UserCreateRequest(BaseModel):
    username: str
    password: str

class UserUpdateRequest(BaseModel):
    username: str | None = None
    password: str | None = None

class UserUpdateRequestForAdmin(BaseModel):
    is_admin: bool | None = None

class AccountLinkCreateRequest(BaseModel):
    twitter_account_id: int
    bluesky_account_id: int

# ***** Twitter 連携 *****

class TwitterCookieAuthRequest(BaseModel):
    cookies_txt: str
    browser_info: BrowserEnvironmentInfoRequest | None = None

class BrowserEnvironmentInfoRequest(BaseModel):
    user_agent_data: BrowserEnvironmentUserAgentData
    navigator_platform: str
    locale: str
    timezone: str

class BrowserEnvironmentInfo(TypedDict):
    http_headers: BrowserEnvironmentHTTPHeaders  # /api/twitter/auth の HTTP リクエストヘッダーから抽出した情報
    user_agent_data: BrowserEnvironmentUserAgentData
    navigator_platform: str
    locale: str
    timezone: str

class BrowserEnvironmentHTTPHeaders(TypedDict):
    user_agent: str | None
    accept_language: str | None
    accept_languages: list[str]
    sec_ch_ua: str | None
    sec_ch_ua_mobile: str | None
    sec_ch_ua_platform: str | None

class BrowserEnvironmentUserAgentData(TypedDict):
    platform: str
    platform_version: str
    architecture: str
    bitness: str
    mobile: bool
    model: str
    wow64: bool

class BlueskyAuthRequest(BaseModel):
    handle: str
    app_password: str

# モデルに関連しない API レスポンスの構造を表す Pydantic モデル
## レスポンスボディの JSON 構造と一致する

# ***** ライブストリーム *****

class LiveStreamStatus(BaseModel):
    status: Literal['Offline', 'Standby', 'ONAir', 'Idling', 'Restart']
    detail: str
    started_at: float
    updated_at: float
    client_count: int

class LiveStreamStatuses(BaseModel):
    Restart: dict[str, LiveStreamStatus]
    Idling: dict[str, LiveStreamStatus]
    ONAir: dict[str, LiveStreamStatus]
    Standby: dict[str, LiveStreamStatus]
    Offline: dict[str, LiveStreamStatus]

# ***** 録画予約 *****

# 以下は EDCB の生のデータモデルをフロントエンドが扱いやすいようモダンに整形し、KonomiTV 独自のプロパティを追加したもの
# EDCB の生のデータモデルは数十年に及ぶ歴史的経緯により複雑怪奇であり、そのままでは非常に扱いにくい
# KonomiTV では以下のモデルを API リクエスト/レスポンスに利用し、サーバー側で EDCB の生のデータモデルと相互に変換している

# 録画予約情報
class Reservation(BaseModel):
    # 録画予約 ID
    id: int
    # 録画予約番組の放送チャンネル
    channel: Channel
    # 録画予約番組の情報
    program: Program
    # 録画予約が現在進行中かどうか
    is_recording_in_progress: bool
    # 実際に録画可能かどうか: 全編録画可能 / チューナー不足のため部分的にのみ録画可能 (一部録画できない) / チューナー不足のため全編録画不可能
    # ref: https://github.com/xtne6f/EDCB/blob/work-plus-s-240212/Common/CommonDef.h#L32-L34
    # ref: https://github.com/xtne6f/EDCB/blob/work-plus-s-240212/Common/StructDef.h#L62
    recording_availability: Literal['Full', 'Partial', 'Unavailable']
    # コメント: EPG 予約で自動追加された予約なら "EPG自動予約" と入る
    comment: str
    # この録画予約を生成したキーワード自動予約条件の ID
    ## Mirakurun バックエンドでのみ判別でき、手動予約・EDCB バックエンドの予約では None になる
    ## (EDCB の予約にはどの条件から追加されたかの情報が含まれないため、コメントの "EPG自動予約" で自動予約かどうかのみ判別する)
    reservation_condition_id: int | None = None
    # 録画予定のファイル名
    ## EDCB からのレスポンスでは配列になっているが、大半の場合は 1 つしか入っていないため単一の値としている
    scheduled_recording_file_name: str
    # 想定録画ファイルサイズ (バイト)
    ## EDCB の Bitrate.ini から取得したビットレート情報を基に算出した推定値
    estimated_recording_file_size: int
    # 録画設定
    record_settings: RecordSettings

# 録画予約情報のリスト
class Reservations(BaseModel):
    total: int
    reservations: list[Reservation]

# キーワード自動予約条件
class ReservationCondition(BaseModel):
    id: int
    # このキーワード自動予約条件で登録されている録画予約の数
    reservation_count: int
    # このキーワード自動予約条件がアーカイブされているかどうか
    ## 無効化したルールだけをアーカイブでき、アーカイブしたルールはルール一覧で折りたたんで表示する
    is_archived: bool = False
    # シーズンアニメ一覧から作成したキーワード自動予約条件の場合は、その作品情報と放送シーズン
    seasonal_anime: ReservationConditionSeasonalAnime | None = None
    # 番組検索条件
    program_search_condition: ProgramSearchCondition
    # 録画設定
    record_settings: RecordSettings

# キーワード自動予約条件に紐付くシーズンアニメの情報
class ReservationConditionSeasonalAnime(BaseModel):
    # Bangumi の条目 ID
    bangumi_subject_id: int
    title: str
    image_url: str | None
    # 放送シーズン
    year: int
    season: Literal['Winter', 'Spring', 'Summer', 'Autumn']
    # アーカイブの分類に使うタグ (例: 2027年冬アニメ)
    tag: str
    # 番組表に最初の放送が載るのを待って、録画するチャンネルを自動で決めるかどうか (決定後は False になる)
    is_channel_selection_pending: bool

# キーワード自動予約条件のリスト
class ReservationConditions(BaseModel):
    total: int
    reservation_conditions: list[ReservationCondition]

# 放送シーズン (3 か月) ごとのアニメの一覧
class SeasonalAnimes(BaseModel):
    total: int
    # 放送シーズン
    year: int
    season: Literal['Winter', 'Spring', 'Summer', 'Autumn']
    # アーカイブの分類に使うタグ (例: 2027年冬アニメ)
    tag: str
    # シーズンの初日と最終日
    start_date: date
    end_date: date
    # シーズンが既に終了しているかどうか (終了したシーズンの作品は予約できない)
    is_ended: bool
    animes: list[SeasonalAnime]

# シーズンアニメ
class SeasonalAnime(BaseModel):
    # Bangumi の条目 ID
    bangumi_subject_id: int
    title: str
    image_url: str | None
    # 作品の紹介文 (未登録の場合は空文字列)
    introduction: str
    # 放送開始日 (YYYY-MM-DD) / 未定の場合は None
    air_date: str | None
    # 話数 / 未定の場合は None
    episode_count: int | None
    # 作品名から生成した、EPG の番組名に一致しやすい検索キーワード
    keyword: str
    # この作品から既に作成されているキーワード自動予約条件の ID / まだない場合は None
    reservation_condition_id: int | None = None

# シーズンアニメの登場人物と声優の一覧
class SeasonalAnimeCasts(BaseModel):
    casts: list[SeasonalAnimeCast]

# シーズンアニメの登場人物と声優
class SeasonalAnimeCast(BaseModel):
    character_name: str
    voice_actor_names: list[str]

# シーズンアニメの PV の一覧
class SeasonalAnimeTrailers(BaseModel):
    # PV が見つかった作品だけを含む
    trailers: list[SeasonalAnimeTrailer]

# シーズンアニメの PV
class SeasonalAnimeTrailer(BaseModel):
    # Bangumi の条目 ID
    bangumi_subject_id: int
    # YouTube の動画 ID
    youtube_video_id: str

# シーズンアニメの、現在の番組表に載っている最初の放送の一覧
class SeasonalAnimeBroadcasts(BaseModel):
    # 放送種別ごとの最初の放送 (最も早いものから順に並び、先頭が自動選択で録画されるチャンネルになる)
    broadcasts: list[SeasonalAnimeBroadcast]

# シーズンアニメの最初の放送
class SeasonalAnimeBroadcast(BaseModel):
    channel_type: Literal['GR', 'BS', 'CS', 'CATV', 'SKY', 'BS4K']
    channel_name: str
    program_title: str
    start_time: datetime
    # 第 1 話の放送かどうか
    is_first_episode: bool

# 番組検索条件
class ProgramSearchCondition(BaseModel):
    # 番組検索条件が有効かどうか
    is_enabled: bool = True
    # 検索キーワード
    keyword: str = ''
    # 除外キーワード
    exclude_keyword: str = ''
    # メモ欄
    note: str = ''
    # 番組名のみを検索対象とするかどうか
    is_title_only: bool = False
    # 大文字小文字を区別するかどうか
    is_case_sensitive: bool = False
    # あいまい検索を行うかどうか
    is_fuzzy_search_enabled: bool = False
    # 正規表現検索を行うかどうか
    is_regex_search_enabled: bool = False
    # 検索対象を絞り込むチャンネル範囲のリスト
    ## None を指定すると全てのチャンネルが検索対象になる
    ## 中のチャンネル ID の順序は保証されない
    service_ranges: list[ProgramSearchConditionService] | None = None
    # 検索対象を絞り込むジャンル範囲のリスト
    ## None を指定すると全てのジャンルが検索対象になる
    genre_ranges: list[Genre] | None = None
    # genre_ranges で指定したジャンルを逆に検索対象から除外するかどうか
    is_exclude_genre_ranges: bool = False
    # 検索対象を絞り込む放送日時範囲のリスト
    ## None を指定すると全ての放送日時が検索対象になる
    date_ranges: list[ProgramSearchConditionDate] | None = None
    # date_ranges で指定した放送日時を逆に検索対象から除外するかどうか
    is_exclude_date_ranges: bool = False
    # 番組長で絞り込む最小範囲 (分)
    ## 指定しない場合は None になる
    duration_range_min: Annotated[int, Field(ge=0)] | None = None
    # 番組長で絞り込む最大範囲 (分)
    ## 指定しない場合は None になる
    duration_range_max: Annotated[int, Field(ge=0)] | None = None
    # 番組の放送種別で絞り込む: すべて / 無料のみ / 有料のみ
    broadcast_type: Literal['All', 'FreeOnly', 'PaidOnly'] = 'All'
    # キーワード自動予約で、同じ番組名の既存録画がある予約を無効化するかどうか
    ## EDCB の番組検索ではこの値は参照されず、自動予約登録時のみ使われる
    ## None: 何もしない / SameChannelOnly: 同じチャンネルのみ対象 / AllChannels: 全てのチャンネルを対象
    ## 同じチャンネルのみ対象にする: 同じチャンネルで同名の番組が既に録画されていれば、新しい予約を無効状態で登録する
    ## 全てのチャンネルを対象にする: 任意のチャンネルで同名の番組が既に録画されていれば、新しい予約を無効状態で登録する
    ## 仕様上予約自体を削除してしまうとすぐ再登録されてしまうので、無効状態で登録することで有効になるのを防いでいるらしい
    duplicate_title_check_scope: Literal['None', 'SameChannelOnly', 'AllChannels'] = 'None'
    # キーワード自動予約で既存録画を探す対象期間 (日単位)
    duplicate_title_check_period_days: Annotated[int, Field(ge=0)] = 6

# 番組検索条件のチャンネル
## KonomiTV 的にはネットワーク ID とサービス ID があればチャンネルを特定できるのだが、
## EDCB はこれらに加えてトランスポートストリーム ID も必要なため、トランスポートストリーム ID も含めている
## 通常の Channel モデルだと API リクエスト時に余計な情報を送らなければならなくため、必要な情報だけを抜き出したモデルを使っている
## チャンネル名などはこれらの ID を元に別途フロントエンド側で取得してもらう想定
class ProgramSearchConditionService(BaseModel):
    # ネットワーク ID
    network_id: int
    # トランスポートストリーム ID
    transport_stream_id: int
    # サービス ID
    service_id: int

# 番組検索条件の日付
class ProgramSearchConditionDate(BaseModel):
    # 検索開始曜日 (0: 日曜日, 1: 月曜日, 2: 火曜日, 3: 水曜日, 4: 木曜日, 5: 金曜日, 6: 土曜日)
    ## 文字列にした方がわかりやすいとも思ったが、day.js が数値で曜日を扱うため数値で統一する
    start_day_of_week: Annotated[int, Field(ge=0, le=6)]
    # 検索開始時刻 (時)
    start_hour: Annotated[int, Field(ge=0, le=23)]
    # 検索開始時刻 (分)
    start_minute: Annotated[int, Field(ge=0, le=59)]
    # 検索終了曜日 (0: 日曜日, 1: 月曜日, 2: 火曜日, 3: 水曜日, 4: 木曜日, 5: 金曜日, 6: 土曜日)
    ## 文字列にした方がわかりやすいとも思ったが、day.js が数値で曜日を扱うため数値で統一する
    end_day_of_week: Annotated[int, Field(ge=0, le=6)]
    # 検索終了時刻 (時)
    end_hour: Annotated[int, Field(ge=0, le=23)]
    # 検索終了時刻 (分)
    end_minute: Annotated[int, Field(ge=0, le=59)]

# 録画設定
## 現実的にほとんど使わないため UI からは設定できない値も含まれる (録画設定変更時に意図せず設定値が抜け落ちることは避けたい)
class RecordSettings(BaseModel):
    # 録画予約が有効かどうか
    is_enabled: bool = True
    # 録画予約の優先度: 1 ~ 5 の数値で数値が大きいほど優先度が高い
    priority: Annotated[int, Field(ge=1, le=5)] = 3
    # 保存先の録画フォルダのパスのリスト
    ## 空リストにするとデフォルトの録画フォルダに保存される
    ## UI 上では単一の録画フォルダしか指定できない (複数のフォルダに同じ内容を保存するユースケースが皆無なため)
    recording_folders: list[RecordingFolder] = []
    # 録画開始マージン (秒) / デフォルト設定に従う場合は None
    recording_start_margin: int | None = None
    # 録画終了マージン (秒) / デフォルト設定に従う場合は None
    recording_end_margin: int | None = None
    # 録画モード: 全サービス / 全サービス (デコードなし) / 指定サービスのみ / 指定サービスのみ (デコードなし) / 視聴
    ## 通常の用途では「指定サービスのみ」以外はまず使わない
    ## UI 上では非表示 (新規追加時は「指定サービスのみ」で固定)
    ## ref: https://github.com/xtne6f/EDCB/blob/work-plus-s-240212/Common/CommonDef.h#L26-L30
    ## ref: https://github.com/xtne6f/EDCB/blob/work-plus-s-240212/Document/Readme_Mod.txt#L264-L266
    recording_mode: Literal['AllServices', 'AllServicesWithoutDecoding', 'SpecifiedService', 'SpecifiedServiceWithoutDecoding', 'View'] = 'SpecifiedService'
    # 字幕データを録画するかどうか (Default のとき、デフォルト設定に従う)
    caption_recording_mode: Literal['Default', 'Enable', 'Disable'] = 'Default'
    # データ放送を録画するかどうか (Default のとき、デフォルト設定に従う)
    data_broadcasting_recording_mode: Literal['Default', 'Enable', 'Disable'] = 'Default'
    # 録画後動作モード: デフォルト設定に従う / 何もしない / スタンバイ / スタンバイ (復帰後再起動) / 休止 / 休止 (復帰後再起動) / シャットダウン
    post_recording_mode: Literal['Default', 'Nothing', 'Standby', 'StandbyAndReboot', 'Suspend', 'SuspendAndReboot', 'Shutdown'] = 'Default'
    # 録画後に実行する bat ファイルのパス / 指定しない場合は None
    post_recording_bat_file_path: str | None = None
    # イベントリレーの追従を行うかどうか
    ## UI 上では非表示 (新規追加時は True で固定)
    is_event_relay_follow_enabled: bool = True
    # 「ぴったり録画」(録画マージンののりしろを残さず本編のみを正確に録画する？) を行うかどうか
    ## 番組は EPG 上の開始時刻よりも早く放送開始することがあるため、基本推奨されないらしい
    ## UI 上では非表示 (新規追加時は False で固定)
    is_exact_recording_enabled: bool = False
    # 録画対象のチャンネルにワンセグ放送が含まれる場合、ワンセグ放送を別ファイルに同時録画するかどうか
    ## UI 上では非表示 (新規追加時は False で固定)
    is_oneseg_separate_output_enabled: bool = False
    # 同一チャンネルで時間的に隣接した録画予約がある場合に、それらを同一の録画ファイルに続けて出力するかどうか
    ## UI 上では非表示 (新規追加時は False で固定)
    is_sequential_recording_in_single_file_enabled: bool = False
    # チューナーを強制指定する際のチューナー ID / 自動選択の場合は None
    # UI 上では非表示 (新規追加時は None で固定)
    forced_tuner_id: Annotated[int, Field(ge=0)] | None = None

# 録画フォルダ
class RecordingFolder(BaseModel):
    # 録画フォルダのパス
    recording_folder_path: str
    # 録画ファイル名テンプレート: RecName_Macro.dll によるファイル名テンプレートの文字列
    ## None のとき、RecName_Macro.dll のデフォルト設定に従う
    recording_file_name_template: str | None = None
    # ワンセグ放送を別ファイルに同時録画する場合の録画フォルダかどうか
    is_oneseg_separate_recording_folder: bool = False

# 録画設定プリセット一覧
class RecordSettingsPresets(BaseModel):
    # グローバルデフォルト値
    global_defaults: RecordSettingsGlobalDefaults
    # プリセット一覧 (ID=0 のデフォルトプリセットを含む)
    presets: list[RecordSettingsPreset]

# 録画設定プリセット
class RecordSettingsPreset(BaseModel):
    # プリセット ID (0 がデフォルトプリセット)
    id: int
    # プリセット名
    name: str
    # このプリセットの録画設定
    record_settings: RecordSettings

# 録画設定のグローバルデフォルト値
## EpgTimerSrv.ini の [SET] セクションから取得した、各設定の「デフォルト設定を使う」選択時に適用される実際の値
class RecordSettingsGlobalDefaults(BaseModel):
    # グローバルデフォルトの録画開始マージン (秒)
    recording_start_margin: int
    # グローバルデフォルトの録画終了マージン (秒)
    recording_end_margin: int
    # 字幕データ録画のグローバルデフォルト
    caption_recording_mode: Literal['Enable', 'Disable']
    # データ放送録画のグローバルデフォルト
    data_broadcasting_recording_mode: Literal['Enable', 'Disable']
    # 録画後動作のグローバルデフォルト
    post_recording_mode: Literal['Nothing', 'Standby', 'StandbyAndReboot', 'Suspend', 'SuspendAndReboot', 'Shutdown']

# ***** データ放送 *****

class DataBroadcastingInternetStatus(BaseModel):
    success: bool
    ip_address: str | None
    response_time_milliseconds: int | None

# ***** ニコニコ実況連携 *****

class JikkyoWebSocketInfo(BaseModel):
    # 視聴セッション維持用 WebSocket API の URL (NX-Jikkyo)
    watch_session_url: str | None
    # 視聴セッション維持用 WebSocket API の URL (ニコニコ生放送)
    nicolive_watch_session_url: str | None = None
    # 視聴セッション維持用 WebSocket API のエラー情報 (ニコニコ生放送)
    nicolive_watch_session_error: str | None = None
    # コメント受信用 WebSocket API の URL (NX-Jikkyo)
    comment_session_url: str | None
    # 現在は NX-Jikkyo のみ存在するニコニコ実況チャンネルかどうか
    is_nxjikkyo_exclusive: bool

class JikkyoComment(BaseModel):
    time: float
    type: Literal['top', 'right', 'bottom']
    size: Literal['big', 'medium', 'small']
    color: str
    author: str
    text: str

class JikkyoComments(BaseModel):
    is_success: bool
    comments: list[JikkyoComment]
    detail: str

class ThirdpartyAuthURL(BaseModel):
    authorization_url: str

# ***** Bangumi 連携 *****

class BangumiAuthRequest(BaseModel):
    access_token: Annotated[str, Field(min_length=1, max_length=512)]

class BangumiPlaybackProgressRequest(BaseModel):
    playback_position: Annotated[float, Field(ge=0)]
    duration: Annotated[float, Field(gt=0)]

# ***** Twitter 連携 *****

class Tweet(BaseModel):
    source: Literal['Twitter', 'Bluesky']
    id: str
    created_at: datetime
    user: TweetUser
    text: str
    lang: str
    via: str
    image_urls: list[str] | None
    movie_url: str | None
    retweet_count: int
    retweeted: bool
    favorite_count: int
    favorited: bool
    retweeted_tweet: Tweet | None
    quoted_tweet: Tweet | None

class TweetUser(BaseModel):
    source: Literal['Twitter', 'Bluesky']
    id: str
    name: str
    screen_name: str
    icon_url: str

class TwitterAPIResult(BaseModel):
    is_success: bool
    detail: str

class PostTweetResult(TwitterAPIResult):
    tweet_url: str
    tweet_id: str | None = None
    post_uri: str | None = None
    post_cid: str | None = None

class TimelineLoadMoreCursor(BaseModel):
    cursor_type: Literal['Older', 'Gap', 'ShowMore']
    cursor_id: str
    entry_id: str | None
    upper_created_at: datetime | None
    lower_created_at: datetime | None

class TimelineTweetsResult(TwitterAPIResult):
    tweets: list[Tweet]
    newer_cursor_id: str | None
    load_more_cursors: list[TimelineLoadMoreCursor]
    is_cursor_consumed: bool

class TwitterGraphQLAPIEndpointInfo(BaseModel):
    method: Literal['GET', 'POST']
    query_id: str
    endpoint: str
    features: dict[str, bool] | None

    @computed_field
    @property
    def path(self) -> str:
        return f'/i/api/graphql/{self.query_id}/{self.endpoint}'

# ***** ユーザー *****

class UserAccessToken(BaseModel):
    access_token: str
    token_type: str

# ***** バージョン情報 *****

class VersionInformation(BaseModel):
    version: str
    latest_version: str | None
    environment: Literal['Windows', 'Linux', 'Linux-Docker', 'Linux-ARM']
    backend: Literal['EDCB', 'Mirakurun']
    encoder: Literal['FFmpeg', 'QSVEncC', 'NVEncC', 'VCEEncC', 'rkmppenc']

# ***** エンコードキュー *****

# エンコーダーの種別の型定義
EncoderType = Literal['FFmpeg', 'QSVEncC', 'NVEncC', 'VCEEncC', 'rkmppenc']

# 出力コンテナ形式の型定義
OutputFormatType = Literal['MP4', 'MKV', 'WebM']

# CM 処理モードの型定義
CMProcessingType = Literal['None', 'Remove', 'SeparateOutput']

# エンコードタスクのステータスの型定義
EncodingTaskStatusType = Literal['Pending', 'Encoding', 'Completed', 'Failed', 'Cancelled']

class EncodingTaskResponse(BaseModel):
    """エンコードタスクの状態を表すレスポンススキーマ"""
    # タスク ID
    id: int
    # エンコード元の録画 TS ファイルパス
    source_file_path: str
    # エンコード後の出力ファイルパス (本編)
    output_file_path: str
    # CM 分離出力時の CM ファイルパス (SeparateOutput 時のみ使用)
    cm_output_file_path: str
    # 関連する RecordedVideo の ID (null 許容)
    recorded_video_id: int | None
    # 使用するエンコーダーの種別
    encoder_type: EncoderType
    # 出力コンテナ形式
    output_format: OutputFormatType
    # 出力映像コーデック
    video_codec: Literal['H.264', 'H.265']
    # エンコーダー固有のプリセット名
    quality_preset: str
    # 映像ビットレート
    video_bitrate: str
    # 音声ビットレート
    audio_bitrate: str
    # CM 処理モード
    cm_processing: CMProcessingType
    # CM 区間に適用する映像ビットレート (SeparateOutput 時に使用)
    cm_video_bitrate: str
    # エンコードタスクのステータス
    status: EncodingTaskStatusType
    # タスクの優先度
    priority: int
    # エンコード進捗率 (0.0 ~ 100.0)
    progress: float
    # 失敗時のエラーメッセージ
    fail_reason: str
    # タスクがキューに追加された日時
    added_at: datetime
    # エンコードが開始された日時
    encoding_started_at: datetime | None
    # エンコードが完了/失敗した日時
    encoding_finished_at: datetime | None

class EncodingTaskListResponse(BaseModel):
    """エンコードタスク一覧のレスポンススキーマ"""
    total: int
    encoding_tasks: list[EncodingTaskResponse]

class EncodingTaskAddRequest(BaseModel):
    """
    エンコードタスク追加のリクエストスキーマ。
    profile_name が指定された場合はサーバー設定のエンコードプロファイルから設定値を読み込む。
    個別のパラメータが指定された場合はプロファイルの値を上書きする。
    """
    # エンコード対象の RecordedVideo の ID
    recorded_video_id: int
    # 使用するエンコードプロファイル名 (サーバー設定で定義されたプロファイルから選択)
    # 省略時はサーバー設定のデフォルトプロファイルが使用される
    profile_name: Annotated[str | None, Field(default=None)]
    # 使用するエンコーダーの種別 (プロファイルの値を上書きする場合に指定)
    encoder_type: Annotated[EncoderType | None, Field(default=None)]
    # 出力コンテナ形式 (プロファイルの値を上書きする場合に指定)
    output_format: Annotated[OutputFormatType | None, Field(default=None)]
    # 出力映像コーデック (プロファイルの値を上書きする場合に指定)
    video_codec: Annotated[Literal['H.264', 'H.265'] | None, Field(default=None)]
    # エンコーダー固有のプリセット名 (プロファイルの値を上書きする場合に指定)
    quality_preset: Annotated[str | None, Field(default=None)]
    # 映像ビットレート (プロファイルの値を上書きする場合に指定)
    video_bitrate: Annotated[str | None, Field(default=None)]
    # 音声ビットレート (プロファイルの値を上書きする場合に指定)
    audio_bitrate: Annotated[str | None, Field(default=None)]
    # CM 処理モード (プロファイルの値を上書きする場合に指定)
    cm_processing: Annotated[CMProcessingType | None, Field(default=None)]
    # CM 区間に適用する映像ビットレート (プロファイルの値を上書きする場合に指定)
    cm_video_bitrate: Annotated[str | None, Field(default=None)]
    # タスクの優先度
    priority: Annotated[int, Field(default=0)]

class EncodingTaskUpdateRequest(BaseModel):
    """エンコードタスク更新のリクエストスキーマ"""
    # タスクの優先度 (変更する場合のみ指定)
    priority: int | None = None
    # ステータス変更 (キャンセルのみ許可)
    status: Literal['Cancelled'] | None = None

# ***** 録画ファイルのバックアップ・同期 *****

class RecordingBackup(BaseModel):
    """録画ファイルを 1 つのバックアップ先へアップロードした状況"""
    id: int
    # バックアップ先の名前 (config.yaml の backup.targets[].name)
    target_name: str
    # バックアップ元の録画ファイル (ローカルから削除済みの場合は None)
    recorded_video_id: int | None
    file_path: str
    file_size: int
    # バックアップ先でのファイルのパス (WebDAV の URL パス、または S3 のオブジェクトキー)
    remote_path: str
    status: Literal['Uploading', 'Completed', 'Failed']
    attempt_count: int
    error_message: str | None
    next_retry_at: datetime | None
    uploaded_at: datetime | None
    created_at: datetime
    updated_at: datetime

class RecordingBackups(BaseModel):
    """録画ファイルのアップロード状況の一覧"""
    total: int
    recording_backups: list[RecordingBackup]

class RecordingBackupCleanupCandidates(BaseModel):
    """「今すぐバックアップ」で削除できる、バックアップ済みの古い録画番組の一覧"""
    # 削除の対象とする、番組の放送開始からの経過日数 (この日数より前に放送された番組が対象)
    older_than_days: int
    # 対象の録画番組の件数
    total: int
    # 対象の録画ファイルの合計サイズ (バイト)
    total_file_size: int
    # 対象の録画番組 (放送開始日時の古い順)
    recorded_programs: list[RecordingBackupCleanupCandidate]

class RecordingBackupCleanupCandidate(BaseModel):
    """削除できるバックアップ済みの録画番組"""
    # 録画番組の ID
    id: int
    # 番組タイトル
    title: str
    # 番組の放送開始日時
    start_time: datetime
    # 録画ファイルのパス
    file_path: str
    # 録画ファイルのサイズ (バイト)
    file_size: int

class RecordingBackupRunRequest(BaseModel):
    """「今すぐバックアップ」のリクエスト"""
    # バックアップの開始と同時に削除する録画番組の ID
    ## 確認ダイアログで表示した RecordingBackupCleanupCandidates の中から、ユーザーが削除を承認したもの
    ## サーバー側で削除の条件を満たすか改めて確認し、満たさないものは削除しない
    delete_video_ids: list[int] = []

class RecordingBackupRunResult(BaseModel):
    """「今すぐバックアップ」の実行結果"""
    # 削除した録画番組の件数
    deleted_count: int
    # 削除した録画ファイルの合計サイズ (バイト)
    deleted_file_size: int
    # 削除に失敗した、または削除の条件を満たさなくなっていたため削除しなかった録画番組の件数
    skipped_count: int
