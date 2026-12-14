package com.letsfishing.conditions;

import java.net.URI;
import org.jspecify.annotations.Nullable;
import org.springframework.modulith.NamedInterface;

/**
 * データの出典。
 *
 * @param source ソース名
 * @param text 表示する出典の文
 * @param link 出典のリンク
 * @param license ライセンス。なければ null
 */
@NamedInterface("query")
public record Attribution(
        String source, String text, URI link, @Nullable String license) {}
