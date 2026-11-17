<?php
declare(strict_types=1);
// Install or test every inventoried application in its own process/autoloader.
$Mode = $argv[1] ?? 'test';
if (!in_array($Mode, ['install', 'test'], true)) { throw new InvalidArgumentException('Use install or test.'); }
$Inventory = json_decode(file_get_contents(dirname(__DIR__) . '/projects.json'), true, flags: JSON_THROW_ON_ERROR);
$Count = 0;
foreach ($Inventory['projects'] as $Project) {
    if ($Project['kind'] !== 'application') { continue; }
    $Root = dirname(__DIR__, 2) . '/' . $Project['directory'];
    $Manifest = json_decode(file_get_contents($Root . '/composer.json'), true, flags: JSON_THROW_ON_ERROR);
    if (!isset($Manifest['extra']['ender'])) { throw new RuntimeException('Missing application profile: ' . $Root); }
    $Command = $Mode === 'install'
        ? 'composer --working-dir=' . escapeshellarg($Root) . ' install --no-interaction --prefer-dist --no-progress --no-scripts'
        : escapeshellarg(PHP_BINARY) . ' ' . escapeshellarg($Root . '/tests/smoke.php');
    passthru($Command, $Code);
    if ($Code !== 0) { exit($Code); }
    if ($Mode === 'test' && $Manifest['extra']['ender']['storage'] === 'sqlite') {
        passthru(escapeshellarg(PHP_BINARY) . ' ' . escapeshellarg($Root . '/tests/database.php'), $Code);
        if ($Code !== 0) { exit($Code); }
    }
    ++$Count;
}
echo $Count . ' independent applications: ' . $Mode . " passed.\n";
