# Requirements Document

## Introduction
条件データ（風・波・天気・潮汐・日の出入り・潮回り）が揃っても、候補の釣り場ごと・日時ごとに見比べて「いつ、どこへ行くか」を決めるのは手間がかかる。spot-comparison は、比較対象に指定された釣り場について、今日から 3 日後までの条件を「釣り場（行）× 時間帯（列）」の一覧で表示し、各時間帯に条件ベースの参考スコアと、その根拠（どの条件で何点加点・減点したか）を併記する。スコアはあくまで参考値であり、最終的な判断は利用者が下す。あわせて、波の予報地点が遠いこと、データの欠け、潮位の代替値の使用、データの出典を画面に明示する。

本書では、比較画面を見て釣行先を決める人を「利用者」、採点のしきい値・重みなどの設定ファイルを管理する人を「運用者」と呼ぶ。

## Boundary Context
- **In scope**: 比較画面（釣り場×時間帯の一覧）、日付と時間帯の切り替え、時間帯ごとの参考スコアの算出と根拠の表示、波の予報地点が遠いときの警告、データの欠け・古いデータ・潮位の代替値の表示、比較画面に表示するデータの出典表示、採点のしきい値・重みの設定ファイル、天気コードの日本語表示
- **Out of scope**: 釣り場の登録・編集・削除と比較対象フラグの変更（spot-registry が担当）、条件データの取得・正規化・保存と再利用（marine-conditions が担当）、釣果に基づく採点、魚種別の推奨、通知、スマートフォン向けレイアウトの最適化、4 日以上先の比較、採点設定を画面から編集する機能
- **Adjacent expectations**: spot-registry は比較対象の釣り場の一覧（名前・座標・種別・海側の方位・任意の潮位観測地点コード）を提供する。marine-conditions は座標と期間に対する時間別・日別の条件データ、波の予報格子点までの距離と遠方警告、潮位のソースと基準面、ソースごとの取得状態、出典情報を提供し、外部への負荷を抑えるための保存と再利用を担う。共通レイアウトと必須出典のフッターは spot-registry が用意する共通基盤が描画する

## Requirements

### Requirement 1: 比較画面と比較対象の釣り場
**Objective:** As a 利用者, I want 比較対象にした釣り場を 1 つの画面で並べて見たい, so that 候補地を行き来せずに行き先を比較できる

#### Acceptance Criteria
1. When 利用者が比較画面を開いたとき, the Spot Comparison Service shall 比較対象に指定されているすべての釣り場を、釣り場一覧と同じ順序（名前順）で 1 釣り場 1 行として表示する
2. The Spot Comparison Service shall 各行に釣り場の名前と種別（堤防・磯・サーフ）を表示する
3. If 比較対象に指定された釣り場が 1 件もない場合, the Spot Comparison Service shall 一覧の代わりに比較対象がないことを伝えるメッセージと、釣り場一覧画面へのリンクを表示する
4. If 比較対象の釣り場の数が運用者の設定した表示上限を超える場合, the Spot Comparison Service shall 上限までの釣り場だけを表示し、表示していない釣り場があることとその件数を表示する
5. The Spot Comparison Service shall 共通レイアウトのナビゲーションに比較画面へのリンクを表示する
6. The Spot Comparison Service shall 比較画面から釣り場の登録・編集・削除・比較対象フラグの変更を行わない

### Requirement 2: 日付と時間帯の切り替え
**Objective:** As a 利用者, I want 比較する日付と時間帯の表示を切り替えたい, so that 行きたい日・時間に絞って候補地を見比べられる

#### Acceptance Criteria
1. The Spot Comparison Service shall 今日（Asia/Tokyo）から 3 日後までの 4 日を比較できる日付として提示し、1 度に 1 日分を表示する
2. When 利用者が日付を指定せずに比較画面を開いたとき, the Spot Comparison Service shall 翌日を表示する
3. The Spot Comparison Service shall 選択した日付について、時間帯を列として左から時刻順に並べる
4. When 利用者が表示間隔（1 時間ごと / 3 時間ごと）を切り替えたとき, the Spot Comparison Service shall 選択した間隔の時刻だけを列として表示する
5. When 利用者が表示範囲（終日 / 日中）を切り替えたとき, the Spot Comparison Service shall 選択した範囲に含まれる時刻だけを列として表示する
6. The Spot Comparison Service shall 表示範囲「日中」の開始・終了時刻を運用者が設定できるようにする
7. When 利用者が日付・表示間隔・表示範囲を切り替えたとき, the Spot Comparison Service shall 画面全体を再読み込みせずに一覧部分を更新し、選択内容をページの URL に反映する
8. When 利用者が選択内容を含む URL を開いたとき, the Spot Comparison Service shall その日付・表示間隔・表示範囲で一覧を表示する
9. If URL で指定された日付が比較できる範囲外であるか、日付・表示間隔・表示範囲の値が不正である場合, the Spot Comparison Service shall 不正な項目を既定値に置き換えて一覧を表示し、指定が無効だったことを表示する

### Requirement 3: 条件の一覧表示
**Objective:** As a 利用者, I want 風・波・天気・潮汐・日の出入り・潮回りを一覧で見たい, so that 複数のサイトを巡回せずに条件を把握できる

#### Acceptance Criteria
1. The Spot Comparison Service shall 各釣り場・各時間帯のセルに、風速（m/s）、風向（16 方位）、最大瞬間風速（m/s）、天気、降水量（mm）、有義波高（m）、潮位の動き（上げ・下げ・満潮付近・干潮付近）を表示する
2. The Spot Comparison Service shall 各セルの風向について、釣り場の海側の方位との関係（向かい風・追い風・横風）を表示する
3. The Spot Comparison Service shall 天気を天気コードに対応する日本語の表示名で表示する
4. If 天気コードに対応する表示名がない場合, the Spot Comparison Service shall 天気コードの数値を表示する
5. The Spot Comparison Service shall 各釣り場の行に、選択した日付の日の出・日の入りの時刻、潮回り（大潮・中潮・小潮・長潮・若潮）、満潮と干潮の時刻を表示する
6. When 利用者がセルを選択したとき, the Spot Comparison Service shall そのセルの全条件値（うねりの波高・周期・波向、波の周期・波向、潮位の値を含む）とスコアの内訳を、画面遷移せずに詳細として表示する
7. If 条件値が欠けている場合, the Spot Comparison Service shall その値を「—」で表示し、0 として表示しない

### Requirement 4: 潮位の表示とソースの区別
**Objective:** As a 利用者, I want 潮位がどのソース・基準面の値かを区別して見たい, so that 基準の異なる値を比べて誤解することを避けられる

#### Acceptance Criteria
1. The Spot Comparison Service shall 潮位の値（cm）を表示する箇所に、その釣り場の潮位の基準面（潮位表基準面 / 平均海面）を併記する
2. While ある釣り場の潮位が気象庁の潮位表に基づくとき, the Spot Comparison Service shall 潮位を潮位表基準面からの値のまま、または上げ・下げ・満潮付近・干潮付近の相対的な動きとして表示する
3. While ある釣り場の潮位が代替値（平均海面基準）であるとき, the Spot Comparison Service shall 代替値であることと代替になった理由を表示し、満潮・干潮の時刻に推定値であることを示す
4. The Spot Comparison Service shall 気象庁の潮位表に基づく潮位と代替値の潮位を、同じグラフや同じ軸に描かない
5. The Spot Comparison Service shall 潮位の数値を釣り場間で比較する表示（釣り場をまたいで潮位の大小を並べるグラフや順位付け）を提供しない
6. If ある釣り場の潮汐データがない場合, the Spot Comparison Service shall その釣り場の潮位・満干を「データなし」と表示する

### Requirement 5: 参考スコアの算出
**Objective:** As a 利用者, I want 時間帯ごとの条件を 1 つの参考スコアにまとめて見たい, so that 多数の条件を見比べる負担を減らせる

#### Acceptance Criteria
1. The Spot Comparison Service shall 各釣り場・各時刻について 0〜100 の整数の参考スコアを、基準点に採点項目ごとの加点・減点を合計し 0〜100 の範囲に収めた値として算出する
2. The Spot Comparison Service shall 風速について、弱いほど高く、強いほど低く採点する
3. The Spot Comparison Service shall 風向と釣り場の海側の方位の関係について、陸側から海側へ吹く風（追い風）を加点し、海側から陸側へ吹く風（向かい風）を減点し、横風は加点も減点もしない
4. The Spot Comparison Service shall 風向と海側の方位の関係による加点・減点の大きさを、釣り場の種別ごとの重みで変える
5. While 風速が設定された下限未満であるとき, the Spot Comparison Service shall 風向と海側の方位の関係による加点・減点を行わない
6. The Spot Comparison Service shall 有義波高について、釣り場の種別ごとのしきい値で採点する
7. The Spot Comparison Service shall 降水量について、多いほど低く採点する
8. The Spot Comparison Service shall 満潮・干潮の時刻の前後の設定された時間内にある時刻を、潮が動く時間帯として加点する
9. The Spot Comparison Service shall その日の潮回り（大潮・中潮・小潮・長潮・若潮）に応じて、潮回りごとに設定された点数を加点または減点する
10. The Spot Comparison Service shall 日の出・日の入りの時刻の前後の設定された時間内にある時刻（朝まずめ・夕まずめ）を加点する
11. The Spot Comparison Service shall 同じ条件データと同じ採点設定からは、常に同じスコアと根拠を算出する

### Requirement 6: スコアの根拠と参考値としての表示
**Objective:** As a 利用者, I want スコアがなぜその値なのかを確認したい, so that スコアを鵜呑みにせず自分で最終判断できる

#### Acceptance Criteria
1. The Spot Comparison Service shall スコアを表示するすべての箇所で、スコアが参考値であることを示す表示を画面上に置く
2. The Spot Comparison Service shall 各セルにスコアとあわせて、加点が最も大きい項目と減点が最も大きい項目の名前を表示する
3. When 利用者がセルの詳細を表示したとき, the Spot Comparison Service shall 採点項目ごとに、項目名・判定に使った値・加点または減点の点数・判定の説明（例: 「向かい風 6.2 m/s（磯）」）を表示する
4. The Spot Comparison Service shall 詳細に表示する各項目の点数と基準点の合計が、0〜100 の範囲に収める前のスコアと一致するように表示し、範囲に収めた場合はそのことを示す
5. The Spot Comparison Service shall スコアの高低を色の違いだけでなく数値でも表示する
6. The Spot Comparison Service shall 各釣り場の行で、表示している時間帯のうちスコアが最も高い時間帯を強調表示する

### Requirement 7: データ欠損時の採点と表示
**Objective:** As a 利用者, I want データが欠けているときにそれがわかる形でスコアを見たい, so that 欠けたデータに基づく高すぎる・低すぎるスコアを誤って信じずに済む

#### Acceptance Criteria
1. If 採点項目の判定に必要な値が欠けている場合, the Spot Comparison Service shall その項目を加点・減点なしとし、根拠に「データなし」と表示する
2. If スコアの算出で 1 つ以上の採点項目が「データなし」になった場合, the Spot Comparison Service shall そのセルのスコアに一部のデータが欠けていることを示す印を表示する
3. If 風速・有義波高・降水量のすべてが欠けている時刻の場合, the Spot Comparison Service shall その時刻のスコアを算出せず、スコアの代わりに「算出不可」と表示する
4. If ある釣り場の条件データの取得が失敗し結果が得られなかった場合, the Spot Comparison Service shall その釣り場の行に取得できなかったことを表示し、他の釣り場の行は通常どおり表示する

### Requirement 8: データ品質の警告
**Objective:** As a 利用者, I want データの限界や鮮度を画面上で知りたい, so that 値の信頼性を考慮して判断できる

#### Acceptance Criteria
1. If ある釣り場の波の予報地点が遠方警告の対象である場合, the Spot Comparison Service shall その釣り場の行に、波の値が沖合の状況を表すことと、予報地点までの距離（km）を表示する
2. While 遠方警告の対象である釣り場の波高で採点するとき, the Spot Comparison Service shall 波高の根拠に予報地点が遠いことを併記する
3. If ある釣り場の条件データのうち気象（風・降水・天気）・波・潮汐のいずれかの取得状態が欠損である場合, the Spot Comparison Service shall その釣り場の行に欠けているデータの種類を表示する
4. If ある釣り場の条件データに、保存期限を過ぎた古いデータが使われている場合, the Spot Comparison Service shall その釣り場の行に古いデータであることと、そのデータの取得時刻を表示する

### Requirement 9: 採点パラメータの設定
**Objective:** As a 運用者, I want 採点のしきい値と重みをプログラムを変えずに調整したい, so that 実際の釣行の感覚に合わせてスコアを育てられる

#### Acceptance Criteria
1. The Spot Comparison Service shall 基準点、各採点項目のしきい値と点数、釣り場の種別ごとの重み、向かい風・追い風・横風を判定する角度、風向の採点を行う風速の下限、満潮・干潮と日の出・日の入りの前後の時間、潮回りごとの点数を、運用者が編集できる設定ファイルから読み込む
2. The Spot Comparison Service shall 表示上限の釣り場数、表示範囲「日中」の開始・終了時刻、同時に条件データを要求する釣り場数の上限を、同じ設定ファイルから読み込む
3. Where 運用者が設定ファイルを用意していない場合, the Spot Comparison Service shall 同梱の既定の設定で動作する
4. If 設定ファイルの内容が不正（必須項目の欠落、型の誤り、範囲外の値、しきい値の順序の誤り）である場合, the Spot Comparison Service shall アプリケーションの起動時にエラーとし、不正な項目名を示す
5. When 運用者が設定ファイルを変更してアプリケーションを再起動したとき, the Spot Comparison Service shall 変更後の設定でスコアを算出する

### Requirement 10: 出典の表示
**Objective:** As a 利用者, I want 比較画面のデータがどこから来たかを知りたい, so that データの出どころを確認でき、利用条件を守れる

#### Acceptance Criteria
1. The Spot Comparison Service shall 比較画面の一覧の近くに、表示している条件データの作成に使われたソースの出典（表示文・リンク・ライセンス）を、重複なく表示する
2. The Spot Comparison Service shall 共通レイアウトのフッターに表示される必須の出典を、比較画面でも省略しない

### Requirement 11: 応答と外部への負荷
**Objective:** As a 利用者, I want 比較画面がすぐに開き、条件データの読み込み中であることがわかるようにしたい, so that 待ち時間に戸惑わずに済み、外部サービスの利用条件も守れる

#### Acceptance Criteria
1. When 利用者が比較画面を開いたとき, the Spot Comparison Service shall 条件データの取得を待たずに画面の枠（日付・時間帯の切り替えを含む）を表示し、一覧の読み込み中であることを表示する
2. The Spot Comparison Service shall 複数の釣り場の条件データを並行して要求し、同時に要求する釣り場の数を設定された上限以下に抑える
3. The Spot Comparison Service shall 一覧を 1 回表示するごとに、1 つの釣り場につき条件データを 1 回だけ要求し、日付・表示間隔・表示範囲の切り替えでは条件データの保存と再利用（marine-conditions が担当）に委ねて外部への要求を増やさない
4. If 一覧の読み込みが通信の失敗などで完了しなかった場合, the Spot Comparison Service shall 一覧の位置にエラーメッセージと再読み込みの操作を表示する
