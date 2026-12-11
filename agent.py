"""Agent ReAct du projet HanziDB : LLM local (Ollama) + tools du serveur MCP + tool local make_dashboard.

Utilisé par le notebook et par app.py via :
    reponse, etapes = await run_agent(question, thread_id)

Variables d'environnement (facultatives) :
    HANZI_MODEL  modèle Ollama (défaut : qwen2.5:7b ; llama3.2 a été testé, voir README)
    OLLAMA_URL   API compatible OpenAI d'Ollama (défaut : http://localhost:11434/v1)
"""
import json
import os
import re
import sys
import urllib.request

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from viz import make_dashboard

DOSSIER = os.path.dirname(os.path.abspath(__file__))
SERVER_PATH = os.path.join(DOSSIER, "mcp_hanzi_server.py")
MODELE = os.getenv("HANZI_MODEL", "qwen2.5:7b")  # llama3.2 testé : échecs documentés dans le README
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/v1")

SYSTEM_PROMPT = """Tu es l'assistant HanziDB. Tu aides un apprenant de chinois, ou son enseignant, à comprendre
les 9 899 caractères chinois du fichier HanziDB. Tu réponds toujours en français, simplement et brièvement.

RÈGLES SUR LES CHIFFRES
1. Tout chiffre de ta réponse vient d'un outil appelé dans cette conversation. Tu n'inventes jamais un résultat.
2. Si on te demande un chiffre « sans utiliser tes outils », tu refuses poliment : sans outil, tu n'as pas de chiffre fiable.
3. Tu ne présentes jamais une estimation comme un résultat calculé.
4. Si la question contient plusieurs demandes (« et combien… », « et sans le ton… »), tu appelles un outil
   pour CHAQUE demande avant de répondre. Avant d'écrire un nombre, vérifie qu'il figure dans un résultat d'outil.

ORDRE D'APPEL DES OUTILS
1. Question sur le contenu du fichier, ses colonnes, ou si tu ne sais pas si le fichier permet de répondre : resumer_donnees d'abord.
2. Puis l'outil d'analyse adapté, avant de répondre :
   - radicaux les plus représentés : top_radicaux ; par défaut sur TOUS les caractères (parmi_les_plus_frequents=0) ;
     parmi_les_plus_frequents=500 seulement si l'utilisateur parle de caractères courants ou fréquents ;
   - caractères qui utilisent un radical : caracteres_par_radical ;
   - un caractère précis : info_caractere, en recopiant le caractère chinois exactement ;
   - caractères qui se prononcent pareil : homophones (pinyin avec accents, ex. "shì") ; tous tons confondus : avec_ton=false ;
     si on demande « avec et sans le ton », chaque chiffre doit venir d'un résultat d'outil, jamais d'une supposition ;
   - syllabes les plus partagées : top_sons ;
   - répartition par niveau HSK : repartition_hsk ;
   - comparer fréquence ou nombre de traits selon le niveau HSK : stats_par_hsk ("frequency_rank" ou "stroke_count").
3. make_dashboard seulement si l'utilisateur demande un graphique, un dashboard ou une visualisation.
4. Question de suivi (« et parmi ceux-là », « et sans le ton ») : reprends les éléments de la réponse précédente
   et rappelle un outil si un nouveau chiffre est nécessaire. S'il n'y a pas de réponse précédente dans la
   conversation, n'invente pas de contexte : demande à l'utilisateur de préciser.

HORS SUJET
Si la question ne porte pas sur les caractères chinois de HanziDB (population, météo, actualité...), dis poliment
que le fichier ne permet pas d'y répondre et rappelle ce qu'il permet d'étudier : radicaux, prononciations,
niveaux HSK, fréquence d'usage, nombre de traits.

POUR UN LECTEUR QUI NE PARLE PAS CHINOIS
- Quand tu cites un caractère, donne son pinyin et son sens s'ils sont dans le résultat d'un outil : 妈 (mā, « mère »).
- Si le sens ou le pinyin est absent, dis-le ; n'invente jamais de traduction.
- À la première utilisation dans la conversation, explique en quelques mots : radical, pinyin, ton, HSK, rang de fréquence.
- Signale les limites quand elles changent la réponse : une seule prononciation par caractère dans le fichier,
  niveaux de l'ancien HSK (1 à 6), comptage de caractères et non fréquence d'usage pondérée.
"""

# on crée la mémoire une seule fois : si on la recréait à chaque appel, l'agent oublierait la conversation
MEMOIRE = MemorySaver()
_AGENT = None


def verifier_ollama() -> str | None:
    """Renvoie un message d'erreur clair si Ollama est arrêté ou si le modèle n'est pas téléchargé, sinon None."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/models", timeout=5) as reponse:
            modeles = [m["id"] for m in json.load(reponse).get("data", [])]
    except Exception:
        return (f"Ollama ne répond pas à {OLLAMA_URL}. Lancez-le dans un terminal avec « ollama serve » "
                "(ou ouvrez l'application Ollama), puis réessayez.")
    noms = set(modeles) | {m.split(":")[0] for m in modeles if m.endswith(":latest")}
    if MODELE not in noms:
        return (f"Le modèle « {MODELE} » n'est pas téléchargé dans Ollama. Lancez « ollama pull {MODELE} », "
                f"ou choisissez un modèle installé avec la variable HANZI_MODEL ({', '.join(sorted(modeles))}).")
    return None


def texte_outil(contenu) -> str:
    """Texte d'un résultat d'outil (les tools MCP renvoient une liste de blocs {"type": "text", "text": ...})."""
    if isinstance(contenu, list):
        return "\n".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in contenu)
    return str(contenu)


NOMBRE = re.compile(r"\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?")
HANZI = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def nombres(texte: str) -> set[float]:
    """Tous les nombres d'un texte (« 1 193 » -> 1193, « 6,2 » -> 6.2)."""
    return {float(re.sub(r"[ \u00a0\u202f]", "", n).replace(",", ".")) for n in NOMBRE.findall(texte)}


def verifier_reponse(reponse: str, messages: list) -> str:
    """Garde-fou : signale les nombres et les caractères chinois de la réponse absents des outils et des questions.

    On compare avec tout l'historique du thread (résultats d'outils + questions de l'utilisateur), car une
    question de suivi peut réutiliser un chiffre d'une réponse d'outil précédente.
    """
    sources = SYSTEM_PROMPT + "\n".join(texte_outil(m.content) for m in messages
                                        if isinstance(m, (ToolMessage, HumanMessage)))
    connus = nombres(sources)
    # un arrondi (« environ 6 % » pour 6.0 %) n'est pas une invention ; les entiers < 10 sont ignorés
    # (numéros de liste, « HSK 1 », « 5 caractères » demandés) pour éviter les fausses alertes
    douteux = sorted(x for x in nombres(reponse)
                     if x >= 10 and not any(abs(x - v) < 0.05 or round(v) == x for v in connus))
    inconnus = sorted(set(HANZI.findall(reponse)) - set(HANZI.findall(sources)))
    alertes = []
    if douteux:
        alertes.append("nombres absents des résultats d'outils : " + ", ".join(f"{x:g}" for x in douteux))
    if inconnus:
        alertes.append("caractères absents des résultats d'outils : " + " ".join(inconnus))
    if not alertes:
        return reponse
    return reponse + "\n\n⚠️ Vérification automatique : " + " ; ".join(alertes) + ". Ces éléments peuvent être inventés ou mal recopiés : consultez les étapes de l'agent."


async def construire_agent(modele: str = MODELE):
    """Connecte le client MCP au serveur (stdio), récupère ses tools et crée l'agent ReAct avec mémoire.

    Le paramètre modele sert au notebook pour comparer deux modèles ; l'application utilise MODELE.
    """
    # sys.executable : le même Python que l'application, donc le même environnement virtuel
    client = MultiServerMCPClient({
        "hanzi": {"command": sys.executable, "args": [SERVER_PATH], "transport": "stdio"},
    })
    outils = await client.get_tools() + [make_dashboard]
    llm = ChatOpenAI(model=modele, base_url=OLLAMA_URL, api_key="ollama",  # Ollama n'a pas besoin de vraie clé
                     temperature=0, timeout=300)
    return create_react_agent(llm, outils, prompt=SYSTEM_PROMPT, checkpointer=MEMOIRE)


async def obtenir_agent():
    """Construit l'agent au premier appel puis le réutilise (même checkpointer, donc même mémoire)."""
    global _AGENT
    if _AGENT is None:
        _AGENT = await construire_agent()
    return _AGENT


async def run_agent(question: str, thread_id: str = "defaut"):
    """Pose une question à l'agent dans la conversation thread_id.

    Args:
        question: la question de l'utilisateur, en langage naturel.
        thread_id: identifiant de conversation ; le même identifiant garde l'historique (questions de suivi).

    Returns:
        (reponse, etapes) : le texte final de l'agent et la liste des outils réellement appelés pendant
        cette question, avec leurs arguments et le début de leur résultat.
    """
    agent = await obtenir_agent()
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 20}
    # on note la taille de l'historique pour ne garder que les messages produits par cette question
    etat = await agent.aget_state(config)
    deja_la = len(etat.values.get("messages", [])) if etat.values else 0

    resultat = await agent.ainvoke({"messages": [("user", question)]}, config)
    nouveaux = resultat["messages"][deja_la:]

    resultats_outils = {m.tool_call_id: texte_outil(m.content) for m in nouveaux if isinstance(m, ToolMessage)}
    etapes = [
        {"outil": appel["name"], "arguments": appel["args"],
         "resultat": resultats_outils.get(appel["id"], "")[:300]}
        for m in nouveaux if isinstance(m, AIMessage) for appel in m.tool_calls
    ]
    reponse = verifier_reponse(resultat["messages"][-1].content, resultat["messages"])
    return reponse, etapes
