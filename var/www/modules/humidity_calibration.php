<?php
    # Messung der maximal erreichbaren Schrankfeuchte (Allgemeine Konfiguration -> Feuchteregelung).
    # Ausfuehrung durch main.py (opt/pi-ager/pi_ager_humidity.py), Austausch ueber current_values.
    # GET: Status als JSON. POST action=start|abort: Messung starten/abbrechen.
    include 'names.php';
    include 'database.php';
    include 'funclib.php';
    include 'logging.php';

    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');

    function hc_value($key, $default = 0) {
        global $current_values_table;
        $v = get_table_value($current_values_table, $key);
        return ($v === null || $v === '') ? $default : 0 + $v;
    }

    $status_piager = intval(get_table_value($current_values_table, $status_piager_key));
    $main_running = exec('pgrep -a python3 | grep main.py') != '';
    $fehler = '';

    if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
        $action = $_POST['action'] ?? '';
        if ($action === 'start') {
            if (!$main_running || $status_piager != 1) {
                $fehler = 'not_running';
            }
            elseif (intval(hc_value('humidity_cal_state')) == 1) {
                $fehler = 'already_running';
            }
            else {
                write_current_value_num('humidity_cal_request', 1);
                logger('INFO', 'humidity calibration requested');
            }
        }
        elseif ($action === 'abort') {
            write_current_value_num('humidity_cal_request', -1);
        }
    }


    $sat = intval(get_table_value($config_settings_table, $saturation_point_key));
    $setpoint = floatval(get_table_value($config_settings_table, $setpoint_humidity_key));
    $modus = intval(get_table_value($config_settings_table, $modus_key));
    $h = floatval(get_table_value($config_settings_table, $humidifier_hysteresis_key));
    $d = floatval(get_table_value($config_settings_table, $dehumidifier_hysteresis_key));
    $ho = floatval(get_table_value($config_settings_table, $humidifier_hysteresis_offset_key));
    $do = floatval(get_table_value($config_settings_table, $dehumidifier_hysteresis_offset_key));

    # Empfehlung: Befeuchter-Hysterese so, dass der Ausschaltpunkt (Sollwert + Hysterese/2) erreichbar bleibt
    $spielraum = ($sat - 1) - ($setpoint + $ho);
    $empfehlung = null;
    if ($spielraum >= 1) {
        $empfehlung = max(2, min(30, floor(2 * $spielraum)));
    }

    echo json_encode(array(
        'state'        => intval(hc_value('humidity_cal_state')),
        'requested'    => intval(hc_value('humidity_cal_request')),
        'start'        => intval(hc_value('humidity_cal_start')),
        'end'          => intval(hc_value('humidity_cal_end')),
        'now'          => time(),
        'current'      => hc_value('humidity_cal_current'),
        'result'       => hc_value('humidity_cal_result'),
        'temperature'  => hc_value('humidity_cal_temp'),
        'old_sat'      => hc_value('humidity_cal_old_sat'),
        'saturation'   => $sat,
        'setpoint'     => $setpoint,
        'hum_hyst'     => $h,
        'recommended_hum_hyst' => $empfehlung,
        'setpoint_reachable'   => $spielraum >= 1,
        'thresholds'   => humidity_thresholds($setpoint, $h, $ho, $d, $do, $sat, $modus),
        'modus'        => $modus,
        'running'      => $main_running && $status_piager == 1,
        'error'        => $fehler,
    ));
