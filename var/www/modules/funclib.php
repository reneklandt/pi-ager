<?php
function convert_seconds_to_dhms($seconds) {
    $string = "";

    $days = intval(intval($seconds) / (3600*24));
    $hours = (intval($seconds) / 3600) % 24;
    $minutes = (intval($seconds) / 60) % 60;
    $seconds = (intval($seconds)) % 60;

    if ($days > 0) {
        if ($days == 1) {
            $string .= "$days" . ' ' . _('day') . ', ';
        }
        else {
            $string .= "$days" . ' ' . _('days') . ', ';
        }
    }
    if ($hours > 0) {
        if ($hours == 1) {
            $string .= "$hours" . ' ' . _('hour') . ', ';
        }
        else {
            $string .= "$hours" . ' ' . _('hours') . ', ';
        }
    }
    if ($minutes > 0) {
        if ($minutes == 1) {
            $string .= "$minutes" . ' ' . _('minute') . ', ';
        }
        else {
            $string .= "$minutes" . ' ' . _('minutes') . ', ';
        }
    }
//    if ($seconds > 0) {
        if ($seconds == 1) {
            $string .= "$seconds" . ' ' . _('second');
        }
        else {
            $string .= "$seconds" . ' ' . _('seconds');
        }
//    }

    return $string;
}

function convert_seconds_to_hours($seconds, $decimals) {
    
    return (number_format($seconds/3600.0, $decimals, '.', '') . ' ' . _('hours'));
}

// Schaltpunkte der Feuchteregelung - identisch mit opt/pi-ager/pi_ager_humidity.py (humidity_thresholds)
// Obergrenze saturation_point - 1 mit Mindestbreite, im Modus 4 Totzone zwischen Be- und Entfeuchtung.
function humidity_thresholds($setpoint, $hum_hyst, $hum_offset, $dehum_hyst, $dehum_offset, $saturation_point, $modus) {
    $min_band = 2.0;
    $sp = floatval($setpoint);
    $h = floatval($hum_hyst);   $ho = floatval($hum_offset);
    $d = floatval($dehum_hyst); $do = floatval($dehum_offset);
    $top = floatval($saturation_point) - 1.0;

    $hum_on = max(0.0, $sp - $h / 2.0 + $ho);
    $hum_off = min($sp + $h / 2.0 + $ho, $top);
    $band = max($min_band, $h / 2.0);
    if ($hum_off - $hum_on < $band) { $hum_on = max(0.0, $hum_off - $band); }

    $dehum_on = min($sp + $d / 2.0 + $do, $top);
    $dehum_off = max(0.0, $sp - $d / 2.0 + $do);
    $band = max($min_band, $d / 2.0);
    if ($dehum_on - $dehum_off < $band) { $dehum_off = max(0.0, $dehum_on - $band); }

    if (intval($modus) == 4) {
        $gap = max($min_band, min($h, $d) / 4.0);
        if ($hum_off > $dehum_on - $gap) {
            $hum_off = max(1.0, $dehum_on - $gap);
            if ($hum_off - $hum_on < $min_band) { $hum_on = max(0.0, $hum_off - $min_band); }
        }
        if ($dehum_off < $hum_on + $gap) { $dehum_off = min($dehum_on - 1.0, $hum_on + $gap); }
    }
    return array('hum_on' => round($hum_on, 1), 'hum_off' => round($hum_off, 1),
                 'dehum_on' => round($dehum_on, 1), 'dehum_off' => round($dehum_off, 1));
}

# find delay and offset for humidifier control by linear interpolation
function eval_humidifier_delay_offset( $humidity_parms, $setp_temp ) {
    $i = -1;
    $count = count($humidity_parms);
    foreach( $humidity_parms as $parms ) {
        if ($setp_temp < $parms['setpoint_temp']) {
            break;
        }
        $i++;
    }
    if ($i == -1) {
       $i = 0; 
    }
    if ($i > ($count - 2)) {
        $i = $count - 2;
    }
    $index0 = $i;
    $index1 = $i + 1; 
    
    $d = ($setp_temp - $humidity_parms[$index0]['setpoint_temp']) / ($humidity_parms[$index1]['setpoint_temp'] - $humidity_parms[$index0]['setpoint_temp']);  // setpoint temperature
    $delay = $humidity_parms[$index0]['delay_humidifier'] + $d * ($humidity_parms[$index1]['delay_humidifier'] - $humidity_parms[$index0]['delay_humidifier']);        // delay
    $offset = $humidity_parms[$index0]['offset_humidifier'] + $d * ($humidity_parms[$index1]['offset_humidifier'] - $humidity_parms[$index0]['offset_humidifier']);       // offset
    return [$delay, $offset];
}

# find delay and offset for dehumidifier control by linear interpolation
function eval_dehumidifier_delay_offset( $dehumidity_parms, $setp_temp ) {
    $i = -1;
    $count = count($dehumidity_parms);
    foreach( $dehumidity_parms as $parms ) {
        if ($setp_temp < $parms['setpoint_temp']) {
            break;
        }
        $i++;
    }
    if ($i == -1) {
       $i = 0; 
    }
    if ($i > ($count - 2)) {
        $i = $count - 2;
    }
    $index0 = $i;
    $index1 = $i + 1; 
    
    $d = ($setp_temp - $dehumidity_parms[$index0]['setpoint_temp']) / ($dehumidity_parms[$index1]['setpoint_temp'] - $dehumidity_parms[$index0]['setpoint_temp']);  // setpoint temperature
    $delay = $dehumidity_parms[$index0]['delay_dehumidifier'] + $d * ($dehumidity_parms[$index1]['delay_dehumidifier'] - $dehumidity_parms[$index0]['delay_dehumidifier']);        // delay
    $offset = $dehumidity_parms[$index0]['offset_dehumidifier'] + $d * ($dehumidity_parms[$index1]['offset_dehumidifier'] - $dehumidity_parms[$index0]['offset_dehumidifier']);       // offset
    return [$delay, $offset];
}



# find cooler_hysteresis_offset and heater_hysteresis offset for temperature control by linear interpolation
function eval_cooler_heater_offsets( $offset_parms, $setp_temp ) {
    $i = -1;
    $count = count($offset_parms);
    foreach( $offset_parms as $parms ) {
        if ($setp_temp < $parms['setpoint_temp']) {
            break;
        }
        $i++;
    }
    if ($i == -1) {
       $i = 0; 
    }
    if ($i > ($count - 2)) {
        $i = $count - 2;
    }
    $index0 = $i;
    $index1 = $i + 1; 
    
    $d = ($setp_temp - $offset_parms[$index0]['setpoint_temp']) / ($offset_parms[$index1]['setpoint_temp'] - $offset_parms[$index0]['setpoint_temp']);  // setpoint temperature
    $cooler_offset = $offset_parms[$index0]['cooler_offset'] + $d * ($offset_parms[$index1]['cooler_offset'] - $offset_parms[$index0]['cooler_offset']);        // cooler_offset
    $heater_offset = $offset_parms[$index0]['heater_offset'] + $d * ($offset_parms[$index1]['heater_offset'] - $offset_parms[$index0]['heater_offset']);       // heater_offset
    return [$cooler_offset, $heater_offset];
}
?>