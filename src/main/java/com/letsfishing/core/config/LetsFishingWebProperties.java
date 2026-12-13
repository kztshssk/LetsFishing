package com.letsfishing.core.config;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;
import org.springframework.validation.annotation.Validated;

/**
 * 画面の共通の設定（{@code letsfishing.web.*}）。
 *
 * @param homePath トップページ（{@code /}）の遷移先。アプリ内のパスに限る（{@code //} で始まる別のホストへの遷移は認めない）
 */
@Validated
@ConfigurationProperties("letsfishing.web")
public record LetsFishingWebProperties(
        @DefaultValue("/spots") @NotBlank @Pattern(regexp = "/(?!/).*")
        String homePath) {}
