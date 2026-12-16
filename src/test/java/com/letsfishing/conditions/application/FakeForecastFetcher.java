package com.letsfishing.conditions.application;

import com.letsfishing.core.Coordinates;
import java.time.LocalDate;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;

/**
 * テスト用の、予報の取得の出力 port のフェイクの共通部分。
 *
 * <ul>
 *   <li>{@link #willReturn} で積んだ結果を、呼ばれた順に 1 つずつ返す
 *   <li>積んだ結果がないのに呼ばれたら {@link IllegalStateException}（取得しないはずの場面で取得したことを見逃さないため）
 *   <li>呼ばれた引数を {@link #calls()} に記録する
 * </ul>
 *
 * @param <T> 系列の型
 */
abstract class FakeForecastFetcher<T> {

    /** 1 回の呼び出しの引数。 */
    record Call(Coordinates location, LocalDate startDate, LocalDate endDate) {}

    private final Deque<FetchResult<T>> scripted = new ArrayDeque<>();
    private final List<Call> calls = new ArrayList<>();

    /** 次の呼び出しで返す結果を積む。 */
    @SafeVarargs
    final FakeForecastFetcher<T> willReturn(FetchResult<T>... results) {
        scripted.addAll(List.of(results));
        return this;
    }

    /** これまでの呼び出し（古い順）。 */
    final List<Call> calls() {
        return List.copyOf(calls);
    }

    final FetchResult<T> next(Coordinates location, LocalDate startDate, LocalDate endDate) {
        calls.add(new Call(location, startDate, endDate));
        FetchResult<T> result = scripted.poll();
        if (result == null) {
            throw new IllegalStateException("no scripted result for " + location + " " + startDate + ".." + endDate);
        }
        return result;
    }
}
