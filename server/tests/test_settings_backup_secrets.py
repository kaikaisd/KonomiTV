import unittest
from typing import Any
from unittest import mock

from fastapi import HTTPException

from app.config import ServerSettings
from app.routers import SettingsRouter
from app.routers.SettingsRouter import (
    BACKUP_SECRET_PLACEHOLDER,
    ServerSettingsAPI,
    ServerSettingsUpdateAPI,
)


def CreateSettings() -> ServerSettings:
    """ 認証情報を含むバックアップ先を 1 つ持つサーバー設定を作る """

    return ServerSettings.model_validate({
        'backup': {
            'targets': [{
                'name': 'nas',
                'type': 'WebDAV',
                'webdav_url': 'https://dav.example.com/',
                'webdav_username': 'user',
                'webdav_password': 'real-password',
                'cloudflare_access_client_id': 'client-id',
                'cloudflare_access_client_secret': '',
                'webdav_extra_headers': {'Authorization': 'Bearer real-token'},
            }],
        },
    })


class ServerSettingsBackupSecretsTest(unittest.IsolatedAsyncioTestCase):
    """ サーバー設定 API で、バックアップ先の設定と認証情報を管理者以外に見せず、保存時に元の値へ戻すことを検証する。 """

    async def test_targets_are_hidden_without_admin(self) -> None:
        # ログインしていない場合や管理者でない場合は、バックアップ先を 1 つも返さない
        with mock.patch.object(SettingsRouter, 'ReadCurrentConfig', return_value=CreateSettings()):
            settings = await ServerSettingsAPI(current_admin_user=None)
        self.assertEqual(settings.backup.targets, [])

    async def test_secrets_are_masked_for_admin(self) -> None:
        # 管理者には、設定されている認証情報だけを固定の文字列に置き換えて返す
        with mock.patch.object(SettingsRouter, 'ReadCurrentConfig', return_value=CreateSettings()):
            settings = await ServerSettingsAPI(current_admin_user=mock.Mock())
        target = settings.backup.targets[0]
        self.assertEqual(target.webdav_password, BACKUP_SECRET_PLACEHOLDER)
        self.assertEqual(target.cloudflare_access_client_secret, '')
        self.assertEqual(target.webdav_extra_headers, {'Authorization': BACKUP_SECRET_PLACEHOLDER})
        # 認証情報でない項目はそのまま返す
        self.assertEqual(target.webdav_username, 'user')
        self.assertEqual(target.cloudflare_access_client_id, 'client-id')

    async def SaveMasked(self, mutate: Any) -> ServerSettings:
        """ 管理者として取得した設定を mutate() で書き換えて保存し、config.yaml に保存される設定を返す """

        with mock.patch.object(SettingsRouter, 'ReadCurrentConfig', return_value=CreateSettings()):
            settings_raw = (await ServerSettingsAPI(current_admin_user=mock.Mock())).model_dump()
            mutate(settings_raw)
            with mock.patch.object(SettingsRouter, 'SaveConfig') as save_config:
                await ServerSettingsUpdateAPI(server_settings_raw=settings_raw, current_user=mock.Mock())
        return save_config.call_args.args[0]

    async def test_placeholders_are_restored_on_save(self) -> None:
        # 固定の文字列のまま送り返された認証情報は、保存済みの値に戻して保存する
        saved = await self.SaveMasked(lambda raw: None)
        target = saved.backup.targets[0]
        self.assertEqual(target.webdav_password, 'real-password')
        self.assertEqual(target.webdav_extra_headers, {'Authorization': 'Bearer real-token'})

    async def test_new_secret_and_rename_with_original_name(self) -> None:
        # 新しく入力した値はそのまま保存し、名前を変更しても original_name で保存済みの値を探せる
        def Mutate(raw: dict[str, Any]) -> None:
            raw['backup']['targets'][0]['original_name'] = 'nas'
            raw['backup']['targets'][0]['name'] = 'nas-renamed'
            raw['backup']['targets'][0]['cloudflare_access_client_secret'] = 'new-secret'

        target = (await self.SaveMasked(Mutate)).backup.targets[0]
        self.assertEqual(target.name, 'nas-renamed')
        self.assertEqual(target.webdav_password, 'real-password')
        self.assertEqual(target.cloudflare_access_client_secret, 'new-secret')

    async def test_unknown_placeholder_is_rejected(self) -> None:
        # 保存済みの値が見つからない固定の文字列は、空の値で保存してしまわないようエラーにする
        def Mutate(raw: dict[str, Any]) -> None:
            raw['backup']['targets'][0]['name'] = 'renamed-without-original-name'

        with self.assertRaises(HTTPException) as context:
            await self.SaveMasked(Mutate)
        self.assertEqual(context.exception.status_code, 422)
