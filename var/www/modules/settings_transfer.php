<?php
    # Einstellungen exportieren und wieder einspielen (z. B. nach einem neuen Image).
    # Exportiert werden nur Einstellungs-Tabellen, keine Messwerte und keine Statusdaten.
    # Das Mail-Passwort ist mit einem geraeteeigenen Schluessel verschluesselt und wird nicht uebertragen.

    define('SETTINGS_FORMAT', 'pi-ager-settings');
    define('SETTINGS_FORMAT_VERSION', 1);

    # Tabelle => Art des Einspielens
    #   key     : Schluessel/Wert-Tabelle, vorhandene Schluessel werden aktualisiert
    #   row     : genau eine Zeile, gemeinsame Spalten werden aktualisiert
    #   by:<sp> : Zeilen werden ueber Spalte <sp> zugeordnet und aktualisiert, neue Zeilen bleiben
    #   replace : Tabelle wird komplett durch die Datei ersetzt
    function settings_transfer_tables() {
        return array(
            'config'                     => 'key',
            'debug'                      => 'key',
            'scale1_settings'            => 'key',
            'scale2_settings'            => 'key',
            'config_nfs_backup'          => 'row',
            'config_defrost'             => 'row',
            'config_current_check'       => 'row',
            'config_mqtt'                => 'row',
            'config_pushover'            => 'row',
            'config_telegram'            => 'row',
            'config_email_server'        => 'row',
            'humidity_offset'            => 'row',
            'atc_device_name'            => 'row',
            'config_messenger_event'     => 'by:event',
            'config_messenger_exception' => 'by:exception',
            'humidifier_params'          => 'by:id',
            'dehumidifier_params'        => 'by:id',
            'temperature_control_params' => 'by:id',
            'meat_sensortypes'           => 'by:id',
            'config_alarm'               => 'replace',
            'config_email_recipient'     => 'replace',
        );
    }

    # Spalten, die nie exportiert werden (geraetegebunden oder geheim ohne Nutzen)
    function settings_transfer_skip_columns() {
        return array('config_email_server' => array('password'));
    }

    function st_quote_ident($name) {
        return '"' . str_replace('"', '""', $name) . '"';
    }

    function st_table_exists($db, $table) {
        $stmt = $db->prepare('SELECT count(*) FROM sqlite_master WHERE type = "table" AND name = :n');
        $stmt->bindValue(':n', $table, SQLITE3_TEXT);
        return intval($stmt->execute()->fetchArray(SQLITE3_NUM)[0]) > 0;
    }

    function st_columns($db, $table) {
        $cols = array();
        $res = $db->query('PRAGMA table_info(' . st_quote_ident($table) . ')');
        while ($row = $res->fetchArray(SQLITE3_ASSOC)) {
            $cols[] = $row['name'];
        }
        return $cols;
    }

    function st_rows($db, $table, $cols) {
        $rows = array();
        $sel = implode(', ', array_map('st_quote_ident', $cols));
        $res = $db->query('SELECT ' . $sel . ' FROM ' . st_quote_ident($table) . ' ORDER BY rowid');
        while ($row = $res->fetchArray(SQLITE3_NUM)) {
            $rows[] = $row;
        }
        return $rows;
    }

    function st_open() {
        $db = new SQLite3('/var/www/config/pi-ager.sqlite3');
        $db->busyTimeout(10000);
        $db->enableExceptions(true);
        return $db;
    }

    # ---------------------------------------------------------------- Export
    function settings_export_data() {
        $db = st_open();
        $skip = settings_transfer_skip_columns();
        $tables = array();
        foreach (settings_transfer_tables() as $table => $mode) {
            if (!st_table_exists($db, $table)) {
                continue;
            }
            $cols = st_columns($db, $table);
            if (isset($skip[$table])) {
                $cols = array_values(array_diff($cols, $skip[$table]));
            }
            if ($mode == 'key') {
                # nur der neueste Wert je Schluessel
                $values = array();
                $res = $db->query('SELECT key, value FROM ' . st_quote_ident($table) . ' ORDER BY id');
                while ($row = $res->fetchArray(SQLITE3_ASSOC)) {
                    $values[$row['key']] = $row['value'];
                }
                $tables[$table] = array('mode' => 'key', 'values' => $values);
            }
            else {
                $tables[$table] = array('mode' => $mode, 'columns' => $cols, 'rows' => st_rows($db, $table, $cols));
            }
        }
        # Reifetabellen
        $agingtables = array();
        $res = $db->query('SELECT id, name FROM agingtables ORDER BY id');
        $names = array();
        while ($row = $res->fetchArray(SQLITE3_ASSOC)) {
            $names[$row['name']] = intval($row['id']);
        }
        foreach ($names as $name => $id) {
            $t = 'agingtable_' . $name;
            if (st_table_exists($db, $t)) {
                $cols = st_columns($db, $t);
                $agingtables[$name] = array('id' => $id, 'columns' => $cols, 'rows' => st_rows($db, $t, $cols));
            }
        }
        # gewaehlte Reifetabelle als Name, weil sich IDs zwischen Installationen unterscheiden
        $selected_id = intval($db->querySingle('SELECT value FROM config WHERE key = "agingtable" ORDER BY id DESC LIMIT 1'));
        $selected_name = array_search($selected_id, $names);
        $version = $db->querySingle('SELECT value FROM system WHERE key = "pi_ager_version" ORDER BY id DESC LIMIT 1');
        $db->close();
        return array(
            'format' => SETTINGS_FORMAT,
            'format_version' => SETTINGS_FORMAT_VERSION,
            'pi_ager_version' => $version,
            'exported' => date('c'),
            'hostname' => gethostname(),
            'tables' => $tables,
            'agingtables' => $agingtables,
            'selected_agingtable' => ($selected_name === false ? null : $selected_name),
        );
    }

    function settings_export_send() {
        $data = settings_export_data();
        $name = 'pi-ager-settings-' . preg_replace('/[^A-Za-z0-9_-]/', '', gethostname()) . '-' . date('Y-m-d_Hi') . '.json';
        header('Content-Type: application/json; charset=utf-8');
        header('Content-Disposition: attachment; filename="' . $name . '"');
        header('Cache-Control: no-store');
        echo json_encode($data, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    }

    # ---------------------------------------------------------------- Import
    # Gibt ein Protokoll zurueck: array('ok' => bool, 'lines' => array(...))
    # $apply = false: nur pruefen und anzeigen, nichts schreiben
    function settings_import($json_text, $apply) {
        $log = array();
        $data = json_decode($json_text, true);
        if (!is_array($data) || ($data['format'] ?? '') !== SETTINGS_FORMAT) {
            return array('ok' => false, 'lines' => array(_('settings import: not a pi-ager settings file')));
        }
        if (intval($data['format_version'] ?? 0) > SETTINGS_FORMAT_VERSION) {
            return array('ok' => false, 'lines' => array(_('settings import: file is from a newer version')));
        }
        $log[] = sprintf(_('settings import: file from %s, version %s, exported %s'),
                         htmlspecialchars($data['hostname'] ?? '?'), htmlspecialchars($data['pi_ager_version'] ?? '?'), htmlspecialchars($data['exported'] ?? '?'));
        $allowed = settings_transfer_tables();
        $skip = settings_transfer_skip_columns();
        $db = st_open();
        $now = time();
        try {
            $db->exec('BEGIN');
            foreach (($data['tables'] ?? array()) as $table => $tdata) {
                if (!isset($allowed[$table]) || !st_table_exists($db, $table)) {
                    $log[] = sprintf(_('settings import: table %s skipped (unknown)'), htmlspecialchars($table));
                    continue;
                }
                $mode = $allowed[$table];
                $cols_db = st_columns($db, $table);
                if ($mode == 'key') {
                    $changed = 0; $unknown = 0;
                    foreach (($tdata['values'] ?? array()) as $key => $value) {
                        $stmt = $db->prepare('SELECT count(*) FROM ' . st_quote_ident($table) . ' WHERE key = :k');
                        $stmt->bindValue(':k', $key, SQLITE3_TEXT);
                        if (intval($stmt->execute()->fetchArray(SQLITE3_NUM)[0]) == 0) {
                            $unknown++;
                            continue;
                        }
                        $stmt = $db->prepare('SELECT value FROM ' . st_quote_ident($table) . ' WHERE key = :k ORDER BY id DESC LIMIT 1');
                        $stmt->bindValue(':k', $key, SQLITE3_TEXT);
                        $old = $stmt->execute()->fetchArray(SQLITE3_NUM)[0];
                        if ((string)$old !== (string)$value) {
                            $changed++;
                            if ($apply) {
                                $set = 'value = :v' . (in_array('last_change', $cols_db) ? ', last_change = :t' : '');
                                $stmt = $db->prepare('UPDATE ' . st_quote_ident($table) . ' SET ' . $set . ' WHERE key = :k');
                                $stmt->bindValue(':v', $value);
                                $stmt->bindValue(':k', $key, SQLITE3_TEXT);
                                if (in_array('last_change', $cols_db)) { $stmt->bindValue(':t', $now, SQLITE3_INTEGER); }
                                $stmt->execute();
                            }
                        }
                    }
                    $log[] = sprintf(_('settings import: %s – %d changed, %d unknown keys skipped'), htmlspecialchars($table), $changed, $unknown);
                    continue;
                }
                $cols_file = $tdata['columns'] ?? array();
                $rows = $tdata['rows'] ?? array();
                $cols = array_values(array_intersect($cols_file, $cols_db));
                if (isset($skip[$table])) {
                    $cols = array_values(array_diff($cols, $skip[$table]));
                }
                $idx = array_flip($cols_file);
                if ($mode == 'row') {
                    if (count($rows) == 0) { continue; }
                    $row = $rows[0];
                    $count = intval($db->querySingle('SELECT count(*) FROM ' . st_quote_ident($table)));
                    if ($apply) {
                        if ($count == 0) {
                            st_insert($db, $table, $cols, $row, $idx);
                        }
                        else {
                            $sets = array(); foreach ($cols as $c) { if ($c != 'id') { $sets[] = st_quote_ident($c) . ' = :' . md5($c); } }
                            if ($sets) {
                                $stmt = $db->prepare('UPDATE ' . st_quote_ident($table) . ' SET ' . implode(', ', $sets) . ' WHERE rowid = (SELECT MIN(rowid) FROM ' . st_quote_ident($table) . ')');
                                foreach ($cols as $c) { if ($c != 'id') { $stmt->bindValue(':' . md5($c), $row[$idx[$c]]); } }
                                $stmt->execute();
                            }
                        }
                    }
                    $log[] = sprintf(_('settings import: %s – taken over'), htmlspecialchars($table));
                }
                elseif (strpos($mode, 'by:') === 0) {
                    $match = substr($mode, 3);
                    if (!in_array($match, $cols)) { continue; }
                    $updated = 0; $missing = 0;
                    foreach ($rows as $row) {
                        $stmt = $db->prepare('SELECT count(*) FROM ' . st_quote_ident($table) . ' WHERE ' . st_quote_ident($match) . ' = :m');
                        $stmt->bindValue(':m', $row[$idx[$match]]);
                        if (intval($stmt->execute()->fetchArray(SQLITE3_NUM)[0]) == 0) { $missing++; continue; }
                        $sets = array(); foreach ($cols as $c) { if ($c != $match && $c != 'id') { $sets[] = st_quote_ident($c) . ' = :' . md5($c); } }
                        if ($apply && $sets) {
                            $stmt = $db->prepare('UPDATE ' . st_quote_ident($table) . ' SET ' . implode(', ', $sets) . ' WHERE ' . st_quote_ident($match) . ' = :m');
                            foreach ($cols as $c) { if ($c != $match && $c != 'id') { $stmt->bindValue(':' . md5($c), $row[$idx[$c]]); } }
                            $stmt->bindValue(':m', $row[$idx[$match]]);
                            $stmt->execute();
                        }
                        $updated++;
                    }
                    $log[] = sprintf(_('settings import: %s – %d rows taken over, %d not present in this version'), htmlspecialchars($table), $updated, $missing);
                }
                elseif ($mode == 'replace') {
                    if ($apply) {
                        $db->exec('DELETE FROM ' . st_quote_ident($table));
                        foreach ($rows as $row) { st_insert($db, $table, $cols, $row, $idx); }
                    }
                    $log[] = sprintf(_('settings import: %s – %d rows'), htmlspecialchars($table), count($rows));
                }
            }
            # Reifetabellen: gleichnamige werden ersetzt, neue angelegt
            $vorlage = 'CREATE TABLE IF NOT EXISTS %s (\'id\' INTEGER DEFAULT 0 PRIMARY KEY NOT NULL, \'modus\' INTEGER, "setpoint_humidity" INTEGER, "setpoint_temperature" INTEGER, "circulation_air_duration" INTEGER, "circulation_air_period" INTEGER, "exhaust_air_duration" INTEGER, "exhaust_air_period" INTEGER, \'hours\' INTEGER DEFAULT 1 NOT NULL, \'comment\' TEXT)';
            foreach (($data['agingtables'] ?? array()) as $name => $tdata) {
                if (!preg_match('/^[A-Za-z0-9_-]{1,40}$/', $name)) {
                    $log[] = sprintf(_('settings import: aging table %s skipped (invalid name)'), htmlspecialchars($name));
                    continue;
                }
                $t = 'agingtable_' . $name;
                $exists = st_table_exists($db, $t);
                if ($apply) {
                    $db->exec(sprintf($vorlage, st_quote_ident($t)));
                    $stmt = $db->prepare('SELECT count(*) FROM agingtables WHERE name = :n');
                    $stmt->bindValue(':n', $name, SQLITE3_TEXT);
                    if (intval($stmt->execute()->fetchArray(SQLITE3_NUM)[0]) == 0) {
                        # bisherige ID behalten, wenn sie hier frei ist
                        $id = intval($tdata['id'] ?? 0);
                        $frei = $id > 0 && intval($db->querySingle('SELECT count(*) FROM agingtables WHERE id = ' . $id)) == 0;
                        $stmt = $db->prepare($frei ? 'INSERT INTO agingtables (id, name) VALUES (:i, :n)' : 'INSERT INTO agingtables (name) VALUES (:n)');
                        if ($frei) { $stmt->bindValue(':i', $id, SQLITE3_INTEGER); }
                        $stmt->bindValue(':n', $name, SQLITE3_TEXT);
                        $stmt->execute();
                    }
                    $cols_db = st_columns($db, $t);
                    $cols = array_values(array_intersect($tdata['columns'] ?? array(), $cols_db));
                    $idx = array_flip($tdata['columns'] ?? array());
                    $db->exec('DELETE FROM ' . st_quote_ident($t));
                    foreach (($tdata['rows'] ?? array()) as $row) { st_insert($db, $t, $cols, $row, $idx); }
                }
                $log[] = sprintf($exists ? _('settings import: aging table %s replaced (%d phases)') : _('settings import: aging table %s added (%d phases)'),
                                 htmlspecialchars($name), count($tdata['rows'] ?? array()));
            }
            # gewaehlte Reifetabelle ueber den Namen zuordnen
            $sel = $data['selected_agingtable'] ?? null;
            if ($sel !== null && $apply) {
                $stmt = $db->prepare('SELECT id FROM agingtables WHERE name = :n');
                $stmt->bindValue(':n', $sel, SQLITE3_TEXT);
                $row = $stmt->execute()->fetchArray(SQLITE3_NUM);
                if ($row) {
                    $stmt = $db->prepare('UPDATE config SET value = :v WHERE key = "agingtable"');
                    $stmt->bindValue(':v', intval($row[0]), SQLITE3_INTEGER);
                    $stmt->execute();
                }
            }
            if ($sel !== null) {
                $log[] = sprintf(_('settings import: selected aging table %s'), htmlspecialchars($sel));
            }
            $db->exec($apply ? 'COMMIT' : 'ROLLBACK');
        }
        catch (Exception $e) {
            $db->exec('ROLLBACK');
            $db->close();
            return array('ok' => false, 'lines' => array_merge($log, array(_('settings import: error, nothing was changed') . ' (' . htmlspecialchars($e->getMessage()) . ')')));
        }
        $db->close();
        $mail = $data['tables']['config_email_server'] ?? null;
        if ($mail && count($mail['rows'] ?? array()) > 0 && trim((string)($mail['rows'][0][array_search('server', $mail['columns'])] ?? '')) !== '') {
            $log[] = _('settings import: please enter the e-mail password again on the notification page');
        }
        return array('ok' => true, 'lines' => $log);
    }

    function st_insert($db, $table, $cols, $row, $idx) {
        if (!$cols) { return; }
        $ph = array(); foreach ($cols as $c) { $ph[] = ':' . md5($c); }
        $stmt = $db->prepare('INSERT INTO ' . st_quote_ident($table) . ' (' . implode(', ', array_map('st_quote_ident', $cols)) . ') VALUES (' . implode(', ', $ph) . ')');
        foreach ($cols as $c) { $stmt->bindValue(':' . md5($c), $row[$idx[$c]]); }
        $stmt->execute();
    }
