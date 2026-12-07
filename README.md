# Ender — espace de travail alpha.18

Les sources vivent dans **72 projets Composer indépendants**, dont **15 applications**, accompagnés de six projets de support. Les composants et le squelette restent dans leurs dossiers Php-Ender-… ; les 14 démonstrations sont dans 『Aide』 Demo/Php-Ender-Demo…, chacune dans son propre dossier. Odyssey conserve Php-OdysseyTE et Php-OdysseyTEAdmin.

Ce dossier contient l'inventaire, la configuration de l'éditeur et les outils de coordination. Les anciennes sources des exemples et les fichiers remplacés du squelette sont conservés uniquement comme archives privées dans var/alpha14-examples et var/alpha14-skeleton ; ils ne sont plus chargés par les applications.

- [Ender.code-workspace](Ender.code-workspace) : toutes les racines dans l'éditeur.
- [projects.json](projects.json) : inventaire et sauvegardes.
- [Architecture des applications](../Php-Ender-Documentation/APPLICATIONS.md).
- [Inventaire détaillé](../Php-Ender-Documentation/PROJECTS.md).
- [Catalogue des démonstrations](../Php-Ender-Examples/README.md).
- [Validation alpha.17](../Php-Ender-Documentation/VALIDATION-ALPHA17.md).

Depuis le dossier parent contenant les projets :

    composer --working-dir=Php-Ender-QualityAssurance install
    php Php-Ender-Workspace/tools/validate.php
    composer --working-dir=Php-Ender-QualityAssurance run lint
    composer --working-dir=Php-Ender-QualityAssurance run test
    php Php-Ender-Workspace/tools/applications.php install
    php Php-Ender-Workspace/tools/applications.php test

Chaque application possède son propre autoload et son propre lockfile. La dernière commande lance chaque scénario dans un processus distinct et inclut le cycle SQLite isolé. Le test MySQL requiert un schéma dédié explicitement choisi : voir [DemoMySQL](<../『Aide』 Demo/Php-Ender-DemoMySQL/README.md>). Php-Ender-Examples est maintenant un catalogue documentaire sans manifeste Composer.

Les chemins entre projets sont relatifs ; le lecteur D: n'est pas requis. Les bibliothèques publiables ne dépendent pas de Workspace ou de QualityAssurance. Les consommateurs déclarent leurs dépôts Composer path locaux.

Les commandes install et test ci-dessus n'initialisent pas les configurations des applications destinées à être utilisées. Après installation, se placer dans le dossier de chaque application et exécuter :

    php bin/console config:init --file=resources/configuration.initial.json --execute
    php bin/console config:status

Les coordonnées de démarrage doivent être renseignées auparavant ; MySQL doit être disponible pour DemoMySQL. Le modèle est importé une seule fois et n'est pas lu au démarrage. Les anciennes configurations PHP sont archivées dans var/alpha15-config-retired. Voir [la migration alpha.17](../Php-Ender-Documentation/MIGRATION-ALPHA17.md).
## Export et CI

    php tools/export.php C:/Temp/ender-snapshot
    docker build -f C:/Temp/ender-snapshot/Php-Ender-QualityAssurance/integration/storage.Dockerfile -t ender-separated-tests C:/Temp/ender-snapshot
    docker run --rm ender-separated-tests
    docker run --rm ender-separated-tests php ../Php-Ender-Workspace/tools/applications.php test

L'export copie uniquement les projets recensés, conserve les chemins de l'inventaire, y compris le regroupement des démonstrations et exclut vendor, var, caches et fichiers .local. Il refuse une destination existante ou interne aux sources. Il sert de contexte Docker, sans envoyer le disque D: entier. Les dépendances sont réinstallées depuis les lockfiles.

Le workflow conservé dans ci/snapshot.yml est ajouté à cet export. Il comprend PHP 8.4/8.5, YAML, les applications et MySQL réel. Les exécutions documentées sont locales ; aucun dépôt distant ni aucune exécution GitHub Actions ne sont revendiqués.

Le futur générateur interactif sera en **C#**, dans son propre projet. À la création d'un projet avec configuration SQL, il demandera si Ender et l'application utilisent une **base commune (par défaut)** ou deux bases séparées, et préparera les fichiers d'environnement correspondants. Ce choix ne fusionne pas les bases existantes. [Cadrage de configuration](../Php-Ender-Documentation/CONFIGURATION-TABLES.md). Le générateur n'est pas implémenté dans cette alpha.
