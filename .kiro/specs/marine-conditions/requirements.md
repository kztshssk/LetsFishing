# Requirements Document

## Introduction
釣行先を決めるには、風・波・天気・潮汐・日の出入り・潮回りを候補地ごとに複数のサイトで見比べる必要があり、手間がかかる。marine-conditions は、座標（と任意の潮位観測地点コード）と 1〜3 日先までの期間を受け取り、外部の予報（Open-Meteo の気象予報・海洋予報）と気象庁の潮位表から得た値、および計算で求めた値（日の出・日の入り、潮回り）を、単位と欠損の扱いをそろえた時間別・日別の条件データとして返す。外部への負荷を抑えるため取得結果を保存して再利用し、外部ソースの障害時もデータの欠けやフォールバックの有無を明示したうえで、取れた範囲の結果を返す。

本書では、条件データを要求する他機能（比較画面など）を「呼び出し元」、観測地点マスタやキャッシュ設定を管理する人を「運用者」と呼ぶ。

## Boundary Context
- **In scope**: 指定された座標・期間に対する気象（風・降水・天気）、波、潮汐（気象庁潮位表を主、海洋予報の海面高度をフォールバック）の取得と正規化、日の出・日の入りと潮回りの算出、取得結果の保存と再利用、潮位観測地点マスタと最寄り地点の自動選択、ソースごとの取得状態の提示、出典情報の提供、下流向けの条件データ形式の定義
- **Out of scope**: 釣り場の登録・保存（spot-registry が担当）、条件の比較表示・参考スコアの算出・天気コードの表示用ラベル化（spot-comparison が担当）、4 日以上先の予報、釣果データ、気象警報・注意報の取得、アプリの骨格・共通レイアウト・出典フッターの描画（spot-registry が用意する共通基盤が担当）
- **Adjacent expectations**: spot-registry は釣り場の座標と任意の潮位観測地点コードを持ち、呼び出し元がそれを引数として渡す。本機能は釣り場の登録情報を直接参照しない。spot-comparison は本機能が返す条件データ・警告フラグ・取得状態・出典情報だけを使って表示と採点を行う

## Requirements

### Requirement 1: 条件データの要求と入力検証
**Objective:** As a 呼び出し元, I want 座標と期間を渡すだけで時間別・日別の条件データをまとめて受け取りたい, so that 釣り場ごとに複数のサイトを巡回せずに条件を比較できる

#### Acceptance Criteria
1. When 呼び出し元が緯度・経度・開始日・終了日と任意の潮位観測地点コードを指定して条件データを要求したとき, the Marine Conditions Service shall 期間内の各日について、0 時から 23 時までの 1 時間ごとの条件データと 1 日ごとの条件データを 1 つの結果として返す
2. The Marine Conditions Service shall 開始日・終了日を Asia/Tokyo の暦日として解釈し、結果に含まれるすべての時刻をタイムゾーン情報付きの Asia/Tokyo の時刻で表す
3. If 期間が今日（Asia/Tokyo）より前の日、または今日から 3 日後より先の日を含む場合, the Marine Conditions Service shall 要求を受け付けず、期間が対象範囲外であることを示すエラーを返す
4. If 開始日が終了日より後の場合, the Marine Conditions Service shall 要求を受け付けず、期間の指定が不正であることを示すエラーを返す
5. If 緯度・経度が日本周辺の対象範囲（北緯 20〜46 度、東経 122〜154 度）の外にある場合, the Marine Conditions Service shall 要求を受け付けず、座標が対象範囲外であることを示すエラーを返す
6. If 指定された潮位観測地点コードが英大文字または数字 2 文字の形式でない場合, the Marine Conditions Service shall 要求を受け付けず、地点コードの形式が不正であることを示すエラーを返す
7. The Marine Conditions Service shall 釣り場の登録情報を参照せず、引数として渡された座標・期間・地点コードだけに基づいて結果を作る

### Requirement 2: 時間別の気象（風・降水・天気）
**Objective:** As a 呼び出し元, I want 1 時間ごとの風・降水・天気を統一した単位で受け取りたい, so that 風の強さや向き、雨の有無で釣りやすさを判断できる

#### Acceptance Criteria
1. When 条件データが要求されたとき, the Marine Conditions Service shall 各時刻について風速（m/s）、風向（度、風が吹いてくる方位）、最大瞬間風速（m/s）、降水量（mm）、天気コード（WMO 天気コード）を返す
2. The Marine Conditions Service shall 1 地点の気象の値を取得する外部呼び出しを、1 回の取得につき 1 回にまとめる
3. If 外部ソースがある時刻の値を返さなかった場合, the Marine Conditions Service shall その値を「値なし」として返し、0 や番兵値で代用しない

### Requirement 3: 時間別の波と格子点の距離
**Objective:** As a 呼び出し元, I want 1 時間ごとの波・うねりの値と、その値がどの地点の予報かを知りたい, so that 波の条件を判断しつつ、釣り場との距離による信頼性の差を考慮できる

#### Acceptance Criteria
1. When 条件データが要求されたとき, the Marine Conditions Service shall 各時刻について有義波高（m）、波向（度）、波の周期（秒）、うねりの波高（m）・波向（度）・周期（秒）を返す
2. When 波の値を取得したとき, the Marine Conditions Service shall 海洋予報が実際に値を返した格子点の緯度・経度と、指定座標からその格子点までの距離（km）を結果に含める
3. If 格子点までの距離が警告距離（既定 5 km、運用者が設定可能）以上の場合, the Marine Conditions Service shall 遠方格子点の警告フラグを立て、波の値が沖合の状況を表すことを示す
4. If 外部ソースがある時刻の波の値を返さなかった場合, the Marine Conditions Service shall その値を「値なし」として返し、0 や番兵値で代用しない

### Requirement 4: 気象庁潮位表による潮汐
**Objective:** As a 呼び出し元, I want 公式の潮位表に基づく潮位と満潮・干潮を受け取りたい, so that 潮の動きや満干の前後を正確に判断できる

#### Acceptance Criteria
1. Where 呼び出し元が潮位観測地点コードを指定した場合, the Marine Conditions Service shall その地点の潮位表を使い、地点が指定によって選ばれたことを結果に示す
2. When 潮位観測地点コードが指定されていないとき, the Marine Conditions Service shall 観測地点マスタから指定座標に最も近い地点を選び、その地点のコード・名称・座標・指定座標からの距離（km）と、自動選択であることを結果に示す
3. If 最も近い観測地点でも選択上限距離（既定 50 km、運用者が設定可能）より遠い場合, the Marine Conditions Service shall 気象庁の潮位を使える地点がないものとして扱う
4. When 気象庁の潮位表から期間内の全日の値が得られたとき, the Marine Conditions Service shall 各時刻の天文潮位（cm）と、各日の満潮・干潮それぞれ最大 4 回の時刻と潮位（cm）を返す
5. The Marine Conditions Service shall 気象庁由来の潮位が「潮位表基準面」からの高さであり平均海面からの高さではないことを、潮位の基準面として結果に明示する
6. If 潮位表の満潮・干潮の枠が空き枠である場合, the Marine Conditions Service shall その枠を満潮・干潮として含めず、空き枠を表す番兵値を結果に含めない
7. The Marine Conditions Service shall 観測地点マスタ（地点コード・名称・緯度・経度）を、運用者がプログラムを変更せずに更新できる形で保持する

### Requirement 5: 潮汐のフォールバック
**Objective:** As a 呼び出し元, I want 公式の潮位表が使えないときも代替の潮位と、その代替であることを知りたい, so that 潮汐の情報が全くない状態を避けつつ、精度の違いを誤解せずに済む

#### Acceptance Criteria
1. If 気象庁の潮位表から期間内の全日の値が得られない場合（観測地点がない、その年の潮位表に地点が掲載されていない、取得に失敗した場合を含む）, the Marine Conditions Service shall 海洋予報の海面高度（平均海面基準）を cm に換算した値を各時刻の潮位として返す
2. While 潮位がフォールバック値である間, the Marine Conditions Service shall 潮位ソースが代替であること、基準面が平均海面であること、フォールバックした理由を結果に示す
3. The Marine Conditions Service shall 1 つの結果の中で、気象庁の潮位と代替の潮位を混在させない
4. While 潮位がフォールバック値である間, the Marine Conditions Service shall 各日の満潮・干潮を 1 時間ごとの潮位の極大・極小から推定し、推定値であることを結果に示す
5. If 気象庁の潮位表も代替の海面高度も得られない場合, the Marine Conditions Service shall 潮位と満潮・干潮を「値なし」として返し、潮汐の取得状態を欠損として示す

### Requirement 6: 日の出・日の入りと潮回り
**Objective:** As a 呼び出し元, I want 日の出・日の入りと潮回りを日ごとに受け取りたい, so that 朝まずめ・夕まずめや大潮・小潮を考慮して時間帯を選べる

#### Acceptance Criteria
1. When 条件データが要求されたとき, the Marine Conditions Service shall 各日について指定座標での日の出・日の入りの時刻（Asia/Tokyo）を返す
2. When 条件データが要求されたとき, the Marine Conditions Service shall 各日について、その日の Asia/Tokyo 正午時点の月齢と、月齢から決めた潮回り（大潮・中潮・小潮・長潮・若潮のいずれか）を返す
3. The Marine Conditions Service shall 潮回りの判定に使う月齢と潮回りの対応表を文書として公開し、判定結果がその表と一致するようにする
4. If ある日の日の出または日の入りを算出できない場合, the Marine Conditions Service shall その値を「値なし」として返す
5. While 外部ソースが利用できない間, the Marine Conditions Service shall 日の出・日の入りと潮回りを外部ソースに依存せずに返す

### Requirement 7: 取得結果の保存と再利用
**Objective:** As a 運用者, I want 外部ソースへの問い合わせを必要最小限に抑えたい, so that 無料枠の利用上限を超えず、提供元に負荷をかけない

#### Acceptance Criteria
1. When 同じ地点（近接した座標を同一とみなす）の気象・波の予報が保存期間内に再び要求されたとき, the Marine Conditions Service shall 外部ソースに問い合わせず、保存済みの結果から応答する
2. The Marine Conditions Service shall 気象・波の予報の保存期間を 1〜3 時間の範囲で運用者が設定できるようにし、既定値を 2 時間とする
3. When 保存期間を過ぎた予報が要求されたとき, the Marine Conditions Service shall 外部ソースから取得し直して保存内容を更新する
4. The Marine Conditions Service shall 気象庁の潮位表を観測地点・年ごとに 1 度だけ取得し、以後は保存済みの内容を使う
5. If 潮位表がその年・地点について存在しない場合, the Marine Conditions Service shall 存在しないことを一定期間（既定 24 時間）記録し、その間は同じ潮位表を再要求しない
6. If 予報の再取得に失敗し、保存期間切れでも許容期間（既定 12 時間、運用者が設定可能）内の保存結果がある場合, the Marine Conditions Service shall その保存結果を使い、取得時刻と古いデータであることを結果に示す
7. The Marine Conditions Service shall 保存した取得結果をアプリの再起動後も再利用できるようにする

### Requirement 8: ソースごとの取得状態と障害時の劣化
**Objective:** As a 呼び出し元, I want どのデータが欠けているか、代替値かを知りたい, so that 欠けた情報を画面上で明示し、利用者が誤った判断をしないようにできる

#### Acceptance Criteria
1. The Marine Conditions Service shall 気象・波・潮汐のソースごとに、取得状態（正常・欠損・フォールバック）、データの取得時刻、古いデータかどうかを結果に含める
2. If いずれかの外部ソースが失敗、時間切れ、または利用上限による拒否を返した場合, the Marine Conditions Service shall 要求全体を失敗させず、そのソースの値を「値なし」とし、他のソースの値と取得状態を返す
3. If 外部ソースが 10 秒以内に応答しない場合, the Marine Conditions Service shall そのソースの取得を打ち切り、失敗として扱う
4. If すべての外部ソースが利用できない場合, the Marine Conditions Service shall 算出値（日の出・日の入り、潮回り）とすべてのソースが欠損である旨を含む結果を返す
5. If 外部ソースの応答が想定した形式でない場合, the Marine Conditions Service shall そのソースを欠損として扱い、不正な値を結果に含めない

### Requirement 9: 出典情報の提供
**Objective:** As a 呼び出し元, I want 利用したデータの出典表示を受け取りたい, so that 利用規約に沿った出典表示を画面に出せる

#### Acceptance Criteria
1. When 条件データを返すとき, the Marine Conditions Service shall 結果の作成に使ったソースの出典情報（表示文、リンク先、ライセンス名）を結果に含める
2. Where Open-Meteo の気象予報または海洋予報を使った場合, the Marine Conditions Service shall 「Weather data by Open-Meteo.com」、Open-Meteo へのリンク、CC BY 4.0 のライセンス表記を出典情報に含める
3. Where 気象庁の潮位表を使った場合, the Marine Conditions Service shall 「出典：気象庁ホームページ（潮位表）を加工して作成」と潮位表ページへのリンクを出典情報に含める
4. The Marine Conditions Service shall 個々の要求とは別に、本機能が使い得るすべてのソースの出典情報を一覧として提供する

### Requirement 10: 下流向けの条件データ形式
**Objective:** As a 下流機能の開発者, I want 単位・欠損・時刻の扱いが明確で安定した結果形式がほしい, so that 比較画面と採点を本機能の内部実装に依存せずに作れる

#### Acceptance Criteria
1. The Marine Conditions Service shall 結果の形式を文書化し、形式の版を結果に含める
2. The Marine Conditions Service shall 数値の項目名に単位を含め（例: m/s、度、mm、m、秒、cm、km）、欠損値を常に「値なし」で表す
3. The Marine Conditions Service shall 要求に使った座標・期間・指定された地点コードを結果に含める
4. The Marine Conditions Service shall 外部ソースを実ネットワークに接続せずに差し替えて検証できるようにする
