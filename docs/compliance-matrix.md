# Partie 6 — Matrice de conformité expérimentale

**11 PASS · 1 PARTIAL · 0 FAIL · 0 NOT TESTED** sur le périmètre mesuré. Chaque commande est un argument de `.\scripts\validate.ps1` exécuté depuis la racine. Certaines lignes nécessitent plusieurs appels. Les références désignent les sections du [rapport](part6-validation.md) ou les propriétés des [mesures JSON](evidence/part6.json).

| N° | Facteur | Problème initial | Correction mise en œuvre | Commande de vérification | Résultat observé | Référence de preuve | Statut | Limite restante |
|---:|---|---|---|---|---|---|---|---|
| 1 | Codebase | Origine de version non vérifiée | Un dépôt et un SHA OCI | `-Only parity`, `-Only fresh` | Clone propre, même révision sur huit conteneurs | [Origine](part6-validation.md#périmètre-et-méthode), initial | PASS | Pas de publication GitHub |
| 2 | Dependencies | Dépendances implicites | Python épinglé et versions explicites | `-Only fresh` | 30 versions identiques à freeze, pip check 0, trois HTTP 200 | [fresh](evidence/part6.json) | PASS | Cache Docker possible, ID différent |
| 3 | Config | Paramètres locaux et risque de fuite | Variables externes et validation au démarrage | `-Only parity`, `-Only security` | Sortie 2 sans configuration, deux APP_ENV, zéro détection | [F3 et sécurité](part6-validation.md), parity | PASS | Fichiers locaux à protéger |
| 4 | Backing Services | Persistance couplée au serveur | URL PostgreSQL et Redis, cache par base | `-Only scale` | A → B → A, deux catalogues, commandes 1 / 0 | [scale.swaps](evidence/part6.json) | PASS | Pas de bascule automatique démontrée |
| 5 | Build, Release, Run | Étapes confondues | Scripts et manifeste par ID | `-Only fresh`, `-Only parity` | Trois sorties 0, ID de livraison exécuté, code inchangé | [fresh.exits](evidence/part6.json) | PASS | Réseau à attacher en mode autonome |
| 6 | Processes | État lié au processus | Sessions et paniers Redis, commandes PostgreSQL | `-Only scale` | Quantité 3 conservée à travers deux réplicas redémarrés | [scale.cartAfter](evidence/part6.json) | PASS | Redis requis pour le panier |
| 7 | Port Binding | Port figé | PORT transmis à Gunicorn | `-Only scale` | 0.0.0.0:8798, catalogue et deux sondes 200 | [scale.direct](evidence/part6.json) | PASS | Test local sans TLS |
| 8 | Concurrency | Web et traitement couplés | Mise à l’échelle indépendante | `-Only scale` | 144/144, répartition des tâches 4 / 4 | [scale.web](evidence/part6.json) | PASS | Quatre clients, capacité maximale inconnue |
| 9 | Disposability | Risque de perte à l’arrêt | Arrêt gracieux, acquittement tardif et outbox | `-Only failure -InjectFailures` | 302 en 2 469 ms, reprise après SIGKILL et panne broker, 179/180 via Nginx | [failure](evidence/part6.json) | PARTIAL | Une 502 et récupération différée |
| 10 | Dev/Prod Parity | Configurations divergentes | Même image et services séparés | `-Only parity -DevOrder` | Versions et ID identiques, commande absente du second projet | [parity](evidence/part6.json) | PASS | Production simulée |
| 11 | Logs | Journaux texte difficiles à relier | Événements JSON et corrélation | `-Only parity -DevOrder`, `-Only security` | 120 lignes JSON stdout, quatre services, deux GET distincts | [parity.events](evidence/part6.json) | PASS | 13 lignes natives, contrôle de fuite borné |
| 12 | Admin Processes | DDL et catalogue au démarrage | Alembic ponctuel et verrou PostgreSQL | `-Only scale`, `-Only regression` | 0002, six produits, invalidité 1, concurrent 2 | [scale.admin](evidence/part6.json), [test_two_migrators](../test_part5.py) | PASS | Verrou coopératif, rôle partagé |

PASS qualifie le contrôle exécuté sur cette version. Le résultat ne garantit ni une livraison externe unique, ni une disponibilité sans interruption.
