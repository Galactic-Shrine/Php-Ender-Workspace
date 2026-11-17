<?php
declare(strict_types=1);

// Export only listed projects, never the contents of their common parent drive.
$Destination = $argv[1] ?? '';
$Parent = realpath(dirname($Destination));
if ($Destination === '' || $Parent === false || file_exists($Destination) || is_link($Destination)) {
    fwrite(STDERR, "Usage: php tools/export.php <new directory under an existing parent>\n");
    exit(1);
}
$Inventory = json_decode(file_get_contents(dirname(__DIR__) . '/projects.json'), true, flags: JSON_THROW_ON_ERROR);
$SourceParent = dirname(__DIR__, 2);
$Projects = array_merge($Inventory['projects'], $Inventory['support']);
$Target = str_replace('\\', '/', $Parent . '/' . basename($Destination));
foreach ($Projects as $Project) {
    $Source = realpath($SourceParent . '/' . $Project['directory']);
    if ($Source === false) { throw new RuntimeException('Missing project: ' . $Project['directory']); }
    $Normalized = str_replace('\\', '/', $Source);
    if (str_starts_with(strtolower($Target) . '/', strtolower($Normalized) . '/')) {
        throw new RuntimeException('Export destination must be outside the source projects.');
    }
}
if (!mkdir($Destination, 0700)) { throw new RuntimeException('Cannot create export directory.'); }
$Count = 0;
foreach ($Projects as $Project) {
    $Source = $SourceParent . '/' . $Project['directory'];
    $Output = $Destination . '/' . $Project['directory'];
    mkdir($Output, 0700);
    $Tree = new RecursiveCallbackFilterIterator(
        new RecursiveDirectoryIterator($Source, FilesystemIterator::SKIP_DOTS),
        static fn (SplFileInfo $File): bool =>
            !in_array($File->getFilename(), ['vendor', 'var', '.git', '.phpunit.cache', 'coverage', '.vscode'], true)
            && !str_ends_with($File->getFilename(), '.local')
    );
    foreach (new RecursiveIteratorIterator($Tree, RecursiveIteratorIterator::SELF_FIRST) as $File) {
        if ($File->isLink()) { throw new RuntimeException('Unexpected source link: ' . $File->getPathname()); }
        $Target = $Output . '/' . substr($File->getPathname(), strlen($Source) + 1);
        if ($File->isDir()) {
            if (!mkdir($Target, 0700) && !is_dir($Target)) { throw new RuntimeException('Cannot create ' . $Target); }
        } else {
            if (!copy($File->getPathname(), $Target)) { throw new RuntimeException('Cannot copy ' . $Target); }
            ++$Count;
        }
    }
}
// The export is the CI checkout/build context; projects stay siblings on every OS.
mkdir($Destination . '/.github/workflows', 0700, true);
if (!copy(dirname(__DIR__) . '/ci/snapshot.yml', $Destination . '/.github/workflows/ci.yml')) {
    throw new RuntimeException('Cannot export CI workflow.');
}
echo count($Projects) . " projects, {$Count} files exported to {$Destination}\n";
