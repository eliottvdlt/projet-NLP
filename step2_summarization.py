import json
import argparse
import ollama
from tqdm.asyncio import tqdm
import os
import sys
import asyncio

def load_data(filepath):
    with open(filepath, 'r', encoding='utf-8') as f:
        return json.load(f)

def dedup_texts(texts):
    """
    Extrait les phrases uniques pour limiter la redondance énorme de texte
    donné au modèle, ce qui l'empêche d'halluciner.
    """
    unique_sentences = set()
    result = []
    for text in texts:
        for sentence in text.split('.'):
            s = sentence.strip()
            if len(s) > 30 and s not in unique_sentences:
                unique_sentences.add(s)
                result.append(s)
    if not result:
        return ""
    return ". ".join(result) + "."

async def summarize_with_ollama(client, names, combined_text, model_name="qwen2:1.5b"):
    """
    Appelle l'API locale Ollama pour générer un résumé abstrait et intelligent.
    """
    names_str = ", ".join(names[:5])
    if len(names) > 5:
        names_str += " et leurs variantes"
        
    # Prompt minimaliste : les petits modèles (1.5B) s'embrouillent avec trop de règles négatives.
    # On leur donne juste le contexte et une tâche simple.
    prompt = f"""Résume brièvement l'origine et la signification de ces prénoms en te basant STRICTEMENT sur les textes fournis. Ne dis rien d'autre.

Prénoms : {names_str}
Textes : {combined_text}

Résumé de l'origine :"""

    try:
        response = await client.chat(model=model_name, messages=[
            {
                'role': 'user',
                'content': prompt
            }
        ], options={
            "num_predict": 120, # Plus grand pour éviter de couper la dernière phrase brutalement
            "temperature": 0.2, # Légèrement plus d'entropie pour la fluidité
            "repeat_penalty": 1.2, # ANTI-LOOP (crucial pour les très petits modèles)
            "num_ctx": 400, 
            "num_thread": 16
        })
        response_content = response['message']['content'].strip()
        
        # Sécurité post-génération : si l'IA s'est excusée ou a renvoyé notre mot-clé
        if "INDISPONIBLE" in response_content or "désolé" in response_content.lower() or len(response_content) < 15:
             return "INDISPONIBLE"
        
        return response_content
    except Exception as e:
        print(f"\nErreur de génération avec Ollama: {e}")
        return None

async def process_group_async(client, idx, group, cache_dict, sem, model_name):
    """Fonction asynchrone pour traiter un seul groupe"""
    async with sem:
        names = group.get("names", [])
        texts = group.get("texts", [])
        
        primary_name = names[0] if names else ""
        
        # 1. Vérification du cache
        if primary_name in cache_dict:
            return idx, {"names": names, "summary": cache_dict[primary_name]}
            
        # 2. Raccourcis très agressif pour les textes courts (VITESSE MAXIMALE)
        
        # Cas spécial: Scrape sans données textuelles brutes (la page était vide ou marquée INDISPONIBLE par l'Etape 3)
        if any("INDISPONIBLE" in str(text) for text in texts):
             return idx, {"names": names, "summary": "Pas de descriptif pour ce prénom."}
             
        # Si le texte fait moins de 200 caractères, on esquive complètement l'IA pour ne pas l'affamer
        # (Un texte trop court la pousse à l'hallucination)
        if len(texts) == 1 and len(texts[0]) < 200:
            return idx, {"names": names, "summary": f"*(Résumé par IA non généré)*\n\n{texts[0]}"}
            
        # 3. Traitement Ollama
        combined_text = dedup_texts(texts)
        
        # Filtre de la dernière chance : si après déduplication et nettoyage il reste moins de 150 caractères
        # de texte utile, c'est que la source est trop pauvre. L'IA va halluciner. On force le Web Search.
        if len(combined_text) < 150:
             return idx, {"names": names, "summary": "Pas de descriptif pour ce prénom."}
             
        summary = await summarize_with_ollama(client, names, combined_text, model_name=model_name)
        
        if summary == "INDISPONIBLE":
             return idx, {"names": names, "summary": "Pas de descriptif pour ce prénom."}
        elif summary:
             return idx, {"names": names, "summary": summary}
        else:
             # Fallback
             return idx, {"names": names, "summary": "(Erreur API Ollama) " + combined_text[:300] + "..."}

async def summarize_texts_async(grouped_data, existing_summaries=None, model_name="qwen2:1.5b", max_concurrent_requests=40):
    """
    Utilise Ollama en local de manière ASYNCHRONE pour condenser les textes.
    """
    existing_summaries = existing_summaries or {}
    
    # Vérification de la disponibilité d'Ollama
    try:
        ollama.list()
    except Exception:
        print("\n[ERREUR CRITIQUE] Impossible de se connecter à Ollama.")
        sys.exit(1)
        
    # Vérification si le modèle demandé est téléchargé (Synchronement d'abord)
    try:
        ollama.show(model_name)
    except ollama.ResponseError as e:
        if e.status_code == 404:
            print(f"\n[ATTENTION] Le modèle '{model_name}' n'est pas téléchargé dans Ollama.")
            print(f"Téléchargement du modèle {model_name} en cours (cela peut prendre du temps...)")
            ollama.pull(model_name)
            print(f"Modèle {model_name} téléchargé avec succès !")
    except Exception as e:
         pass
    
    cache_dict = {}
    for item in existing_summaries:
        if "names" in item and "summary" in item:
            primary_name = item["names"][0]
            cache_dict[primary_name] = item["summary"]
            
    summarized_results = [None] * len(grouped_data)
    
    print(f"Début de la génération de résumés asynchrone ultra-rapide (Ollama - Modèle {model_name})...")
    print(f"-> Traitement de {max_concurrent_requests} groupes en parallèle pour saturer le GPU.")
    
    # Sémaphore pour limiter le nombre de requêtes simultanées à Ollama (pour ne pas crash la VRAM)
    sem = asyncio.Semaphore(max_concurrent_requests)
    client = ollama.AsyncClient()
    
    tasks = [process_group_async(client, idx, group, cache_dict, sem, model_name) for idx, group in enumerate(grouped_data)]
    
    # Affichage de la barre de progression asynchrone
    for f in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="Génération des résumés"):
        idx, result = await f
        summarized_results[idx] = result

    return summarized_results

def main():
    parser = argparse.ArgumentParser(description="Étape 2 : Résumé des origines des variantes de noms avec Ollama")
    parser.add_argument("--input", default="data/grouped_names.json", help="Chemin vers le fichier de groupes")
    parser.add_argument("--output", default="data/summarized_names.json", help="Chemin pour sauvegarder le résultat")
    parser.add_argument("--sample", type=int, default=None, help="Nombre d'échantillons à traiter")
    parser.add_argument("--model", default="qwen2:1.5b", help="Nom du modèle Ollama à utiliser (recommandé: qwen2:1.5b pour la vitesse)")
    args = parser.parse_args()
    
    if not os.path.exists(args.input):
        print(f"Erreur: Le fichier d'entrée est introuvable: {args.input}")
        return

    grouped_data = load_data(args.input)
    
    # CHARGEMENT DU CACHE
    existing_summaries = []
    if os.path.exists(args.output):
        print(f"[{args.output} détecté] Chargement du cache incrémental...")
        existing_summaries = load_data(args.output)
    
    if args.sample:
        print(f"Échantillonnage activé. Traitement sur {args.sample} groupes.")
        grouped_data = grouped_data[:args.sample]
        
    if os.name == 'nt': # Fix asynchio sur windows
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        
    summarized_data = asyncio.run(summarize_texts_async(grouped_data, existing_summaries=existing_summaries, model_name=args.model))
    
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(summarized_data, f, ensure_ascii=False, indent=4)
        
    print(f"Résumé terminé. Résultats sauvegardés dans {args.output}")

if __name__ == "__main__":
    main()
