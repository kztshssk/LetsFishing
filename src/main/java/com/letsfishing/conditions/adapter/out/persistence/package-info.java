/** conditions の永続化アダプタ。予報のキャッシュなどの表を JPA で読み書きし、出力 port の約束（DB の失敗は例外にしない）に変える。 */
@SecondaryAdapter
package com.letsfishing.conditions.adapter.out.persistence;

import org.jmolecules.architecture.hexagonal.SecondaryAdapter;
