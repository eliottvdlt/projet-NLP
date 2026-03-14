import json
import argparse
import os
import asyncio
import aiohttp
from bs4 import BeautifulSoup
from tqdm import tqdm
import re

import step1_grouping as grouping_module

extract_variants_from_text = grouping_module.extract_variants_from_text
process_and_group = grouping_module.process_and_group

async def fetch_html(session, url, semaphore, retries=3):
    async with semaphore:
        for attempt in range(retries):
            try:
                # Anti-Freeze Bouclier et Header User-Agent robuste
                timeout = aiohttp.ClientTimeout(total=15, connect=5)
                HEADERS = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
                    "Accept": "text/html,application/xhtml+xml"
                }
                async with session.get(url, timeout=timeout, headers=HEADERS) as response:
                    if response.status == 200:
                        text = await response.text()
                        # Capture de l'URL finale (Anti-Redirection silencieuse)
                        return str(response.url), text
            except Exception:
                pass
            await asyncio.sleep(1) # Mini-pause avant de réessayer
        return url, None

async def fetch_prenoms_links(base_url="https://originenom.com/liste-des-prenoms/"):
    """
    Récupère la liste des différentes lettres de l'alphabet pour les prénoms,
    puis récupère tous les liens vers les prénoms pour chaque lettre.
    """
    print(f"Scraping de la page d'accueil : {base_url}")
    semaphore = asyncio.Semaphore(30)
    
    async with aiohttp.ClientSession() as session:
        url, html = await fetch_html(session, base_url, semaphore)
        if not html:
            print("Erreur globale : impossible d'accéder au site.")
            return []

        soup = BeautifulSoup(html, 'html.parser')
        
        # 1. On cherche d'abord les pages par lettres si elles existent (ex: A, B, C...)
        letter_links = set()
        for link in soup.find_all('a', href=True):
            href = link['href']
            if '/liste-des-prenoms/' in href and href != base_url:
                 letter_links.add(href if href.startswith('http') else 'https://originenom.com' + href)
                 
        prenoms_links = set()
        
        if not letter_links:
             # On cherche directement sur la page courante
             prenoms_links = _extract_prenom_links_from_page(soup)
        else:
             print(f"Parcours asynchrone des alphabets ({len(letter_links)} liens)...")
             tasks = [fetch_html(session, url, semaphore) for url in letter_links]
             results = await asyncio.gather(*tasks)
             for res_url, res_html in results:
                 if res_html:
                     letter_soup = BeautifulSoup(res_html, 'html.parser')
                     links = _extract_prenom_links_from_page(letter_soup)
                     prenoms_links.update(links)

        return list(prenoms_links)

def _extract_prenom_links_from_page(soup):
    links = set()
    for a in soup.find_all('a', href=True):
        href = a['href']
        # Hypothèse sur l'URL de base pour un prénom : on s'assure qu'il y a un mot après /origine-du-prenom/
        if '/origine-du-prenom/' in href:
            parts = [p for p in href.split('/') if p]
            if len(parts) >= 4 and parts[-1] != 'origine-du-prenom':
                full_url = href if href.startswith('http') else 'https://originenom.com' + href
                links.add(full_url)
    return links

def parse_prenom_details(html, url):
    """
    Extrait le nom du prénom et son texte explicatif depuis le HTML.
    """
    if not html:
         return None
    try:
         soup = BeautifulSoup(html, 'html.parser')
         
         # 1. Extraction robuste du prénom via l'URL (ex: https://originenom.com/origine-du-prenom/adrian/)
         # Cela évite de scraper des H1 pollués (ex: "Bien sûr...")
         match = re.search(r'/origine-du-prenom/([^/]+)', url)
         if match:
             # Retrait des tirets éventuels pour nettoyer le nom URLisé
             name = match.group(1).replace('-', ' ').lower().strip()
         else:
             return None # Sécurité: on rejette si ce n'est pas une page de prénom
             
         # 2. Sécurité : Filtrage Anti Faux-Prénoms
         # Si le "nom" fait plus de 2 mots (ex: "en diminutif affectueux") ou contient des mots-clés interdits
         forbidden_names = ["diminutif", "origine", "langue", "nom", "famille", "géographique", "statistiques", "cartes", "les", "des", "pour", "dans"]
         if len(name.split()) > 2 or any(fw in name for fw in forbidden_names):
             return None
             
         # 3. Extraction de la Section Explicite des "Variantes"
         variants_found = []
         variant_text_to_add = ""
         for h in soup.find_all(['h2', 'h3']):
             if "variantes" in h.text.lower():
                 sibling = h.find_next_sibling()
                 if sibling:
                     # 3.1 Chercher des listes à puces HTML (<li>) (Bug Alyssa)
                     lists = sibling.find_all(['ul', 'ol'])
                     if lists:
                         for l in lists:
                             for li in l.find_all('li'):
                                 # FIX BOUG Darii/Chaïma : Ne JAMAIS lowercaser ici pour passer le filtre Majuscule de 1_grouping !
                                 v_name = li.get_text(strip=True)
                                 # Sécurité ++ : On passe au crible le Levenshtein strict pour éviter les erreurs de Scraping
                                 if len(v_name.split()) <= 2 and v_name.lower() != name.lower():
                                     if grouping_module.is_valid_variant(name, v_name, v_name.lower()):
                                         variants_found.append(v_name)
                         # On garde quand même le texte descriptif qui accompagne la liste
                         variant_text_to_add = sibling.get_text(separator=' ', strip=True)
                     else:
                         var_text = sibling.get_text(separator=' ', strip=True)
                         variant_text_to_add = var_text
                         # Le Regex Regex pour matcher les Mots-Clés avec Tirets (ex: "Adrián – Utilisé principalement")
                         matches = re.finditer(r"([A-ZÀ-Ÿ][a-zà-ÿ]+(?:\s+[A-ZÀ-Ÿa-zà-ÿ]+)?)\s*[-–]", var_text)
                         for m in matches:
                             v_name = m.group(1).strip()
                             # Protection contre les fakes dans les variantes aussi + les faux positifs de grammaire
                             if len(v_name.split()) <= 2 and v_name.lower() != name.lower() and v_name.lower() not in ["voici", "ces", "les"]:
                                 if grouping_module.is_valid_variant(name, v_name, v_name.lower()):
                                     variants_found.append(v_name)
                 break
         
         # 4. Extraire le texte explicatif
         content_div = soup.find('div', class_='entry-content')
         if content_div:
             paragraphs = content_div.find_all('p')
         else:
            paragraphs = soup.find_all('p')
             
         text_parts = []
         for p in paragraphs:
             text_content = p.get_text(strip=True)
             
             # Filtrage de nettoyage : ignorer les textes trop courts 
             # ET les phrases de bas de page (copyright, auteur, etc.)
             if len(text_content) > 20:
                 lower_content = text_content.lower()
                 spam_words = [
                     "guignen", "copyright", "tous droits réservés", "mentions légales", 
                     "découvrez l'origine", "cartes de répartition géographique",
                     "généalogistes", "faites découvrir", "retrouvez nos derniers articles",
                     "déduire l’origine", "variantes et orthographes du prenom"
                 ]
                 # Anti Pages Vides (Sandey Bug) : Rejeter les faux-titres non ponctués
                 # Si le paragraphe fait moins de 80 caractères et ne finit pas par un point ou équivalent.
                 if len(text_content) < 80 and not text_content.endswith(('.', '!', '?', ']', ')')):
                     continue
                     
                 # On ignore aussi le bloc qui contenait les variantes brutes pour éviter la redondance dans T5
                 # La variable variant_text_to_add contient déjà tout le contenu riche de ce bloc !
                 if not any(spam in lower_content for spam in spam_words) and "–" not in text_content[:20] and text_content not in variant_text_to_add:
                     text_parts.append(text_content)
                     
         origin_text = " ".join(text_parts)
         
         # Ajouter la description détaillée des variantes si on a trouvé un peu de texte
         if variant_text_to_add and len(text_parts) > 0:
             origin_text += " " + variant_text_to_add
             
         # Gérer le cas où la page est "vide"
         # Si le texte fait moins de 30 caractères avant d'ajouter la simple liste de variantes, on le déclare INDISPONIBLE
         if len("".join(text_parts).strip()) < 30:
             origin_text = "INDISPONIBLE"
         elif variants_found:
             # Injecter la phrase canonique pour 1_grouping.py ("Variantes : X, Y.")
             origin_text += f" Variantes : {', '.join(variants_found)}."
         
         return {
             "name": name.lower(),
             "origin_text": origin_text
         }
    except Exception:
         return None

async def scrape_all_prenoms(links, memory_cache):
    """
    Lance l'extraction asynchrone des descriptions des liens non mis en cache.
    """
    semaphore = asyncio.Semaphore(30) # Goulot d'étranglement pour ne pas crasher le site cible
    raw_data = []
    
    # Exclure les liens déjà scrapés (selon le nom URLisé)
    new_links = []
    for link in links:
        match = re.search(r'/origine-du-prenom/([^/]+)', link)
        if match:
            # On vérifie si ce nom est déjà dans la base
            url_name = match.group(1).replace('-', ' ').lower().strip()
            if url_name not in memory_cache:
                new_links.append(link)
                
    if not new_links:
        print("Tous les liens sont déjà en cache. Aucun scraping nécessaire !")
        return raw_data
        
    print(f"{len(new_links)} nouveaux liens à scraper (Ignorés: {len(links) - len(new_links)}).")
    
    async with aiohttp.ClientSession() as session:
        tasks = [fetch_html(session, link, semaphore) for link in new_links]
        
        for f in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="Extraction asynchrone"):
            url, html = await f
            details = parse_prenom_details(html, url)
            if details:
                raw_data.append(details)
                
    return raw_data

def main():
    parser = argparse.ArgumentParser(description="Étape 3 : Scraping, Regroupement et Résumé des Prénoms")
    parser.add_argument("--output_raw", default="data/scraped_prenoms.json", help="Chemin vers le fichier brut")
    parser.add_argument("--output_final", default="data/final_prenoms.json", help="Chemin vers le fichier final (regroupé et résumé)")
    parser.add_argument("--limit", type=int, default=None, help="Limite de prénoms à scraper (None = tout scraper)")
    args = parser.parse_args()
    
    os.makedirs(os.path.dirname(args.output_raw), exist_ok=True)
    
    # 0. Chargement du Cache (Incrémental)
    memory_cache = set()
    existing_raw_data = []
    if os.path.exists(args.output_raw):
        with open(args.output_raw, 'r', encoding='utf-8') as f:
            existing_raw_data = json.load(f)
            for item in existing_raw_data:
                memory_cache.add(item["name"])
        print(f"[{len(memory_cache)}] prénoms déjà scrapés trouvés en mémoire local.")
    
    # 1. Scraping Asynchrone
    print("Étape 3.1: Scraping asynchrone des prénoms...")
    
    if os.name == 'nt': # Fix asynchio sur windows
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        
    links = asyncio.run(fetch_prenoms_links())
    print(f"{len(links)} liens de prénoms potentiels trouvés sur le site.")
    
    if args.limit:
        links = links[:args.limit]
        print(f"Limitation aux {args.limit} premiers liens.")
        
    new_raw_data = asyncio.run(scrape_all_prenoms(links, memory_cache))
    
    # Fusion des anciennes et nouvelles données
    all_raw_data = existing_raw_data + new_raw_data
    
    with open(args.output_raw, 'w', encoding='utf-8') as f:
        json.dump(all_raw_data, f, indent=4, ensure_ascii=False)
        
    print(f"-> Données brutes sauvegardées en cache incrémental ({len(all_raw_data)} prénoms au total).")
    
    # Formatage
    names_format = []
    origins_format = {}
    
    for i, details in enumerate(all_raw_data):
        oid = f"P{i}"
        names_format.append({"name": details["name"], "origins": [oid]})
        origins_format[oid] = details["origin_text"]

    print(f"Étape 3.2: Formatage pour regroupement ({len(names_format)} prénoms, {len(origins_format)} textes)")
        
    if not names_format:
        print("Aucune donnée scrapée valide. Arrêt.")
        return
        
    # 2. Application de l'algorithme de regroupement (Etape 1 partagée)
    print("\nÉtape 3.2: Regroupement des variantes sur les prénoms scrapés...")
    grouped_prenoms = process_and_group(names_format, origins_format)
    
    # 3. Sauvegarde finale
    # On sauvegarde directement les variations et textes bruts (l'IA Llama 3 agira dynamiquement dans app.py)
    with open(args.output_final, 'w', encoding='utf-8') as f:
         json.dump(grouped_prenoms, f, ensure_ascii=False, indent=4)
         
    print(f"\nProjet validé ! Résultats finaux des prénoms dans {args.output_final}")

if __name__ == "__main__":
    main()
