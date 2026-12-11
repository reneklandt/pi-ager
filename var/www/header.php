<?php
    if (session_status() !== PHP_SESSION_ACTIVE) { session_start(); }
    require_once __DIR__ . '/modules/csrf_guard.php';

    # Fehler ins Log statt auf die Seite (Debug-Ausgabe auf der Seite: PIAGER_DEBUG=1 im Webserver setzen)
    error_reporting(E_ALL);
    ini_set('display_errors', getenv('PIAGER_DEBUG') ? '1' : '0');
    ini_set('log_errors', '1');

    # Navigation: Datei => Text. Unterseiten erscheinen nur, solange sie geöffnet sind.
    $current_page = basename($_SERVER['PHP_SELF']);
    $nav_pages = array(
        'index.php'        => array('label' => 'monitor'),
        'diagrams.php'     => array('label' => 'diagrams'),
        'settings.php'     => array('label' => 'settings'),
        'admin.php'        => array('label' => 'admin'),
        'notification.php' => array('label' => 'notification'),
        'logs.php'         => array('label' => 'logs'),
        'webcam.php'       => array('label' => 'webcam'),
        'changelog.php'    => array('label' => 'changelog', 'only_when_open' => true),
        'scale_wizzard.php'=> array('label' => 'scale wizzard', 'only_when_open' => true,
                                    'also' => array('calibrate_scale.php', 'tara_scale.php')),
        'edit_agingtable.php' => array('label' => 'edit agingtable', 'only_when_open' => true),
    );
    $active_page = $current_page;
    foreach ($nav_pages as $file => $page) {
        if (isset($page['also']) && in_array($current_page, $page['also'])) {
            $active_page = $file;
        }
    }
    # Kompatibilität: diese Variablen werden weiter unten und evtl. in Erweiterungen genutzt
    $monitor_active  = ($active_page == 'index.php') ? 'active' : '';
    $diagrams_active = ($active_page == 'diagrams.php') ? 'active' : '';

    # Sprache aus der Datenbank
    include 'modules/read_language.php';
    $language = get_language();
    if ($language == 1) {
        $language = 'de_DE.utf8';
    }
    elseif ($language == 2) {
        $language = 'en_GB.utf8';
    }
    putenv("LANG=$language");
    setlocale(LC_ALL, $language);
    $domain = 'pi-ager';
    bindtextdomain($domain, "/var/www/locale");
    textdomain($domain);
?>
<!DOCTYPE html>
<html lang="<?php echo substr($language, 0, 2); ?>">
    <head>
        <title>Pi-Ager</title>
        <meta charset="UTF-8" />
        <meta http-equiv="cache-control" content="no-cache, no-store, must-revalidate" />
        <meta http-equiv="pragma" content="no-cache" />
        <meta http-equiv="expires" content="0" />
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link href="css/style_pi_ager.css" rel="stylesheet" type="text/css" />
        <link rel="stylesheet" href="css/style.css" media="screen">
        <link rel="stylesheet" href="css/style.responsive.css" media="all">
        <link rel="stylesheet" href="css/modern.css?v=8" media="all">
        <link rel="shortcut icon" type="image/x-icon" href="images/favicon.ico">

<!-- <script src="./node_modules/chart.js/dist/Chart.min.js"></script> -->
<!-- <script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/2.4.0/Chart.min.js"></script> -->
        <script src="js/jquery.js"></script>
        <script src="js/script.js"></script>
        <script src="js/script.responsive.js"></script>


       <?php

            if ($monitor_active == 'active'){
                echo "<script src='js/moment.min.js'></script>";
                echo "<script src='js/Chart.js'></script>";
            }
            if ($diagrams_active == 'active'){
                echo "<script src='js/moment.min.js'></script>";
                echo "<script src='js/Chart.js'></script>";
            }
#            if ($logs_active == 'active'){
#                echo '<meta http-equiv="cache-control" content="no-cache"> <!-- tells browser not to cache -->';
#                echo '<meta http-equiv="expires" content="0"> <!-- says that the cache expires now -->';
#                echo '<meta http-equiv="pragma" content="no-cache"> <!-- says not to use cached stuff, if there is any -->';
#            }
            
        ?>

    </head>
    <body onclick >  <!--  this hack is for tooltip not hiding when tipped outside the input element on iPhone and iPad and other smartphones -->
        <div id="art-main">
            <header class="art-header">
                <div class="art-shapes">
                    <div class="art-logo"></div>
                </div>
                <h1 class="art-headline">Pi-Ager</h1>
                <h2 class="art-slogan"><?php echo _('by') . ' ' . ('Grillsportverein'); ?></h2>
                <h2 id="server_date_time_id" class="date-header"><?php echo exec('date +"%Y-%m-%d %H:%M"');?></h2>
                <h2 id="server_ip_id" class="ip-header"><?php
                    $local_ip = $_SERVER['REMOTE_ADDR'];
                    if (strpos($local_ip, '10.0.0') !== false) {
                        echo 'AP Mode';
                    }
                    else {
                        echo 'Client Mode';
                    }?></h2>
                <nav class="art-nav">
                    <div class="art-nav-inner">
                        <ul class="art-hmenu">
                            <?php
                                foreach ($nav_pages as $file => $page) {
                                    if (!empty($page['only_when_open']) && $active_page != $file) {
                                        continue;
                                    }
                                    $class = ($active_page == $file) ? 'active' : '';
                                    echo '<li><a href="' . $file . '?rand=' . rand() . '" class="' . $class . '">' . _($page['label']) . '</a></li>';
                                }
                            ?>
                        </ul>
                    </div>
                </nav>
                <script src='js/ajaxdatetime.js'></script>
                <script src='js/sticky_nav.js?v=2'></script>
            </header>
            <div class="art-sheet clearfix">
                <div class="art-layout-wrapper">
                    <div class="art-content-layout">
                        <div class="art-content-layout-row">
                            <div class="art-layout-cell art-content">
