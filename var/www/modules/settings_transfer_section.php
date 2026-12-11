<?php
    # Abschnitt "Einstellungen sichern / einspielen" auf der Admin-Seite
    $st_result = null;
    $st_token = '';
    $st_dir = sys_get_temp_dir();
    if (isset($_POST['settings_import_check']) && isset($_FILES['settings_file']) && $_FILES['settings_file']['error'] == UPLOAD_ERR_OK) {
        $text = file_get_contents($_FILES['settings_file']['tmp_name']);
        $st_result = settings_import($text, false);
        if ($st_result['ok']) {
            $st_token = bin2hex(random_bytes(16));
            file_put_contents($st_dir . '/pi-ager-import-' . $st_token . '.json', $text);
        }
    }
    elseif (isset($_POST['settings_import_apply']) && preg_match('/^[0-9a-f]{32}$/', $_POST['settings_import_token'] ?? '')) {
        $file = $st_dir . '/pi-ager-import-' . $_POST['settings_import_token'] . '.json';
        if (!is_file($file)) {
            $st_result = array('ok' => false, 'lines' => array(_('settings import: please upload the file again')));
        }
        elseif (intval(get_table_value($current_values_table, $status_piager_key)) != 0) {
            $st_result = array('ok' => false, 'lines' => array(_('settings import: stop the pi-ager first')));
        }
        else {
            $st_result = settings_import(file_get_contents($file), true);
            unlink($file);
            if ($st_result['ok']) {
                logger('INFO', 'settings imported from file');
                # main.py neu starten, damit alle Werte neu gelesen werden
                shell_exec('sudo /var/sudowebscript.sh pkillmain');
                shell_exec('sudo /var/sudowebscript.sh startmain');
                $st_result['lines'][] = _('settings import: done, main.py was restarted');
                $st_result['done'] = true;
            }
        }
    }
?>
                                <hr>
                                <a id="settings_transfer"></a>
                                <h2 class="art-postheader"><?php echo _('settings backup'); ?></h2>
                                <div class="hg_container">
                                    <p style="text-align: left;"><?php echo _('settings backup helptext'); ?></p>
                                    <form method="post" name="settings_export_form">
                                        <button class="art-button" name="settings_export" value="1"><?php echo _('export settings'); ?></button>
                                    </form>
                                    <form method="post" name="settings_import_form" enctype="multipart/form-data" action="admin.php#settings_transfer" style="margin-top: 12px;">
                                        <input type="file" name="settings_file" accept=".json,application/json" required>
                                        <button class="art-button" name="settings_import_check" value="1"><?php echo _('check file'); ?></button>
                                    </form>
                                    <?php
                                        if ($st_result !== null) {
                                            $farbe = $st_result['ok'] ? '#1c1917' : '#C00000';
                                            echo '<ul style="text-align: left; color: ' . $farbe . ';">';
                                            foreach ($st_result['lines'] as $line) { echo '<li>' . $line . '</li>'; }
                                            echo '</ul>';
                                            if ($st_token != '') {
                                                echo '<form method="post" name="settings_import_apply_form" action="admin.php#settings_transfer">';
                                                echo '<input type="hidden" name="settings_import_token" value="' . $st_token . '">';
                                                echo '<p style="text-align: left;">' . _('settings import: apply hint') . '</p>';
                                                echo '<button class="art-button" name="settings_import_apply" value="1" onclick="return confirm(\'' . _('apply settings now?') . '\');">' . _('apply settings') . '</button>';
                                                echo '</form>';
                                            }
                                        }
                                    ?>
                                </div>
