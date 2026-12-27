# Partie 7 — Intégration continue et livraison d’image

## Objectif et périmètre

Vérifier le code, produire une seule image Linux amd64 et contrôler son identité jusqu’à la relecture dans GHCR. Le pipeline s’arrête à la vérification de l’image. Aucun déploiement automatique. Les mesures k6 historiques restent associées à leur révision d’origine.

La branche locale constatée est `master`. Aucun dépôt distant ne permet encore de confirmer la branche par défaut sur GitHub. Le workflow traite les PR vers master, les push sur master ou un tag v*, et le lancement manuel. Les exécutions d’une même référence sont regroupées. Seules les anciennes exécutions de PR sont annulées.

```mermaid
graph LR
  secrets --> build
  tests --> build
  audit --> build
  build --> publish
  build --> verify
  publish --> verify
```

| Job | Limite | Contrôle |
|---|---:|---|
| secrets | 10 min | Gitleaks sur l’index exporté et l’historique complet disponible |
| tests | 15 min | Python 3.12.10, pip check, au moins 45 tests, sans omission |
| audit | 10 min | pip-audit séparé, couverture des versions épinglées |
| build | 40 min | Buildx, archive, Trivy, CycloneDX puis tests sur l’image |
| publish | 15 min | Contrôle de l’archive et publication conditionnelle |
| verify | 15 min | Nouvelle machine, pull par digest, comparaison et reprise des tests d’image |

Tous les jobs utilisent Ubuntu 24.04 et contents en lecture. Seul publish dispose de packages en écriture. Verify dispose de packages en lecture. Aucun droit OIDC ni attestation. Les actions sont référencées par SHA complet avec leur version en commentaire. Dependabot surveille chaque semaine les actions, Docker et les deux jeux de dépendances Python. Les images d’outillage épinglées dans les scripts demandent une revue manuelle.

Le job publish exige un push sur master protégé ou un tag protégé vX.Y.Z sans zéro initial, la variable de dépôt ENABLE_GHCR égale à true et le passage par l’environnement ghcr. Créer cet environnement et configurer ses approbateurs avant activation. Une PR ou une demande manuelle ne publie rien. Ne jamais accorder de jetons en écriture aux forks. Restreindre la création des tags et revoir les changements des workflows et scripts. Le job de publication ne récupère aucun code source.

## Environnement et contrôles

Le lanceur Python existant utilise Docker sur le runner sans PowerShell. Il démarre PostgreSQL 17.6 et Redis 7.4.2 en boucle locale sur 15432 et 16379. Les tests utilisent leurs valeurs synthétiques, leurs migrations et une notification simulée. La suite attend les services puis détruit uniquement ses conteneurs. Les scénarios de l’image utilisent deux réseaux internes successifs, des mots de passe aléatoires, Redis 3 pour l’état et 4 pour Celery, sans montage applicatif. Le test de panne séparé nécessite docker-compose et les ports locaux 19100 à 19103 et 19111 à 19112.

Les règles de [sécurité](../SECURITY.md) précèdent l’analyse. Gitleaks masque ses résultats. Le contrôle local ajoute les changements indexés. Les seuls fichiers d’environnement versionnés sont trois exemples. L’examen des chemins et les scans ne garantissent pas l’absence de toute donnée personnelle. Ne jamais transférer le répertoire .release. Seuls les rapports sélectionnés sont conservés sept jours dans Actions, et l’archive de livraison un jour.

pip-audit examine directement les versions exactes, sans résoudre les paquets sur le réseau. Il interroge le service d’avis et vérifie la couverture de la liste. Le premier passage a signalé Mako 1.3.10, PYSEC-2026-2617, alias GHSA-2h4p-vjrc-8xpq et CVE-2026-44307. Le passage à 1.3.12 est le seul changement de version Python applicative. pip-audit ne fournit pas ici de gravité fiable. Trivy classait CVE-2026-44307 HIGH. L’image de référence comportait 63 HIGH et 7 CRITICAL corrigeables. Les 32 paquets Debian ciblés ont été choisis dans ce rapport. La base Python reste fixée par digest. Les versions Debian peuvent disparaître des miroirs actifs. Il faudra alors réexaminer les versions et relancer tous les contrôles. Le cache Buildx est alimenté sur master. Ni les index externes, ni les dépendances transitives des outils, ni l’horodatage des couches ne garantissent une reconstruction identique bit pour bit.

Trivy contrôle la fraîcheur de sa base, inspecte les composants système et Python et recherche des secrets. Le code du scanner et la décision de politique sont distincts. Une base périmée, un scan incomplet, un secret ou une alerte HIGH ou CRITICAL corrigeable bloque le transfert. Les alertes sans correctif restent visibles. La nomenclature CycloneDX inventorie les composants et ne certifie aucune absence de vulnérabilité. Le dépôt et son offre GitHub sont inconnus. Aucune signature ni attestation de provenance n’a été émise.

## Identité de la livraison

Le SHA Git désigne les sources. Un tag Docker, même nommé avec ce SHA, peut être déplacé. L’ID local dépend du moteur Docker. Docker Desktop a exposé le digest du manifeste local alors que Trivy identifie la configuration. Le workflow vérifie le SHA-256 de l’archive téléchargée par identifiant d’artefact et celui du JSON de configuration, qui inclut les empreintes des couches décompressées. Il compare cette configuration après chargement et après pull. Le digest du manifeste GHCR vient du push et sert à relire l’image. Un tag Git vX.Y.Z valide ajoute le même tag Docker et doit donner le même digest. Le compte et le dépôt sont convertis en minuscules.

## Résultats locaux du 27 décembre 2026

Les [preuves JSON](evidence/cicd/) portent sur le commit propre `fb2831e577e5885a22ad38a255f09efa65c61c38`. La révision OCI et le tag sams-shop reprennent ce SHA intégral. L’image pèse 87 887 562 octets. Son ID Docker Desktop est `sha256:2f3d163f41944885211f9d32c876e640a195e8896e3253f6bb744be9b3a1225f`. La source locale générique git+file:///sams-shop sera remplacée par l’URL du dépôt dans Actions. Les digests de l’archive et de la configuration figurent dans [trivy.json](evidence/cicd/trivy.json). Le contrôle du SBOM a retrouvé le même identifiant de configuration.

| Contrôle | Résultat |
|---|---|
| Python 3.12.10 | pip check 0, 45/45 en 23,824 s, sortie 0 |
| pip-audit 2.10.1 | 30 versions examinées, aucune alerte, sortie 0 |
| Gitleaks 8.30.0 | Aucune fuite détectée dans les changements indexés, l’arbre exporté et l’historique de 26 commits avant documentation |
| actionlint 1.7.9 | Workflow valide, sortie 0 |
| Docker | Construction locale avec scripts/build.ps1, sortie 0 |
| Trivy 0.74.0 | Base vérifiée encore valide en cache, sorties base, analyse et politique à 0, aucun secret |
| [CycloneDX 1.7](evidence/cicd/sbom.cdx.json) | 105 composants Debian et 31 PyPI, sortie 0 |
| Tests d’image | dev et prod simulé, sortie 0 |

| Gravité Trivy | Avec correctif | Sans correctif |
|---|---:|---:|
| CRITICAL | 0 | 2 |
| HIGH | 0 | 87 |
| MEDIUM | 20 | 181 |
| LOW | 2 | 118 |
| UNKNOWN | 7 | 29 |

Les deux CRITICAL sans correctif indiqué concernent libsqlite3-0 (CVE-2025-7458) et zlib1g (CVE-2023-45853). Examiner l’exposition réelle et surveiller les mises à jour Debian. Trivy signale aussi CVE-2026-102991 sur Mako 1.3.12, de gravité MEDIUM avec 1.4.2 indiqué comme correctif. Examiner cette évolution séparément. Les données de pip-audit et de Trivy diffèrent. Le [rapport initial](evidence/cicd/baseline.json) conserve les constats corrigibles de gravité élevée et critique. Le code du scanner de référence n’a pas été récupéré. Les critères bloquants sont satisfaits sur l’image finale. Les alertes restantes exigent un suivi.

La revalidation ciblée couvre pip check dans le conteneur, les paramètres injectés au lancement, deux migrations puis deux chargements de données avec la même image, la liaison directe sur 8787, le catalogue et les sondes live et ready à 200. La réplique survivante a conservé le panier via le même cookie. La commande a répondu 302, l’outbox a atteint published et la notification completed. Les journaux JSON relient les trois événements. Les deux processus web, le worker et le dispatcher partagent la même image, sans montage, avec UID non nul. Ces essais complètent l’évaluation cumulative des douze facteurs.

Les six essais de perte de réplique ont réussi 1 080 lectures sur 1 080, avec reprises internes Nginx. Une discontinuité d’environ vingt minutes de l’horloge hôte pendant les essais limite l’interprétation des durées. Le premier essai distinct de reprise du worker a expiré en attendant la cinquième notification, sortie 1. La cause exacte reste indéterminée. La seconde exécution inchangée a réussi. Après SIGKILL, le worker a terminé la notification à la deuxième tentative en 38,735 s. Après la panne du broker, six commandes sur six avaient une notification terminée. Les [deux essais](evidence/cicd/recovery.json) sont conservés. Pendant chaque panne PostgreSQL ou Redis, live a répondu 200 et ready 503. Les [tests de panne](evidence/cicd/chaos.json) confirment le retour du panier et le traitement de nouvelles commandes après reprise. La vérification locale relie le SHA-256 de l’archive au manifeste local, à sa configuration et au SBOM. Pour rejouer le scénario de cycle de vie avec la révision testée sans modifier le script historique, utiliser la commande suivante après la construction.

```powershell
& $py -u -c "import sys; sys.path.insert(0,'scripts'); import recovery7; recovery7.REV=sys.argv[1]; recovery7.recovery()" $rev
```

Aucune exécution GitHub Actions ni publication GHCR. La visibilité du paquet, le digest distant et les URL de runs sont donc indisponibles. Le build local Docker Desktop ne valide pas l’exécution Buildx sur GitHub. Le moteur Docker était indisponible à la reprise de session. Les anciens conteneurs observés arrêtés après le démarrage du moteur n’ont pas été redéployés. Aucun volume historique n’a été supprimé.

## Reproduction PowerShell

Lancer depuis la racine. Pour retrouver les sources testées, utiliser une copie propre de la révision indiquée dans les résultats. Les bases de vulnérabilités évoluent. Les rapports locaux sont dans `.release/ci/reports`.

```powershell
# Utiliser un arbre propre et Python 3.12.10
$rev = git rev-parse HEAD
if (git status --porcelain) { throw "Arbre modifié" }
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -c "import sys; assert sys.version_info[:3] == (3,12,10)"
if ($LASTEXITCODE) { throw "Python 3.12.10 requis" }
& $py -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw "Installation" }
& $py -m pip check
if ($LASTEXITCODE) { throw "Dépendances" }
& $py ci/checks.py
if ($LASTEXITCODE) { throw "Workflow ou secret" }
& $py ci/tests_ci.py
if ($LASTEXITCODE) { throw "Tests" }
& $py -m venv .release/audit
$audit = ".\.release\audit\Scripts\python.exe"
& $audit -m pip install -r ci/requirements.txt
if ($LASTEXITCODE) { throw "Installation audit" }
& $audit ci/audit.py
if ($LASTEXITCODE) { throw "Audit" }
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build.ps1
if ($LASTEXITCODE) { throw "Construction" }
$image = "sams-shop:$rev"
docker save -o .release/ci/image.tar $image
if ($LASTEXITCODE) { throw "Archive" }
& $py ci/scan.py
if ($LASTEXITCODE) { throw "Trivy ou SBOM" }
& $py ci/smoke.py $image $rev
if ($LASTEXITCODE) { throw "Intégration" }
# Expérience locale facultative, sur une pile jetable distincte
& $py scripts/lab7.py --inject $rev
if ($LASTEXITCODE) { throw "Résilience" }
```

## Point d’arrêt GitHub

GitHub CLI absent, authentification indéterminée, aucun remote. Proposition soumise à validation du propriétaire, dépôt privé sams-shop sur le compte authentifié. Les commandes suivantes n’ont pas été exécutées. Vérifier le compte et l’absence de remote avant la création. Utiliser un compte autorisé à créer le dépôt et à pousser les workflows.

```powershell
# Après approbation du propriétaire uniquement
winget install --id GitHub.cli -e
# Ouvrir une nouvelle console à la racine du projet
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git
gh auth status --hostname github.com
$owner = gh api user --jq .login
if ($LASTEXITCODE -or !$owner) { throw "Compte inconnu" }
$repo = "$owner/sams-shop"
gh repo create $repo --private
if ($LASTEXITCODE) { throw "Création interrompue" }
git remote add origin "https://github.com/$repo.git"
if ($LASTEXITCODE) { throw "Vérifier origin" }
git push -u origin master
if ($LASTEXITCODE) { throw "Push interrompu" }
gh repo edit $repo --default-branch master
gh run list -R $repo --workflow ci.yml --limit 5
$run = gh run list -R $repo --workflow ci.yml --commit (git rev-parse HEAD) --json databaseId --jq '.[0].databaseId'
if (!$run) { throw "Attendre la création du run" }
gh run watch $run -R $repo --exit-status
gh run view $run -R $repo --web
```

Après examen de la première CI, protéger master et les tags, exiger les quatre contrôles, créer ghcr avec revue obligatoire si l’offre le permet, autoriser Actions à écrire dans le registre et vérifier les droits du paquet. Si la revue requise est indisponible, conserver la publication désactivée. Après autorisation distincte de livrer, exécuter `gh variable set ENABLE_GHCR --body true -R $repo`. Le prochain push protégé éligible déclenchera la livraison. Pour une CI manuelle seule, utiliser `gh workflow run ci.yml --ref master -R $repo`. Sélectionner le numéro du run publié avec `gh run list -R $repo`, puis définir `$run = Read-Host "Numéro du run publié"`.

Le workflow se connecte avec GITHUB_TOKEN. Pour une vérification locale privée, transmettre le jeton de la session directement à Docker sans l’afficher. Vérifier la visibilité du paquet dans GitHub Packages sans la modifier. Voir la [documentation GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).

```powershell
$sha = gh run view $run -R $repo --json headSha --jq .headSha
$digest = Read-Host "Digest sha256 du résumé du job publish"
if ($digest -cnotmatch '^sha256:[0-9a-f]{64}$') { throw "Digest invalide" }
$ref = "ghcr.io/$($repo.ToLowerInvariant())@$digest"
# Pour un paquet privé, utiliser une session autorisée en lecture
gh auth refresh -h github.com -s read:packages
gh auth token -h github.com | docker login ghcr.io -u $owner --password-stdin
if ($LASTEXITCODE) { throw "Connexion refusée" }
try {
    docker pull $ref
    if ($LASTEXITCODE) { throw "Image inaccessible" }
    docker image inspect $ref --format '{{.Id}} {{.Config.User}} {{json .Config.Labels}}'
    .\.venv\Scripts\python.exe ci/smoke.py $ref $sha
    if ($LASTEXITCODE) { throw "Image non validée" }
} finally {
    docker logout ghcr.io
}
```

## Captures conseillées

Conserver le graphe du workflow, les résultats des tests, les compteurs Trivy, le résumé du SBOM et les labels OCI sélectionnés. Après autorisation seulement, ajouter le run réel et le digest du paquet. Masquer comptes, journaux bruts, cookies et valeurs d’environnement.
