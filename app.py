"""Interface Streamlit d'Agent Po, l'assistant HanziDB.

Lancer :  python -m streamlit run app.py
Prérequis : Ollama lancé (ollama serve) et le modèle téléchargé (ollama pull qwen2.5:7b).
"""
import asyncio
import json
import os
import threading
import uuid
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Agent Po", page_icon="🐼", layout="wide")

AVATAR_AGENT = "🐼"  # le logo d'Agent Po, utilisé pour chaque réponse

# on vérifie les données avant tout : sans le CSV nettoyé, ni le serveur MCP ni les graphiques ne marchent
from viz import (CSV_PROPRE, DASHBOARD_PATH, charger_donnees, fig_hsk, fig_hsk_boites, fig_radicaux,  # noqa: E402
                 fig_sons, make_dashboard)

if not os.path.exists(CSV_PROPRE):
    st.error(f"Fichier de données introuvable : {CSV_PROPRE}.\n\n"
             "Exécutez la section 4 du notebook `notebooks/01_exploration.ipynb` (elle crée ce fichier à partir de "
             "`data/hanzidb.csv`), puis relancez l'application.")
    st.stop()

try:
    from agent import MODELE, OLLAMA_URL, run_agent, verifier_ollama
except ImportError as e:
    st.error(f"Import impossible ({e}). Installez les dépendances : `pip install -r requirements.txt`.")
    st.stop()

EXEMPLES = [
    "Quel est le radical le plus représenté ?",
    "Combien de caractères se prononcent shì ? Et sans compter le ton ?",
    "Comment les caractères se répartissent-ils par niveau HSK ?",
    "Les caractères HSK 1 ont-ils généralement moins de traits ?",
    "Que signifie le caractère 妈 et quel est son radical ?",
    "Fais-moi un dashboard.",
]


@st.cache_resource
def boucle_asyncio():
    """Une seule boucle asyncio pour toute l'application, dans un thread à part.

    L'agent est construit une fois et garde sa mémoire ; il doit toujours tourner sur la même boucle,
    alors que Streamlit relance le script à chaque interaction.
    """
    boucle = asyncio.new_event_loop()
    threading.Thread(target=boucle.run_forever, daemon=True).start()
    return boucle


@st.cache_data
def donnees():
    return charger_donnees()


@st.cache_resource
def liste_outils():
    """Outils lus dans le code : ceux du serveur MCP (via FastMCP) et l'outil local make_dashboard."""
    import mcp_hanzi_server  # on lit seulement la description des tools, l'agent passe toujours par stdio
    outils_mcp = [(o.name, list(o.inputSchema.get("properties", {})), o.description.strip().splitlines()[0])
                  for o in asyncio.run(mcp_hanzi_server.mcp.list_tools())]
    outil_local = [(make_dashboard.name, list(make_dashboard.args), make_dashboard.description.strip().splitlines()[0])]
    return outils_mcp, outil_local


def message_erreur(e: Exception) -> str:
    """Traduit une exception en consigne claire pour l'utilisateur."""
    nom, texte = type(e).__name__, str(e)
    if "APIConnectionError" in nom or "Connection refused" in texte:
        return f"Ollama ne répond pas ({OLLAMA_URL}). Lancez « ollama serve » puis reposez la question."
    if "NotFoundError" in nom or "not found" in texte.lower():
        return f"Le modèle « {MODELE} » est introuvable dans Ollama. Lancez « ollama pull {MODELE} »."
    if "Timeout" in nom or isinstance(e, TimeoutError):
        return "Le modèle a mis trop de temps à répondre. Réessayez avec une question plus courte."
    if "McpError" in nom or "ExceptionGroup" in nom or "stdio" in texte.lower():
        return ("Le serveur MCP n'a pas pu démarrer ou a échoué. Testez-le seul avec « python mcp_hanzi_server.py » "
                f"et vérifiez les dépendances (pip install -r requirements.txt). Détail : {nom} : {texte[:300]}")
    return f"Erreur inattendue ({nom}) : {texte[:300]}"


def afficher_etapes(etapes: list):
    """Outils réellement appelés par l'agent pour cette réponse."""
    with st.expander(f"Étapes de l'agent ({len(etapes)} appel(s) d'outil)"):
        if not etapes:
            st.write("Aucun outil appelé : la réponse ne s'appuie sur aucun calcul.")
        for i, e in enumerate(etapes, start=1):
            st.markdown(f"**{i}. `{e['outil']}`**")
            st.code(json.dumps(e["arguments"], ensure_ascii=False), language="json")
            if e.get("resultat", "").startswith("Erreur"):
                st.warning(f"L'outil a renvoyé une erreur : {e['resultat']}")
            elif e.get("resultat"):
                st.caption(e["resultat"][:300] + ("…" if len(e["resultat"]) >= 300 else ""))


def afficher_dashboard():
    st.iframe(Path(DASHBOARD_PATH), height=1950)  # Path : st.iframe charge le fichier local


# --- état de la conversation : un thread_id par conversation, l'historique pour l'affichage ---
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
    st.session_state.messages = []

with st.sidebar:
    st.header("Conversation", anchor=False)
    if st.button("Nouvelle conversation avec Po", width="stretch"):
        # nouveau thread_id : l'agent repart d'un historique vide (l'ancienne conversation reste en mémoire)
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.messages = []
        st.rerun()
    st.caption(f"thread_id : `{st.session_state.thread_id[:8]}…`")
    st.caption(f"Modèle : `{MODELE}` via Ollama")
    st.caption("Base de données : [HanziDB](https://www.kaggle.com/datasets/ruddfawcett/hanzidb) (Kaggle)")
    st.subheader("Questions d'exemple")
    for exemple in EXEMPLES:
        st.markdown(f"- {exemple}")

    # liste dépliante des outils que Po peut appeler, lue dans le code
    outils_mcp, outil_local = liste_outils()
    with st.expander(f"🧰 Les outils de Po ({len(outils_mcp) + len(outil_local)})"):
        st.markdown("**Outils MCP** · serveur `mcp_hanzi_server.py`, appelés par le client MCP (stdio)")
        for nom, parametres, description in outils_mcp:
            st.markdown(f"- `{nom}({', '.join(parametres)})` : {description}")
        st.markdown("**Outil local** · `viz.py`, appelé directement par l'agent (`@tool`)")
        for nom, parametres, description in outil_local:
            st.markdown(f"- `{nom}({', '.join(parametres)})` : {description}")

st.title("🐼 Agent Po", anchor=False)

# explications repliables : le lecteur les ouvre s'il ne connaît pas le chinois
with st.expander("🐼 Po souhaite vous donner quelques informations"):
    # chiffres vérifiés : dictionnaire de Kangxi (Wikipédia), liste officielle de 2013 (Wikipédia), fichier HanziDB
    st.markdown(
    "Le dictionnaire de Kangxi (1716) recense **47 035 caractères** chinois ; la liste officielle publiée par la Chine "
    "en 2013 en retient **8 105**, dont **3 500 d'usage courant**. Ces caractères ne sont pas tous entièrement "
    "différents : la plupart sont composés de caractères plus simples, avec un **radical** qui indique souvent le "
    "sens et parfois une **partie sonore** qui donne un indice sur la prononciation. Par exemple, 妈 (mā, « mère ») "
    "= 女 (« femme », le sens) + 马 (mǎ, le son).")
    # chiffres vérifiés : HSK 2.0 à 6 niveaux (Wikipédia), 2 662 caractères avec un niveau dans le fichier
    st.markdown(
    "Le **HSK** est l'examen officiel de chinois pour les étrangers. Il compte **6 niveaux**, du HSK 1 (débutant) au HSK 6 (avancé). À eux six, ces niveaux "
    "couvrent **2 662** des 9 899 caractères du fichier ; les autres sont dits « hors HSK ».")
st.caption("Posez vos questions sur les 9 899 caractères de HanziDB : radicaux, prononciations, niveaux HSK, "
           "fréquence et nombre de traits. Les chiffres sont calculés par des outils MCP qui interrogent le fichier.")

# appelé hors des onglets, le champ de saisie est fixé en bas de la page dès l'ouverture
question = st.chat_input("Posez une question sur les caractères chinois…")

onglet_chat, onglet_q1, onglet_q2, onglet_q3, onglet_q4, onglet_dash = st.tabs(
    ["Assistant", "Q1 · Radicaux", "Q2 · Prononciations", "Q3 · Niveaux HSK", "Q4 · Fréquence et traits", "Dashboard"])

with onglet_chat:
    with st.container():
        for message in st.session_state.messages:
            with st.chat_message(message["role"], avatar=AVATAR_AGENT if message["role"] == "assistant" else None):
                st.markdown(message["contenu"])
                if message["role"] == "assistant":
                    afficher_etapes(message.get("etapes", []))

        if question:
            st.session_state.messages.append({"role": "user", "contenu": question})
            with st.chat_message("user"):
                st.markdown(question)
            with st.chat_message("assistant", avatar=AVATAR_AGENT):
                probleme = verifier_ollama()  # Ollama lancé ? modèle téléchargé ?
                if probleme:
                    st.error(probleme)
                    st.session_state.messages.append({"role": "assistant", "contenu": f"⚠️ {probleme}", "etapes": []})
                else:
                    try:
                        with st.spinner("Agent Po réfléchit…"):
                            futur = asyncio.run_coroutine_threadsafe(
                                run_agent(question, st.session_state.thread_id), boucle_asyncio())
                            reponse, etapes = futur.result(timeout=600)
                        st.markdown(reponse)
                        afficher_etapes(etapes)
                        if any(e["outil"] == "make_dashboard" for e in etapes) and os.path.exists(DASHBOARD_PATH):
                            st.success("Dashboard généré : il est affiché ci-dessous et dans l'onglet « Dashboard ».")
                            afficher_dashboard()
                        st.session_state.messages.append({"role": "assistant", "contenu": reponse, "etapes": etapes})
                    except Exception as e:
                        texte = message_erreur(e)
                        st.error(texte)
                        st.session_state.messages.append({"role": "assistant", "contenu": f"⚠️ {texte}", "etapes": []})

df = donnees()
with onglet_q1:
    st.plotly_chart(fig_radicaux(df), width="stretch")
    st.caption("Nombre de caractères classés sous chaque radical (forme pleine). À droite, seulement les 500 caractères "
               "les plus fréquents : ce n'est pas une fréquence d'usage pondérée.")
with onglet_q2:
    st.plotly_chart(fig_sons(df), width="stretch")
    st.caption("Une seule prononciation par caractère dans le fichier. Sans les tons, yì, yī, yí, yǐ deviennent « yi ».")
with onglet_q3:
    st.plotly_chart(fig_hsk(df), width="stretch")
    st.caption("Niveaux de l'ancien HSK (2010-2021). « Hors HSK » = case vide : caractère hors des niveaux 1 à 6.")
with onglet_q4:
    st.plotly_chart(fig_hsk_boites(df), width="stretch")
    st.caption("Boîtes : médiane (trait central), quartiles (boîte), min et max (moustaches). Corrélation, pas causalité.")
with onglet_dash:
    if os.path.exists(DASHBOARD_PATH):
        afficher_dashboard()
    else:
        st.info("Pas encore de dashboard : demandez « Fais-moi un dashboard » à l'assistant.")
