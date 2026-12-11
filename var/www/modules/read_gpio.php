<?php
    # Schaltzustände der Relais und Eingänge lesen (WiringPi: gpio -g read <pin>)
    if (!function_exists('read_gpio_pin')) {
        function read_gpio_pin($pin) {
            return shell_exec('gpio -g read ' . intval($pin));
        }
    }

    # Relais sind aktiv LOW: 0 = eingeschaltet
    if (!function_exists('relay_png')) {
        function relay_png($value) {
            return (trim((string)$value) === '0') ? 'images/icons/status_on_20x20.png' : 'images/icons/status_off_20x20.png';
        }
    }

    if (!function_exists('status_png')) {
        function status_png($running) {
            return $running ? 'images/icons/status_on_20x20.png' : 'images/icons/status_off_20x20.png';
        }
    }

    $read_gpio_cooling_compressor = read_gpio_pin($gpio_cooling_compressor);   # Kühlung
    $read_gpio_heater             = read_gpio_pin($gpio_heater);               # Heizung
    $read_gpio_humidifier         = read_gpio_pin($gpio_humidifier);           # Luftbefeuchter
    $read_gpio_circulating_air    = read_gpio_pin($gpio_circulating_air);      # Umluft
    $read_gpio_exhausting_air     = read_gpio_pin($gpio_exhausting_air);       # Abluft
    $read_gpio_uv                 = read_gpio_pin($gpio_uv_light);             # UV-Licht
    $read_gpio_light              = read_gpio_pin($gpio_light);                # Licht
    $read_gpio_dehumidifier       = read_gpio_pin($gpio_dehumidifier);         # Entfeuchter
    $read_gpio_voltage            = read_gpio_pin($gpio_voltage);              # Spannung anliegend
    $read_gpio_battery            = read_gpio_pin($gpio_battery);              # Batterie schwach
    $read_gpio_digital_switch     = read_gpio_pin($gpio_digital_switch);       # Schalter

    # Laufen main.py, Reifeprogramm, Backup?
    $grepmain = (exec('pgrep -a python3 | grep main.py') != '') ? 1 : 0;
    $grepagingtable = intval(get_table_value($current_values_table, $status_agingtable_key));
    $grepbackup = shell_exec('ps ax | grep -v grep | grep pi-ager_backup.sh');
    $scale1_thread_alive = intval(get_table_value($current_values_table, $scale1_thread_alive_key));
    $scale2_thread_alive = intval(get_table_value($current_values_table, $scale2_thread_alive_key));

    # Symbole für die Statusanzeige
    $cooler_on_off_png       = relay_png($read_gpio_cooling_compressor);
    $heater_on_off_png       = relay_png($read_gpio_heater);
    $circulating_on_off_png  = relay_png($read_gpio_circulating_air);
    $exhausting_on_off_png   = relay_png($read_gpio_exhausting_air);
    $humidifier_on_off_png   = relay_png($read_gpio_humidifier);
    $uv_on_off_png           = relay_png($read_gpio_uv);
    $light_on_off_png        = relay_png($read_gpio_light);
    $dehumidifier_on_off_png = relay_png($read_gpio_dehumidifier);
    $agingtable_on_off_png   = status_png($grepagingtable != 0);
    $pi_ager_on_off_png      = status_png($grepmain != 0);

    logger('DEBUG', 'read_gpio performed');
?>
