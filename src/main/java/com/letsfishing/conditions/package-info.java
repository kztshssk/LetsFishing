/**
 * 釣り場の条件データ（気象・波・潮汐・日の出入り・潮回り）の取得、保存、算出。依存してよいのは {@code core} だけ。
 *
 * <p>釣り場の登録情報（{@code spots}）は参照せず、座標・期間・地点コードを引数で受け取る。
 */
@ApplicationModule(allowedDependencies = "core")
package com.letsfishing.conditions;

import org.springframework.modulith.ApplicationModule;
