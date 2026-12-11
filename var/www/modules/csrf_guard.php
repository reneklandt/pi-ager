<?php
    # Schutz gegen Cross-Site-Request-Forgery (lokal ergaenzt)
    # Die Anmeldung (HTTP-Digest) merkt sich der Browser. Ohne diese Pruefung koennte eine
    # fremde Webseite im Hintergrund Formulare an den Pi-Ager schicken (Einstellungen
    # aendern, Neustart ...). POST-Anfragen werden deshalb nur von derselben Herkunft
    # angenommen. Browser senden bei POST immer den Origin-Header (sonst den Referer).
    if (!function_exists('piager_same_origin_or_die')) {
        function piager_same_origin_or_die()
        {
            if (php_sapi_name() == 'cli' || ($_SERVER['REQUEST_METHOD'] ?? 'GET') !== 'POST') {
                return;
            }
            $quelle = $_SERVER['HTTP_ORIGIN'] ?? ($_SERVER['HTTP_REFERER'] ?? '');
            if ($quelle === '') {
                return;     # kein Browser (z. B. curl im Heimnetz) - der Browser-Angriffsweg setzt immer einen der Header
            }
            $teile = parse_url($quelle);
            $host = strtolower(($teile['host'] ?? '') . (isset($teile['port']) ? ':' . $teile['port'] : ''));
            $eigener = strtolower($_SERVER['HTTP_HOST'] ?? '');
            # Standardports duerfen fehlen
            $ohne_port = function ($h) { return preg_replace('/:(80|443)$/', '', $h); };
            if ($host !== '' && $ohne_port($host) === $ohne_port($eigener)) {
                return;
            }
            http_response_code(403);
            error_log('Pi-Ager: POST von fremder Herkunft abgewiesen: ' . $quelle);
            exit('403 - request from foreign origin rejected');
        }

        # Einmal-Freigabe fuer Seiten, die beim Aufruf etwas ausloesen (Neustart, Herunterfahren, WLAN).
        # Die Freigabe setzt das POST-Formular; ein direkter Link oder ein fremdes <img> loest nichts aus.
        function piager_action_allow($name)
        {
            if (session_status() !== PHP_SESSION_ACTIVE) { session_start(); }
            $_SESSION['piager_action_' . $name] = time();
        }

        function piager_action_take($name)
        {
            if (session_status() !== PHP_SESSION_ACTIVE) { session_start(); }
            $zeit = $_SESSION['piager_action_' . $name] ?? 0;
            unset($_SESSION['piager_action_' . $name]);
            return $zeit > 0 && time() - $zeit < 120;
        }
    }
    piager_same_origin_or_die();
