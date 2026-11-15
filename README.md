# Ender — espace de travail

Les sources vivent dans **48 projets Composer indépendants**, chacun dans un dossier frère `Php-Ender-…`. Ce dossier contient exclusivement l'inventaire, la configuration de l'éditeur et les outils de coordination. Il ne contient aucun package, aucun test produit et aucune copie des sources.

- Ouvrir [Ender.code-workspace](Ender.code-workspace) pour travailler avec tous les dossiers.
- [projects.json](projects.json) : correspondance entre nom Composer, dossier actuel et ancien emplacement.
- [Organisation et migration](../Php-Ender-Documentation/PROJECTS.md).
- [Tests transversaux](../Php-Ender-QualityAssurance/README.md).
- [Exemples exécutables](../Php-Ender-Examples/README.md).

Depuis le dossier parent des projets :

```powershell
composer --working-dir=Php-Ender-QualityAssurance install
php Php-Ender-Workspace/tools/validate.php
composer --working-dir=Php-Ender-QualityAssurance run lint
composer --working-dir=Php-Ender-QualityAssurance run test
composer --working-dir=Php-Ender-Examples install
```

Les chemins sont relatifs entre projets voisins ; le lecteur D: n'est pas requis par le code. Les noms et dépendances des packages publiables restent inchangés. Les dépôts Composer locaux sont déclarés seulement par les consommateurs de développement.

## Export transportable et CI

`php tools/export.php <nouveau-dossier>` assemble une copie des seuls projets recensés, sans vendor, données d'exécution ni caches. Il refuse un dossier existant et une destination interne aux sources. L'export sert de contexte Docker et de checkout pour la configuration CI conservée dans `ci/snapshot.yml`. Il n'est pas la source de développement.

```powershell
php tools/export.php C:/Temp/ender-snapshot
docker build -f C:/Temp/ender-snapshot/Php-Ender-QualityAssurance/integration/storage.Dockerfile -t ender-separated-tests C:/Temp/ender-snapshot
docker run --rm ender-separated-tests
```

Aucun dépôt distant n'est créé. La future CI multi-dépôts devra préciser les URL et révisions de chaque dépôt ; le workflow de snapshot permet déjà de vérifier l'ensemble exporté.
