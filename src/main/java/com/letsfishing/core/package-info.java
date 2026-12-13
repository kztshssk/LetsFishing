/**
 * 全モジュールで共有する土台。共有の素の値、画面の骨格、横断的なフィルタとハンドラ、地図の共通部品だけを置く。
 *
 * <p>サブパッケージ（{@code core.web} など）も他のモジュールから使えるよう、開いたモジュールにする。機能モジュールには依存しない。
 */
@ApplicationModule(type = ApplicationModule.Type.OPEN)
package com.letsfishing.core;

import org.springframework.modulith.ApplicationModule;
