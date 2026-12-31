# MicroPlastic AI

Projet de classification de matériaux à partir de spectres Raman. La plateforme visée permettra d'importer un TXT ou un CSV, de visualiser le spectre et de prédire un type de matériau. SLoPP et SLoPP-E servent de bibliothèques de référence. La détection de microplastiques dans le thé vert demanderait des mesures et une validation dédiées.

## Démarrage local sous Windows

Depuis la racine du projet, avec Python 3.13 :

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -B -m src.ingestion.inspect_slopp
```

L'audit lit par défaut `data/raw/slopp-and-slopp-e.zip` et écrit son résultat JSON sur la sortie standard. Il accepte aussi un chemin d'archive en argument. Le ZIP déjà téléchargé a été copié dans `data/raw/` avec vérification SHA-256.

```powershell
docker compose config --quiet
docker compose run --rm --build audit
```

La première commande valide la configuration. La seconde exécute l'audit dans un conteneur et nécessite un moteur Docker actif. Le conteneur accède aux données brutes en lecture seule. `.env.example` documente le nom d'archive que Compose accepte de remplacer via `SLOPP_ARCHIVE`.

## Infrastructure locale

Le Compose déclare trois services pour la phase Data Engineering. Ils partagent le réseau du projet et chacun dispose d'un volume Docker nommé qui conserve ses données entre deux recréations du conteneur.

| Service | Rôle | Depuis Windows | Depuis le réseau Compose |
| --- | --- | --- | --- |
| Kafka | Transporte les événements d'ingestion | `127.0.0.1:9092` | `kafka:19092` |
| MinIO | Stocke les fichiers spectraux | API `http://127.0.0.1:9000`, console `http://127.0.0.1:9001` | `http://minio:9000` |
| PostgreSQL | Accueille l'historique applicatif et les bases séparées d'Airflow et de MLflow | `127.0.0.1:5433` | `postgres:5432` |

Kafka fonctionne en mode KRaft avec un seul nœud qui cumule les rôles de broker et de contrôleur. Les ports publiés sont limités à la boucle locale. Les valeurs de `.env.example` correspondent à un usage local. Un fichier `.env` permet de les personnaliser. Les trois contrôles de santé vérifient que chaque service répond.

Les paramètres `KAFKA_IMAGE` et `POSTGRES_IMAGE` permettent de sélectionner des images disponibles localement. Utiliser une image Apache Kafka avec KRaft et une image PostgreSQL de même version majeure que le volume de données existant.

Le premier démarrage construit l'image locale avec `Dockerfile.minio`. Elle inclut le serveur MinIO `RELEASE.2025-10-15T17-29-55Z` et le client `mc` `RELEASE.2025-08-13T08-35-41Z`, compilés à partir de leurs sources officielles.

Depuis PowerShell, avec le moteur Linux de Docker Desktop démarré :

```powershell
docker compose config --quiet
docker compose up -d --wait kafka minio postgres
docker compose ps
docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:19092 --create --if-not-exists --topic raman-spectra --partitions 1 --replication-factor 1
docker compose run --rm minio-init
docker compose run --rm postgres-init
```

Le démarrage attend les contrôles de santé. La commande `exec` utilise l'outil fourni dans le conteneur Kafka pour créer le topic `raman-spectra` s'il est absent. Les tâches `minio-init` et `postgres-init` préparent les buckets MinIO `spectra-raw`, `spectra-processed` et `mlflow-artifacts` avec versionnement, et les bases PostgreSQL `airflow` et `mlflow`. Ces commandes peuvent être relancées avec les volumes existants. PostgreSQL crée la base applicative au premier démarrage avec le nom défini dans `POSTGRES_DB`.

Les tâches d'audit et d'initialisation s'exécutent à la demande. `docker compose stop` arrête les services en conservant les volumes.

### Interfaces dans le navigateur

```powershell
docker compose up -d kafka-ui adminer
```

| Interface | Adresse locale | Accès et contenu |
| --- | --- | --- |
| Kafka UI | http://127.0.0.1:8080 | Accès local sans identifiant. Ouvrir le cluster `microplastic-local`, puis **Brokers**, **Topics** ou **Consumers**. Le topic est `raman-spectra` et le groupe est `microplastic-ingestion`. |
| Adminer | http://127.0.0.1:8081 | Système **PostgreSQL**, serveur `postgres`, base `microplastic`. Utiliser `POSTGRES_USER` et `POSTGRES_PASSWORD` de `.env` ou les valeurs de développement de `.env.example`. |
| Console MinIO | http://127.0.0.1:9001 | Utiliser `MINIO_ROOT_USER` et `MINIO_ROOT_PASSWORD` de `.env` ou les valeurs de développement de `.env.example`. Ouvrir le bucket `spectra-raw`. |

Les ports des interfaces sont limités à la boucle locale. Les deux interfaces optionnelles peuvent être arrêtées avec `docker compose stop kafka-ui adminer`.

## Ingestion SLoPP et SLoPP-E

Depuis la racine du projet dans PowerShell, après le démarrage de Kafka et de MinIO et la création du topic et des buckets :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ingestion.txt
.\.venv\Scripts\python.exe -B -m src.ingestion.manifest
.\.venv\Scripts\python.exe -B -m src.ingestion.producer --limit 1
.\.venv\Scripts\python.exe -B -m src.ingestion.consumer --limit 1 --idle-timeout 25
```

1. `src/ingestion/manifest.py` lit les TXT et l'inventaire Excel dans le ZIP. Chaque ligne de `data/metadata/manifest.jsonl` décrit un spectre avec son identifiant, sa bibliothèque, son libellé de dossier, son chemin, son empreinte SHA-256 et son statut de rapprochement avec l'inventaire. Le libellé de dossier est conservé pour la traçabilité. La sélection des classes d'entraînement viendra après l'exploration.
2. `src/ingestion/producer.py` relit le TXT indiqué dans le manifeste, vérifie son empreinte et publie ses octets encodés en Base64 et ses métadonnées dans un message JSON sur `raman-spectra`. La clé Kafka est l'identifiant du spectre. Le producteur attend la confirmation de Kafka avant d'annoncer les messages envoyés.
3. `src/ingestion/consumer.py` lit le message, vérifie l'empreinte et conserve les octets originaux du TXT dans `spectra-raw/<id>.txt`. L'objet porte un champ de métadonnées S3 `spectrum` qui contient l'entrée du manifeste. Le consommateur confirme l'offset Kafka après le stockage. Si le message est rejoué, l'écriture conditionnelle évite une nouvelle version et le consommateur indique `déjà présent` lorsque les métadonnées correspondent.

Les scripts lisent le fichier local `.env` pour les ports et les identifiants MinIO. Pour afficher la première ligne du manifeste dans PowerShell :

```powershell
Get-Content data/metadata/manifest.jsonl -Encoding UTF8 -TotalCount 1 | ConvertFrom-Json
```

Sans `--limit 1`, le producteur publie tout le manifeste. Le consommateur tourne en continu sans `--limit` et s'arrête avec Ctrl+C. Il reprend le groupe Kafka `microplastic-ingestion` à partir de ses offsets confirmés.

## Exploration des spectres

Le notebook [01_eda.ipynb](notebooks/01_eda.ipynb) vérifie les spectres du manifeste, trace les effectifs et des exemples de courbes Raman, puis compare les TXT et les entrées Excel sans correspondance exacte. Il lit le manifeste et le ZIP locaux.

Depuis la racine du projet, avec le manifeste généré :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-eda.txt
.\.venv\Scripts\python.exe -m jupyterlab notebooks/01_eda.ipynb
```

Dans JupyterLab, **Run → Run All Cells** recalcule les tableaux et les graphiques.

## Prétraitement des spectres

`src/preprocessing/spectral.py` interpole chaque spectre sur une grille fixe de 204 à 1 998 cm⁻¹ par pas de 2 cm⁻¹, estime et soustrait le fond (AsLS), lisse les intensités (Savitzky–Golay, fenêtre de 11 points, ordre 3), puis les normalise. La normalisation vectorielle et la SNV sont comparées dans [02_preprocessing.ipynb](notebooks/02_preprocessing.ipynb).

Depuis PowerShell et à partir du manifeste existant :

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
.\.venv\Scripts\python.exe -B -m src.preprocessing.prepare_dataset
.\.venv\Scripts\python.exe -m jupyterlab notebooks/02_preprocessing.ipynb
```

Le CSV généré `data/processed/spectra_preprocessed.csv` contient une ligne par spectre, 898 intensités et quatre colonnes de métadonnées. Le script utilise la normalisation vectorielle par défaut. Pour comparer un CSV normalisé par SNV, ajouter `--normalization snv --output data/processed/spectra_snv.csv` à la commande d’export. La version de référence reste destinée à l’exploration jusqu’à la sélection des classes et des paramètres sur les données d’entraînement.

## Caractéristiques et jeu Gold

```powershell
.\.venv\Scripts\python.exe -B -m src.features.prepare_gold
.\.venv\Scripts\python.exe -m jupyterlab notebooks/03_features.ipynb
```

Le CSV local `data/gold/spectra_features.csv` conserve les spectres PE, PP, PS et PET dont le libellé concorde avec l’inventaire Excel. Le PE oxydé fait partie de la famille PE. Les deux PE sans correspondance exacte sont laissés de côté pour la première expérimentation.

Les colonnes `raman_*`, `d1_*`, `d2_*` et `peak_*` constituent quatre représentations à comparer. La partition provisoire `train` ou `test` conserve chaque provenance Excel dans un seul groupe, avec une graine fixe. La colonne `Source` décrit une provenance. L’indépendance par objet reste à vérifier avant l’évaluation finale. Le [notebook](notebooks/03_features.ipynb) ajuste la PCA sur l’entraînement et affiche sa variance expliquée.

## Entraînement et évaluation

```powershell
.\.venv\Scripts\python.exe -B -m src.training.train
.\.venv\Scripts\python.exe -m jupyterlab notebooks/04_training.ipynb
```

L’entraînement compare une référence majoritaire, SVM, Random Forest et PLS-DA. La sélection par F1 macro utilise les mêmes plis groupés par provenance. La PCA et la standardisation sont ajustées à l’intérieur des plis. La configuration retenue est réentraînée sur la partition `train`, puis évaluée à partir des TXT d’origine de la partition `test`.

`models/raman_classifier.joblib` contient le modèle et sa grille. Sa méthode `predict` reçoit des couples axe et intensité et applique le prétraitement et la représentation sélectionnée. `models/training_report.json` contient les scores, les paramètres et la matrice de confusion. Le [notebook d’évaluation](notebooks/04_training.ipynb) présente les résultats.

## Suivi des expériences dans MLflow

MLflow conserve les paramètres, scores et versions du registre dans la base PostgreSQL `mlflow`. Les fichiers d’évaluation et les modèles transitent par le serveur et sont stockés dans le bucket MinIO `mlflow-artifacts`. L’interface locale est disponible sur http://127.0.0.1:5000.

Pour démarrer le serveur conteneurisé depuis la racine du projet :

```powershell
docker compose build minio mlflow
docker compose up -d --wait mlflow
```

Pour démarrer MLflow depuis Python sous Windows, avec PostgreSQL et MinIO dans Docker, utiliser ces commandes à la place :

```powershell
docker compose up -d --wait postgres minio
docker compose run --rm postgres-init
docker compose run --rm minio-init
.\.venv\Scripts\python.exe -m pip install -r requirements-mlflow.txt
.\.venv\Scripts\python.exe -B mlflow/start_server.py
```

Depuis un autre PowerShell, installer les dépendances MLflow dans l’environnement local, puis utiliser l’une de ces commandes :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-mlflow.txt
.\.venv\Scripts\python.exe -B -m src.training.track_mlflow
# Pour entraîner à nouveau et enregistrer le résultat :
.\.venv\Scripts\python.exe -B -m src.training.train --track
```

Dans **Experiments → MicroPlastic-AI**, le run `Évaluation du modèle retenu` sépare les métriques de validation (`cv_*`) et celles du test (`test_*`). Sous ce run, les essais de validation apparaissent avec leur algorithme et leur représentation. La matrice de confusion est sous **Artifacts → evaluation**. Sous **Models**, chaque version de `microplastic-raman-classifier` enregistrée ici porte le statut `candidate`. Le modèle reçoit un tableau avec les colonnes `raman_shift` et `intensity`, contenant chacune un tableau numérique par spectre.

## Exécution manuelle avec Airflow

Le DAG [microplastic_training](airflow/dags/microplastic_training.py) vérifie le manifeste, génère les jeux Silver et Gold, entraîne et évalue le modèle, puis enregistre le résultat dans MLflow. Les tâches réutilisent les commandes décrites plus haut. Les chemins des fichiers d’entrée et de sortie sont fixes. Airflow transmet uniquement l’état des tâches et conserve leurs journaux.

Démarrer d’abord MLflow. Airflow contacte par défaut le serveur Windows via `host.docker.internal`. Pour utiliser le service MLflow de Compose, renseigner `AIRFLOW_MLFLOW_TRACKING_URI=http://mlflow:5000` dans le fichier `.env` local.

```powershell
# Construire l’image d’audit si elle est absente.
docker compose build audit
docker compose up -d --wait --wait-timeout 900 airflow
```

Airflow réutilise l’image Python d’audit. La première exécution peut prendre plusieurs minutes. Elle installe Airflow et l’environnement des tâches séparément dans `.airflow-runtime`, sur le disque du projet. Airflow utilise sa base PostgreSQL `airflow`. La commande suivante affiche le mot de passe local généré pour l’utilisateur `admin` :

```powershell
docker compose exec -T airflow cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

Ouvrir [Airflow](http://127.0.0.1:8082), sélectionner `microplastic_training`, activer le DAG et choisir **Trigger DAG**. Dans **Grid**, sélectionner une tâche puis **Logs** pour lire sa sortie. Le DAG est déclenché à la demande. Le modèle enregistré conserve le statut de candidat.

## API de prédiction Raman

Démarrer PostgreSQL et MLflow, puis lancer l’API depuis la racine du projet sous Windows :

```powershell
docker compose up -d --wait postgres
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt
.\.venv\Scripts\python.exe -B -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Dans [Swagger](http://127.0.0.1:8000/docs), ouvrir **POST /predict**, choisir **Try it out**, sélectionner un TXT Raman dans `spectra-raw` ou un CSV et cliquer sur **Execute**. Les colonnes donnent le déplacement Raman en cm⁻¹ et l’intensité. Un CSV peut utiliser une virgule ou un point-virgule, avec un en-tête facultatif `raman_shift,intensity`. La limite est de 1 Mio par fichier. Un spectre valide doit couvrir la plage de mesure du modèle.

L’API charge le candidat `microplastic-raman-classifier` version 2 depuis MLflow au démarrage. `API_MODEL_VERSION` permet de choisir une autre version locale. Le résultat renvoyé par **POST /predict** est aussi enregistré dans la table `predictions` de la base applicative PostgreSQL avec le nom du fichier, le matériau, l’horodatage et la version. **GET /predictions** affiche les derniers résultats. Le paramètre `before_id` continue la lecture après la page courante.

Le profil Docker `app` permet aussi de démarrer l’API avec `docker compose up -d --build api`. Elle contacte alors MLflow via `host.docker.internal` par défaut. Si MLflow tourne dans Compose, utiliser `API_MLFLOW_TRACKING_URI=http://mlflow:5000` dans `.env`.

## Tableau de bord Next.js

Après le démarrage de FastAPI, exécuter depuis la racine avec Node.js 20.9 ou plus récent :

```cmd
npm --prefix frontend ci
npm --prefix frontend run dev -- --hostname 127.0.0.1
```

Ouvrir [Spectre individuel](http://127.0.0.1:3000/spectre). Choisir un fichier TXT ou CSV ou le déposer dans la zone d’import, puis cliquer sur **Analyser**. Le graphique permet de basculer entre le signal brut et le signal prétraité, de zoomer et de lire une intensité au survol. L’écran affiche un exemple illustratif avant la première analyse. L’historique provient de PostgreSQL.

L’interface demande les courbes avec `POST /predict?include_spectrum=true` et contacte FastAPI par un proxy Next.js. Pour utiliser un autre serveur, définir `MICROPLASTIC_API_URL` avant de démarrer Next.js. `npm --prefix frontend run build` vérifie la construction de production.

## Fichiers d'initialisation

| Fichier | Rôle |
| --- | --- |
| `src/ingestion/inspect_slopp.py` | Vérifie les formats, axes Raman, intensités, doublons exacts et correspondances avec l'inventaire. |
| `docs/audit-dataset.md` | Consigne les effectifs, les classes et les écarts à vérifier. |
| `requirements.txt` | Fixe les versions de la pile scientifique et des lecteurs Excel et PDF. |
| `Dockerfile` et `docker-compose.yml` | Définissent l'image Python d'audit, le montage en lecture seule et les services locaux Kafka, MinIO et PostgreSQL. |
| `infra/postgres/init-databases.sql` | Crée les bases Airflow et MLflow si elles sont absentes. |
| `.dockerignore` et `.gitignore` | Excluent les fichiers locaux, notamment l'environnement et les données, des contextes de construction et du suivi Git. |
| `.gitkeep` | Préserve la structure des dossiers qui accueilleront les composants des prochaines phases. |

`data/raw` contient les données originales, `data/metadata` le manifeste, `data/processed` les spectres prétraités, `data/gold` le tableau d’entraînement et `notebooks` les analyses. Les phases suivantes ajouteront la CI et le monitoring.

## Détection et identification avec RaMPI

RaMPI permet d'évaluer la détection de plastique sur des cartes Raman de particules déposées sur verre. Le dépôt Borealis fournit les cartes WDF, les annotations CSV et les métadonnées sous licence CC BY 4.0. Placer `maps`, `assignments` et `RaMPI-metadata.csv` dans `data/raw/RaMPI`. [Dépôt RaMPI](https://doi.org/10.5683/SP3/8UQQQN)

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-rampi.txt
.venv\Scripts\python.exe -B -m src.training.train_rampi
```

Le pipeline vérifie la correspondance entre les spectres et les positions, puis écarte les cartes dont les fichiers divergent. Les spectres bruts sont interpolés sur une grille de 720 à 1800 cm⁻¹. Le choix du prétraitement Savitzky–Golay, de l'ordre de dérivée et du nombre de composantes PLS-DA se fait par validation croisée stratifiée et groupée. Le test final porte sur des cartes entières et les répétitions nommées restent ensemble. Un polymère disponible dans un seul groupe d'entraînement est conservé pour l'ajustement du modèle, sans score de validation indépendant pour ce groupe.

Les résultats sont écrits dans `data/processed/rampi`. `rapport.json` contient l'audit, les matrices de confusion et les scores par carte. `predictions_test.csv` contient les coordonnées, le polymère de référence et la prédiction. `cartes` contient les figures comparant la localisation annotée et celle obtenue par PLS-DA. L'évaluation porte sur des points de mesure. Ces données ne fournissent pas une concentration par volume ni une validation sur le thé vert.

### Comparer PLS-DA, SVM et Random Forest

```powershell
.venv\Scripts\python.exe -B -m src.training.train_rampi --compare
```

PLS-DA, le SVM linéaire et Random Forest utilisent les mêmes cartes de test et les mêmes plis groupés. Pour chaque tâche, le prétraitement choisi par validation croisée pour PLS-DA sert aussi aux deux comparateurs, qui utilisent des paramètres fixés. Le SVM linéaire minimise une perte charnière par descente de gradient stochastique. Le CSV `data/processed/rampi/comparaison.csv` présente cinq métriques pour la détection, l'identification sur les points annotés plastique et la chaîne complète. Le rapport JSON contient aussi les matrices de confusion et les scores par classe pour chaque modèle.

Pour la détection, la précision, le rappel et le F1 concernent la classe plastique. Pour les résultats multiclasse, ces trois métriques sont des moyennes macro sur les classes effectivement présentes dans le test. L'accuracy est la proportion de prédictions correctes. Le coefficient de corrélation de Matthews (MCC) résume la matrice de confusion sur une échelle de −1 à 1.

### Ouvrir le studio RaMPI

Depuis la racine, générer les fichiers du tableau de bord après l'évaluation `--compare`.

```powershell
.venv\Scripts\python.exe -B -m src.training.export_rampi_studio
npm.cmd --prefix frontend run dev
```

Le [studio Raman](http://127.0.0.1:3000) s'ouvre sur les cartes de test. Les points sont sélectionnables à la souris ou aux flèches du clavier. Les courbes proviennent des mesures WDF, interpolées sur l'axe commun. La vue prétraitée affiche la représentation utilisée pour la détection, avec une mise à l'échelle visuelle pour chaque courbe. L'onglet Performance lit les métriques du benchmark. L'historique des cartes consultées est local au navigateur. La route `/spectre` conserve l'import d'un spectre individuel via FastAPI.

### Évaluer SLoPP et SLoPP-E dans le laboratoire externe

Depuis la racine, utiliser le classifieur sauvegardé de RaMPI et l'archive locale SLoPP/SLoPP-E.

```powershell
.venv\Scripts\python.exe -B -m src.training.evaluate_external
```

L'évaluation applique le prétraitement sauvegardé de RaMPI aux spectres PE, PP, PS et PET dont le dossier concorde avec l'inventaire. Elle mesure uniquement l'identification du polymère. Les prédictions vers une autre classe sont conservées dans la matrice et comptées comme erreurs. L'onglet **Laboratoire externe** affiche les résultats séparément des cartes RaMPI, avec un filtre par bibliothèque et un inspecteur de spectres. Les fichiers générés restent dans `frontend/public/external`. Les modèles SVM et Random Forest n'ont pas d'artefacts d'inférence sauvegardés pour cette évaluation.
