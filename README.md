# Automatisation du rapport hebdomadaire V1 - Jira

Ce projet collecte les tickets Jira d'une période et produit un compte rendu Word
hebdomadaire des incidents et des demandes pour l'équipe configurée.

## Fonctionnement

Le traitement se déroule dans cet ordre :

1. `src/main.py` lit `config.yaml` et construit la JQL à partir des dates, des membres
   de l'équipe et des projets facultatifs.
2. `src/jira_client.py` s'authentifie auprès de Jira et envoie la recherche à
   `/rest/api/2/search`. Les résultats sont paginés (100 tickets par page par défaut)
   jusqu'à ce que tous les tickets correspondants aient été récupérés.
3. Pour chaque ticket, le programme récupère les commentaires par l'API
   `/rest/api/2/issue/{key}/comment`. Les commentaires sont également paginés.
4. `src/main.py` exclut les tickets créés par `Supervision_Open`, les tickets dont le
   résumé ou la description contient une expression de `excluded_descriptions.txt` et les clés Jira
   indiquées dans `excluded_tickets.txt`. Les tickets de priorité `P1` sont toujours
   conservés. Les mêmes expressions empêchent aussi les commentaires de relance
   automatique d'apparaître dans la colonne « Actions résolution ».
5. `src/transform.py` transforme les champs Jira : type, composant/client, titre,
   dernière mise à jour, statut, assigné et résumé d'action. Si l'assigné n'est pas
   dans l'équipe, le programme cherche dans les commentaires le membre de l'équipe
   ayant commenté le plus récemment. Tout ticket de priorité `P1` est classé comme
   incident, même si son type Jira est une demande ou une tâche. Les remerciements,
   formules de politesse et signatures qui les suivent sont omis du résumé des actions;
   si aucune action utile ne reste, la cellule est laissée vide.
6. `src/exporters.py` génère un fichier Word dans `output/`, avec deux tableaux :
   Incidents et Demandes. Le nom du composant est affiché en gras au-dessus de la clé
   du ticket, qui est un lien Jira. Le document utilise Calibri 8,5 pt.

La JQL de rapport filtre les tickets créés entre `start_date` et `end_date` inclus
(la borne de fin est calculée comme le jour suivant, exclu), et dont l'assigné a été
un des membres configurés (`assignee was in`). Les tickets créés avant la période
ne sont donc pas inclus, même s'ils ont été modifiés pendant celle-ci.

## Prérequis

- Windows avec PowerShell (ou un environnement Unix avec Python 3).
- Python 3.11 recommandé.
- Accès réseau et droits de lecture sur Jira :
  `https://jira.soprahronline.com/`.
- Un compte de service et un token accepté par l'instance Jira.

Les dépendances Python sont listées dans `requirements.txt` :

| Paquet | Utilisation |
|---|---|
| `requests` | Appels HTTP à l'API REST Jira |
| `PyYAML` | Lecture de `config.yaml` |
| `python-docx` | Création des rapports Word `.docx` |
| `openpyxl` | Export Excel historique; le flux actuel de `src/main.py` ne génère pas d'Excel |

## Configuration

1. Créer la configuration locale si elle n'existe pas :

   ```powershell
   Copy-Item config.example.yaml config.yaml
   ```

2. Renseigner dans `config.yaml` :
   - `jira.base_url` : URL racine de l'instance, sans `/browse/`.
   - `jira.auth_mode` : `bearer` pour le token Jira renouvelable.
   - `jira.token` : token Jira utilisé par le client et mis à jour lors du renouvellement.
   - `jira.token_env` : variable d'environnement de secours (par défaut `JIRA_TOKEN`)
     utilisée lorsque `jira.token` est vide.
   - `report.start_date` et `report.end_date` : période au format `YYYY-MM-DD`.
   - `report.team` : identifiants Jira des membres.
   - `report.incident_types` et `report.request_types` : noms exacts des types Jira.
   - `report.automated_reporter` et `report.automated_priority` : reporter automatique
     exclu et priorité toujours conservée (`Supervision_Open` et `P1` par défaut).
   - `excluded_descriptions.txt` : expressions recherchées dans le résumé ou la
     description Jira pour exclure un ticket.
   - `excluded_tickets.txt` : clés Jira des tickets à exclure individuellement.

Ces fichiers se trouvent à côté de `config.yaml`. Mets une expression ou une clé par
ligne; les lignes vides et les lignes commençant par `#` sont ignorées. Les expressions
ne sont pas sensibles aux majuscules/minuscules. Les tickets P1 restent toujours inclus,
même si leur clé figure dans la liste.

**Sécurité :** `jira.token` est enregistré en clair dans `config.yaml`. Ce fichier est
ignoré par Git, mais si le dossier du projet est synchronisé avec OneDrive, le token
peut également y être synchronisé. Ne partagez pas ce fichier et ne copiez pas le token
dans le code source ou dans un flux Power Automate. Base64 n'est pas un chiffrement.

## Installation et démarrage sous Windows

Ouvrir PowerShell à la racine du projet :

```powershell
Set-Location 'C:\chemin\vers\v1_jira_automation'
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item config.example.yaml config.yaml
```

Modifier ensuite `config.yaml`. Pour initialiser le token, saisir le token Jira actif
de façon masquée dans PowerShell et demander son renouvellement. Le nouveau token sera
enregistré automatiquement dans `jira.token` :

```powershell
$secret = Read-Host "Token Jira" -AsSecureString
$env:JIRA_TOKEN = [System.Net.NetworkCredential]::new("", $secret).Password
.\refresh_jira_token.bat
Remove-Item Env:JIRA_TOKEN
Remove-Variable secret
```

Si l'ancien token est déjà dans le fichier local `api_key.txt`, il est possible de le
fournir temporairement à la place du prompt masqué :

```powershell
$tokenFile = Join-Path $env:LOCALAPPDATA "v1_jira_automation\api_key.txt"
$env:JIRA_TOKEN = [System.IO.File]::ReadAllText($tokenFile).Trim()
.\refresh_jira_token.bat
Remove-Item Env:JIRA_TOKEN
```

Après cette initialisation, `generate_v1.bat` utilise le token de `config.yaml` :

```powershell
.\generate_v1.bat
```

Pour renouveler le token avant son expiration :

```powershell
.\refresh_jira_token.bat
```

Le renouvellement appelle `/plugins/servlet/fetchtokens` avec le token actuel et demande
un nouveau token valable deux jours. Il remplace uniquement `jira.token` si la réponse
contient une nouvelle clé valide; en cas d'erreur, l'ancienne configuration reste intacte.
La valeur du token n'est jamais affichée. Comme il expire après 48 heures, planifier ce
flux de bureau **chaque jour** et vérifier les échecs, pas uniquement le jeudi. Le
rapport hebdomadaire peut être lancé séparément chaque jeudi à 14 h.

Dans Power Automate, créer un flux Desktop quotidien qui exécute
`refresh_jira_token.bat`, puis un autre flux Desktop qui exécute `generate_v1.bat`.
Déclencher le premier chaque jour et le second le jeudi à 14 h (heure de Tunis).
Le flux cloud doit cibler la même machine et le même dossier de projet; configurer
des notifications en cas d'échec. La machine doit être disponible et connectée au
réseau Jira.

```powershell
.\generate_v1.bat --test-jira
```

Le test appelle d'abord `/rest/api/2/myself`, puis lance
`assignee = currentUser() ORDER BY updated DESC`, limité à 10 tickets. Il affiche
le statut HTTP, les tickets retenus et crée un document `jira_test_*.docx`.

Pour vérifier l'export sans connexion Jira :

```powershell
& .\.venv\Scripts\python.exe -m src.main --config config.yaml --demo
```

## Démarrage sous Linux/macOS

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
cp config.example.yaml config.yaml
```

Après avoir renseigné un token actif dans `jira.token` ou défini `JIRA_TOKEN`, lancer :

```sh
python -m src.main --config config.yaml
```

Le renouvellement peut être lancé avec `python -m src.refresh_jira_token --config config.yaml`.

## Docker

Créer d'abord `config.yaml` à la racine du projet, puis le dossier de sortie :

```sh
cp config.example.yaml config.yaml
mkdir -p output
```

Construire l'image et lancer le rapport :

```sh
export JIRA_TOKEN='token-jira-valide'
docker compose build
docker compose run --rm report
docker compose run --rm report --test-jira
docker compose run --rm report --demo
unset JIRA_TOKEN
```

Renouveler le token :

```sh
export JIRA_TOKEN='token-jira-actuel'
docker compose run --rm refresh-token
unset JIRA_TOKEN
```

`config.yaml` reste sur l'hôte et doit être monté en écriture pour permettre au renouvellement d'enregistrer le nouveau token. Ne placez pas `config.yaml` dans l'image Docker. Les fichiers d'exclusion sont inclus dans l'image à côté de `/app/config.yaml`. Les documents sont écrits dans `output/` sur l'hôte.

### Interface web

Définissez un identifiant et un mot de passe, puis démarrez le service web :

```sh
export WEB_USERNAME='admin'
export WEB_PASSWORD='mot-de-passe-long-et-secret'
export JIRA_TOKEN='token-jira-actuel'
docker compose up -d web
```

L'interface est accessible à travers Nginx sur `https://V1-manager.soprahronline.sopra`.

Créer un enregistrement DNS interne `A` vers l'adresse du serveur, puis fournir un certificat interne dans `certs/fullchain.pem` et `certs/privkey.pem`. Pour un certificat temporaire à valider et installer manuellement, utiliser :

```sh
chmod +x scripts/generate-v1-certificate.sh
scripts/generate-v1-certificate.sh
```

Démarrer les services avec leur réseau Docker interne :

```sh
export WEB_USERNAME='admin'
export WEB_PASSWORD='mot-de-passe-long-et-secret'
export JIRA_TOKEN='token-jira-actuel'
docker compose up -d web nginx
sudo firewall-cmd --permanent --add-service=http
sudo firewall-cmd --permanent --add-service=https
sudo firewall-cmd --reload
docker compose ps
```

Le port `8080` n'est plus publié directement. Nginx écoute sur les ports `80` et `443` et transmet les requêtes internes au service `web`. Pour remplacer le certificat temporaire, déposer le certificat PKI interne dans les deux fichiers attendus puis relancer `docker compose restart nginx`.

L'interface permet de modifier les dates, l'équipe, les types, les champs Jira et le token, puis de lancer le rapport, le test ou le renouvellement.

Si `jira.token` est vide, le renouvellement utilise `JIRA_TOKEN` et enregistre le nouveau
token dans la configuration.

## Modules du projet

| Fichier | Responsabilité |
|---|---|
| `src/main.py` | Arguments CLI, lecture de configuration, JQL, orchestration, filtrage et export |
| `src/jira_client.py` | Authentification, appels REST, pagination des recherches et commentaires |
| `src/refresh_jira_token.py` | Renouvellement du token et remplacement atomique du fichier secret |
| `src/transform.py` | Conversion des issues Jira en tickets du rapport et sélection des actions |
| `src/models.py` | Modèle de données `Ticket` |
| `src/exporters.py` | Génération des documents Word et utilitaire d'export Excel historique |
| `data/demo_issues.json` | Issues de démonstration pour un essai hors ligne |
| `generate_v1.bat` / `generate_v1.sh` | Installation de l'environnement et lancement du rapport |
| `refresh_jira_token.bat` | Renouvellement du token sous Windows |

## Fichiers générés

Le flux normal crée un document Word dans le dossier spécifié par `report.output_dir`,
avec un nom de la forme :

```text
V1_<date-début>_<date-fin>.docx
```

Le terminal affiche la JQL exécutée, le statut HTTP, le nombre de tickets collectés,
les totaux par catégorie, le nombre de tickets de supervision exclus et le chemin
du document.

## Dépannage

- **Token manquant** : renseigner `jira.token` dans `config.yaml` ou définir `JIRA_TOKEN`.
- **HTTP 401/403** : vérifier le type de token et `auth_mode`, la validité du secret,
  les droits Jira du compte de service et l'accès aux projets. Jira renvoie son corps
  d'erreur dans le terminal.
- **JQL HTTP 400** : vérifier les identifiants d'assignés et les noms de champs/types
  dans la requête.
- **Aucun ticket** : contrôler les dates, les comptes de `report.team` et les filtres
  JQL; le filtre de période porte sur la création des tickets.
- **Client absent dans Word** : le nom client est tiré du champ standard Jira
  `components` (Component/s), sauf si un `report.client_field` dédié est renseigné.
