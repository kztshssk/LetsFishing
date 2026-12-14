// 方位の計算（要件 3.1、3.4）。DOM にも Leaflet にも依存しない純粋な関数だけを置く。

/** 度をラジアンに変える。 */
function toRadians(deg) {
    return (deg * Math.PI) / 180;
}

/**
 * from から to へ向かう大圏の初期方位を、北を 0°として時計回りの整数度（0〜359）で返す。
 * 角度は Math.round で整数に丸め、360 になる値は 0 に収める。同じ地点どうしは 0 を返す。
 *
 * @param {{lat: number, lng: number}} from 起点（釣り場の位置）
 * @param {{lat: number, lng: number}} to 終点（地図でクリックした海側の地点）
 * @returns {number} 0〜359 の整数度
 */
export function initialBearingDeg(from, to) {
    const phi1 = toRadians(from.lat);
    const phi2 = toRadians(to.lat);
    const deltaLambda = toRadians(to.lng - from.lng);
    const y = Math.sin(deltaLambda) * Math.cos(phi2);
    const x = Math.cos(phi1) * Math.sin(phi2) - Math.sin(phi1) * Math.cos(phi2) * Math.cos(deltaLambda);
    const deg = Math.round((Math.atan2(y, x) * 180) / Math.PI);
    return ((deg % 360) + 360) % 360;
}
