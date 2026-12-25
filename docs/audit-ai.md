# Audit technique indépendant — Sam's Shop

## 1. Executive summary

L'application Sam's Shop est un prototype Flask fonctionnel et compréhensible. Elle fournit un catalogue de six produits, un panier, une mise à jour des quantités, une suppression, un checkout et une page de confirmation. Les trois tests unitaires présents ont tous été exécutés avec succès : **3 passed, 0 failed**.

La conception est toutefois largement adaptée à une exécution locale sur une seule instance. Les écarts les plus importants concernent la gestion de la configuration, les dépendances non déclarées, l'état en mémoire des sessions et paniers, l'utilisation de SQLite dans le système de fichiers applicatif, les logs écrits dans un fichier, le serveur de développement et l'initialisation de la base lors de l'import. Ces points empêchent une portabilité, une scalabilité horizontalement indépendante et une exploitation cloud native fiables.

Une absence notable ne doit pas être interprétée comme une conformité automatique : aucun dépôt Git n'a été trouvé dans le workspace inspecté. Aucun fichier de déclaration de dépendances (`requirements.txt`, `pyproject.toml`, `Pipfile`, etc.), aucun fichier `.env` et aucune autre configuration applicative n'ont été détectés.

## 2. Initial application architecture

- **Runtime** : Python 3.12.10 dans `.venv` ; Flask.
- **Interface web** : HTML Jinja (`templates/`) et CSS (`static/style.css`).
- **Persisting service** : SQLite local dans `shop.db`.
- **Stateful in-process data** : dictionnaires globaux `SESSIONS` et `CARTS`.
- **Point d'entrée** : `app.py` initialise la base puis lance `app.run()` sur `127.0.0.1:5000`.
- **Tables SQLite** : `products`, `orders`, `order_items`.
- **Tests** : `test_app.py`, basé sur `unittest` et le test client Flask.
- **Logging** : `shop.log` dans le dossier applicatif.
- **Repository** : aucun dépôt Git détecté dans le workspace.

### Éléments vérifiés du workspace

- `shop.db` contient 6 produits, 1 commande et 2 lignes de commande au moment de l'inspection.
- `PRAGMA foreign_keys` retourne `0` sur une nouvelle connexion, donc l'application ne vérifie pas automatiquement les contraintes de clés étrangères sans activation explicite préalable.
- `shop.log` contient des événements historiques de test ou d'exécution locale, notamment des adresses e-mail de clients.
- Aucun manifest de dépendances ni fichier de configuration séparé n'est présent.

## 3. Functional test results

Commande réellement exécutée :

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

Résultat réel :

- 3 tests discovered.
- 3 tests passed.
- 0 tests failed.
- Durée observée : 0.514 seconde.

Tests présents :

1. `test_customer_can_add_update_and_remove_cart_items` — passe : catalogue, ajout, mise à jour et suppression du panier.
2. `test_checkout_saves_order_and_shows_confirmation` — passe : checkout, confirmation, création de la commande et de ses lignes ; le délai est remplacé par un mock.
3. `test_checkout_rejects_empty_cart` — passe : rejet d'un checkout sans panier.

Limites de vérification :

- Aucun test ne couvre plusieurs instances, la concurrence, le retry, l'idempotence, le redémarrage, les sessions expirées, les erreurs SQL ou les contraintes de clés étrangères.
- Le test du checkout remplace `time.sleep(5)` ; il ne mesure donc pas le comportement synchrone réel de cinq secondes.
- Les tests utilisent des bases SQLite temporaires isolées et modifient `shop.DATABASE` pendant l'exécution.

## 4. Detailed audit findings

### TF-001 — Codebase unique non versionnée

- **Facteurs** : 1 — Codebase.
- **Description** : La source paraît former une application unique, mais le workspace ne contient pas de dépôt Git visible.
- **Preuve** : `git status --short --branch` et `git rev-parse --show-toplevel` échouent avec « not a git repository ». Aucun fichier `.git` ou métadonnée Git n'a été détecté dans le workspace.
- **Sévérité** : Medium.
- **Conséquences cloud** : Impossible de relier un déploiement à un commit immuable, de distinguer les environnements ou de garantir l'auditabilité des releases.
- **Correction future** : Placer le projet dans un dépôt Git unique, utiliser les tags/commits et construire tous les déploiements à partir d'une révision précise.
- **Statut** : Partially compliant.

### TF-002 — Dépendances non déclarées et non épinglées

- **Facteurs** : 2 — Dependencies.
- **Description** : Flask est installé dans `.venv`, mais aucune dépendance n'est déclarée dans un manifest versionné ou épinglé.
- **Preuve** : `README.md:13-14` indique `.\.venv\Scripts\python.exe -m pip install Flask` sans version. Aucun `requirements.txt`, `pyproject.toml`, `Pipfile`, `poetry.lock`, `setup.py`, `setup.cfg` ou `environment.yml` n'existe.
- **Sévérité** : High.
- **Conséquences cloud** : Des builds successifs peuvent obtenir des versions différentes et provoquer des incompatibilités ou des changements de comportement.
- **Correction future** : Déclarer toutes les dépendances directes avec des contraintes/pinnings reproductibles et produire idéalement un lock file.
- **Statut** : Non-compliant.

### TF-003 — Configuration durcie dans le code source

- **Facteurs** : 3 — Config.
- **Description** : L'emplacement de la base, les paramètres email, le secret applicatif et le port sont codés en dur.
- **Preuve** : `app.py:13-19` :

```python
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "shop.db")
APP_SECRET = "sams-shop-fake-development-secret"
EMAIL_HOST = "smtp.example.test"
EMAIL_USERNAME = "sam@example.test"
EMAIL_PASSWORD = "fake-email-password-not-a-real-credential"
PORT = 5000
```

`app.py:22` affecte la clé à `app.config["SECRET_KEY"]`.
- **Sévérité** : High.
- **Conséquences cloud** : Le même artéfact ne peut pas être configuré simplement pour différents environnements ; des secrets factices ou réels peuvent être modifiés uniquement par une nouvelle compilation.
- **Correction future** : Lire les paramètres non secrets et secrets depuis des variables d'environnement ou un secret/config manager, avec validation au démarrage.
- **Statut** : Non-compliant.

### TF-004 — Database locale comme backing service

- **Facteurs** : 4 — Backing Services.
- **Description** : SQLite est intégré au répertoire applicatif plutôt que traité comme une ressource externe attachable.
- **Preuve** : `app.py:13-14` utilise `BASE_DIR` pour construire `DATABASE = os.path.join(BASE_DIR, "shop.db")`. `app.py:45-53` ouvre une nouvelle connexion à chaque opération. Le fichier `shop.db` existe dans la racine du workspace.
- **Sévérité** : Critical.
- **Conséquences cloud** : Le fichier peut être perdu lors d'un remplacement de pod/instance, ne peut pas être partagé de façon sûre entre plusieurs instances et n'offre pas les garanties opérationnelles d'un service managé.
- **Correction future** : Exposer un service de données via une URL de connexion injectée dans la configuration ; gérer migrations, backups, pooling et redondance séparément.
- **Statut** : Non-compliant.

### TF-005 — Absence de séparation Build, Release, Run

- **Facteurs** : 5 — Build, Release, Run.
- **Description** : Les instructions lancent directement le code source avec l'environnement Python local ; aucune étape de build ou de release distincte n'est décrite.
- **Preuve** : `README.md:21-25` lance `.\.venv\Scripts\python.exe app.py` et indique l'URL locale. Il n'y a ni définition de build, ni artefact d'application, ni release immuable.
- **Sévérité** : High.
- **Conséquences cloud** : Les environnements peuvent exécuter des fichiers locaux différents ou des dépendances différentes, sans audit trail ni promotion de release.
- **Correction future** : Produire un artefact reproductible, ajouter une configuration de release et exécuter ce même artefact dans tous les environnements.
- **Statut** : Non-compliant.

### TF-006 — Processus non exécutables comme instances jetables sans état partagé

- **Facteurs** : 6 — Processes.
- **Description** : Les sessions et paniers sont stockés dans des dictionnaires Python globaux.
- **Preuve** : `app.py:25-26` :

```python
SESSIONS = {}
CARTS = {}
```

`app.py:95-101` recrée ou récupère une session via le dictionnaire global ; `app.py:111-130` lit `CARTS` pour construire le panier.
- **Sévérité** : Critical.
- **Conséquences cloud** : Après un redémarrage ou une migration vers une autre instance, les paniers sont perdus ; deux instances ne partagent pas le même état ; la réplication horizontale est donc non fiable.
- **Correction future** : Stocker l'état de panier dans un backing store partagé ou persister la session selon des règles explicites hors du process.
- **Statut** : Non-compliant.

### TF-007 — Port binding direct mais port fixe et interface loopback

- **Facteurs** : 7 — Port Binding.
- **Description** : L'application est un processus autonome qui écoute un port au lieu de demander à l'hôte web, mais le port est fixe et la méthode de binding est codée en dur.
- **Preuve** : `app.py:19` définit `PORT = 5000` ; `app.py:248` lance `app.run(host="127.0.0.1", port=PORT)`.
- **Sévérité** : Medium.
- **Conséquences cloud** : `127.0.0.1` limite l'accès à l'hôte ; un port fixe peut entrer en conflit avec l'orchestration ou les sidecars ; la configuration ne suit pas un binding injecté.
- **Correction future** : Bind sur `0.0.0.0` avec un port configurable, tout en conservant un serveur WSGI de production séparé.
- **Statut** : Partially compliant.

### TF-008 — Concurrence sans support multi-instance

- **Facteurs** : 8 — Concurrency.
- **Description** : L'application utilise son propre serveur mais l'état global suppose une seule instance.
- **Preuve** : `app.py:25-26` garde les sessions/paniers en mémoire. `app.py:248` lance le serveur intégré par défaut, sans modèle explicite de workers ni partage d'état.
- **Sévérité** : High.
- **Conséquences cloud** : Plusieurs workers/instances peuvent produire des réponses incohérentes pour le même cookie et des paniers différents.
- **Correction future** : Augmenter les processus uniquement après avoir déplacé l'état dans des services partagés et avoir validé les transactions SQLite ou les limites du backing store.
- **Statut** : Non-compliant.

### TF-009 — Disposability limitée

- **Facteurs** : 9 — Disposability.
- **Description** : La base est initialisée à l'import et aucun arrêt graceful n'est géré ; l'état global n'est pas reconstruit au redémarrage.
- **Preuve** : `app.py:55-107` définit l'initialisation ; `app.py:244` appelle `initialize_database()` au chargement du module ; `app.py:247-248` lance le serveur sans handlers de signal ni fermeture explicite.
- **Sévérité** : High.
- **Conséquences cloud** : Un arrêt brusque peut abandonner des requêtes pendant le délai email ou empêcher une période de draining ; un redémarrage perd les paniers.
- **Correction future** : Séparer l'initialisation et les migrations, gérer les signaux, stopper l'acceptation de nouvelles requêtes, attendre les tâches actives et rendre les opérations retryables.
- **Statut** : Non-compliant.

### TF-010 — Dev/Prod parity limitée

- **Facteurs** : 10 — Dev/Prod Parity.
- **Description** : Le README décrit surtout l'exécution locale avec le serveur de développement et un fichier SQLite local.
- **Preuve** : `README.md:21-25` utilise directement l'interpréteur et le serveur Flask. `app.py:248` lance `app.run()` avec une configuration locale. Aucun profil production ou dépendance de production n'est déclaré.
- **Sévérité** : High.
- **Conséquences cloud** : Dev et prod peuvent différer fortement en serveur HTTP, persistance, configuration, durée des opérations et robustesse.
- **Correction future** : Utiliser le même packaging et le même type de backing service entre environnements, avec uniquement des différences de configuration explicites.
- **Statut** : Non-compliant.

### TF-011 — Logs écrits dans un fichier local

- **Facteurs** : 11 — Logs.
- **Description** : Les logs sont orientés vers `shop.log` au lieu d'un event stream vers stdout/stderr.
- **Preuve** : `app.py:28-31` utilise `logging.basicConfig(filename=os.path.join(BASE_DIR, "shop.log"), ...)`. `shop.log` contient des événements applicatifs réels dans le dossier du projet.
- **Sévérité** : High.
- **Conséquences cloud** : Rotation et collecte dépendent du disque local ; les fichiers sont perdus avec le container/pod ; le parsing centralisé est difficile.
- **Correction future** : Écrire les logs sans PII dans stdout/stderr et laisser la plateforme les agréger.
- **Statut** : Non-compliant.

### TF-012 — Processus admin non séparés

- **Facteurs** : 12 — Admin Processes.
- **Description** : L'initialisation de la base est liée au démarrage/import de l'application au lieu d'être un one-off process explicite.
- **Preuve** : `app.py:55-107` contient `initialize_database()` ; `app.py:244` appelle cette fonction lors de l'import du module. Aucun script de migration ou commande admin séparée n'est présent.
- **Sévérité** : High.
- **Conséquences cloud** : Plusieurs instances peuvent exécuter la même initialisation au démarrage ; les changements de schéma ne sont pas versionnés ni séparés du release/deploy.
- **Correction future** : Fournir des migrations explicites et des one-off admin tasks exécutées dans le même environnement/release avant ou pendant le déploiement contrôlé.
- **Statut** : Non-compliant.

## 5. Twelve-Factor compliance matrix

| Factor | Statut | Synthèse |
|---|---|---|
| 1. Codebase | Partially compliant | Une application source unique est visible, mais aucun dépôt Git n'est présent dans le workspace. |
| 2. Dependencies | Non-compliant | Flask est installé mais non déclaré/épinglé dans un manifest. |
| 3. Config | Non-compliant | Base, secret, email et port sont durcis dans `app.py`. |
| 4. Backing Services | Non-compliant | SQLite est un fichier local du filesystem applicatif. |
| 5. Build, Release, Run | Non-compliant | Exécution directe du code source, sans artefact ni release. |
| 6. Processes | Non-compliant | Paniers/sessions globaux en mémoire. |
| 7. Port Binding | Partially compliant | Binding HTTP autonome, mais port fixe et interface loopback. |
| 8. Concurrency | Non-compliant | Serveur intégré avec état global ; aucune réplication horizontale sûre. |
| 9. Disposability | Non-compliant | Initialisation à l'import, aucune gestion de shutdown, perte d'état au redémarrage. |
| 10. Dev/Prod Parity | Non-compliant | Serveur de développement, SQLite local et configuration hardcodée diffèrent d'une infrastructure cloud. |
| 11. Logs | Non-compliant | Fichier local au lieu de stdout/stderr. |
| 12. Admin Processes | Non-compliant | Initialisation automatique couplée à l'import plutôt qu'un one-off process de migration. |

## 6. Additional software engineering concerns

### SEC-001 — Personnally identifiable information dans les logs

- **Catégorie** : Privacy / Logging.
- **Preuve** : `app.py:220` logge `customer_email` via `app.logger.info("Placed order %s for %s", order_id, customer_email)`. `shop.log` contient des adresses e-mail dans les lignes historiques observées.
- **Sévérité** : High.
- **Conséquences** : Réutilisation ou fuite de données personnelles, explosion du volume de logs, difficultés de rétention/effacement et possible conformité non conforme.
- **Correction future** : Ne jamais loguer les adresses e-mail ; utiliser un identifiant opaque ou un hash non réversible de corrélation si nécessaire.

### SEC-002 — Croissance mémoire des sessions

- **Catégorie** : Session lifecycle.
- **Preuve** : `app.py:95-101` ajoute une entrée dans `SESSIONS` pour chaque cookie inconnu ou absent ; `app.py:26` conserve `CARTS` et aucune expiration, nettoyage ou limite n'existe.
- **Sévérité** : High.
- **Conséquences** : Croissance mémoire potentiellement illimitée avec le nombre de visiteurs ; perte sur redémarrage ; cart state non supprimé après les paniers vides inactifs.
- **Correction future** : TTL, eviction, stockage partagé, nettoyage périodique et identification de session robuste.

### SEC-003 — Concurrence sur les dictionnaires globaux

- **Catégorie** : Concurrency.
- **Preuve** : `app.py:101-104` lit/écrit `SESSIONS` et `CARTS` ; `app.py:163-180` modifie `CARTS`; `app.py:219` vide le panier directement.
- **Sévérité** : High.
- **Conséquences** : Requêtes simultanées peuvent perdre des mises à jour ; les threads ou workers ne sont pas garants de la sémantique du panier ; l'état diffère selon l'instance.
- **Correction future** : Utiliser un store atomique/transactionnel partagé pour les états de panier et fournir des opérations concurrent-safe.

### SEC-004 — Checkout non idempotent et duplication d'ordres

- **Catégorie** : Order processing / Idempotency.
- **Preuve** : `app.py:189-224` insère une nouvelle commande puis ses lignes à chaque appel de `POST /checkout`, sans clé d'idempotence ni enregistrement du statut. `app.py:219` vide ensuite le panier.
- **Sévérité** : Critical.
- **Conséquences** : Un double clic, un retry réseau ou une resubmission peut créer plusieurs commandes. Le délai synchrone peut provoquer des retries pendant que la première commande existe déjà.
- **Correction future** : Fournir une clé d'idempotence côté checkout, persister le statut de l'opération et rendre l'insertion de l'ordre atomique avec une contrainte unique.

### SEC-005 — Transaction checkout correcte en contexte mais contraintes SQLite non activées

- **Catégorie** : Database transaction.
- **Preuve** : `app.py:45-53` utilise `with connection` pour les transactions. `app.py:204-217` insère l'ordre puis les lignes dans le même contexte. Cependant, les contraintes `FOREIGN KEY` sont déclarées aux lignes 83-84 sans activation globale du pragma `PRAGMA foreign_keys = ON` dans `connect_db()`.
- **Sévérité** : High.
- **Conséquences** : La persistance peut devenir incohérente si les lignes sont insérées avec des identifiants invalides ; le contexte n'offre pas à lui seul une intégrité relationnelle durable.
- **Correction future** : Activer les clés étrangères à chaque connexion, gérer les foreign key constraints explicitement et tester les scénarios d'échec.

### SEC-006 — Calcul monétaire sur des floats

- **Catégorie** : Monetary correctness.
- **Preuve** : `app.py:62-71` stocke le prix et le total dans des colonnes `REAL`. `app.py:124-130` calcule `line_total` avec des floats et `round()`. `templates/confirmation.html:12-14` recalcule les lignes avec Jinja.
- **Sévérité** : High.
- **Conséquences** : Arrondis binaires, écarts cumulés, règles d'affichage incohérentes ou montants incorrects en cas de devise, taxes ou conversions futures.
- **Correction future** : Utiliser des entiers en unité minimale (centimes) ou une représentation decimal exacte avec une règle d'arrondi centralisée.

### SEC-007 — Accès aux commandes sans autorisation

- **Catégorie** : Access control / IDOR.
- **Preuve** : `app.py:230-235` charge une commande uniquement par `/orders/<int:order_id>` et ne vérifie ni propriété de session ni authentification. `app.py:242-244` initialise les données puis l'enregistrement est accessible directement.
- **Sévérité** : High.
- **Conséquences** : Un utilisateur peut tenter les identifiants séquentiels pour consulter le nom et l'adresse e-mail d'une autre commande.
- **Correction future** : Authentifier la commande à un compte ou à un jeton opaque à usage unique/limité en durée et autoriser l'accès sur le serveur.

### SEC-008 — Absence de gestion centralisée des erreurs

- **Catégorie** : Error handling.
- **Preuve** : Aucun handler global n'est présent dans `app.py`. Le checkout valide quelques cas uniquement aux lignes 194-201 ; les erreurs SQLite, email ou rendu ne sont pas capturées en dehors du test client Flask.
- **Sévérité** : Medium.
- **Conséquences** : Une erreur serveur peut exposer une page par défaut ou une stack trace en mode debug, avec une perte d'observabilité et une expérience utilisateur incohérente.
- **Correction future** : Ajouter des handlers structurés, des identifiants de corrélation et des réponses 4xx/5xx sans détail interne.

### SEC-009 — Données de carte non limitées côté serveur

- **Catégorie** : Input validation / Resource limits.
- **Preuve** : `app.py:163-180` accepte les quantités du formulaire et limite seulement à 99 lors de la mise à jour. `app.py:172` transforme un champ arbitraire en entier sans autre validation globale ; `app.py:168` ignore les clés inconnues.
- **Sévérité** : Medium.
- **Conséquences** : Manipulation du formulaire, répétitions de POST et croissance des dictionnaires si l'entrée est mal utilisée. Le service peut fournir une quantité inattendue si les règles de validation divergent entre UI et backend.
- **Correction future** : Valider chaque champ côté serveur selon un schéma central, vérifier les produits autorisés et appliquer des limites métier.

### SEC-010 — Validation email uniquement minimale

- **Catégorie** : Input validation.
- **Preuve** : `app.py:190-194` vérifie seulement que le champ n'est pas vide. `templates/cart.html:28-29` fournit aussi une validation HTML. Flask ne valide pas le format avant de persister.
- **Sévérité** : Low.
- **Conséquences** : Enregistrement de chaînes invalides, logs inutiles et risque d'email bounce ultérieur.
- **Correction future** : Valider le format de façon robuste côté serveur et séparer la validation de l'entité email du stockage.

### SEC-011 — Opération email synchrone de cinq secondes

- **Catégorie** : Availability / Latency.
- **Preuve** : `app.py:219-224` vide le panier, loggue puis appelle `time.sleep(5)` avant la redirection ; le test `test_app.py:41-45` mocke ce délai.
- **Sévérité** : Medium.
- **Conséquences** : Le thread/woker est bloqué, les latences p95 augmentent et une interruption peut laisser la commande existante sans livraison de notification.
- **Correction future** : Créer la commande, persister son statut, puis publier un job asynchrone vers une queue de confirmation.

### SEC-012 — Initialisation de base pendant l'import

- **Catégorie** : Startup reliability.
- **Preuve** : `app.py:244` appelle `initialize_database()` lors de l'import, avant `app.run()`. Les tests modifient `shop.DATABASE` après l'import puis rappellent explicitement l'initialisation.
- **Sévérité** : Medium.
- **Conséquences** : Les outils/tests/imports peuvent déclencher des effets de bord sur le stockage ; les migrations non contrôlées peuvent dépendre du moment de démarrage.
- **Correction future** : Effectuer migrations et seed séparément, idéalement à chaque release et non à chaque instance.

### SEC-013 — Absence de CSRF explicitement visible

- **Catégorie** : Web security.
- **Preuve** : Les formulaires POST dans `templates/cart.html:9`, `templates/cart.html:16` et `templates/cart.html:27` ne contiennent aucun jeton CSRF dans le template.
- **Sévérité** : Medium.
- **Conséquences** : Selon les navigateurs et les politiques de cookies, des actions cart/checkout peuvent être soumises depuis des contextes tierces.
- **Correction future** : Générer des jetons CSRF par session/formulaire et vérifier l'origine des requêtes.

### SEC-014 — Confidentialité du cookie de session

- **Catégorie** : Session security.
- **Preuve** : `app.py:106-108` utilise `httponly=True` et `samesite="Lax"`, mais aucun indicateur `secure=True` n'est configuré.
- **Sévérité** : Low à Medium selon déploiement.
- **Conséquences** : Le cookie peut être transmis sans protection HTTPS sur une plateforme mal configurée.
- **Correction future** : Définir `Secure` en HTTPS/production, utiliser une configuration de session explicite et ajouter les en-têtes de sécurité appropriés.

### SEC-015 — Données persistantes et migrations

- **Catégorie** : Persistence / Evolvability.
- **Preuve** : `shop.db` existe dans le workspace ; `app.py:55-107` utilise uniquement des `CREATE TABLE IF NOT EXISTS` et des seeds. Aucun système de migration ou de rollback n'est présent.
- **Sévérité** : Medium.
- **Conséquences** : Une modification de schéma peut faire échouer plusieurs instances ou laisser des données dans un état incohérent.
- **Correction future** : Introduire des migrations versionnées, des politiques de backup/restore et des changements backward-compatible.

## 7. Prioritized remediation roadmap

### Priorité 0 — Bloquants cloud et intégrité de commande

1. Remplacer les dictionnaires globaux par un stockage partagé ou une session persistante.
2. Remplacer SQLite local par un backing service géré ou justifier une seule instance avec une persistance portable/backup.
3. Introduire l'idempotence du checkout et les contraintes transactionnelles/clé étrangère.
4. Séparer l'identification/autorisation des commandes et éviter les IDs séquentiels publics.
5. Déclarer et épingler les dépendances dans un manifest.

### Priorité 1 — Configuration et exploitation

1. Externaliser tous les paramètres de configuration et les secrets.
2. Remplacer les logs fichier par stdout/stderr avec redaction des PII.
3. Remplacer le serveur de développement par un serveur WSGI de production configuré.
4. Séparer migrations/initialisation des démarrages d'application.
5. Ajouter un lifecycle de shutdown et des probes de readiness/liveness.

### Priorité 2 — Fiabilité et sécurité applicative

1. Passer les montants à une représentation entière en centimes ou Decimal exact.
2. Ajouter validation stricte, CSRF, session secure et handlers d'erreurs centralisés.
3. Remplacer le délai email synchrone par un job asynchrone.
4. Ajouter TTL/session cleanup et limites de ressources.
5. Ajouter des tests de concurrence, retry/idempotence, migrations et accès aux commandes.

### Priorité 3 — Build et observabilité

1. Initialiser un dépôt Git et gérer les releases par commits/tags.
2. Définir des phases build/release/run reproductibles.
3. Ajouter logging structuré, métriques, traces et identifiants de corrélation.
4. Ajouter un processus admin/migration documenté et automatisable.

## 8. Conclusion

Sam's Shop satisfait les fonctionnalités principales locales et les trois tests présents passent. Toutefois, l'état applicatif, la persistance locale, la configuration, les logs, le serveur de développement et l'initialisation automatiques ne constituent pas une base cloud native. Les risques les plus critiques sont les paniers non partagés entre instances, les commandes potentiellement dupliquées, l'accès direct aux commandes sans autorisation et la perte/latence liée au stockage local.

Les éléments conformes ou partiellement conformes sont principalement les opérations HTTP simples, le paramétrage SQL avec placeholders, la gestion des redirections/confirmations et la structure modulaire Flask/Jinja. Les corrections doivent être priorisées avant toute mise à l'échelle ou déploiement en environnement partagé/production.
