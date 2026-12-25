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


def CreateSettings(telegram_bot_token: str = '1234567890:real-token') -> ServerSettings:
    """ Telegram 通知の Bot トークンを持つサーバー設定を作る """

    return ServerSettings.model_validate({
        'notification': {
            'telegram_notification_enabled': True,
            'telegram_bot_token': telegram_bot_token,
            'telegram_chat_id': '123456789',
        },
    })


class ServerSettingsTelegramBotTokenTest(unittest.IsolatedAsyncioTestCase):
    """ サーバー設定 API で、Telegram の Bot トークンを管理者以外に見せず、保存時に元の値へ戻すことを検証する。 """

    async def test_token_is_hidden_without_admin(self) -> None:
        # ログインしていない場合や管理者でない場合は、Bot トークンを空文字で返す
        with mock.patch.object(SettingsRouter, 'ReadCurrentConfig', return_value=CreateSettings()):
            settings = await ServerSettingsAPI(current_admin_user=None)
        self.assertEqual(settings.notification.telegram_bot_token, '')
        # Bot トークン以外の通知設定はそのまま返す
        self.assertEqual(settings.notification.telegram_chat_id, '123456789')
        self.assertTrue(settings.notification.telegram_notification_enabled)

    async def test_token_is_masked_for_admin(self) -> None:
        # 管理者には、設定されている Bot トークンを固定の文字列に置き換えて返す
        with mock.patch.object(SettingsRouter, 'ReadCurrentConfig', return_value=CreateSettings()):
            settings = await ServerSettingsAPI(current_admin_user=mock.Mock())
        self.assertEqual(settings.notification.telegram_bot_token, BACKUP_SECRET_PLACEHOLDER)

    async def test_empty_token_stays_empty_for_admin(self) -> None:
        # Bot トークンが未設定の場合は、管理者にも空文字のまま返す (未設定であることが分かるようにする)
        with mock.patch.object(SettingsRouter, 'ReadCurrentConfig', return_value=CreateSettings('')):
            settings = await ServerSettingsAPI(current_admin_user=mock.Mock())
        self.assertEqual(settings.notification.telegram_bot_token, '')

    async def test_token_is_not_modified_in_saved_settings(self) -> None:
        # 置き換えは返すコピーだけに行い、読み込んだ設定そのものは書き換えない
        current_settings = CreateSettings()
        with mock.patch.object(SettingsRouter, 'ReadCurrentConfig', return_value=current_settings):
            await ServerSettingsAPI(current_admin_user=mock.Mock())
        self.assertEqual(current_settings.notification.telegram_bot_token, '1234567890:real-token')

    async def SaveMasked(self, mutate: Any, current_settings: ServerSettings | None = None) -> ServerSettings:
        """ 管理者として取得した設定を mutate() で書き換えて保存し、config.yaml に保存される設定を返す """

        with mock.patch.object(SettingsRouter, 'ReadCurrentConfig', return_value=current_settings or CreateSettings()):
            settings_raw = (await ServerSettingsAPI(current_admin_user=mock.Mock())).model_dump()
            mutate(settings_raw)
            with mock.patch.object(SettingsRouter, 'SaveConfig') as save_config:
                await ServerSettingsUpdateAPI(server_settings_raw=settings_raw, current_user=mock.Mock())
        return save_config.call_args.args[0]

    async def test_placeholder_is_restored_on_save(self) -> None:
        # 固定の文字列のまま送り返された Bot トークンは、保存済みの値に戻して保存する
        saved = await self.SaveMasked(lambda raw: None)
        self.assertEqual(saved.notification.telegram_bot_token, '1234567890:real-token')

    async def test_new_token_is_saved(self) -> None:
        # 新しく入力した Bot トークンはそのまま保存する
        def Mutate(raw: dict[str, Any]) -> None:
            raw['notification']['telegram_bot_token'] = '9876543210:new-token'

        saved = await self.SaveMasked(Mutate)
        self.assertEqual(saved.notification.telegram_bot_token, '9876543210:new-token')

    async def test_cleared_token_is_saved(self) -> None:
        # Bot トークンを消して保存した場合は、空文字のまま保存する
        def Mutate(raw: dict[str, Any]) -> None:
            raw['notification']['telegram_bot_token'] = ''

        saved = await self.SaveMasked(Mutate)
        self.assertEqual(saved.notification.telegram_bot_token, '')

    async def test_unknown_placeholder_is_rejected(self) -> None:
        # 保存済みの Bot トークンがないのに固定の文字列が送られてきた場合、固定の文字列を保存してしまわないようエラーにする
        def Mutate(raw: dict[str, Any]) -> None:
            raw['notification']['telegram_bot_token'] = BACKUP_SECRET_PLACEHOLDER

        with self.assertRaises(HTTPException) as context:
            await self.SaveMasked(Mutate, CreateSettings(''))
        self.assertEqual(context.exception.status_code, 422)
