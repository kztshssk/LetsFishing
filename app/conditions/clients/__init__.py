"""外部ソースの HTTP 取得だけを行うクライアント（パースもキャッシュもしない）。

httpx の ``AsyncClient`` は注入され、テストでは respx でモックする。取得失敗は
``SourceFetchError``（``clients/errors.py``）で通知する。
"""
