# Guide equipe - Rapport V1 Jira

## Pour qui

Ce guide est destine aux membres de l'equipe qui doivent generer ou recuperer le rapport Word hebdomadaire V1.

Aucune interface navigateur n'est necessaire. Le rapport est genere depuis le serveur Linux avec Docker.

## Avant de commencer

L'adresse du serveur est :

```text
10.7.176.163
```

Le projet est situe dans :

```text
/opt/v1-jira
```

Les fichiers Word sont places dans :

```text
/opt/v1-jira/output
```

## Connexion au serveur

Depuis Windows, ouvrir PowerShell et se connecter :

```powershell
ssh <votre-utilisateur>@10.7.176.163
```

Remplacez `<votre-utilisateur>` par votre compte Linux autorise.

## Generer un rapport

Se placer dans le projet :

```bash
cd /opt/v1-jira
```

Le token actuel est stocke sur le serveur dans `/etc/v1-jira/environment`. Chargez-le :

```bash
set -a
source /etc/v1-jira/environment
set +a
```

Générez le rapport en indiquant les dates au format `YYYY-MM-DD` :

```bash
docker compose run --rm report \
  --start-date 2026-12-17 \
  --end-date 2026-12-23
```

Puis retirez le token de la session :

```bash
unset JIRA_TOKEN
```

Exemple de résultat :

```text
Word créé: /app/output/V1_2026-12-17_2026-12-23.docx
```

Sur le serveur, le fichier se trouve ici :

```bash
ls -lh /opt/v1-jira/output
```

## Récupérer le rapport sur Windows

Lister les rapports disponibles :

```bash
ls -lh /opt/v1-jira/output
```

Depuis PowerShell Windows, copier le dernier rapport :

```powershell
scp <utilisateur>@10.7.176.163:/opt/v1-jira/output/V1_*.docx C:\Chemin\Destination\
```

Remplacez `<utilisateur>` par votre compte Linux.

Pour copier un rapport precis :

```powershell
scp <utilisateur>@10.7.176.163:/opt/v1-jira/output/V1_2026-12-17_2026-12-23.docx C:\Chemin\Destination\
```

## Tester la connexion Jira

Cette verification ne genere pas le rapport hebdomadaire principal :

```bash
cd /opt/v1-jira
set -a
source /etc/v1-jira/environment
set +a

docker compose run --rm report --test-jira
unset JIRA_TOKEN
```

Le test doit afficher `Connexion Jira : OK` avec un statut HTTP `200`.

## Règles des dates

- `--start-date` : premier jour inclus.
- `--end-date` : dernier jour inclus.
- Les dates doivent être au format `YYYY-MM-DD`.
- La date de fin ne doit pas être antérieure à la date de début.

Pour le rapport de la semaine précédente, utiliser typiquement le lundi comme date de début et le dimanche comme date de fin.

## Génération automatique jeudi

Un timer systemd doit générer le rapport chaque jeudi à 14 h.

Vérifier son état :

```bash
sudo systemctl status v1-jira-report.timer --no-pager
systemctl list-timers --all | grep v1-jira-report
```

Le timer doit afficher :

```text
Thu *-*-* 14:00:00
```

Consulter les erreurs du dernier rapport automatique :

```bash
sudo journalctl -u v1-jira-report.service -n 100 --no-pager
```

## Génération automatique du token

Le timer de renouvellement doit être séparé du rapport.

Vérifier son état :

```bash
sudo systemctl status v1-jira-refresh.timer --no-pager
systemctl list-timers --all | grep v1-jira-refresh
```

Si Jira refuse le renouvellement avec HTTP 403, ne modifiez pas le timer. Contacter l'administrateur Jira pour autoriser le renouvellement du token.

Le timer de renouvellement ne remplace jamais l'ancien token en cas d'échec.

Consulter les erreurs :

```bash
sudo journalctl -u v1-jira-refresh.service -n 100 --no-pager
```

## En cas d'erreur

### Docker n'est pas trouvé

```bash
docker --version
docker compose version
```

### Token manquant

```bash
sudo test -s /etc/v1-jira/environment && echo "Fichier token présent"
sudo grep -n '^  token:' /opt/v1-jira/config.yaml || true
```

Ne transmettez jamais le token dans un message ou une capture d'écran.

### HTTP 401 ou 403

- HTTP 401 : token manquant ou expiré.
- HTTP 403 : compte Jira ou droit de renouvellement non autorisé.

### Aucun ticket trouve

Verifier :

- les dates saisies;
- les identifiants Jira de l'équipe;
- les permissions sur les projets;
- le fichier `config.yaml`.

## A ne pas faire

- ne partagez pas le token Jira;
- ne modifiez pas `config.yaml` depuis plusieurs utilisateurs simultanément;
- ne lancez pas plusieurs générations en même temps;
- ne publiez pas le dossier `output/` sur Git;
- ne copiez pas les clés personnelles dans les fichiers partagés.
