# Partie 7 — Résilience et expériences de panne

## Cadre

Avant chaque série, les deux réplicas répondent 200, le panier témoin est lisible et une commande a été validée avec une notification terminée. Si un web disparaît, le second doit pouvoir servir une lecture. En l’absence d’une dépendance indispensable, la disponibilité doit passer à 503, le processus rester vivant et un checkout non validé ne doit pas sembler réussi.

| Série | Révision et étiquette sams-shop | ID Docker vérifié |
|---|---|---|
| [Référence](evidence/part7-baseline.json) | `401581faee1ce0ddbc6294d7a34d916643664f04` | `sha256:9e628f419bfbb55ff5f9dfd0cb000fd15506da0dbbf8dc2be65c66406504f139` |
| [Correction](evidence/part7-corrected.json) | `4a5b588620cb7618f67d3faa25f57cbdd49df7c6` | `sha256:f3a198a1bbdcb415fd78aeb5e399b2e8068f4476d5b92c346ba5326935fe439f` |

L’image corrigée a été construite depuis l’arbre propre après le commit. Taille déclarée 67 589 791 octets. Les sondes vérifient le label OCI, les ID des services, l’utilisateur et l’absence de montage de code dans les processus Python. La configuration Nginx est lue depuis le même SHA. Pour le diagnostic seulement, la copie temporaire ajoute les champs upstream au journal JSON et abaisse le seuil du journal natif de crit à error.

Chaque projet Compose jetable a son réseau, ses volumes anonymes et ses données synthétiques. PostgreSQL 17.6, migrations Alembic 0002, six produits, Redis 7.4.2 avec AOF everysec pour les sessions, broker Redis séparé, Nginx 1.27.5, deux processus Gunicorn par web, un worker Celery de concurrence deux. Cache catalogue de 900 s. Les arrêts ne ciblent que les noms du projet aléatoire. Nettoyage par `down -v` du projet dans un bloc finally. Aucune panne sur shop5dev, shop5prod ou PostgreSQL historique.

## Diagnostic du proxy

La partie 4 signalait déjà [19 succès sur 20](part4-stateless-concurrency.md). Les [mesures complémentaires](part5-asynchronous-disposability.md) et la [partie 6](part6-validation.md) ont chacune obtenu 179/180. Le 502 antérieur coïncidait avec une réinitialisation pendant la lecture de l’en-tête amont. Dans la nouvelle référence, le maître Gunicorn s’arrête à 22:18:09,308 UTC, le conteneur à 22:18:09,415. Le GET identifié par `822c975dd9b5885fef65331f9d2edaae` a donné 502 en 1 ms à 22:18:09. À 22:18:23, `85c99f3886d500541fcec4914504b7dc` a donné 504 en 3 004 ms. Les deux accès visent 172.27.0.8:8080. Un SIGKILL ultérieur a également produit un 502 en 1 ms.

Les traces prouvent une tentative vers une adresse devenue indisponible et l’absence de seconde tentative. Elles ne permettent pas de déterminer précisément la date de retrait dans le DNS. Les erreurs natives agrégées depuis le démarrage du réplica peuvent inclure les sondes de démarrage. Les listes upstream par identifiant HTTP sont limitées à la série. Le cache DNS Docker et l’état des pairs peuvent prolonger la fenêtre. HTTP/1.1 seul ne démontre pas la réutilisation d’une connexion amont. Aucun pool keepalive amont n’est configuré. Une fermeture pendant la réponse et un refus de nouvelle connexion sont deux cas distincts.

### Choix appliqués

- Résolution dynamique Docker conservée, validité réduite de 10 à 2 s. Après un échec, exclusion passive pendant 5 s. Délai de connexion de 1 s au lieu de 3 s, adapté au réseau local.
- Pour GET et HEAD, deux tentatives au maximum sur erreur de transport, expiration, 502 ou 504. Le 503 fonctionnel n’est pas rejoué. Les autres méthodes suivent une destination nommée interne avec `proxy_next_upstream off`. Aucun rejeu automatique du POST de checkout. Un succès après seconde tentative exige un autre pair disponible et une réponse encore non envoyée au client.
- Arrêt planifié par SIGTERM avec 35 s de grâce Docker pour 30 s Gunicorn. Le maître a pu terminer la transaction active lors de la validation précédente. SIGKILL ne laisse aucun délai. Les essais comparent le même arrêt, sans drainage préalable. Compose n’écarte pas automatiquement un réplica sur la base de sa readiness. Pour une maintenance avec écritures actives, retirer explicitement le pair du routage et attendre la fin des requêtes avant l’arrêt reste une précaution opérationnelle. Aucune garantie de drainage n’est attribuée à ce correctif.

## Expériences web

Chaque fenêtre comprend deux processus web contrôlés directement par réplica, 11 s de stabilisation, 180 GET /cart avec 60 ms de pause et 12 s de délai réseau, budget de 80 s vérifié avant chaque envoi. Après 40 réponses, arrêt concurrent du premier conteneur. Chaque fenêtre se termine par un redémarrage et un contrôle des deux paniers. Les fenêtres successives partagent PostgreSQL, Redis et le panier témoin, avec un nouveau processus du réplica testé. Les mesures ne constituent pas des tirages indépendants sur plusieurs machines. L’intervalle maximal sépare les fins de deux succès, attente client comprise.


| Série | Signal | GET | 200 | 502 | Autres HTTP | Transport | 200 web-1 | 200 web-2 | Écart max ms | Sortie | Reprises |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Référence | TERM | 180 | 178 | 1 | 1 | 0 | 22 | 156 | 3172 | 0 | 0 |
| Référence | KILL | 180 | 179 | 1 | 0 | 0 | 22 | 157 | 297 | 137 | 0 |
| Corrigé 1 | TERM | 180 | 180 | 0 | 0 | 0 | 21 | 159 | 297 | 0 | 1 |
| Corrigé 1 | KILL | 180 | 180 | 0 | 0 | 0 | 23 | 157 | 234 | 137 | 1 |
| Corrigé 2 | TERM | 180 | 180 | 0 | 0 | 0 | 22 | 158 | 359 | 0 | 1 |
| Corrigé 2 | KILL | 180 | 180 | 0 | 0 | 0 | 22 | 158 | 218 | 137 | 1 |
| Corrigé 3 | TERM | 180 | 180 | 0 | 0 | 0 | 22 | 158 | 282 | 0 | 1 |
| Corrigé 3 | KILL | 180 | 180 | 0 | 0 | 0 | 22 | 158 | 219 | 137 | 1 |

Les distributions par processus, les horodatages de cycle de vie, la fin du maître Gunicorn pour TERM et les requêtes représentatives figurent dans les deux JSON. Les huit fenêtres complètes ont conservé le panier, le cookie et la commande. Le réplica arrêté est redevenu disponible après chaque démarrage. La première tentative a échoué une fois par fenêtre corrigée et le second pair a répondu. Exemple de champs extraits de l’accès du premier arrêt corrigé.

```json
{"timestamp":"2026-12-26T22:43:35+00:00","service":"nginx","event":"http_completed","instance_id":"057a686d3f63","request_id":"6280ec9aab59e77b40f9a5de8790983c","correlation_id":"6280ec9aab59e77b40f9a5de8790983c","up":"502, 200","peer":"172.27.0.9:8080, 172.27.0.8:8080","method":"GET","path":"/cart","status_code":200,"duration_s":0.045}
```

Dans les six fenêtres de confirmation, 1 080 réponses 200 sur 1 080 GET. L’écart maximal de 359 ms dépasse les 266 ms du test historique de partie 6. Le résultat porte sur les lectures de panier avec un pair disponible. Il ne prédit ni les POST interrompus ni une disponibilité universelle.

Une première exécution corrigée a été interrompue. [Arrêt gracieux](evidence/part7-interrupted.json) 180/180, intervalle de 266 ms. Pendant SIGKILL, seuls 75 GET avaient terminé avant expiration du budget, tous réussis. En parallèle, la [sonde du premier cycle Celery](evidence/part7-interrupted.txt) a expiré pendant l’attente de fin. Une discontinuité de l’horloge de l’hôte a été observée, sans preuve de sa cause. Ces essais sont conservés séparément. La série complète a été relancée avec les mêmes bornes, avec sauvegarde avant assertion de longueur.

## Dépendances

Arrêt sans suppression de volume après réchauffement du catalogue. Les valeurs sont HTTP / ms. « Nouvelle » utilise un client sans cookie. La modification demande une quantité de 1 pour le produit existant. Les chronomètres de reprise partent de la commande de redémarrage et s’arrêtent à la première readiness 200.


| Opération | PostgreSQL initial | PostgreSQL corrigé | Redis initial | Redis corrigé |
|---|---|---|---|---|
| live | 200 / 16 | 200 / 16 | 200 / 15 | 200 / 79 |
| ready | 503 / 4015 | 503 / 4016 | 503 / 4079 | 503 / 4031 |
| catalog | 200 / 16 | 200 / 78 | 503 / 3187 | 503 / 4015 |
| new | 200 / 78 | 200 / 15 | 503 / 3328 | 503 / 3985 |
| cart | 503 / 3266 | 503 / 3985 | 503 / 3140 | 503 / 4015 |
| update | 302 / 47 | 302 / 15 | 503 / 3235 | 503 / 4079 |
| checkout | 503 / 3234 | 503 / 4016 | 503 / 3172 | 503 / 4046 |
| Reprise en ms | 1281 | 1109 | 1062 | 985 |

Le catalogue servi pendant l’arrêt PostgreSQL était déjà en cache. Le panier complet relit les prix en base, tandis que la mise à jour d’une quantité existante peut se faire dans Redis. L’arrêt Redis empêche même la création de session. Aucun basculement en mémoire locale. Les POST de checkout ont échoué sans créer de commande. Après chaque retour, lecture de la première commande, panier témoin puis nouveau checkout et notification terminée ont été vérifiés. Aucun état perdu observé pendant ces arrêts propres. AOF everysec laisse une fenêtre de perte en cas de coupure brutale.

Les connexions PostgreSQL applicatives, du dispatcher, du worker et du peuplement utilisent maintenant `connect_timeout=2`. Le cache Redis applique les mêmes délais de connexion et de lecture de 2 s que le magasin de sessions. La durée totale peut dépasser 2 s, notamment pour la résolution DNS ou plusieurs appels. Les mesures ne permettent pas d’isoler le coût du DNS. Les erreurs de dépendance suivent les gestionnaires 503 et les événements structurés existants. Pas de nouvelle boucle de reprise des écritures ambiguës. Le dispatcher conserve son intervalle de 1 s, Celery sa reprise de connexion bornée et ses délais de tâche. Une temporisation exponentielle côté requête aurait ajouté des appels et de la latence. Les observations ne justifient pas un disjoncteur supplémentaire.

## Traitement asynchrone

Le worker de l’image de référence a confirmé Kombu 5.7.0, intervalle 10 et facteur de filtrage 10. Dans `kombu/transport/redis.py`, `on_poll_init` tente une restauration au démarrage. Le minuteur rappelle `maybe_restore_messages`, mais `QoS.restore_visible` ne consulte effectivement l’index Redis qu’un appel sur dix. Le seuil est calculé à partir du temps courant moins la visibilité. Si la tâche n’est pas encore éligible au démarrage, un balayage effectif peut donc attendre environ 100 s. S’y ajoutent démarrage, ordonnancement et simulation. Cela explique l’ordre de grandeur de 99,765 s en partie 6. La visibilité n’est pas une échéance de fin.

La correction conserve l’intervalle de 10 s et met `unacked_restore_throttle` à 1. Coût potentiel de dix fois plus de consultations périodiques par worker inactif. La visibilité reste de 300 s en exploitation et 30 s uniquement pour les pannes contrôlées, au-dessus de la limite dure de 25 s (limite souple 20 s). Un seuil trop court rendrait possible une seconde exécution avant la fin de la première. Acquittement tardif, rejet en cas de perte du processus, préchargement unitaire et idempotence PostgreSQL conservés. La redélivrance d’une tâche déjà publiée dépend du broker. L’outbox reprend les publications échouées mais ne republie pas automatiquement une ligne déjà marquée published.

## Rejeu de la partie 6 et décision sur le facteur 9

[Sortie filtrée du rejeu](evidence/part7-recovery.txt). Projet distinct, même image corrigée. La procédure reprend les contrôles de la partie 6, y compris le verrou de contrôle sur la transaction métier et le broker réservé à Celery.

| Vérification | Partie 6 | Rejeu partie 7 |
|---|---:|---:|
| Médiane web prêt, ms | 5 812 | 6 953 |
| Médiane dispatcher publication, ms | 5 000 | 3 422 |
| Médiane worker en traitement, ms | 6 515 | 4 750 |
| Checkout actif pendant SIGTERM | 302 en 2 469 ms | 302 en 3 562 ms |
| Sortie Gunicorn | 0 | 0 |
| GET de panier derrière le proxy | 179/180 | 180/180 |
| Reprise depuis SIGKILL du worker | 99,765 s | 42,140 s |
| Checkout broker indisponible | 302 en 93 ms | 302 en 172 ms |
| Publication après retour du broker | 1,094 s | 1,250 s |
| Notification achevée après retour du broker | 17,672 s | 16,891 s |

Le processus Gunicorn inoccupé s’est arrêté alors que le checkout restait bloqué. Après libération du verrou, la commande a été conservée, le panier témoin est resté accessible sur le survivant et le nouveau test de transition a donné un écart maximal de 297 ms.

Commande 5, notification en traitement avant le SIGKILL, sortie 137, une tâche non acquittée à l’arrêt puis zéro. Une publication, deux tentatives de traitement. La reprise a pris 41,031 s depuis le redémarrage. La baisse mesurée de 57,625 s depuis le signal concorde avec la cadence de balayage corrigée. Un seul rejeu terminé à 30 s de visibilité ne donne pas le temps de récupération avec les 300 s de production.

Commande 6, panier 200 pendant la panne du broker. L’outbox est passée de pending à publishing puis à pending après OperationalError. Après redémarrage, deuxième tentative de publication, une tentative de traitement et statut completed. Les six commandes, six lignes de commande, six événements et six notifications terminées ont été contrôlés. Le résultat concerne l’état PostgreSQL et le traitement simulé. Aucun envoi externe unique n’est garanti. Le Redis partagé de la pile habituelle reste une dépendance commune, contrairement au broker indépendant des essais.

**Décision** — PASS pour F9 dans les scénarios terminés sur cette version. Le statut PARTIAL de la version 401581f est conservé dans la [matrice](compliance-matrix.md). Les autres facteurs conservent le périmètre et la révision des preuves de partie 6. La baisse de latence des opérations sur dépendances indisponibles n’est pas démontrée. Le délai de connexion ne borne pas la durée HTTP totale.

## Contrôles et commandes

45 tests réussis en 27,082 s, dont cinq nouveaux contrôles sur la portée des reprises, les connexions, les délais Redis, le balayage Celery et l’absence d’écriture en cas d’indisponibilité du panier. Nginx -t, pip check local et dans l’image réussis. Gitleaks v8.30.0, index, fichiers suivis et historique complet, sorties 0 sans détection. Contrôle séparé des marqueurs synthétiques et valeurs locales connues dans les preuves.

Depuis la racine PowerShell avec les images présentes. La sonde de chaos enregistre désormais les nouveaux résultats dans test-results pour préserver les fichiers de référence. Le diagnostic de la partie 6 reste attaché à sa version de Nginx. Le rejeu utilise la configuration de la version corrigée.

```powershell
$baseline = '401581faee1ce0ddbc6294d7a34d916643664f04'
$corrected = '4a5b588620cb7618f67d3faa25f57cbdd49df7c6'
.\.venv\Scripts\python.exe -u scripts\lab7.py --inject $baseline
.\.venv\Scripts\python.exe -u scripts\lab7.py --inject $corrected
.\.venv\Scripts\python.exe -u scripts\recovery7.py --inject
.\.venv\Scripts\python.exe scripts\checks6.py regression
docker run --rm --network none "sams-shop:$corrected" python -m pip check
```

Voir aussi [les essais k6](part7-load-testing.md) et les [prérequis](../README.md).
