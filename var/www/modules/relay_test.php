<?php
    # Relaistest (Admin): ein Relais kurz einschalten, nur bei gestopptem Pi-Ager.
    # Die Ausfuehrung uebernimmt main.py (pi_ager_relay_test.py) ueber current_values.
    $relay_test_codes = array(
        1 => 'heater',
        2 => 'compressor',
        3 => 'humidifier',
        4 => 'dehumidifier',
        5 => 'circulating air',
        6 => 'exhausting air',
        7 => 'light',
        8 => 'uv light',
    );

    function relay_test_write($key, $value)
    {
        global $current_values_table, $value_field, $last_change_field, $key_field;
        open_connection();
        $now = strval(get_current_time());
        $exists = get_query_result('SELECT count(*) AS n FROM ' . $current_values_table . ' WHERE ' . $key_field . ' = "' . $key . '"')->fetchArray(SQLITE3_ASSOC);
        if (intval($exists['n']) == 0) {
            execute_query('INSERT INTO ' . $current_values_table . ' ("' . $key_field . '", "' . $value_field . '", "' . $last_change_field . '") VALUES ("' . $key . '", ' . intval($value) . ', ' . $now . ')');
        }
        else {
            execute_query('UPDATE ' . $current_values_table . ' SET "' . $value_field . '" = ' . intval($value) . ', "' . $last_change_field . '" = ' . $now . ' WHERE ' . $key_field . ' = "' . $key . '"');
        }
        close_database();
    }

    if (isset($_POST['relay_test']) && array_key_exists(intval($_POST['relay_test']), $relay_test_codes)) {
        if (intval(get_table_value($current_values_table, $status_piager_key)) == 0) {
            relay_test_write('relay_test_request', intval($_POST['relay_test']));
            logger('INFO', 'relay test requested: ' . $relay_test_codes[intval($_POST['relay_test'])]);
        }
    }
    if (isset($_POST['relay_test_stop'])) {
        relay_test_write('relay_test_request', -1);
    }

    $relay_test_piager_running = intval(get_table_value($current_values_table, $status_piager_key)) == 1;
    $relay_test_main_running = exec('pgrep -a python3 | grep main.py') != '';
    $relay_test_active = intval(get_table_value($current_values_table, 'relay_test_active'));
    $relay_test_requested = intval(get_table_value($current_values_table, 'relay_test_request'));
    $relay_test_lock_left = intval(get_table_value($current_values_table, 'relay_test_lock_until')) - time();
?>
                                <hr>
                                <h2 class="art-postheader"><?php echo _('relay test'); ?></h2>
                                <div class="hg_container">
                                    <form method="post" name="relay_test_form">
                                        <p style="text-align: left;"><?php echo _('relay test helptext'); ?></p>
                                        <?php
                                            if (!$relay_test_main_running) {
                                                echo '<p style="color: #C00000;">' . _('relay test: main.py is not running') . '</p>';
                                            }
                                            elseif ($relay_test_piager_running) {
                                                echo '<p style="color: #C00000;">' . _('relay test: stop the pi-ager first') . '</p>';
                                            }
                                            $relay_test_disabled = (!$relay_test_main_running || $relay_test_piager_running || $relay_test_active != 0 || $relay_test_requested > 0) ? ' disabled' : '';
                                        ?>
                                        <table style="width: 100%;">
                                            <?php
                                                foreach ($relay_test_codes as $code => $name) {
                                                    $state = ($relay_test_active == $code) ? '<img src="images/icons/status_on_20x20.png" alt=""> ' . _('on') : '<img src="images/icons/status_off_20x20.png" alt="">';
                                                    $disabled = $relay_test_disabled;
                                                    $note = '';
                                                    if ($code == 2 && $relay_test_lock_left > 0 && $disabled == '') {
                                                        $disabled = ' disabled';
                                                        $note = sprintf(_('compressor protection: available in %d min'), ceil($relay_test_lock_left / 60));
                                                    }
                                                    echo '<tr>';
                                                    echo '<td style="text-align: left; width: 40%;">' . _($name) . '</td>';
                                                    echo '<td style="width: 15%;">' . $state . '</td>';
                                                    echo '<td style="text-align: left;"><button class="art-button" name="relay_test" value="' . $code . '"' . $disabled . '>' . _('test 10 s') . '</button> <span style="font-size: small;">' . $note . '</span></td>';
                                                    echo '</tr>';
                                                }
                                            ?>
                                        </table>
                                        <?php
                                            if ($relay_test_active != 0 || $relay_test_requested > 0) {
                                                # laeuft: Restzeit anzeigen und nach Testende einmal neu laden
                                                $relay_test_left = ($relay_test_active != 0) ? max(1, 10 - (time() - intval(get_last_change($current_values_table, 'relay_test_active')))) : 2;
                                                echo '<button class="art-button" name="relay_test_stop" value="1">' . _('switch off now') . '</button> <span id="relay_test_countdown" style="font-size: small;"></span>';
                                                echo '<script>(function(){ var rest = ' . intval($relay_test_left) . '; var el = document.getElementById("relay_test_countdown");'
                                                   . ' function tick(){ if (el) { el.textContent = rest + " s"; } if (rest <= 0) { window.location.href = window.location.pathname + "#relay_test"; window.location.reload(); return; } rest--; setTimeout(tick, 1000); } tick(); })();</script>';
                                            }
                                        ?>
                                    </form>
                                </div>
