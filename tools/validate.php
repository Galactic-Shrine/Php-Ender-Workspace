<?php
declare(strict_types=1);

$Parent = dirname(__DIR__, 2);
$Inventory = json_decode(file_get_contents(dirname(__DIR__) . '/projects.json'), true, flags: JSON_THROW_ON_ERROR);
$Directories = [];
$Manifests = 0;
foreach (array_merge($Inventory['projects'], $Inventory['support']) as $Project) {
    $Name = $Project['directory'];
    if (!preg_match('/\A(?:Php-(?:Ender-[A-Za-z0-9]+|OdysseyTE(?:Admin)?)|『Aide』 Demo\/Php-Ender-Demo[A-Za-z0-9]+)\z/u', $Name) || isset($Directories[$Name])) {
        throw new RuntimeException('Invalid or duplicate project directory: ' . $Name);
    }
    $Directories[$Name] = true;
    $Directory = $Parent . '/' . $Name;
    if (!is_dir($Directory) || is_link($Directory)) { throw new RuntimeException('Missing or linked project: ' . $Directory); }
    $File = $Directory . '/composer.json';
    if (!is_file($File)) {
        if (isset($Project['name'])) { throw new RuntimeException('Missing Composer manifest: ' . $File); }
        continue;
    }
    $Manifest = json_decode(file_get_contents($File), true, flags: JSON_THROW_ON_ERROR);
    if (isset($Project['name']) && $Manifest['name'] !== $Project['name']) { throw new RuntimeException('Package identity mismatch: ' . $File); }
    foreach (($Manifest['autoload']['psr-4'] ?? []) as $Paths) {
        foreach ((array) $Paths as $Path) {
            if (!is_dir($Directory . '/' . $Path)) { throw new RuntimeException('Missing autoload directory: ' . $File); }
        }
    }
    passthru('composer validate --strict --no-check-publish ' . escapeshellarg($File), $Code);
    if ($Code !== 0) { exit($Code); }
    ++$Manifests;
}
echo count($Directories) . " separate projects; {$Manifests} valid Composer manifests.\n";
