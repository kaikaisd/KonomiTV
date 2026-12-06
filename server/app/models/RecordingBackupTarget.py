# Type Hints を指定できるように
# ref: https://stackoverflow.com/a/33533514/17124142
from __future__ import annotations

from tortoise import fields
from tortoise.models import Model as TortoiseModel


class RecordingBackupTarget(TortoiseModel):
    """
    バックアップ先を初めて有効にした日時を、バックアップ先の名前ごとに保持する。
    include_existing が false のバックアップ先で、この日時以降に録画が完了したものだけをバックアップ対象にするために使う。
    """

    # データベース上のテーブル名
    class Meta(TortoiseModel.Meta):
        table: str = 'recording_backup_targets'

    id = fields.IntField(pk=True)
    # バックアップ先の名前 (config.yaml の backup.targets[].name)
    name = fields.CharField(255, unique=True)
    # バックアップ先を初めて有効にした日時
    first_enabled_at = fields.DatetimeField(auto_now_add=True)
