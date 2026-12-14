package com.letsfishing.spots;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.core.BusinessException;
import java.sql.SQLException;
import org.junit.jupiter.api.Test;

class SpotExceptionsTest {

    @Test
    void 見つからない例外はspots_not_foundのコードを持つ業務例外になる() {
        SpotId id = SpotId.parse("3f2504e0-4f89-41d3-9a0c-0305e82c3301");

        SpotNotFoundException exception = new SpotNotFoundException(id);

        assertThat(exception).isInstanceOf(BusinessException.class);
        assertThat(exception.code()).isEqualTo("spots.not-found");
        assertThat(exception.getMessage()).contains("3f2504e0-4f89-41d3-9a0c-0305e82c3301");
    }

    @Test
    void 名前の重複の例外はspots_duplicate_nameのコードを持つ業務例外になる() {
        DuplicateSpotNameException exception = new DuplicateSpotNameException("城ヶ島");

        assertThat(exception).isInstanceOf(BusinessException.class);
        assertThat(exception.code()).isEqualTo("spots.duplicate-name");
        assertThat(exception.getMessage()).contains("城ヶ島");
    }

    @Test
    void 保存先の障害の例外は業務例外ではなく原因を保持する() {
        SQLException cause = new SQLException("connection refused");

        SpotStorageException exception = new SpotStorageException("failed to save spot", cause);

        assertThat(exception).isNotInstanceOf(BusinessException.class).isInstanceOf(RuntimeException.class);
        assertThat(exception).hasMessage("failed to save spot").hasCause(cause);
    }
}
