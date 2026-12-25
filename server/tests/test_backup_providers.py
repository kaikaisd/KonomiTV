import tempfile
import time
import unittest
from pathlib import Path, PurePosixPath
from typing import Any
from unittest import mock
from urllib.parse import unquote

from aiohttp import web
from botocore.exceptions import ClientError

from app.backup.BackupProviders import (
    BackupUploadError,
    BandwidthLimiter,
    BuildRemotePath,
    FolderBackupProvider,
    S3BackupProvider,
    ValidateBackupTarget,
    WebDAVBackupProvider,
)
from app.config import ServerSettingsBackupTarget


class FakeWebDAVServer:
    """
    テスト用の最小限の WebDAV サーバー
    (MKCOL / PUT / PROPFIND / MOVE / DELETE と、Content-Range 付きの PUT・Nextcloud のチャンクアップロードに対応)。
    """

    def __init__(
        self,
        require_cloudflare_access: bool = False,
        redirect_to_access_login: bool = False,
        ignore_content_range: bool = False,
        drop_connection_after_bytes: int | None = None,
    ) -> None:
        """
        FakeWebDAVServer を初期化する。

        Args:
            require_cloudflare_access (bool): Cloudflare Access のサービストークンのヘッダーを必須にするか。
            redirect_to_access_login (bool): すべてのリクエストを Cloudflare Access のログイン画面へリダイレクトするか。
            ignore_content_range (bool): Content-Range を無視して、PUT のたびにファイル全体を上書きするか。
            drop_connection_after_bytes (int | None): 最初の PUT で、本文をこのバイト数だけ受信した時点で接続を切るか。
                (Apache mod_dav と同じく、受信できた所までのデータはファイルに残す)
        """

        self.require_cloudflare_access = require_cloudflare_access
        self.redirect_to_access_login = redirect_to_access_login
        self.ignore_content_range = ignore_content_range
        self.drop_connection_after_bytes = drop_connection_after_bytes
        # パスごとに保存されたファイルの内容と、作成されたコレクションの一覧
        self.files: dict[str, bytes] = {}
        self.collections: set[str] = set()
        # 受け付けたリクエストのメソッドとパスの一覧
        self.requests: list[tuple[str, str]] = []
        self.runner: web.AppRunner | None = None
        self.base_url = ''

    async def handle(self, request: web.Request) -> web.StreamResponse:
        """すべてのリクエストを処理する。"""

        self.requests.append((request.method, request.path))
        if self.redirect_to_access_login is True:
            raise web.HTTPFound('https://example.cloudflareaccess.com/cdn-cgi/access/login')
        if self.require_cloudflare_access is True and (
            request.headers.get('CF-Access-Client-Id') != 'client-id' or
            request.headers.get('CF-Access-Client-Secret') != 'client-secret'
        ):
            return web.Response(status=403, text='forbidden')

        path = request.path.rstrip('/')
        if request.method == 'MKCOL':
            if path in self.collections:
                return web.Response(status=405)
            self.collections.add(path)
            return web.Response(status=201)
        if request.method == 'PUT':
            if 'Content-Length' not in request.headers:
                return web.Response(status=411, text='length required')
            # 書き込み開始位置 (Content-Range があればその開始位置、なければファイル全体を上書き)
            content_range = request.headers.get('Content-Range')
            offset = 0
            if content_range is not None and self.ignore_content_range is False:
                offset = int(content_range.split(' ', 1)[1].split('-', 1)[0])
            existing = self.files.get(path, b'') if content_range is not None and self.ignore_content_range is False else b''
            if offset > len(existing):
                return web.Response(status=416)
            # 指定されたバイト数を受信した時点で接続を切る (通信の途中切断を再現する)
            if self.drop_connection_after_bytes is not None:
                received = await request.content.readexactly(self.drop_connection_after_bytes)
                self.drop_connection_after_bytes = None
                self.files[path] = existing[:offset] + received
                assert request.transport is not None
                request.transport.close()
                return web.Response(status=500)
            body = await request.read()
            self.files[path] = existing[:offset] + body + existing[offset + len(body):]
            return web.Response(status=201 if offset == 0 else 204)
        if request.method == 'PROPFIND':
            if path not in self.files:
                return web.Response(status=404)
            return web.Response(status=207, content_type='application/xml', text=(
                '<?xml version="1.0" encoding="utf-8"?><D:multistatus xmlns:D="DAV:"><D:response>'
                f'<D:href>{request.path}</D:href><D:propstat><D:prop>'
                f'<lp1:getcontentlength xmlns:lp1="DAV:">{len(self.files[path])}</lp1:getcontentlength>'
                '</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response></D:multistatus>'
            ))
        if request.method == 'MOVE' and path in self.files:
            # 通常のファイルの MOVE (名前の変更)
            destination = '/' + request.headers['Destination'].split('//', 1)[1].split('/', 1)[1]
            self.files[unquote(destination)] = self.files.pop(path)
            return web.Response(status=201)
        if request.method == 'MOVE':
            # Nextcloud のチャンクアップロード: アップロード用フォルダのチャンクを連結して Destination に保存する
            upload_dir = path.rsplit('/', 1)[0]
            chunk_paths = sorted(file_path for file_path in self.files if file_path.startswith(upload_dir + '/'))
            destination = PurePosixPath(request.headers['Destination'].split('//', 1)[1].split('/', 1)[1])
            self.files['/' + str(destination)] = b''.join(self.files.pop(chunk_path) for chunk_path in chunk_paths)
            return web.Response(status=201)
        if request.method == 'DELETE':
            self.files.pop(path, None)
            return web.Response(status=204)
        return web.Response(status=405)

    async def start(self) -> None:
        """サーバーを空きポートで起動する。"""

        app = web.Application(client_max_size=64 * 1024 * 1024)
        app.router.add_route('*', '/{tail:.*}', self.handle)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, '127.0.0.1', 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
        self.base_url = f'http://127.0.0.1:{port}'

    async def stop(self) -> None:
        """サーバーを停止する。"""

        if self.runner is not None:
            await self.runner.cleanup()


def webdav_target(**overrides: Any) -> ServerSettingsBackupTarget:
    """WebDAV のバックアップ先の設定を作る。"""

    return ServerSettingsBackupTarget.model_validate({'name': 'dav', 'type': 'WebDAV', **overrides})


class WebDAVBackupProviderTest(unittest.IsolatedAsyncioTestCase):
    """WebDAVBackupProvider のアップロードを、実際の HTTP サーバーに対して検証する。"""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.local_path = Path(self.temp_dir.name) / 'recording.m2ts'
        self.content = bytes(range(256)) * 40000  # 約 10MB
        self.local_path.write_bytes(self.content)

    async def asyncTearDown(self) -> None:
        self.temp_dir.cleanup()

    async def test_plain_put_with_cloudflare_access_headers(self) -> None:
        """フォルダを作成してから Content-Length 付きの PUT でアップロードし、サービストークンのヘッダーが送られることを検証する。"""

        server = FakeWebDAVServer(require_cloudflare_access=True)
        await server.start()
        try:
            target = webdav_target(
                webdav_url = f'{server.base_url}/dav/',
                cloudflare_access_client_id = 'client-id',
                cloudflare_access_client_secret = 'client-secret',
            )
            await WebDAVBackupProvider(target).upload(self.local_path, '2026/12/番組 #1.m2ts', len(self.content))
        finally:
            await server.stop()
        self.assertIn('/dav/2026', server.collections)
        self.assertIn('/dav/2026/12', server.collections)
        self.assertEqual(server.files['/dav/2026/12/番組 #1.m2ts'], self.content)

    async def test_nextcloud_chunked_upload(self) -> None:
        """Nextcloud のチャンクアップロードで、分割したチャンクが結合されて保存されることを検証する。"""

        server = FakeWebDAVServer()
        await server.start()
        try:
            target = webdav_target(
                webdav_url = f'{server.base_url}/remote.php/dav/files/alice/Recordings/',
                webdav_chunked_upload = 'Nextcloud',
                webdav_chunk_size_mb = 5,
            )
            self.assertIsNone(ValidateBackupTarget(target))
            await WebDAVBackupProvider(target).upload(self.local_path, 'hoge.m2ts', len(self.content))
        finally:
            await server.stop()
        self.assertEqual(server.files['/remote.php/dav/files/alice/Recordings/hoge.m2ts'], self.content)
        chunk_puts = [path for method, path in server.requests if method == 'PUT']
        self.assertEqual(len(chunk_puts), 2)  # 約 10MB を 5MB ごとに分割
        self.assertTrue(all(path.startswith('/remote.php/dav/uploads/alice/konomitv-') for path in chunk_puts))

    async def test_content_range_upload(self) -> None:
        """ContentRange 方式で、一時ファイルにチャンクを書き足してから本来のファイル名に MOVE されることを検証する。"""

        server = FakeWebDAVServer()
        await server.start()
        try:
            target = webdav_target(
                webdav_url = f'{server.base_url}/dav/',
                webdav_chunked_upload = 'ContentRange',
                webdav_chunk_size_mb = 5,
            )
            self.assertIsNone(ValidateBackupTarget(target))
            await WebDAVBackupProvider(target).upload(self.local_path, '2026/番組 #1.m2ts', len(self.content))
        finally:
            await server.stop()
        # 本来のファイル名で保存され、一時ファイルは残っていない
        self.assertEqual(server.files['/dav/2026/番組 #1.m2ts'], self.content)
        self.assertEqual(list(server.files), ['/dav/2026/番組 #1.m2ts'])
        chunk_puts = [path for method, path in server.requests if method == 'PUT']
        self.assertEqual(len(chunk_puts), 2)  # 約 10MB を 5MB ごとに分割
        self.assertTrue(all(path.startswith('/dav/2026/.konomitv-upload-') for path in chunk_puts))

    async def test_content_range_upload_resumes_after_disconnect(self) -> None:
        """ContentRange 方式で、通信が途中で切れても、サーバーに残ったデータの続きから再開して完了することを検証する。"""

        # 最初のチャンクの途中 (3MB) で接続を切る
        server = FakeWebDAVServer(drop_connection_after_bytes=3 * 1024 * 1024)
        await server.start()
        try:
            target = webdav_target(
                webdav_url = f'{server.base_url}/dav/',
                webdav_chunked_upload = 'ContentRange',
                webdav_chunk_size_mb = 5,
            )
            with mock.patch.object(WebDAVBackupProvider, 'RESUMABLE_RESUME_INTERVAL_SECONDS', 0.0):
                await WebDAVBackupProvider(target).upload(self.local_path, 'hoge.m2ts', len(self.content))
        finally:
            await server.stop()
        self.assertEqual(server.files['/dav/hoge.m2ts'], self.content)
        # 再開後の最初の PUT は、切断された 3MB の位置から送られている
        put_count = len([method for method, _ in server.requests if method == 'PUT'])
        self.assertEqual(put_count, 3)  # 切断された PUT (0〜3MB で切断) + 3MB〜8MB + 8MB〜末尾 の計 3 回

    async def test_content_range_resumes_from_existing_partial(self) -> None:
        """前回のアップロードで残った一時ファイルがあれば、その続きから送ることを検証する。"""

        server = FakeWebDAVServer()
        await server.start()
        try:
            target = webdav_target(
                webdav_url = f'{server.base_url}/dav/',
                webdav_chunked_upload = 'ContentRange',
                webdav_chunk_size_mb = 5,
            )
            # 1 回目: 最初の PUT が終わった時点で例外を発生させ、一時ファイルを残したまま中断する
            provider = WebDAVBackupProvider(target)
            original_request = provider._WebDAVBackupProvider__request  # type: ignore[attr-defined]
            async def FailAfterFirstPut(session: Any, method: str, url: str, *args: Any, **kwargs: Any) -> int:
                status = await original_request(session, method, url, *args, **kwargs)
                if method == 'PUT':
                    raise BackupUploadError('simulated failure')
                return status
            with mock.patch.object(provider, '_WebDAVBackupProvider__request', FailAfterFirstPut):
                with self.assertRaisesRegex(BackupUploadError, 'simulated failure'):
                    await provider.upload(self.local_path, 'hoge.m2ts', len(self.content))
            partial_paths = [path for path in server.files if '.konomitv-upload-' in path]
            self.assertEqual(len(partial_paths), 1)
            self.assertEqual(len(server.files[partial_paths[0]]), 5 * 1024 * 1024)

            # 2 回目: 残りの約 5MB だけを送って完了する
            server.requests.clear()
            await WebDAVBackupProvider(target).upload(self.local_path, 'hoge.m2ts', len(self.content))
        finally:
            await server.stop()
        self.assertEqual(server.files['/dav/hoge.m2ts'], self.content)
        self.assertEqual(len([method for method, _ in server.requests if method == 'PUT']), 1)

    async def test_content_range_unsupported_server_is_reported(self) -> None:
        """Content-Range を無視するサーバーでは、ファイルを壊さずにエラーとして報告することを検証する。"""

        server = FakeWebDAVServer(ignore_content_range=True)
        await server.start()
        try:
            target = webdav_target(
                webdav_url = f'{server.base_url}/dav/',
                webdav_chunked_upload = 'ContentRange',
                webdav_chunk_size_mb = 5,
            )
            with self.assertRaisesRegex(BackupUploadError, 'does not support Content-Range'):
                await WebDAVBackupProvider(target).upload(self.local_path, 'hoge.m2ts', len(self.content))
        finally:
            await server.stop()
        # 壊れた一時ファイルは削除され、本来のファイル名でも保存されていない
        self.assertEqual(server.files, {})

    async def test_cloudflare_access_login_redirect_is_reported(self) -> None:
        """Cloudflare Access のログイン画面へリダイレクトされた場合に、認証失敗として例外になることを検証する。"""

        server = FakeWebDAVServer(redirect_to_access_login=True)
        await server.start()
        try:
            with self.assertRaisesRegex(BackupUploadError, 'Cloudflare Access login'):
                await WebDAVBackupProvider(webdav_target(webdav_url=f'{server.base_url}/dav/')).upload(
                    self.local_path, 'hoge.m2ts', len(self.content))
        finally:
            await server.stop()

    async def test_http_error_is_reported(self) -> None:
        """サービストークンが誤っていて 403 が返された場合に例外になることを検証する。"""

        server = FakeWebDAVServer(require_cloudflare_access=True)
        await server.start()
        try:
            with self.assertRaisesRegex(BackupUploadError, 'HTTP 403'):
                await WebDAVBackupProvider(webdav_target(webdav_url=f'{server.base_url}/dav/')).upload(
                    self.local_path, 'hoge.m2ts', len(self.content))
        finally:
            await server.stop()


class WebDAVRemoteFileSizeTest(unittest.IsolatedAsyncioTestCase):
    """WebDAVBackupProvider.getRemoteFileSize() を、実際の HTTP サーバーに対して検証する。"""

    async def test_remote_file_size(self) -> None:
        """既にあるファイルはサイズを、ないファイルは None を返すことを検証する。"""

        server = FakeWebDAVServer()
        await server.start()
        try:
            server.files['/dav/2026/hoge.m2ts'] = b'x' * 1234
            provider = WebDAVBackupProvider(webdav_target(webdav_url=f'{server.base_url}/dav/'))
            self.assertEqual(await provider.getRemoteFileSize('2026/hoge.m2ts'), 1234)
            self.assertIsNone(await provider.getRemoteFileSize('2026/none.m2ts'))
        finally:
            await server.stop()


class FolderBackupProviderTest(unittest.IsolatedAsyncioTestCase):
    """FolderBackupProvider のコピーを、一時フォルダに対して検証する。"""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.local_path = Path(self.temp_dir.name) / 'recording.m2ts'
        self.content = bytes(range(256)) * 40000  # 約 10MB
        self.local_path.write_bytes(self.content)
        self.destination_root = Path(self.temp_dir.name) / 'nas'
        self.destination_root.mkdir()

    async def asyncTearDown(self) -> None:
        self.temp_dir.cleanup()

    def folder_target(self, **overrides: Any) -> ServerSettingsBackupTarget:
        """コピー先のフォルダのバックアップ先の設定を作る。"""

        return ServerSettingsBackupTarget.model_validate({
            'name': 'folder', 'type': 'Folder', 'folder_path': str(self.destination_root), **overrides,
        })

    async def test_copy_creates_subfolders_and_leaves_no_partial(self) -> None:
        """サブフォルダを作成してコピーし、一時ファイルが残らないことを検証する。"""

        provider = FolderBackupProvider(self.folder_target())
        await provider.upload(self.local_path, '2026/12/番組 #1.m2ts', len(self.content))
        destination = self.destination_root / '2026' / '12' / '番組 #1.m2ts'
        self.assertEqual(destination.read_bytes(), self.content)
        self.assertEqual([path.name for path in destination.parent.iterdir()], ['番組 #1.m2ts'])
        self.assertEqual(await provider.getRemoteFileSize('2026/12/番組 #1.m2ts'), len(self.content))
        self.assertIsNone(await provider.getRemoteFileSize('2026/12/none.m2ts'))

    async def test_copy_resumes_from_partial(self) -> None:
        """前回中断した一時ファイルの続きからコピーすることを検証する。"""

        provider = FolderBackupProvider(self.folder_target())
        # 先頭 3MB だけコピーした状態の一時ファイルを用意し、その続きだけを読み出すことを確かめる
        import hashlib
        partial_key = hashlib.sha1(f'hoge.m2ts\n{len(self.content)}'.encode()).hexdigest()[:16]
        partial_path = self.destination_root / f'.konomitv-upload-{partial_key}.partial'
        partial_path.write_bytes(self.content[:3 * 1024 * 1024])
        read_offsets: list[int] = []
        original_open = open

        def TrackingOpen(file: Any, mode: str = 'r', *args: Any, **kwargs: Any) -> Any:
            handle = original_open(file, mode, *args, **kwargs)
            if Path(file) == self.local_path:
                original_seek = handle.seek
                def Seek(offset: int, *seek_args: Any) -> int:
                    read_offsets.append(offset)
                    return original_seek(offset, *seek_args)
                handle.seek = Seek
            return handle

        with mock.patch('builtins.open', TrackingOpen):
            await provider.upload(self.local_path, 'hoge.m2ts', len(self.content))
        self.assertEqual(read_offsets, [3 * 1024 * 1024])
        self.assertEqual((self.destination_root / 'hoge.m2ts').read_bytes(), self.content)
        self.assertFalse(partial_path.exists())

    async def test_missing_root_is_not_created(self) -> None:
        """コピー先のフォルダがない (マウントされていない) 場合は、作成せずにエラーにすることを検証する。"""

        missing_root = Path(self.temp_dir.name) / 'not-mounted'
        provider = FolderBackupProvider(self.folder_target(folder_path=str(missing_root)))
        with self.assertRaisesRegex(BackupUploadError, 'is the share mounted'):
            await provider.upload(self.local_path, 'hoge.m2ts', len(self.content))
        self.assertFalse(missing_root.exists())

    async def test_path_outside_root_is_rejected(self) -> None:
        """コピー先のフォルダの外を指すパスを拒否することを検証する。"""

        with self.assertRaises(BackupUploadError):
            await FolderBackupProvider(self.folder_target()).upload(self.local_path, '../escape.m2ts', len(self.content))


class BandwidthLimiterTest(unittest.TestCase):
    """BandwidthLimiter が、送ったデータ量に応じた待ち時間を返すことを検証する。"""

    def test_reserve_paces_transfers(self) -> None:
        """上限の速度で送り終える時刻まで待たせ、しばらく送っていなくても余裕を貯めすぎないことを検証する。"""

        with mock.patch('app.backup.BackupProviders.time.monotonic', return_value=100.0):
            limiter = BandwidthLimiter(bytes_per_second=1000)
            # 最初の 1 秒分は貯めた余裕で送れる
            self.assertAlmostEqual(limiter.reserve(1000), 0.0)
            # 続けて 2000 バイト送ると、合計 3 秒分のうち余裕の 1 秒を除いた 2 秒待つ
            self.assertAlmostEqual(limiter.reserve(2000), 2.0)
        # 長い時間が経っても、貯められる余裕は 1 秒分まで
        with mock.patch('app.backup.BackupProviders.time.monotonic', return_value=1000.0):
            self.assertAlmostEqual(limiter.reserve(3000), 2.0)

    def test_wait_sync_sleeps(self) -> None:
        """waitSync() が待ち時間だけ実際に待つことを検証する。"""

        limiter = BandwidthLimiter(bytes_per_second=10000)
        started_at = time.monotonic()
        limiter.waitSync(10000)
        limiter.waitSync(1000)
        self.assertGreaterEqual(time.monotonic() - started_at, 0.09)


class S3BackupProviderTest(unittest.IsolatedAsyncioTestCase):
    """S3BackupProvider が、種類ごとに正しいエンドポイント・リージョン・ストレージクラスで boto3 を呼ぶことを検証する。"""

    async def upload_with_mock(self, target: ServerSettingsBackupTarget, uploaded_size: int = 3) -> tuple[mock.MagicMock, mock.MagicMock]:
        """
        boto3 をモックに差し替えてアップロードし、セッションとクライアントのモックを返す。

        Args:
            target (ServerSettingsBackupTarget): バックアップ先の設定。
            uploaded_size (int): head_object が返すオブジェクトのサイズ。

        Returns:
            tuple[mock.MagicMock, mock.MagicMock]: boto3.Session と S3 クライアントのモック。
        """

        client = mock.MagicMock()
        client.head_object.return_value = {'ContentLength': uploaded_size}
        session = mock.MagicMock()
        session.return_value.client.return_value = client
        with tempfile.TemporaryDirectory() as temp_dir, mock.patch('app.backup.BackupProviders.boto3.Session', session):
            local_path = Path(temp_dir) / 'recording.m2ts'
            local_path.write_bytes(b'abc')
            await S3BackupProvider(target).upload(local_path, 'prefix/recording.m2ts', 3)
        return session, client

    def s3_target(self, **overrides: Any) -> ServerSettingsBackupTarget:
        """S3 互換ストレージのバックアップ先の設定を作る。"""

        return ServerSettingsBackupTarget.model_validate({
            'name': 's3', 's3_bucket': 'bucket', 's3_access_key_id': 'key', 's3_secret_access_key': 'secret', **overrides,
        })

    async def test_glacier_uses_glacier_storage_class_on_aws(self) -> None:
        """Glacier は AWS のエンドポイントで、ストレージクラス GLACIER を指定してアップロードすることを検証する。"""

        session, client = await self.upload_with_mock(self.s3_target(type='Glacier', s3_region='ap-northeast-1'))
        client_kwargs = session.return_value.client.call_args.kwargs
        self.assertIsNone(client_kwargs['endpoint_url'])
        self.assertEqual(client_kwargs['region_name'], 'ap-northeast-1')
        self.assertEqual(client.upload_file.call_args.kwargs['ExtraArgs']['StorageClass'], 'GLACIER')

    async def test_gcs_archive_defaults(self) -> None:
        """GCSArchive は Google Cloud Storage のエンドポイントと ARCHIVE ストレージクラスを使い、チェックサムを必要な場合に絞ることを検証する。"""

        session, client = await self.upload_with_mock(self.s3_target(type='GCSArchive'))
        client_kwargs = session.return_value.client.call_args.kwargs
        self.assertEqual(client_kwargs['endpoint_url'], 'https://storage.googleapis.com')
        self.assertEqual(client_kwargs['region_name'], 'auto')
        self.assertEqual(client_kwargs['config'].request_checksum_calculation, 'when_required')
        self.assertEqual(client.upload_file.call_args.kwargs['ExtraArgs']['StorageClass'], 'ARCHIVE')

    async def test_r2_and_b2_regions(self) -> None:
        """R2 はリージョン auto、B2 はエンドポイントの URL からリージョンを取得し、ストレージクラスを指定しないことを検証する。"""

        session, client = await self.upload_with_mock(self.s3_target(type='R2', s3_endpoint_url='https://acc.r2.cloudflarestorage.com'))
        self.assertEqual(session.return_value.client.call_args.kwargs['region_name'], 'auto')
        self.assertNotIn('StorageClass', client.upload_file.call_args.kwargs['ExtraArgs'])

        session, _ = await self.upload_with_mock(self.s3_target(type='B2', s3_endpoint_url='https://s3.us-west-004.backblazeb2.com'))
        self.assertEqual(session.return_value.client.call_args.kwargs['region_name'], 'us-west-004')

    async def test_remote_file_size(self) -> None:
        """head_object のサイズを返し、オブジェクトがない (404) 場合は None を返すことを検証する。"""

        client = mock.MagicMock()
        session = mock.MagicMock()
        session.return_value.client.return_value = client
        provider = S3BackupProvider(self.s3_target(type='S3', s3_region='ap-northeast-1'))
        with mock.patch('app.backup.BackupProviders.boto3.Session', session):
            client.head_object.return_value = {'ContentLength': 42}
            self.assertEqual(await provider.getRemoteFileSize('hoge.m2ts'), 42)
            client.head_object.side_effect = ClientError({'Error': {'Code': '404', 'Message': 'Not Found'}}, 'HeadObject')
            self.assertIsNone(await provider.getRemoteFileSize('hoge.m2ts'))
            client.head_object.side_effect = ClientError({'Error': {'Code': '403', 'Message': 'Forbidden'}}, 'HeadObject')
            with self.assertRaises(BackupUploadError):
                await provider.getRemoteFileSize('hoge.m2ts')

    async def test_size_mismatch_is_error(self) -> None:
        """アップロード後のオブジェクトのサイズが録画ファイルと異なる場合に例外になることを検証する。"""

        with self.assertRaisesRegex(BackupUploadError, 'size mismatch'):
            await self.upload_with_mock(self.s3_target(type='S3', s3_region='us-east-1'), uploaded_size=2)


class BackupSettingsTest(unittest.TestCase):
    """バックアップ先の設定の検証と保存先パスの組み立てを検証する。"""

    def test_validate_backup_target(self) -> None:
        """必須項目が足りない設定を検出することを検証する。"""

        self.assertIsNotNone(ValidateBackupTarget(webdav_target()))
        self.assertIsNotNone(ValidateBackupTarget(webdav_target(webdav_url='https://dav.example.com/', webdav_chunked_upload='Nextcloud')))
        r2 = ServerSettingsBackupTarget.model_validate({'name': 'r2', 'type': 'R2', 's3_bucket': 'b', 's3_access_key_id': 'k', 's3_secret_access_key': 's'})
        self.assertIn('s3_endpoint_url', ValidateBackupTarget(r2) or '')
        glacier = ServerSettingsBackupTarget.model_validate({'name': 'g', 'type': 'Glacier', 's3_bucket': 'b', 's3_access_key_id': 'k', 's3_secret_access_key': 's'})
        self.assertIn('s3_region', ValidateBackupTarget(glacier) or '')
        folder = ServerSettingsBackupTarget.model_validate({'name': 'f', 'type': 'Folder'})
        self.assertIn('folder_path', ValidateBackupTarget(folder) or '')
        relative_folder = ServerSettingsBackupTarget.model_validate({'name': 'f', 'type': 'Folder', 'folder_path': 'backup'})
        self.assertIn('absolute', ValidateBackupTarget(relative_folder) or '')

    def test_build_remote_path(self) -> None:
        """保存先フォルダと録画フォルダからの相対パスを、余分なスラッシュなしで連結することを検証する。"""

        self.assertEqual(BuildRemotePath(webdav_target(remote_prefix='/KonomiTV/'), PurePosixPath('2026/hoge.m2ts')), 'KonomiTV/2026/hoge.m2ts')
        self.assertEqual(BuildRemotePath(webdav_target(), PurePosixPath('hoge.m2ts')), 'hoge.m2ts')

    def test_duplicate_target_names_are_rejected(self) -> None:
        """バックアップ先の名前が重複している設定を拒否することを検証する。"""

        from app.config import ServerSettings
        with self.assertRaisesRegex(ValueError, 'must be unique'):
            ServerSettings.model_validate({'backup': {'targets': [{'name': 'a', 'type': 'WebDAV'}, {'name': 'a', 'type': 'S3'}]}})


if __name__ == '__main__':
    unittest.main()
