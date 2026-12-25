from __future__ import annotations

import asyncio
import hashlib
import os
import re
import threading
import time
import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar
from urllib.parse import quote

import aiohttp
import anyio
import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config as BotocoreConfig
from botocore.exceptions import ClientError

from app import logging
from app.config import ServerSettingsBackupTarget


class BackupUploadError(Exception):
    """
    バックアップ先へのアップロードに失敗したことを表す例外。
    """


def ValidateBackupTarget(target: ServerSettingsBackupTarget) -> str | None:
    """
    バックアップ先の設定に、アップロードに必要な項目が揃っているかを確認する。

    Args:
        target (ServerSettingsBackupTarget): バックアップ先の設定

    Returns:
        str | None: 設定に不備がある場合はその内容 (英語のログ用メッセージ)、問題がなければ None
    """

    if target.type == 'WebDAV':
        if target.webdav_url.strip() == '':
            return 'webdav_url is not set.'
        if re.match(r'^https?://', target.webdav_url) is None:
            return 'webdav_url must start with http:// or https://.'
        if target.webdav_chunked_upload == 'Nextcloud' and NEXTCLOUD_DAV_URL_PATTERN.match(target.webdav_url) is None:
            return 'webdav_url must be a Nextcloud files URL (.../remote.php/dav/files/USER/...) to use Nextcloud chunked upload.'
        return None

    if target.type == 'Folder':
        if target.folder_path.strip() == '':
            return 'folder_path is not set.'
        # 相対パスだと KonomiTV サーバーの作業フォルダ基準になり、意図しない場所へコピーしてしまうため、絶対パスに限る
        if Path(target.folder_path).is_absolute() is False:
            return 'folder_path must be an absolute path.'
        return None

    # S3 互換ストレージ
    if target.s3_bucket.strip() == '':
        return 's3_bucket is not set.'
    if target.s3_access_key_id.strip() == '' or target.s3_secret_access_key.strip() == '':
        return 's3_access_key_id and s3_secret_access_key must be set.'
    if target.type in ('R2', 'B2') and target.s3_endpoint_url.strip() == '':
        return f's3_endpoint_url is required for {target.type}.'
    if target.type in ('S3', 'Glacier') and target.s3_region.strip() == '':
        return f's3_region is required for {target.type}.'
    return None


def BuildRemotePath(target: ServerSettingsBackupTarget, relative_path: PurePosixPath) -> str:
    """
    バックアップ先での保存先パス (WebDAV の URL パス、または S3 のオブジェクトキー) を組み立てる。

    Args:
        target (ServerSettingsBackupTarget): バックアップ先の設定
        relative_path (PurePosixPath): 録画フォルダからの相対パス

    Returns:
        str: 先頭にスラッシュを含まない保存先パス (例: "recordings/2026/hoge.m2ts")
            Folder では、このパスを folder_path からの相対パスとして扱う
    """

    prefix = target.remote_prefix.replace('\\', '/').strip('/')
    remote_path = str(relative_path).lstrip('/')
    return f'{prefix}/{remote_path}' if prefix != '' else remote_path


class BandwidthLimiter:
    """
    1 つのバックアップ先へのアップロード速度を、設定した上限以下に抑える。
    同じバックアップ先へ同時に送る複数のアップロードで 1 つのインスタンスを共有し、合計の速度を上限以下にする。
    S3 のアップロードは boto3 の複数のスレッドから呼ばれるため、スレッドセーフに実装している。
    """

    # 一時的に上限を超えて送ることを許す時間 (秒)
    ## しばらく送っていなかった後に、その分をまとめて送って上限を大きく超えないよう、貯められる余裕をこの時間分に限る
    MAX_BURST_SECONDS: ClassVar[float] = 1.0


    def __init__(self, bytes_per_second: float) -> None:
        """
        BandwidthLimiter を初期化する。

        Args:
            bytes_per_second (float): アップロード速度の上限 (バイト/秒, 0 より大きい値)
        """

        # アップロード速度の上限 (バイト/秒) (reserve() から参照される)
        self.bytes_per_second = bytes_per_second
        # これまでに送ったデータを上限の速度で送り終える予定の時刻 (time.monotonic() の値)
        ## reserve() のたびに、送るデータの量に応じて先へ進める
        ## 送り始めにも MAX_BURST_SECONDS 分の余裕を持たせ、しばらく送っていなかった場合と同じ扱いにする
        self._next_available_at = time.monotonic() - self.MAX_BURST_SECONDS
        # _next_available_at を複数のスレッド・タスクから同時に更新しないためのロック
        self._lock = threading.Lock()


    def reserve(self, size: int) -> float:
        """
        size バイトを送ることを予約し、上限の速度に収めるために待つべき秒数を返す。

        Args:
            size (int): これから送る (または送った) データの量 (バイト)

        Returns:
            float: 待つべき秒数 (待つ必要がない場合は 0)
        """

        with self._lock:
            now = time.monotonic()
            # しばらく送っていなかった場合でも、貯められる余裕は MAX_BURST_SECONDS 分までにする
            start_at = max(self._next_available_at, now - self.MAX_BURST_SECONDS)
            self._next_available_at = start_at + size / self.bytes_per_second
            return max(self._next_available_at - now, 0.0)


    async def wait(self, size: int) -> None:
        """
        size バイトを送る前に、上限の速度に収まるまで待つ (非同期版)。

        Args:
            size (int): これから送るデータの量 (バイト)
        """

        delay = self.reserve(size)
        if delay > 0:
            await asyncio.sleep(delay)


    def waitSync(self, size: int) -> None:
        """
        size バイトを送る前 (または送った後) に、上限の速度に収まるまで待つ (同期版、別スレッドで実行される処理から呼ぶ)。

        Args:
            size (int): これから送る (または送った) データの量 (バイト)
        """

        delay = self.reserve(size)
        if delay > 0:
            time.sleep(delay)


def CreateBandwidthLimiter(target: ServerSettingsBackupTarget) -> BandwidthLimiter | None:
    """
    バックアップ先の設定に応じて、アップロード速度の上限を守るための BandwidthLimiter を生成する。

    Args:
        target (ServerSettingsBackupTarget): バックアップ先の設定

    Returns:
        BandwidthLimiter | None: 速度の上限を設定していない (0) 場合は None
    """

    if target.max_upload_speed_mb <= 0:
        return None
    return BandwidthLimiter(target.max_upload_speed_mb * 1024 * 1024)


async def _ReadFileChunks(
    file_path: Path,
    offset: int,
    length: int,
    limiter: BandwidthLimiter | None = None,
    read_size: int = 1024 * 1024,
) -> AsyncIterator[bytes]:
    """
    ファイルの指定範囲を、メモリに一度に読み込まずに少しずつ読み出す。

    Args:
        file_path (Path): 読み出すファイルのパス
        offset (int): 読み出しを開始する位置 (バイト)
        length (int): 読み出す長さ (バイト)
        limiter (BandwidthLimiter | None): アップロード速度の上限 (None の場合は無制限)
        read_size (int): 1 回に読み出す長さ (バイト)

    Yields:
        bytes: 読み出したデータ
    """

    remaining = length
    async with await anyio.open_file(file_path, 'rb') as file:
        await file.seek(offset)
        while remaining > 0:
            # 速度の上限がある場合は、読み出す前に上限に収まるまで待つ
            ## 読み出しを待たせることで、HTTP の送信も同じ速度に抑えられる
            if limiter is not None:
                await limiter.wait(min(read_size, remaining))
            data = await file.read(min(read_size, remaining))
            if not data:
                raise BackupUploadError(f'File ended before the expected size: {file_path}')
            remaining -= len(data)
            yield data


class BackupProvider(ABC):
    """
    録画ファイルを 1 つのバックアップ先へアップロードするクラスの基底クラス。
    """

    def __init__(self, target: ServerSettingsBackupTarget, limiter: BandwidthLimiter | None = None) -> None:
        """
        BackupProvider を初期化する。

        Args:
            target (ServerSettingsBackupTarget): バックアップ先の設定
            limiter (BandwidthLimiter | None): アップロード速度の上限 (None の場合は無制限)
                同じバックアップ先へ同時に送るアップロードで、同じインスタンスを共有する
        """

        # バックアップ先の設定 (upload() / getRemoteFileSize() から参照される)
        self.target = target
        # アップロード速度の上限 (upload() から参照される。None の場合は無制限)
        self.limiter = limiter


    @abstractmethod
    async def upload(self, local_path: Path, remote_path: str, file_size: int) -> None:
        """
        録画ファイルをバックアップ先へアップロードする。

        Args:
            local_path (Path): アップロードする録画ファイルのパス
            remote_path (str): バックアップ先での保存先パス (BuildRemotePath() の戻り値)
            file_size (int): アップロードする録画ファイルのサイズ (バイト)

        Raises:
            BackupUploadError: アップロードに失敗した場合
        """


    @abstractmethod
    async def getRemoteFileSize(self, remote_path: str) -> int | None:
        """
        バックアップ先に既にあるファイルのサイズを取得する。
        skip_existing が有効な場合に、同じファイルを送り直さないかの判定に使う。

        Args:
            remote_path (str): バックアップ先での保存先パス (BuildRemotePath() の戻り値)

        Returns:
            int | None: ファイルのサイズ (バイト)。ファイルが存在しない場合は None

        Raises:
            BackupUploadError: バックアップ先への問い合わせに失敗した場合
        """


# WebDAV の PROPFIND でファイルサイズ (getcontentlength) だけを取得するリクエストボディ
PROPFIND_CONTENT_LENGTH_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<D:propfind xmlns:D="DAV:"><D:prop><D:getcontentlength/></D:prop></D:propfind>'
)

# PROPFIND のレスポンス (multistatus XML) から getcontentlength の値を取り出す正規表現
## 名前空間の接頭辞はサーバーごとに異なる (D: / d: / lp1: など) ため、接頭辞を問わずに一致させる
## 録画ファイル 1 つ分の PROPFIND (Depth: 0) なので、最初に見つかった値をそのファイルのサイズとして扱う
GETCONTENTLENGTH_PATTERN = re.compile(r'<(?:[A-Za-z0-9_.-]+:)?getcontentlength(?:\s[^>]*)?>\s*(\d+)\s*<')


# Nextcloud / ownCloud の WebDAV のファイル URL
## 例: https://cloud.example.com/remote.php/dav/files/alice/Recordings/
NEXTCLOUD_DAV_URL_PATTERN = re.compile(r'^(?P<dav_root>https?://.+/remote\.php/dav)/files/(?P<user>[^/]+)(?:/|$)')


class WebDAVBackupProvider(BackupProvider):
    """
    WebDAV サーバーへ録画ファイルをアップロードするクラス。
    Cloudflare Access で保護されたサーバーには、サービストークンのヘッダーで認証する。
    """

    # 1 つのリクエストの読み書きが止まったとみなすまでの秒数
    ## 録画ファイルは数 GB あるため、リクエスト全体のタイムアウトは設けない
    SOCKET_TIMEOUT_SECONDS: ClassVar[float] = 300.0

    # ContentRange 方式で、通信エラーにより中断したアップロードを同じ upload() の中で再開する最大回数
    ## これを超えた場合は upload() を失敗させ、RecordingBackupTask の再試行 (間隔を空けて実行) に任せる
    ## どちらの場合も、サーバー上に残った途中までのデータの続きから再開する
    RESUMABLE_MAX_RESUME_COUNT: ClassVar[int] = 5
    # ContentRange 方式で、通信エラーから再開するまでの待機時間 (秒)
    RESUMABLE_RESUME_INTERVAL_SECONDS: ClassVar[float] = 10.0


    def __buildHeaders(self) -> dict[str, str]:
        """
        すべてのリクエストに付与する HTTP ヘッダーを組み立てる。

        Returns:
            dict[str, str]: HTTP ヘッダー
        """

        headers: dict[str, str] = {'User-Agent': 'KonomiTV-RecordingBackup'}
        # Cloudflare Access のサービストークン
        ## ref: https://developers.cloudflare.com/cloudflare-one/identity/service-tokens/
        if self.target.cloudflare_access_client_id != '' and self.target.cloudflare_access_client_secret != '':
            headers['CF-Access-Client-Id'] = self.target.cloudflare_access_client_id
            headers['CF-Access-Client-Secret'] = self.target.cloudflare_access_client_secret
        headers.update(self.target.webdav_extra_headers)
        return headers


    def __buildAuth(self) -> aiohttp.BasicAuth | None:
        """
        Basic 認証の情報を返す。

        Returns:
            aiohttp.BasicAuth | None: ユーザー名が設定されていない場合は None
        """

        if self.target.webdav_username == '':
            return None
        return aiohttp.BasicAuth(self.target.webdav_username, self.target.webdav_password)


    def __buildURL(self, remote_path: str) -> str:
        """
        バックアップ先での保存先パスから、WebDAV の URL を組み立てる。

        Args:
            remote_path (str): バックアップ先での保存先パス

        Returns:
            str: パスの各要素を URL エンコードした WebDAV の URL
        """

        return self.target.webdav_url.rstrip('/') + '/' + quote(remote_path, safe='/')


    async def __request(
        self,
        session: aiohttp.ClientSession,
        method: str,
        url: str,
        expected_statuses: tuple[int, ...],
        headers: dict[str, str] | None = None,
        data: AsyncIterator[bytes] | None = None,
    ) -> int:
        """
        WebDAV サーバーへリクエストを送り、想定外のステータスコードであれば例外を送出する。

        Args:
            session (aiohttp.ClientSession): HTTP セッション
            method (str): HTTP メソッド
            url (str): リクエスト先の URL
            expected_statuses (tuple[int, ...]): 成功とみなすステータスコード
            headers (dict[str, str] | None): 追加の HTTP ヘッダー
            data (AsyncIterator[bytes] | None): リクエストボディ

        Returns:
            int: ステータスコード

        Raises:
            BackupUploadError: 想定外のステータスコードが返された場合
        """

        # Cloudflare Access のログイン画面へのリダイレクトを成功と誤認しないよう、リダイレクトは自動で追わない
        async with session.request(
            method, url, headers=headers, data=data, auth=self.__buildAuth(), allow_redirects=False,
        ) as response:
            if response.status not in expected_statuses:
                body = (await response.text(errors='replace'))[:300]
                # Cloudflare Access のログイン画面へリダイレクトされた場合は、認証に失敗している
                if response.status in (301, 302, 303) and 'cloudflareaccess.com' in response.headers.get('Location', ''):
                    raise BackupUploadError(f'{method} {url} was redirected to Cloudflare Access login. Check the service token.')
                raise BackupUploadError(f'{method} {url} failed with HTTP {response.status}: {body}')
            return response.status


    async def __ensureCollections(self, session: aiohttp.ClientSession, remote_path: str) -> None:
        """
        保存先のフォルダ (コレクション) を、上の階層から順に作成する。

        Args:
            session (aiohttp.ClientSession): HTTP セッション
            remote_path (str): バックアップ先での保存先パス (ファイル名を含む)
        """

        parent_parts = PurePosixPath(remote_path).parent.parts
        for index in range(len(parent_parts)):
            collection_url = self.__buildURL('/'.join(parent_parts[:index + 1])) + '/'
            # 201: 作成した / 405: 既に存在する (RFC 4918) / 301: 末尾スラッシュ付きへのリダイレクト (既に存在する)
            await self.__request(session, 'MKCOL', collection_url, (201, 405, 301))


    async def upload(self, local_path: Path, remote_path: str, file_size: int) -> None:
        """
        録画ファイルを WebDAV サーバーへアップロードする。

        Args:
            local_path (Path): アップロードする録画ファイルのパス
            remote_path (str): バックアップ先での保存先パス
            file_size (int): アップロードする録画ファイルのサイズ (バイト)

        Raises:
            BackupUploadError: アップロードに失敗した場合
        """

        timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=self.SOCKET_TIMEOUT_SECONDS)
        async with aiohttp.ClientSession(headers=self.__buildHeaders(), timeout=timeout) as session:
            try:
                await self.__ensureCollections(session, remote_path)
                if self.target.webdav_chunked_upload == 'Nextcloud':
                    await self.__uploadNextcloudChunked(session, local_path, remote_path, file_size)
                elif self.target.webdav_chunked_upload == 'ContentRange':
                    await self.__uploadContentRange(session, local_path, remote_path, file_size)
                else:
                    # Content-Length を明示し、チャンク転送エンコーディングを受け付けない WebDAV サーバーでもアップロードできるようにする
                    await self.__request(
                        session, 'PUT', self.__buildURL(remote_path), (200, 201, 204),
                        headers = {'Content-Length': str(file_size), 'Content-Type': 'application/octet-stream'},
                        data = _ReadFileChunks(local_path, 0, file_size, self.limiter),
                    )
            except aiohttp.ClientError as ex:
                raise BackupUploadError(f'WebDAV request failed: {ex}') from ex


    async def getRemoteFileSize(self, remote_path: str) -> int | None:
        """
        WebDAV サーバー上に既にあるファイルのサイズを取得する。

        Args:
            remote_path (str): バックアップ先での保存先パス

        Returns:
            int | None: ファイルのサイズ (バイト)。ファイルが存在しない場合は None

        Raises:
            BackupUploadError: 問い合わせに失敗した場合
        """

        timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=self.SOCKET_TIMEOUT_SECONDS)
        async with aiohttp.ClientSession(headers=self.__buildHeaders(), timeout=timeout) as session:
            try:
                return await self.__getRemoteFileSize(session, self.__buildURL(remote_path))
            except aiohttp.ClientError as ex:
                raise BackupUploadError(f'WebDAV request failed: {ex}') from ex


    async def __getRemoteFileSize(self, session: aiohttp.ClientSession, url: str) -> int | None:
        """
        PROPFIND (Depth: 0) で、WebDAV サーバー上のファイルのサイズを取得する。

        Args:
            session (aiohttp.ClientSession): HTTP セッション
            url (str): サイズを取得するファイルの URL

        Returns:
            int | None: ファイルのサイズ (バイト)。ファイルが存在しない場合は None

        Raises:
            BackupUploadError: 想定外のステータスコードが返された場合や、サイズを取得できなかった場合
        """

        async with session.request(
            'PROPFIND', url,
            headers = {'Depth': '0', 'Content-Type': 'application/xml; charset=utf-8'},
            data = PROPFIND_CONTENT_LENGTH_BODY.encode('utf-8'),
            auth = self.__buildAuth(),
            allow_redirects = False,
        ) as response:
            # 404: まだファイルが存在しない (初めてアップロードする)
            if response.status == 404:
                return None
            body = await response.text(errors='replace')
            if response.status != 207:
                raise BackupUploadError(f'PROPFIND {url} failed with HTTP {response.status}: {body[:300]}')
        match = GETCONTENTLENGTH_PATTERN.search(body)
        if match is None:
            raise BackupUploadError(f'PROPFIND {url} did not return getcontentlength.')
        return int(match.group(1))


    async def __uploadContentRange(
        self,
        session: aiohttp.ClientSession,
        local_path: Path,
        remote_path: str,
        file_size: int,
    ) -> None:
        """
        Content-Range 付きの PUT で、録画ファイルを分割してアップロードする (中断した場合は続きから再開できる)。
        Synology DSM の WebDAV Server や Apache (mod_dav) は、Content-Range 付きの PUT を受け取ると、
        既存のファイルの指定位置にデータを書き込む。これを利用して、同じフォルダの一時ファイルにチャンクを順に書き足し、
        すべて書き終えたら MOVE で本来のファイル名に変更する。
        通信が途中で切れても、サーバー上の一時ファイルには受信できた所までの正しいデータが残るため、
        次回はそのサイズを PROPFIND で調べて続きから送る。

        Args:
            session (aiohttp.ClientSession): HTTP セッション
            local_path (Path): アップロードする録画ファイルのパス
            remote_path (str): バックアップ先での保存先パス
            file_size (int): アップロードする録画ファイルのサイズ (バイト)

        Raises:
            BackupUploadError: アップロードに失敗した場合
        """

        destination_url = self.__buildURL(remote_path)
        # 一時ファイルは保存先と同じフォルダに置く (MOVE が同じボリューム内のリネームで済むようにする)
        ## 番組名を含む長いファイル名に接尾辞を付けると、ファイル名の長さの上限 (255 バイト) を超えることがあるため、
        ## 保存先パスとファイルサイズのハッシュから短い名前を作る
        ## ファイルサイズを含めることで、同じパスに別の内容のファイルを再アップロードする際に、古い一時ファイルの続きから送らないようにする
        partial_key = hashlib.sha1(f'{remote_path}\n{file_size}'.encode()).hexdigest()[:16]
        partial_path = str(PurePosixPath(remote_path).with_name(f'.konomitv-upload-{partial_key}.partial'))
        partial_url = self.__buildURL(partial_path)
        chunk_size = self.target.webdav_chunk_size_mb * 1024 * 1024

        resume_count = 0
        while True:
            try:
                # サーバー上に残っている一時ファイルのサイズを調べ、その続きから送る
                uploaded_size = await self.__getRemoteFileSize(session, partial_url) or 0
                # 録画ファイルより大きい一時ファイルは壊れているため、削除して最初から送り直す
                if uploaded_size > file_size:
                    logging.warning(
                        f'[WebDAVBackupProvider] Partial upload is larger than the recording. Restarting from the beginning. '
                        f'[partial: {uploaded_size} bytes, file: {file_size} bytes]'
                    )
                    await self.__request(session, 'DELETE', partial_url, (200, 204, 404))
                    uploaded_size = 0
                if uploaded_size > 0:
                    logging.info(
                        f'[WebDAVBackupProvider] Resuming upload of {remote_path} from '
                        f'{uploaded_size / 1024 / 1024:.1f} MB / {file_size / 1024 / 1024:.1f} MB.'
                    )

                # チャンクを順に Content-Range 付きの PUT で書き足す
                while uploaded_size < file_size:
                    length = min(chunk_size, file_size - uploaded_size)
                    await self.__request(
                        session, 'PUT', partial_url, (200, 201, 204),
                        headers = {
                            'Content-Length': str(length),
                            'Content-Range': f'bytes {uploaded_size}-{uploaded_size + length - 1}/{file_size}',
                            'Content-Type': 'application/octet-stream',
                        },
                        data = _ReadFileChunks(local_path, uploaded_size, length, self.limiter),
                    )
                    # サーバーが Content-Range に従って書き足したかを、一時ファイルのサイズで確かめる
                    ## Content-Range を無視するサーバーでは、PUT のたびにファイル全体がそのチャンクで上書きされてしまう
                    expected_size = uploaded_size + length
                    actual_size = await self.__getRemoteFileSize(session, partial_url)
                    if actual_size != expected_size:
                        # 2 つ目以降のチャンクで、一時ファイルがそのチャンクのサイズになっている場合は上書きされている
                        if uploaded_size > 0 and actual_size == length:
                            await self.__request(session, 'DELETE', partial_url, (200, 204, 404))
                            raise BackupUploadError(
                                'The WebDAV server does not support Content-Range PUT (each chunk overwrote the file). '
                                "Set webdav_chunked_upload to 'None' for this server."
                            )
                        raise BackupUploadError(
                            f'Partial upload size mismatch after PUT. [expected: {expected_size} bytes, actual: {actual_size} bytes]'
                        )
                    uploaded_size = expected_size
                break

            except (aiohttp.ClientError, TimeoutError) as ex:
                # 通信エラーで中断した場合は、少し待ってからサーバー上に残ったデータの続きから再開する
                resume_count += 1
                if resume_count > self.RESUMABLE_MAX_RESUME_COUNT:
                    raise BackupUploadError(
                        f'WebDAV upload was interrupted {resume_count} times. The next retry will resume from the uploaded part: {ex}'
                    ) from ex
                logging.warning(
                    f'[WebDAVBackupProvider] Upload of {remote_path} was interrupted. '
                    f'Resuming in {self.RESUMABLE_RESUME_INTERVAL_SECONDS:.0f}s '
                    f'({resume_count}/{self.RESUMABLE_MAX_RESUME_COUNT}): {ex!r}'
                )
                await asyncio.sleep(self.RESUMABLE_RESUME_INTERVAL_SECONDS)

        # すべてのチャンクを書き終えたら、一時ファイルを本来のファイル名に変更する (同名のファイルがあれば上書きする)
        await self.__request(
            session, 'MOVE', partial_url, (201, 204),
            headers = {'Destination': destination_url, 'Overwrite': 'T'},
        )
        # 変更後のファイルのサイズが録画ファイルと一致することを確かめる
        final_size = await self.__getRemoteFileSize(session, destination_url)
        if final_size != file_size:
            raise BackupUploadError(f'Uploaded file size mismatch. [expected: {file_size} bytes, actual: {final_size} bytes]')


    async def __uploadNextcloudChunked(
        self,
        session: aiohttp.ClientSession,
        local_path: Path,
        remote_path: str,
        file_size: int,
    ) -> None:
        """
        Nextcloud / ownCloud のチャンクアップロード (v2) で、録画ファイルを分割してアップロードする。
        ref: https://docs.nextcloud.com/server/latest/developer_manual/client_apis/WebDAV/chunking.html

        Args:
            session (aiohttp.ClientSession): HTTP セッション
            local_path (Path): アップロードする録画ファイルのパス
            remote_path (str): バックアップ先での保存先パス
            file_size (int): アップロードする録画ファイルのサイズ (バイト)
        """

        match = NEXTCLOUD_DAV_URL_PATTERN.match(self.target.webdav_url)
        if match is None:
            raise BackupUploadError('webdav_url is not a Nextcloud files URL.')
        # アップロード用の一時フォルダ (例: https://cloud.example.com/remote.php/dav/uploads/alice/konomitv-xxxx)
        upload_url = f'{match.group("dav_root")}/uploads/{match.group("user")}/konomitv-{uuid.uuid4().hex}'
        destination_url = self.__buildURL(remote_path)
        common_headers = {'Destination': destination_url, 'OC-Total-Length': str(file_size)}
        chunk_size = self.target.webdav_chunk_size_mb * 1024 * 1024

        await self.__request(session, 'MKCOL', upload_url, (201,), headers=common_headers)
        try:
            # チャンクは 00001 から始まる連番で送り、最後に .file を MOVE して 1 つのファイルに結合させる
            for chunk_index, offset in enumerate(range(0, file_size, chunk_size), start=1):
                length = min(chunk_size, file_size - offset)
                await self.__request(
                    session, 'PUT', f'{upload_url}/{chunk_index:05d}', (201, 204),
                    headers = {**common_headers, 'Content-Length': str(length), 'Content-Type': 'application/octet-stream'},
                    data = _ReadFileChunks(local_path, offset, length, self.limiter),
                )
            await self.__request(session, 'MOVE', f'{upload_url}/.file', (201, 204), headers=common_headers)
        except BaseException:
            # 途中で失敗した場合は、サーバー上に残ったチャンクを片付ける (失敗しても元の例外を優先する)
            try:
                async with session.request('DELETE', upload_url, auth=self.__buildAuth(), allow_redirects=False):
                    pass
            except Exception:
                pass
            raise


class S3BackupProvider(BackupProvider):
    """
    S3 互換ストレージ (Amazon S3 / S3 Glacier / Cloudflare R2 / Backblaze B2 / Google Cloud Storage) へ
    録画ファイルをアップロードするクラス。
    """

    # type ごとの既定のエンドポイント・リージョン・ストレージクラス
    DEFAULT_ENDPOINT_URLS: ClassVar[dict[str, str]] = {
        'GCSArchive': 'https://storage.googleapis.com',
    }
    DEFAULT_REGIONS: ClassVar[dict[str, str]] = {
        'R2': 'auto',
        'GCSArchive': 'auto',
    }
    DEFAULT_STORAGE_CLASSES: ClassVar[dict[str, str]] = {
        'Glacier': 'GLACIER',
        'GCSArchive': 'ARCHIVE',
    }

    # マルチパートアップロードの設定
    ## S3 の 1 回の PUT は 5GB までのため、それより大きな録画ファイルは分割して送る必要がある
    ## 64MB × 最大 10000 パートで 640GB まで扱える
    TRANSFER_CONFIG: ClassVar[TransferConfig] = TransferConfig(
        multipart_threshold = 64 * 1024 * 1024,
        multipart_chunksize = 64 * 1024 * 1024,
        max_concurrency = 4,
    )


    def __createClient(self) -> Any:
        """
        S3 互換ストレージのクライアントを生成する。

        Returns:
            Any: S3 のクライアント (boto3 のクライアントは実行時に動的に生成されるクラスのため、型を静的に表現できない)
        """

        endpoint_url = self.target.s3_endpoint_url.strip() or self.DEFAULT_ENDPOINT_URLS.get(self.target.type)
        region = self.target.s3_region.strip() or self.DEFAULT_REGIONS.get(self.target.type)
        # Backblaze B2 はエンドポイントの URL にリージョンが含まれるため、そこから取得する
        if region is None and self.target.type == 'B2' and endpoint_url is not None:
            region_match = re.search(r's3\.([a-z0-9-]+)\.backblazeb2\.com', endpoint_url)
            if region_match is not None:
                region = region_match.group(1)

        is_aws = self.target.type in ('S3', 'Glacier') and endpoint_url is None
        botocore_config = BotocoreConfig(
            signature_version = 's3v4',
            retries = {'max_attempts': 5, 'mode': 'standard'},
            # AWS 以外の S3 互換ストレージでは、パス形式のアドレス指定のほうが互換性が高い
            s3 = {'addressing_style': 'auto' if is_aws else 'path'},
            # boto3 1.36 以降は既定でチェックサムのヘッダー・トレーラーを付与するが、
            # R2 / B2 / Google Cloud Storage などはこれに対応しておらずアップロードが失敗するため、必要な場合のみに絞る
            request_checksum_calculation = 'when_supported' if is_aws else 'when_required',
            response_checksum_validation = 'when_supported' if is_aws else 'when_required',
        )
        return boto3.Session().client(
            's3',
            endpoint_url = endpoint_url,
            region_name = region,
            aws_access_key_id = self.target.s3_access_key_id,
            aws_secret_access_key = self.target.s3_secret_access_key,
            config = botocore_config,
        )


    def __uploadSync(self, local_path: Path, remote_path: str, file_size: int) -> None:
        """
        録画ファイルを S3 互換ストレージへアップロードし、保存されたサイズを確認する (同期関数)。

        Args:
            local_path (Path): アップロードする録画ファイルのパス
            remote_path (str): バックアップ先でのオブジェクトキー
            file_size (int): アップロードする録画ファイルのサイズ (バイト)
        """

        client = self.__createClient()
        storage_class = self.target.s3_storage_class.strip() or self.DEFAULT_STORAGE_CLASSES.get(self.target.type)
        extra_args: dict[str, str] = {'ContentType': 'video/mp2t'}
        if storage_class is not None:
            extra_args['StorageClass'] = storage_class
        try:
            # 速度の上限がある場合は、boto3 が送信したデータ量を知らせるコールバックで、送信したスレッドを待たせる
            ## コールバックは各パートを送る boto3 のスレッドから呼ばれるため、そのスレッドの次の送信が遅れ、全体の速度が上限に収まる
            limiter = self.limiter
            client.upload_file(
                str(local_path), self.target.s3_bucket, remote_path,
                ExtraArgs = extra_args,
                Config = self.TRANSFER_CONFIG,
                Callback = limiter.waitSync if limiter is not None else None,
            )
            # アップロードされたオブジェクトのサイズが録画ファイルと一致するかを確認する
            ## マルチパートアップロードの ETag は MD5 ではないため、サイズで検証する
            head = client.head_object(Bucket=self.target.s3_bucket, Key=remote_path)
        except Exception as ex:
            raise BackupUploadError(f'S3 upload failed: {ex}') from ex
        uploaded_size = int(head.get('ContentLength', -1))
        if uploaded_size != file_size:
            raise BackupUploadError(f'Uploaded object size mismatch (expected {file_size}, got {uploaded_size}).')


    async def upload(self, local_path: Path, remote_path: str, file_size: int) -> None:
        """
        録画ファイルを S3 互換ストレージへアップロードする。
        boto3 は同期 API のため、イベントループを止めないよう別スレッドで実行する。

        Args:
            local_path (Path): アップロードする録画ファイルのパス
            remote_path (str): バックアップ先でのオブジェクトキー
            file_size (int): アップロードする録画ファイルのサイズ (バイト)

        Raises:
            BackupUploadError: アップロードに失敗した場合
        """

        await asyncio.to_thread(self.__uploadSync, local_path, remote_path, file_size)


    def __getRemoteFileSizeSync(self, remote_path: str) -> int | None:
        """
        S3 互換ストレージに既にあるオブジェクトのサイズを取得する (同期関数)。

        Args:
            remote_path (str): バックアップ先でのオブジェクトキー

        Returns:
            int | None: オブジェクトのサイズ (バイト)。オブジェクトが存在しない場合は None
        """

        try:
            head = self.__createClient().head_object(Bucket=self.target.s3_bucket, Key=remote_path)
        except ClientError as ex:
            # オブジェクトが存在しない場合は 404 (HEAD リクエストのためエラーコードは本文ではなくステータスコードで返る)
            if str(ex.response.get('Error', {}).get('Code', '')) in ('404', 'NoSuchKey', 'NotFound'):
                return None
            raise BackupUploadError(f'S3 HEAD request failed: {ex}') from ex
        except Exception as ex:
            raise BackupUploadError(f'S3 HEAD request failed: {ex}') from ex
        return int(head.get('ContentLength', -1))


    async def getRemoteFileSize(self, remote_path: str) -> int | None:
        """
        S3 互換ストレージに既にあるオブジェクトのサイズを取得する。

        Args:
            remote_path (str): バックアップ先でのオブジェクトキー

        Returns:
            int | None: オブジェクトのサイズ (バイト)。オブジェクトが存在しない場合は None

        Raises:
            BackupUploadError: 問い合わせに失敗した場合
        """

        return await asyncio.to_thread(self.__getRemoteFileSizeSync, remote_path)


class FolderBackupProvider(BackupProvider):
    """
    サーバーからアクセスできるフォルダ (マウントした NAS の共有フォルダ・外付けディスクなど) へ録画ファイルをコピーするクラス。
    コピー先と同じフォルダの一時ファイルに書き足していき、書き終えたら本来のファイル名に変更する。
    途中で中断しても、次回は一時ファイルの続きからコピーを再開する (robocopy の /Z に相当)。
    """

    # 1 回に読み書きする長さ (バイト)
    COPY_BUFFER_SIZE: ClassVar[int] = 4 * 1024 * 1024


    def __resolveDestination(self, remote_path: str) -> tuple[Path, Path]:
        """
        コピー先のフォルダと、コピー先のファイルのパスを求める。

        Args:
            remote_path (str): folder_path からの相対パス (BuildRemotePath() の戻り値)

        Returns:
            tuple[Path, Path]: コピー先のフォルダ (folder_path) と、コピー先のファイルのパス

        Raises:
            BackupUploadError: 相対パスがコピー先のフォルダの外を指している場合
        """

        root = Path(self.target.folder_path)
        relative_path = PurePosixPath(remote_path)
        # 録画フォルダからの相対パスに ".." が含まれることは通常ないが、コピー先のフォルダの外へ書き込まないよう念のため確認する
        if relative_path.is_absolute() or '..' in relative_path.parts:
            raise BackupUploadError(f'Invalid destination path: {remote_path}')
        return root, root.joinpath(*relative_path.parts)


    def __uploadSync(self, local_path: Path, remote_path: str, file_size: int) -> None:
        """
        録画ファイルをコピー先のフォルダへコピーする (同期関数、別スレッドで実行される)。

        Args:
            local_path (Path): コピーする録画ファイルのパス
            remote_path (str): folder_path からの相対パス
            file_size (int): コピーする録画ファイルのサイズ (バイト)
        """

        root, destination = self.__resolveDestination(remote_path)
        # コピー先のフォルダ自体は作成しない
        ## NAS の共有フォルダがマウントされていないときに作成すると、ローカルディスク上のマウントポイントに書き込んでしまうため
        if root.is_dir() is False:
            raise BackupUploadError(f'folder_path does not exist or is not a folder (is the share mounted?): {root}')
        destination.parent.mkdir(parents=True, exist_ok=True)

        # 一時ファイルは WebDAV の ContentRange 方式と同じく、コピー先のパスとファイルサイズのハッシュから短い名前を作る
        partial_key = hashlib.sha1(f'{remote_path}\n{file_size}'.encode()).hexdigest()[:16]
        partial_path = destination.with_name(f'.konomitv-upload-{partial_key}.partial')

        # 前回中断した一時ファイルがあれば、その続きからコピーする
        copied_size = partial_path.stat().st_size if partial_path.exists() else 0
        if copied_size > file_size:
            # 録画ファイルより大きい一時ファイルは壊れているため、削除して最初からコピーし直す
            logging.warning(
                f'[FolderBackupProvider] Partial copy is larger than the recording. Restarting from the beginning. '
                f'[partial: {copied_size} bytes, file: {file_size} bytes]'
            )
            partial_path.unlink()
            copied_size = 0
        if copied_size > 0:
            logging.info(
                f'[FolderBackupProvider] Resuming copy of {remote_path} from '
                f'{copied_size / 1024 / 1024:.1f} MB / {file_size / 1024 / 1024:.1f} MB.'
            )

        # 追記モードで開き、録画ファイルの同じ位置から続きを書き足す
        with open(local_path, 'rb') as source, open(partial_path, 'ab') as partial:
            source.seek(copied_size)
            while copied_size < file_size:
                length = min(self.COPY_BUFFER_SIZE, file_size - copied_size)
                if self.limiter is not None:
                    self.limiter.waitSync(length)
                data = source.read(length)
                if not data:
                    raise BackupUploadError(f'File ended before the expected size: {local_path}')
                partial.write(data)
                copied_size += len(data)
            # 本来のファイル名に変更する前に、書き込んだ内容をディスク (NAS) まで確実に書き出す
            partial.flush()
            os.fsync(partial.fileno())

        # 一時ファイルのサイズが録画ファイルと一致することを確かめてから、本来のファイル名に変更する (同名のファイルがあれば上書きする)
        partial_size = partial_path.stat().st_size
        if partial_size != file_size:
            raise BackupUploadError(f'Copied file size mismatch. [expected: {file_size} bytes, actual: {partial_size} bytes]')
        os.replace(partial_path, destination)


    async def upload(self, local_path: Path, remote_path: str, file_size: int) -> None:
        """
        録画ファイルをコピー先のフォルダへコピーする。
        ファイルの読み書きでイベントループを止めないよう、別スレッドで実行する。

        Args:
            local_path (Path): コピーする録画ファイルのパス
            remote_path (str): folder_path からの相対パス
            file_size (int): コピーする録画ファイルのサイズ (バイト)

        Raises:
            BackupUploadError: コピー先のフォルダがない場合など、コピーできなかった場合
            OSError: ファイルの読み書きに失敗した場合
        """

        await asyncio.to_thread(self.__uploadSync, local_path, remote_path, file_size)


    def __getRemoteFileSizeSync(self, remote_path: str) -> int | None:
        """
        コピー先のフォルダに既にあるファイルのサイズを取得する (同期関数)。

        Args:
            remote_path (str): folder_path からの相対パス

        Returns:
            int | None: ファイルのサイズ (バイト)。ファイルが存在しない場合は None
        """

        root, destination = self.__resolveDestination(remote_path)
        if root.is_dir() is False:
            raise BackupUploadError(f'folder_path does not exist or is not a folder (is the share mounted?): {root}')
        if destination.is_file() is False:
            return None
        return destination.stat().st_size


    async def getRemoteFileSize(self, remote_path: str) -> int | None:
        """
        コピー先のフォルダに既にあるファイルのサイズを取得する。

        Args:
            remote_path (str): folder_path からの相対パス

        Returns:
            int | None: ファイルのサイズ (バイト)。ファイルが存在しない場合は None

        Raises:
            BackupUploadError: コピー先のフォルダがない場合
        """

        return await asyncio.to_thread(self.__getRemoteFileSizeSync, remote_path)


def CreateBackupProvider(target: ServerSettingsBackupTarget, limiter: BandwidthLimiter | None = None) -> BackupProvider:
    """
    バックアップ先の種類に応じたアップロード用クラスのインスタンスを生成する。

    Args:
        target (ServerSettingsBackupTarget): バックアップ先の設定
        limiter (BandwidthLimiter | None): アップロード速度の上限 (None の場合は無制限)

    Returns:
        BackupProvider: アップロード用クラスのインスタンス
    """

    if target.type == 'WebDAV':
        return WebDAVBackupProvider(target, limiter)
    if target.type == 'Folder':
        return FolderBackupProvider(target, limiter)
    return S3BackupProvider(target, limiter)
