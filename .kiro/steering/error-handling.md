# エラー処理の方針

[目的: エラーの分類、層ごとの扱い、画面への出し方、ログを統一し、外部ソースの障害でもアプリ全体を止めない]

> 外部ソースの障害・タイムアウト・キャッシュの扱いは marine-conditions の design で確定した内容に同期済み。他の spec の design で確定したら、その都度同期する。
> 層と依存の規約は `architecture.md`、ログの出力先とアラームは `deployment.md` を参照。
> 判断の理由・比較した案・見直す条件は ADR を正本とする（[ADR-0008](../../docs/adr/0008-external-failures-as-values.md)、[ADR-0009](../../docs/adr/0009-no-retry-in-request.md)）。判断を変えるときは、先に ADR を書いてからこのファイルを同期する。

## 基本の考え方

- **想定内の失敗と想定外の失敗を分ける**: 入力の誤り、業務ルールの違反、外部ソースの障害は「想定内」として、発生した層の近くで型として扱う。それ以外は「想定外」として共通のハンドラまで上げ、500 にする
- **外部ソースの障害は値で返す**: 予報や潮位表が取れないことは、このアプリでは日常的に起こる。例外で要求全体を失敗させず、ソースごとの取得状態（正常・欠損・フォールバック・古いデータ）として結果に含め、画面まで運ぶ
- **ドメインは画面の言葉を持たない**: ドメインとユースケースは安定したエラーコードを持つ型を返す・投げるだけにする。日本語のメッセージへの変換は入力アダプタが行う
- **設定の誤りは起動時に止める**: 必須の設定値、採点のしきい値の順序などは `@ConfigurationProperties` の検証で起動時に確かめ、実行中に見つけることを避ける

### この方式を選んだ理由

基幹システムでは、外部システムとの連携の失敗と業務エラーの扱いが、画面やバッチなど入口ごとにばらつきやすい。失敗を「型」として中心で定義し、入口ごとの見せ方をアダプタに閉じておけば、入口（バッチ、API、イベント）が増えても中心は変えずに済む。

## エラーの分類

| 分類 | 例 | 表し方 | 画面への出し方 | ログ |
|---|---|---|---|---|
| 入力の誤り | 名前が空、方位が範囲外 | Bean Validation のエラー | 422。フォームを入力値を保ったまま再表示し、項目ごとにエラーを示す | 出さない |
| 業務ルールの違反 | 名前の重複、期間が対象外、更新の競合 | 公開 API の業務例外（エラーコード付き） | 409 / 422 / 404。フォームか画面の所定の位置にメッセージを示す | DEBUG |
| 外部ソースの障害 | 時間切れ、5xx、429、形式が想定外 | 出力 port の戻り値（取得状態） | 正常な応答（200）の中で、欠け・代替・古いデータとして示す | WARN |
| 想定外の失敗 | DB の接続断、バグ | 例外のまま上げる | 5xx。共通のエラー画面か、エラーの部分 HTML | ERROR（スタックトレース付き） |

- ドメインの不変条件の違反（値オブジェクトに範囲外の値を渡した、など）は、画面の入力検証を通った後では起こらないはずのものとして、`IllegalArgumentException` などで「想定外の失敗」として扱う。利用者向けの検証は入力アダプタと業務例外で行う

## 層ごとの扱い

| 層 | 行うこと | 行わないこと |
|---|---|---|
| `domain` | 業務ルールを判定し、違反を業務例外で表す。不変条件を守る | ログ出力、HTTP や画面の知識を持つこと |
| `application` | 業務例外をそのまま上げる。出力 port が返した取得状態を、結果の `record` に詰める | 外部 API の例外型（`RestClientException` など）を扱うこと |
| `adapter/out` | 技術の例外を捕まえ、出力 port の約束に変換する（取得状態、または業務例外）。WARN のログを出す（例外: 出力アダプタが本文をそのまま返し、application が解析して形式の誤りを見つける場合は、application で WARN を 1 回出す） | 技術の例外をそのまま中心へ漏らすこと |
| `adapter/in/web` | 業務例外とエラーコードを、HTTP ステータスと日本語のメッセージに変換する | 業務判断、例外の握りつぶし |
| `core` の共通ハンドラ | 想定外の例外を 500 にし、ERROR のログを 1 回だけ出す | 業務例外の個別の扱い |

### 業務例外

- 各モジュールの公開 API（パッケージ直下）に置き、`core` の共通の基底クラスを継承する。非検査例外にする（`@Transactional` の既定でロールバックさせるため）
- 名前は `...Exception`。エラーコードは `<モジュール>.<内容>` の形の安定した文字列にする

```java
// core/BusinessException.java — 素の Java
public abstract class BusinessException extends RuntimeException {
    private final String code;
    protected BusinessException(String code, String detail) { super(detail); this.code = code; }
    public String code() { return code; }
}

// spots/DuplicateSpotNameException.java — 公開 API
public final class DuplicateSpotNameException extends BusinessException {
    public DuplicateSpotNameException(String name) {
        super("spots.duplicate-name", "spot name already exists: " + name);
    }
}
```

- 例外の `message` は開発者向け（英語、ログ用）とし、画面には出さない。画面の文言は `messages.properties` にエラーコードをキーとして置き、入力アダプタが `MessageSource` で引く

### 外部ソースの障害

- 外部 API の出力アダプタは、失敗しても例外を投げず、結果と取得状態を返す。出力 port の戻り値は sealed interface で「取得できた／できなかった（理由付き）」を表し、呼ぶ側が両方を扱わないとコンパイルが通らないようにする

```java
// conditions/application/WeatherForecastFetcher.java — 出力 port
public interface WeatherForecastFetcher {
    FetchResult<WeatherSeries> fetch(Coordinates location, LocalDate startDate, LocalDate endDate);
}

// conditions/application/FetchResult.java
public sealed interface FetchResult<T> {
    record Fetched<T>(T value, ZonedDateTime fetchedAt) implements FetchResult<T> {}
    record Failed<T>(SourceProblem reason, @Nullable Duration retryAfter) implements FetchResult<T> {}
}

// conditions/SourceProblem.java — 公開 API。取得の失敗の理由（前の 4 つ）と、欠損・代替の理由（後の 4 つ）
public enum SourceProblem {
    TIMEOUT, RATE_LIMITED, UPSTREAM_ERROR, MALFORMED_RESPONSE,
    BACKING_OFF, NO_STATION_NEARBY, NOT_PUBLISHED, INCOMPLETE_TABLE
}
```

- 形式が想定外の応答は、一部の値だけを使わず、そのソース全体を欠損として扱う。不正な値を下流に流さない

## タイムアウトとリトライ

- **タイムアウト**: 外部 API の `RestClient` には、接続と読み取りのタイムアウトを必ず設定する。1 回の呼び出しの上限は 10 秒（marine-conditions の要件）とし、設定値にする。Spring 7 の JDK `HttpClient` 用の実装は接続から本文の受け取りまでを 1 つのタイマーで数えるので、両方に同じ値を設定すれば 1 回の呼び出しがその値で打ち切られる
- **要求の中ではリトライしない**: 利用者を待たせないこと、Open-Meteo の利用上限（約 10,000 回/日、600 回/分）を消費しないことを優先する。代わりに、許容期間内の古いキャッシュで代用する
- **失敗の直後に取り直さない**: あるソースの取得に失敗したら、短い間（期間は marine-conditions の design で決め、設定値にする）同じソースへの要求を控え、古いキャッシュか欠損として返す。画面の再読み込みの連打が外部 API への連打にならないようにする
- **429（利用上限）**: 時間切れや 5xx と同じく障害として扱い、`RATE_LIMITED` として記録する。`Retry-After` があれば、上の控える期間に反映してよい
- **並行して取得する**: 1 つの要求で複数の外部ソースを使うときは、仮想スレッドで並行に取得し、待ち時間の上限を 1 ソース分（10 秒）に抑える。例外として、期間が年をまたぎ潮位表の保存結果がないときは 2 年分を順に取得するので最大約 20 秒になる（年末年始に限られるので受け入れる）
- **作り直せるデータの DB の失敗**: キャッシュの読み書きの失敗は WARN にとどめ、要求全体を失敗させない（読み出し → 保存結果なし、書き込み → 何もしない）。DB に接続できないときの `TransactionException`（`CannotCreateTransactionException`）も `DataAccessException` と同じく扱う
- **DB のトランザクションの外で取得する**: 外部 API の呼び出しを DB のトランザクションの中に入れない。最大 10 秒の待ちの間、DB の接続を握り続けないようにする

## 画面への出し方

- **ページ全体の要求**: 成功したら PRG（POST → リダイレクト → GET）にする。入力の誤りと業務ルールの違反は、ステータス 422 / 409 でフォームを再表示する
- **htmx の要求**: htmx 2 は既定で 4xx・5xx の応答を差し替えないため、共通レイアウトで `htmx.config.responseHandling` を設定し、422 と 409 と 5xx の応答も差し替える。エラーの部分 HTML は、要求ごとの差し替え先にそのまま入る形にする
- **通信の失敗**（応答なし）: 共通のスクリプトで `htmx:sendError` を受け、差し替え先にエラーメッセージと再読み込みの操作を出す。5xx のときの部分 HTML と同じ見た目にする
- **モジュールの例外ハンドラ**: 各モジュールの `@ControllerAdvice` は、対象のコントローラーを `assignableTypes` で絞り、`@Order` で core の共通のハンドラ（最も低い優先度）より高い優先度を明示する
- **フォームの業務ルールの違反**: 名前の重複などをほかの入力の誤りと一緒にフォームへ出すときは、1つの応答にまとめるため 422 にする
- **要求の誤り**: 値の型が合わない、UTF-8 として読めない値などは、共通のハンドラが 400 にして共通レイアウトの `error/4xx` を出す（ERROR は出さない）
- **想定外の失敗の画面**: 「処理できませんでした」という一般的なメッセージと要求 ID だけを出す。スタックトレース、例外のメッセージ、SQL は出さない（`server.error.include-stacktrace=never`、`include-message=never`）
- **一部だけの失敗**: 比較画面などで一部の釣り場やソースが取れなくても、画面全体はエラーにせず、その行や項目に欠け・代替・古いデータを示す（spot-comparison の要件）

## ログ

- **1 回だけ出す**: 例外を捕まえて上に投げ直す層ではログを出さない。外部ソースの障害は出力アダプタで WARN、想定外の失敗は共通ハンドラで ERROR を出す。出力アダプタが本文をそのまま返し、application が解析して初めて形式の誤りが分かる場合（気象庁の潮位表）は、application で WARN を出す
- **ERROR は人の対応が必要なときだけ**: ERROR はアラームの対象になりうる。外部ソースの一時的な障害や、利用者の入力の誤りでは ERROR を出さない
- **要求 ID**: 共通のフィルタで、ALB が付ける `X-Amzn-Trace-Id` があればそれを、なければ新しい ID を MDC の `requestId` に入れる。構造化ログ（JSON）の全行と、エラー画面に同じ ID を出す
- **外部ソースの WARN に含める項目**: ソース名、失敗の理由（`SourceProblem`）、HTTP ステータス、かかった時間、対象の座標と期間（潮位表は地点記号と年）
- **出さないもの**: 釣り場のメモなど利用者が書いた本文、外部 API の応答の本文全体、接続情報や秘密情報

| レベル | 使う場面 |
|---|---|
| ERROR | 想定外の失敗。起動時の設定の誤り |
| WARN | 外部ソースの障害、作り直せるデータの DB の失敗。古いキャッシュでの代用では足さない（失敗した時点で 1 回出している） |
| INFO | 起動、外部ソースからの取得の成功（件数と時間）、マイグレーション |
| DEBUG | 業務例外、入力の誤り、調査用の詳細 |

## テスト

- 出力アダプタは、時間切れ、5xx、429、形式が想定外の応答のそれぞれについて、取得状態に変換されることを WireMock か `MockRestServiceServer` で確かめる
- ユースケースは、出力 port のフェイクで失敗を返させ、一部が欠けた結果になることを単体テストで確かめる
- 入力アダプタは、業務例外と入力の誤りが期待したステータスと画面の文言になることを `@WebMvcTest` で確かめる

## 見直すタイミング

次の場合は、このファイルを更新する:
- 画面以外の入口（バッチ、API、イベント）を追加する。入口ごとのエラーの見せ方を追記する
- 外部ソースが増え、要求の中での待ち時間の合計が問題になった（事前の取得のバッチ化を検討する。並列取得は marine-conditions で採用済み）
- 外部 API の失敗が多く、控える期間だけでは利用上限を守れなくなった（サーキットブレーカーの導入を検討する）

---
_created_at: 2026-12-12 — 外部ソースの障害を値として運ぶ方針と、層ごとの責務を、基幹システムの予行練習として先に決めた_
