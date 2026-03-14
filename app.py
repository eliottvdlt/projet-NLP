import streamlit as st
import json
import pandas as pd
import plotly.express as px
import os
import random
from duckduckgo_search import DDGS
import ollama

st.set_page_config(page_title="Projet NLP - Noms & Prénoms", page_icon="📖", layout="wide")

# ==========================================
# 1. INITIALISATION STATE & CSS
# ==========================================

def inject_custom_css():
    st.markdown("""
    <style>
    /* Cacher le menu Streamlit par défaut et le footer pour un look plus pro */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    
    /* Titre stylisé avec un dégradé élégant */
    .header-style {
        background: linear-gradient(90deg, #4b6cb7 0%, #182848 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-weight: 800;
        padding-bottom: 20px;
    }
    
    /* Personnalisation légère des conteneurs */
    div[data-testid="stVerticalBlock"] > div[style*="border"] {
        border-radius: 12px !important;
        box-shadow: 0 4px 6px rgba(0,0,0,0.05);
        background-color: #fafbfc;
    }
    </style>
    """, unsafe_allow_html=True)

if 'history_noms' not in st.session_state:
    st.session_state['history_noms'] = []
if 'history_prenoms' not in st.session_state:
    st.session_state['history_prenoms'] = []

def add_to_history(query, history_key):
    if query and query not in st.session_state[history_key]:
        st.session_state[history_key].insert(0, query)
        # Garder les 5 derniers
        if len(st.session_state[history_key]) > 5:
            st.session_state[history_key].pop()

# ==========================================
# 2. HELPERS DONNÉES & IA
# ==========================================

@st.cache_data
def load_data(filepath):
    if os.path.exists(filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []

def dedup_texts(texts):
    """Nettoyage NLP pour limiter la redondance devant Llama 3"""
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

@st.cache_data
def build_search_index_full(grouped_data, summarized_data):
    index = {}
    summary_map = {}
    
    if summarized_data:
        for group in summarized_data:
            summary = group.get("summary", "")
            for name in group.get("names", []):
                summary_map[name.lower()] = summary

    if grouped_data:
        for group in grouped_data:
            names = group.get("names", [])
            texts = group.get("texts", [])
            individual_texts = group.get("individual_texts", {})
            
            summary = None
            for name in names:
                if name.lower() in summary_map:
                    summary = summary_map[name.lower()]
                    break
            
            if not summary:
                summary = "*(Résumé par IA non généré)*"
                
            for name in names:
                index[name.lower()] = {
                    "variants": names, 
                    "summary": summary, 
                    "texts": texts,
                    "individual_texts": individual_texts
                }
                
    return index

def get_fallback_ui(query, qtype="nom de famille"):
    state_key = f"web_{query}_{qtype}"
    if state_key not in st.session_state:
        if st.button(f"🌐 Rechercher l'origine de '{query.capitalize()}' sur le Web", key=f"btn_web_{query}_{qtype}"):
            with st.spinner("Recherche Web en cours..."):
                try:
                    results = DDGS().text(f"origine étymologique signification {qtype} {query}", max_results=3)
                    if results:
                        web_context = " ".join([r['body'] for r in results])
                        with st.spinner("Génération de la synthèse par IA (Llama 3)..."):
                            prompt = f"Voici des extraits du web sur le {qtype} {query} : {web_context}\n\nRédige un résumé clair de 2 ou 3 phrases sur l'origine et la signification de ce {qtype}. Va à l'essentiel, ne cite pas tes sources."
                            response = ollama.chat(model='llama3', messages=[{"role": "user", "content": prompt}])
                            st.session_state[state_key] = response['message']['content']
                            st.rerun()
                    else:
                        st.error("Aucun résultat trouvé sur le Web.")
                except Exception as e:
                    st.error(f"Une erreur est survenue lors de la recherche/génération : {e}")
    
    if state_key in st.session_state:
        st.success("✨ **[Généré par Llama 3 et le Web]**\n\n" + st.session_state[state_key])
        return st.session_state[state_key]
    return None

# ==========================================
# 3. COMPOSANTS UI
# ==========================================

def render_sidebar():
    with st.sidebar:
        st.markdown("### ℹ️ À Propos du Projet")
        st.info(
            "Ce projet académique explore les pipelines avancés en **Traitement du Langage Naturel (NLP)**. \n\n"
            "Il démontre l'utilisation combinée du **Web Scraping** robuste, du "
            "regroupement sémantique par **théorie des graphes**, et de la génération Live "
            "de synthèses asynchrones via des **LLMs Locaux (Llama 3)**."
        )
        st.divider()
        
        st.markdown("### 🕒 Historique (Noms)")
        if not st.session_state['history_noms']:
            st.caption("Aucune recherche récente.")
        else:
            for h in st.session_state['history_noms']:
                st.markdown(f"🔸 {h.capitalize()}")
                
        st.markdown("<br>", unsafe_allow_html=True)
                
        st.markdown("### 🕒 Historique (Prénoms)")
        if not st.session_state['history_prenoms']:
            st.caption("Aucune recherche récente.")
        else:
            for h in st.session_state['history_prenoms']:
                st.markdown(f"🔸 {h.capitalize()}")
                
        st.divider()
        st.caption("🎓 Réalisé dans le cadre de la formation Data Science.")

def render_tab_noms(name_index):
    st.header("🔍 Explorateur de Noms de Famille")
    st.markdown("Recherchez un nom de famille et découvrez ses origines structurées.")
    
    all_names = sorted(list(name_index.keys()))
    if not all_names:
        st.warning("Données introuvables. Vérifiez les scripts de scraping/grouping.")
        return

    col_search, col_btn = st.columns([4, 1])
    with col_btn:
        st.write("") # Spacer vertical
        st.write("")
        if st.button("🎲 Nom au hasard", use_container_width=True, icon="🔀"):
            st.session_state['random_nom'] = random.choice(all_names)
            st.rerun()
            
    # Gestion du pre-remplissage via le mode aléatoire
    options = [""] + all_names
    default_index = 0
    if 'random_nom' in st.session_state and st.session_state['random_nom'] in all_names:
        default_index = options.index(st.session_state['random_nom'])

    search_query = col_search.selectbox("Sélectionnez ou tapez un nom :", options, index=default_index)
    
    if search_query:
        add_to_history(search_query, 'history_noms')
        data = name_index[search_query]
        
        with st.container(border=True):
            st.markdown(f"### Dictionnaire : **{search_query.capitalize()}**")
            st.caption(f"Appartient à un regroupement sémantique de {len(data['variants'])} variante(s).")
            
            c1, c2 = st.columns([1, 2])
            with c1:
                st.markdown("#### 🔗 Variantes Liées")
                for v in data['variants']:
                    st.markdown(f"- {v.capitalize()}")
                    
            with c2:
                st.markdown("#### 📖 Origine & Signification")
                
                indiv_text = data.get('individual_texts', {}).get(search_query, "")
                is_empty = "Pas de descriptif" in indiv_text or "INDISPONIBLE" in indiv_text or len(indiv_text.strip()) < 30
                export_text = ""
                
                if is_empty:
                    st.warning("⚠️ Ce nom ne possède aucune description spécifique dans le dictionnaire source.")
                    res = get_fallback_ui(search_query, "nom de famille")
                    if res: export_text = res
                else:
                    st.success("📚 **Extraction Structurée des Textes Dédupliqués :**")
                    for t in data.get('texts', []):
                        st.markdown(f"- {t}")
                        export_text += t + "\n"
                        
                if export_text:
                    st.download_button(
                        label="📥 Exporter ce résumé",
                        data=export_text,
                        file_name=f"origine_famille_{search_query}.txt",
                        mime="text/plain",
                        use_container_width=True
                    )

def render_tab_prenoms(prenom_index):
    st.header("👤 Explorateur de Prénoms")
    st.markdown("Base de données asynchrone issue du Web Scraping, infusée à l'Intelligence Artificielle Locale.")
    
    all_prenoms = sorted(list(prenom_index.keys()))
    if not all_prenoms:
        st.warning("Données introuvables. Exécutez le script d'extraction (`step3_scraping_prenoms.py`).")
        return

    col_search, col_btn = st.columns([4, 1])
    with col_btn:
        st.write("") # Spacer vertical
        st.write("")
        if st.button("🎲 Prénom au hasard", use_container_width=True, icon="🔀"):
            st.session_state['random_prenom'] = random.choice(all_prenoms)
            st.rerun()
            
    options = [""] + [p.capitalize() for p in all_prenoms]
    default_index = 0
    if 'random_prenom' in st.session_state and st.session_state['random_prenom'].capitalize() in options:
        default_index = options.index(st.session_state['random_prenom'].capitalize())

    display_choice = col_search.selectbox("Sélectionnez ou tapez un prénom :", options, index=default_index)
    search_query_p = display_choice.lower() if display_choice else ""
    
    if search_query_p:
        add_to_history(search_query_p, 'history_prenoms')
        data = prenom_index[search_query_p]
        
        with st.container(border=True):
            st.markdown(f"### Dictionnaire : **{search_query_p.capitalize()}**")
            st.caption(f"Appartient à un regroupement sémantique de {len(data['variants'])} variante(s).")
            
            c1, c2 = st.columns([1, 2])
            with c1:
                st.markdown("#### 🔗 Variantes Liées")
                for v in data['variants']:
                    st.markdown(f"- {v.capitalize()}")
                    
            with c2:
                st.markdown("#### 🧠 Analyse NLP & Signification")
                indiv_text = data.get('individual_texts', {}).get(search_query_p, "")
                is_empty = "Pas de descriptif" in indiv_text or "INDISPONIBLE" in indiv_text or len(indiv_text.strip()) < 30
                export_text = ""
                
                if is_empty:
                    st.warning("⚠️ Ce prénom ne possède aucune description spécifique dans le dictionnaire source.")
                    res = get_fallback_ui(search_query_p, "prénom")
                    if res: export_text = res
                else:
                    state_key_p = f"live_{search_query_p}"
                    
                    # On place l'expander avant la génération IA pour qu'il soit consultable
                    with st.expander("📄 Afficher la donnée brute scrapée", expanded=False):
                        for t in data.get('texts', []):
                            st.markdown(f"- _\"{t}\"_")
                            
                    if state_key_p not in st.session_state:
                        with st.spinner("Génération asynchrone en cours (Llama 3)..."):
                            combined_text = dedup_texts(data.get('texts', []))
                            prompt = f"Tu dois résumer l'origine historique et la signification du prénom '{search_query_p.capitalize()}' en te basant STRICTEMENT sur les textes fournis ci-dessous. Note que ce prénom partage exactement la même origine que ses variantes : {', '.join(data['variants'])}.\n\nTextes sources : {combined_text}\n\nRédige un résumé fluide de 2 ou 3 phrases centré sur '{search_query_p.capitalize()}'."
                            try:
                                response = ollama.chat(model='llama3', messages=[{"role": "user", "content": prompt}])
                                st.session_state[state_key_p] = response['message']['content']
                            except Exception as e:
                                st.error(f"Erreur d'inférence locale : {e}")
                                
                    if state_key_p in st.session_state:
                        st.success("✨ **[Synthèse Dynamique via Llama 3]**\n\n" + st.session_state[state_key_p])
                        export_text = st.session_state[state_key_p]
                        
                if export_text:
                    st.download_button(
                        label="📥 Exporter ce résumé",
                        data=export_text,
                        file_name=f"origine_prenom_{search_query_p}.txt",
                        mime="text/plain",
                        use_container_width=True
                    )

def render_tab_stats(grouped_names, scraped_prenoms):
    st.header("📊 Métriques & Statistiques Globales")
    st.markdown("Aperçu de la structure des données analysées par théorie des Graphes.")
    
    stat_tab1, stat_tab2 = st.tabs(["📌 Patronymiques (Noms)", "📌 Prénoms"])
    
    with stat_tab1:
        if grouped_names:
            total_groups = len(grouped_names)
            total_names = sum(len(g["names"]) for g in grouped_names)
            
            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("Total Entrées Modélisées", f"{total_names:,}".replace(',', ' '))
            with c2:
                st.metric("Groupes/Clusters Uniques", f"{total_groups:,}".replace(',', ' '))
            with c3:
                st.metric("Moyenne Variantes par Groupe", round(total_names/total_groups, 2))
            
            st.divider()
            group_sizes = [{"Membres": len(g["names"]), "Nom principal": g["names"][0].capitalize()} for g in grouped_names]
            df_sizes = pd.DataFrame(group_sizes).sort_values(by="Membres", ascending=False).head(20)
            
            fig = px.bar(df_sizes, x="Nom principal", y="Membres", title="Top 20 des Réseaux Patronymiques les plus denses",
                         color="Membres", color_continuous_scale="Viridis")
            fig.update_layout(xaxis_title="Racine du Nom", yaxis_title="Degré (Nombre de variantes)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Données absentes. Scriptez `step1_grouping.py`.")
            
    with stat_tab2:
        if scraped_prenoms:
            total_groups_p = len(scraped_prenoms)
            total_prenoms = sum(len(g["names"]) for g in scraped_prenoms)
            
            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("Total Prénoms Scrapés", f"{total_prenoms:,}".replace(',', ' '))
            with c2:
                st.metric("Composantes Connexes d'Origine", f"{total_groups_p:,}".replace(',', ' '))
            with c3:
                st.metric("Moyenne Variantes par Cluster", round(total_prenoms/total_groups_p, 2) if total_groups_p else 0)
            
            st.divider()
            group_sizes_p = [{"Membres": len(g["names"]), "Prénom principal": g["names"][0].capitalize()} for g in scraped_prenoms]
            df_sizes_p = pd.DataFrame(group_sizes_p).sort_values(by="Membres", ascending=False).head(20)
            
            fig2 = px.bar(df_sizes_p, x="Prénom principal", y="Membres", title="Top 20 des Racines de Prénoms les plus ramifiées",
                         color="Membres", color_continuous_scale="Turbo")
            fig2.update_layout(xaxis_title="Racine du Prénom", yaxis_title="Degré (Nombre de variantes)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("Données absentes. Scriptez `step3_scraping_prenoms.py`.")

# ==========================================
# MAIN APP EXECUTION
# ==========================================
inject_custom_css()
render_sidebar()

st.markdown("<h1 class='header-style'>✨ Projet NLP : Intelligence Sémantique des Patronymes</h1>", unsafe_allow_html=True)

BASE_DIR = r"C:\Users\eliot\Sup_de_Vinci\M2\NLP\devoir"
grouped_names = load_data(os.path.join(BASE_DIR, "data/grouped_names.json"))
summarized_names = load_data(os.path.join(BASE_DIR, "data/summarized_names.json"))
if not summarized_names:
    summarized_names = load_data(os.path.join(BASE_DIR, "data/summarized_names_test.json"))
scraped_prenoms = load_data(os.path.join(BASE_DIR, "data/final_prenoms.json"))

name_index = build_search_index_full(grouped_names, summarized_names)
prenom_index = build_search_index_full(scraped_prenoms, scraped_prenoms)

tab_noms, tab_prenoms, tab_stats = st.tabs(["🔍 Noms de Famille", "👤 Prénoms", "📊 Statistiques"])

with tab_noms:
    render_tab_noms(name_index)
with tab_prenoms:
    render_tab_prenoms(prenom_index)
with tab_stats:
    render_tab_stats(grouped_names, scraped_prenoms)
