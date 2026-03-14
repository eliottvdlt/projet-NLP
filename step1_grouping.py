import json
import re
import networkx as nx
import argparse
from tqdm import tqdm
import os
from thefuzz import fuzz

def load_data(names_path, origins_path):
    """Charge les fichiers names.json et origins.json"""
    with open(names_path, 'r', encoding='utf-8') as f:
        names_data = json.load(f)
    with open(origins_path, 'r', encoding='utf-8') as f:
        origins_data = json.load(f)
    return names_data, origins_data

# Pré-compilation des modèles réguliers pour améliorer les performances
PATTERNS = [
    re.compile(r"Variante\s+de\s+([A-Z][a-zà-ÿ]+)"),
    re.compile(r"[Vv]ariante[s]*\s*:\s*([A-Za-zà-ÿ\s,]+)\."),
    re.compile(r"[Ff]ormes?\s+voisines?\s*:\s*([A-Za-zà-ÿ\s,]+)\."),
    re.compile(r"[Dd]iminutifs?\s*:\s*([A-Za-zà-ÿ\s,]+)\."),
    re.compile(r"[Éé]galement\s+écrit\s+([A-Za-zà-ÿ\s,]+)[,\.]"),
    re.compile(r"[Aa]utres?\s+formes?\s*:\s*([A-Za-zà-ÿ\s,]+)\."),
    re.compile(r"[Vv]ariante\s+ancienne\s*:\s*([A-Za-zà-ÿ\s,]+)\."),
    re.compile(r"[Vv]ariantes\s+ou\s+formes\s+voisines\s*:\s*([A-Za-zà-ÿ\s,]+)\."),
    re.compile(r"[A-Z][a-zà-ÿ]+\s+\(variante\s*:\s*([A-Z][a-zà-ÿ]+)\)"),
]

def is_valid_variant(base_name, raw_token, cleaned):
    # 1. Rejet des longueurs suspectes ou des stopwords
    if len(cleaned) < 3 or len(cleaned.split()) > 3:
         return False
         
    # 2. Levenshtein agit UNIQUEMENT comme barrière de sécurité antivol.
    # On autorise presque tout ce que le scrap ou le regex a validé 
    # sauf si le mot n'a STRICTEMENT aucun rapport avec le prénom racine (< 40% de similarité).
    # Cela permet de bloquer les erreurs de scraping massives ("masculin", "découvrez", ou un faux-clic).
    similarity = fuzz.token_sort_ratio(base_name.lower(), cleaned)
    
    # Prénom complètement différent (ex: "Alexandre" pour "Jessica" -> rejet)
    if similarity < 40:
        return False
        
    return True

def extract_variants_from_text(text, base_name):
    """
    Extrait les variantes d'un nom de famille depuis le texte explicatif.
    Utilise des expressions régulières pour cibler les mots clés courants.
    """
    variants = set()
    
    # Mots interdits qui polluent l'extraction regex
    stopwords = ["comme", "telle", "telles", "tel", "tels", "que", "ou", "et", "bien", "sûr", "le", "la", "les", "un", "une", "des", "de", "du"]
    
    for pattern in PATTERNS:
        matches = pattern.finditer(text)
        for match in matches:
            found_str = match.group(1)
            # Nettoyer et séparer par virgule ou "et" ou "ou"
            parts = re.split(r',|\bet\b|\bou\b', found_str)
            for p in parts:
                raw_token = p.strip()
                if not raw_token:
                    continue
                    
                cleaned = raw_token.strip('()[]{}').lower()
                # Retrait des "voir aussi" ou références interieures
                cleaned = re.sub(r'\(voir ce nom\)', '', cleaned).strip()
                
                # Strip out common noise phrasing like "telles que lena" -> "lena"
                cleaned = re.sub(r'^(comme|telles? que|tels? que|ou bien|bien sûr|de|des|les?|las?)\s+', '', cleaned)
                
                # Garder uniquement les mots valides (et minimiser le bruit)
                if cleaned not in stopwords:
                    # Remplacement du bouclier majuscule par un contrôle Fuzzy/NLP robuste
                    if is_valid_variant(base_name, raw_token, cleaned):
                        variants.add(cleaned)
    return variants

def process_and_group(names_data, origins_data):
    """
    Construit un graphe des variantes et regroupe les textes.
    """
    # Construction d'un graphe
    G = nx.Graph()
    
    # Dictionnaire inversé pour associer l'origine ID à du texte
    # et pour savoir quel texte appartient à quel nom
    name_to_texts = {}
    
    print("Construction du graphe et extraction des variantes...")
    for item in tqdm(names_data):
        current_name = item['name'].lower()
        origins_ids = item['origins']
        G.add_node(current_name)
        
        combined_texts = []
        for oid in origins_ids:
            if oid in origins_data:
                text = origins_data[oid]
                combined_texts.append(text)
                
                # Chercher les variantes dans le texte
                extracted_variants = extract_variants_from_text(text, current_name)
                for var in extracted_variants:
                    # Ajouter le lien dans le graphe
                    var_lower = var.lower()
                    G.add_edge(current_name, var_lower)
        
        name_to_texts[current_name] = combined_texts
        
    print("Calcul des composantes connexes (regroupement)...")
    components = list(nx.connected_components(G))
    print(f"Nombre total de groupes trouvés : {len(components)}")
    
    grouped_data = []
    
    for comp in components:
        comp_names = list(comp)
        
        # Récupérer tous les textes uniques pour ce groupe
        all_texts = set()
        for name in comp_names:
            if name in name_to_texts:
                for text in name_to_texts[name]:
                    all_texts.add(text)
                    
        # Mémoriser également le texte spécifique exact de chaque variante
        individual_texts = {}
        for name in comp_names:
            if name in name_to_texts and name_to_texts[name]:
                individual_texts[name] = " ".join(name_to_texts[name])
            else:
                individual_texts[name] = ""
                    
        grouped_data.append({
            "names": comp_names,
            "texts": list(all_texts),
            "individual_texts": individual_texts
        })
        
    return grouped_data

def main():
    parser = argparse.ArgumentParser(description="Étape 1 : Regroupement des noms de famille par variantes")
    parser.add_argument("--names", default="data/names.json", help="Chemin vers names.json")
    parser.add_argument("--origins", default="data/origins.json", help="Chemin vers origins.json")
    parser.add_argument("--output", default="data/grouped_names.json", help="Chemin pour sauvegarder le résultat")
    args = parser.parse_args()
    
    if not os.path.exists(args.names) or not os.path.exists(args.origins):
        print(f"Erreur: Les fichiers de données sont introuvables. Chemin scrutés: {args.names}, {args.origins}")
        return

    names_data, origins_data = load_data(args.names, args.origins)
    grouped_data = process_and_group(names_data, origins_data)
    
    # Création du dossier data si nécessaire
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    
    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(grouped_data, f, ensure_ascii=False, indent=4)
        
    print(f"Regroupement terminé avec succès. Les résultats sont sauvegardés dans {args.output}")

if __name__ == "__main__":
    main()
