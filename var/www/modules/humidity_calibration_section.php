<?php
    # Allgemeine Konfiguration: maximal erreichbare Feuchte messen (siehe modules/humidity_calibration.php)
?>
                                            <div id="hcal" class="hcal">
                                                <h3><?php echo _('maximum achievable humidity'); ?></h3>
                                                <p class="hcal-text"><?php echo _('hcal helptext'); ?></p>
                                                <div class="hcal-werte">
                                                    <div><span><?php echo _('saturation point'); ?></span><b id="hcal_sat">–</b></div>
                                                    <div><span><?php echo _('last measurement'); ?></span><b id="hcal_result">–</b></div>
                                                    <div><span><?php echo _('humidifier on / off'); ?></span><b id="hcal_hum">–</b></div>
                                                    <div id="hcal_dehum_box"><span><?php echo _('dehumidifier on / off'); ?></span><b id="hcal_dehum">–</b></div>
                                                </div>
                                                <p id="hcal_status" class="hcal-status"></p>
                                                <p id="hcal_hint" class="hcal-hint"></p>
                                                <button class="art-button" type="button" id="hcal_start"><?php echo _('measure maximum humidity'); ?></button>
                                                <button class="art-button" type="button" id="hcal_abort" style="display: none;"><?php echo _('abort measurement'); ?></button>
                                            </div>
                                            <script>
                                            (function () {
                                                var T = {
                                                    idle: <?php echo json_encode(_('no measurement yet')); ?>,
                                                    running: <?php echo json_encode(_('measurement running: humidifier is on until the humidity stops rising (30 to 180 min).')); ?>,
                                                    current: <?php echo json_encode(_('current humidity')); ?>,
                                                    since: <?php echo json_encode(_('running for')); ?>,
                                                    done: <?php echo json_encode(_('measured on')); ?>,
                                                    timeout: <?php echo json_encode(_('time limit reached, humidity was still rising slightly - value taken anyway.')); ?>,
                                                    aborted: <?php echo json_encode(_('last measurement was aborted.')); ?>,
                                                    applied: <?php echo json_encode(_('applied as saturation point (before: %s %%).')); ?>,
                                                    at: <?php echo json_encode(_('at')); ?>,
                                                    notrunning: <?php echo json_encode(_('the pi-ager must be running (start it on the monitor page).')); ?>,
                                                    unreachable: <?php echo json_encode(_('the humidity setpoint is above what the cabinet can reach. The humidifier switches off at the saturation point - 1 %.')); ?>,
                                                    recommend: <?php echo json_encode(_('recommended humidifier hysteresis for the current setpoint: up to %s %%')); ?>,
                                                    confirm: <?php echo json_encode(_('Start measurement? The humidifier runs continuously until the humidity no longer rises. Dehumidifier and exhaust air stay off.')); ?>,
                                                    minutes: <?php echo json_encode(_('min')); ?>
                                                };
                                                var $ = function (id) { return document.getElementById(id); };
                                                var timer = null;
                                                function fmt(x) { return (Math.round(x * 10) / 10).toString().replace('.', ','); }
                                                function datum(ts) { var d = new Date(ts * 1000); return d.toLocaleDateString() + ' ' + d.toLocaleTimeString().slice(0, 5); }
                                                function zeigen(r) {
                                                    $('hcal_sat').textContent = r.saturation + ' %';
                                                    $('hcal_result').textContent = r.result > 0 ? fmt(r.result) + ' % ' + T.at + ' ' + fmt(r.temperature) + ' °C' : '–';
                                                    $('hcal_hum').textContent = fmt(r.thresholds.hum_on) + ' / ' + fmt(r.thresholds.hum_off) + ' %';
                                                    $('hcal_dehum_box').style.display = r.modus == 4 ? '' : 'none';
                                                    $('hcal_dehum').textContent = fmt(r.thresholds.dehum_on) + ' / ' + fmt(r.thresholds.dehum_off) + ' %';
                                                    var laeuft = r.state == 1 || r.requested == 1;
                                                    var st = '';
                                                    if (laeuft) {
                                                        st = T.running + (r.state == 1 ? ' ' + T.current + ': ' + fmt(r.current) + ' %, ' + T.since + ' ' + Math.max(0, Math.round((r.now - r.start) / 60)) + ' ' + T.minutes + '.' : '');
                                                    } else if (r.state == 2 || r.state == 4) {
                                                        st = T.done + ' ' + datum(r.end) + ': ' + T.applied.replace('%s', r.old_sat).replace('%%', '%') + (r.state == 4 ? ' ' + T.timeout : '');
                                                    } else if (r.state == 3) {
                                                        st = T.aborted;
                                                    } else {
                                                        st = T.idle;
                                                    }
                                                    if (r.error == 'not_running' || (!r.running && !laeuft)) { st += ' ' + T.notrunning; }
                                                    $('hcal_status').textContent = st;
                                                    var hint = [];
                                                    if (!r.setpoint_reachable) { hint.push(T.unreachable); }
                                                    else if (r.recommended_hum_hyst !== null && r.hum_hyst > r.recommended_hum_hyst) { hint.push(T.recommend.replace('%s', r.recommended_hum_hyst).replace('%%', '%')); }
                                                    $('hcal_hint').textContent = hint.join(' ');
                                                    $('hcal_start').style.display = laeuft ? 'none' : '';
                                                    $('hcal_start').disabled = !r.running;
                                                    $('hcal_abort').style.display = laeuft ? '' : 'none';
                                                    clearTimeout(timer);
                                                    timer = setTimeout(laden, laeuft ? 5000 : 30000);
                                                }
                                                function laden(daten) {
                                                    var opt = daten ? { method: 'POST', body: daten } : {};
                                                    fetch('modules/humidity_calibration.php', opt).then(function (a) { return a.json(); }).then(zeigen).catch(function () {});
                                                }
                                                $('hcal_start').addEventListener('click', function () {
                                                    if (!confirm(T.confirm)) { return; }
                                                    var f = new FormData(); f.append('action', 'start'); laden(f);
                                                });
                                                $('hcal_abort').addEventListener('click', function () {
                                                    var f = new FormData(); f.append('action', 'abort'); laden(f);
                                                });
                                                laden();
                                            })();
                                            </script>
