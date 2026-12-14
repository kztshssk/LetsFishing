package com.letsfishing.core.web;

import java.util.Objects;

/**
 * 共通ヘッダーのナビゲーションのリンク。各モジュールは自分の config でこの型の Bean を登録する。
 *
 * @param label 表示名
 * @param path アプリ内のパス（{@code /} で始まる）
 * @param order 並び順（小さいほど左）
 */
public record NavigationItem(String label, String path, int order) {

    public NavigationItem {
        Objects.requireNonNull(label, "label");
        Objects.requireNonNull(path, "path");
        if (label.isBlank()) {
            throw new IllegalArgumentException("ナビゲーションの表示名が空です");
        }
        if (!path.startsWith("/")) {
            throw new IllegalArgumentException("ナビゲーションのパスは / で始めます: " + path);
        }
    }
}
