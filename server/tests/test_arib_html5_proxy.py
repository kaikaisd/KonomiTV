import asyncio
import unittest

from fastapi import HTTPException

from app.routers.DataBroadcastingRouter import (
    ARIBHTML5ExternalProxyResolver,
    ReplaceReceiverIdentityInARIBHTML5JSON,
    ValidateARIBHTML5ExternalProxyURL,
)


class ARIBHTML5ExternalProxyURLTest(unittest.TestCase):
    """ ARIB HTML5 データ放送の外部通信プロキシが、許可ホスト以外へ中継しないことを確認する。 """

    def assertRejected(self, url: str) -> None:
        with self.assertRaises(HTTPException):
            ValidateARIBHTML5ExternalProxyURL(url)

    def test_allows_allowlisted_hosts(self) -> None:
        # 許可ホストへの HTTP(S) URL はそのまま返す
        for url in [
            'https://www.nhk.or.jp/data/4k/index.html?x=1',
            'http://api.qvc.jp/v1/items',
            'https://WWW.NHK.OR.JP:443/',
        ]:
            self.assertEqual(ValidateARIBHTML5ExternalProxyURL(url), url)

    def test_rejects_other_hosts_and_tricks(self) -> None:
        # 許可ホスト以外・サブドメインの後方一致・認証情報・非標準ポート・末尾ドット・制御文字はすべて拒否する
        for url in [
            'https://example.com/',
            'https://evil.www.nhk.or.jp/',
            'https://www.nhk.or.jp.evil.com/',
            'https://user:pass@www.nhk.or.jp/',
            'https://www.nhk.or.jp:8443/',
            'https://www.nhk.or.jp./',
            'https://www.nhk.or.jp/#fragment',
            'https://www.nhk.or.jp/\r\nX-Injected: 1',
            'ftp://www.nhk.or.jp/',
            'file:///etc/passwd',
            '//www.nhk.or.jp/',
            'http://127.0.0.1:7000/api/users/me',
        ]:
            self.assertRejected(url)

    def test_replaces_receiver_identity_only_in_values(self) -> None:
        # JSON の値に含まれる開発用受信機名だけを置換し、キー名はそのまま維持する
        replaced = ReplaceReceiverIdentityInARIBHTML5JSON({'huggy': ['Huggy-1', {'name': 'HUGGY'}], 'n': 1})
        self.assertEqual(replaced, {'huggy': ['test-1', {'name': 'test'}], 'n': 1})

    def test_resolver_rejects_private_addresses(self) -> None:
        # 許可ホストの DNS がプライベート IP を返した場合でも接続させない (DNS リバインディング対策)
        async def run() -> None:
            # aiohttp の Resolver は実行中のイベントループ上で生成する必要がある
            resolver = ARIBHTML5ExternalProxyResolver()
            try:
                with self.assertRaises(OSError):
                    await resolver.resolve('localhost', 80)
            finally:
                await resolver.close()

        asyncio.run(run())


if __name__ == '__main__':
    unittest.main()
