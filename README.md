# 📖 Intelligence Sémantique des Patronymes et Prénoms
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Streamlit](https://img.shields.io/badge/Streamlit-1.32.0-red)
![NLP](https://img.shields.io/badge/NLP-Llama%203-orange)
![Status](https://img.shields.io/badge/Status-Project%20Completed-brightgreen)

## 📌 Description du Projet
Ce projet académique est une plateforme de traitement du langage naturel (NLP) permettant l'analyse, le regroupement et la synthèse des noms de famille et prénoms.
En s'appuyant sur des méthodes avancées de **théorie des graphes** et du **Web Scraping asynchrone**, l'application identifie les multiples variantes d'un même patronyme (ex: *Durand* et *Durant*).
Les résumés explicatifs de leurs origines sont générés ou affinés dynamiquement grâce à une intégration locale du modèle de langage **Llama 3** (via Ollama) et de recherches DuckDuckGo.

## 📂 Structure du Projet
- `step1_grouping.py` : Script d'extraction des variantes orthographiques au sein d'une base de données JSON (noms et origines). Il utilise NetworkX pour regrouper les noms par composantes connexes (graphes sémantiques) et exporte le résultat.
- `step3_scraping_prenoms.py` : Scraper asynchrone (aiohttp/BeautifulSoup) ciblant un site de prénoms pour en extraire l'origine. Il applique le même algorithme de regroupement que l'étape 1 aux prénoms récupérés pour les unifier par racine.
- `app.py` : Interface web interactive réalisée avec **Streamlit**. Permet d'explorer la base de données finalisée, d'afficher les variantes liées à un nom/prénom, de générer des résumés à la volée avec Ollama (Llama 3) et d'afficher des statistiques détaillées avec Plotly.
- `requirements.txt` : Liste des dépendances et bibliothèques nécessaires à l'exécution du projet.

## ⚙️ Prérequis et Installation

1. Assurez-vous d'avoir [Python 3.10+](https://www.python.org/) installé sur votre machine.
2. Assurez-vous d'avoir [Ollama](https://ollama.com/) installé localement et que le modèle `llama3` est préalablement téléchargé (commande: `ollama run llama3`).
3. Il est recommandé de créer un environnement virtuel :
   ```bash
   python -m venv venv
   # Sur Windows :
   venv\Scripts\activate
   # Sur macOS/Linux :
   source venv/bin/activate
   ```
4. Installez les dépendances du projet :
   ```bash
   pip install -r requirements.txt
   ```

## 🚀 Utilisation

Les différentes étapes doivent être exécutées dans l'ordre pour constituer la base de données complète avant le lancement de l'interface.

### 1. Regroupement des Noms de Famille :
Génère le graphe de variantes à partir des fichiers sources `names.json` et `origins.json` situés idéalement dans un dossier `data/` :
```bash
python step1_grouping.py
```
*(Vous pouvez préciser les chemins via les arguments `--names`, `--origins` et `--output`)*

### 2. Scraping et Regroupement des Prénoms :
Moissonne les données du web et les unifie :
```bash
python step3_scraping_prenoms.py
```

### 3. Lancement de l'Interface Web (App Streamlit) :
Démarrez l'application web pour visualiser les résultats et interagir dynamiquement avec l'IA Llama 3 :
```bash
streamlit run app.py
```
L'interface sera alors accessible via votre navigateur (par défaut sur `http://localhost:8501`).
