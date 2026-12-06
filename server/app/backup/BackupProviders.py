from __future__ import annotations

import asyncio
import re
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
    """

    prefix = target.remote_prefix.replace('\\', '/').strip('/')
    remote_path = str(relative_path).lstrip('/')
    return f'{prefix}/{remote_path}' if prefix != '' else remote_path


async def _ReadFileChunks(file_path: Path, offset: int, length: int, read_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
    """
    ファイルの指定範囲を、メモリに一度に読み込まずに少しずつ読み出す。

    Args:
        file_path (Path): 読み出すファイルのパス
        offset (int): 読み出しを開始する位置 (バイト)
        length (int): 読み出す長さ (バイト)
        read_size (int): 1 回に読み出す長さ (バイト)

    Yields:
        bytes: 読み出したデータ
    """

    remaining = length
    async with await anyio.open_file(file_path, 'rb') as file:
        await file.seek(offset)
        while remaining > 0:
            data = await file.read(min(read_size, remaining))
            if not data:
                raise BackupUploadError(f'File ended before the expected size: {file_path}')
            remaining -= len(data)
            yield data


class BackupProvider(ABC):
    """
    録画ファイルを 1 つのバックアップ先へアップロードするクラスの基底クラス。
    """

    def __init__(self, target: ServerSettingsBackupTarget) -> None:
        """
        BackupProvider を初期化する。

        Args:
            target (ServerSettingsBackupTarget): バックアップ先の設定
        """

        # バックアップ先の設定 (upload() から参照される)
        self.target = target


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
                else:
                    # Content-Length を明示し、チャンク転送エンコーディングを受け付けない WebDAV サーバーでもアップロードできるようにする
                    await self.__request(
                        session, 'PUT', self.__buildURL(remote_path), (200, 201, 204),
                        headers = {'Content-Length': str(file_size), 'Content-Type': 'application/octet-stream'},
                        data = _ReadFileChunks(local_path, 0, file_size),
                    )
            except aiohttp.ClientError as ex:
                raise BackupUploadError(f'WebDAV request failed: {ex}') from ex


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
                    data = _ReadFileChunks(local_path, offset, length),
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
            client.upload_file(
                str(local_path), self.target.s3_bucket, remote_path,
                ExtraArgs = extra_args,
                Config = self.TRANSFER_CONFIG,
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


def CreateBackupProvider(target: ServerSettingsBackupTarget) -> BackupProvider:
    """
    バックアップ先の種類に応じたアップロード用クラスのインスタンスを生成する。

    Args:
        target (ServerSettingsBackupTarget): バックアップ先の設定

    Returns:
        BackupProvider: アップロード用クラスのインスタンス
    """

    if target.type == 'WebDAV':
        return WebDAVBackupProvider(target)
    return S3BackupProvider(target)
