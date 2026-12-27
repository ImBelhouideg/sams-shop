# Politique de sécurité

Signaler une vulnérabilité en privé au propriétaire, via le signalement privé GitHub lorsqu’il est activé. Ne pas ouvrir une issue publique contenant des secrets, des données personnelles ou une démonstration exploitable. Seule la dernière révision maintenue sur la branche par défaut est examinée.

## Conditions de livraison

- Bloquer une détection Gitleaks ou Trivy de secret, un test en échec, un audit incomplet, un composant Python ignoré, une base Trivy non actualisable ou une nomenclature manquante.
- Bloquer toute vulnérabilité Python signalée par pip-audit avec correctif et toute vulnérabilité HIGH ou CRITICAL avec correctif repérée par Trivy dans les paquets système ou applicatifs. Conserver les autres constats, notamment les HIGH et CRITICAL sans correctif, pour revue. Aucune exclusion en vigueur.
- Toute dérogation nécessite une décision documentée du responsable de sécurité avant modification du contrôle, avec identifiant, périmètre, justification, mesure compensatoire et échéance. Une erreur réseau ne vaut jamais approbation.
- Protéger la branche par défaut, les tags de version, les scripts CI et les workflows par revue obligatoire. Réserver les droits d’écriture des paquets au seul job de publication. Interdire les jetons en écriture pour les PR de forks et ne jamais y transmettre de secrets.
- Révoquer et remplacer immédiatement tout secret exposé. Suspendre la livraison et examiner les journaux, artefacts et accès concernés. Toute réécriture d’historique nécessite une approbation distincte.
- Les rapports et SBOM peuvent révéler les versions déployées. Restreindre leur accès et leur durée de conservation. Ne pas joindre les journaux bruts ni les archives Docker aux issues.
