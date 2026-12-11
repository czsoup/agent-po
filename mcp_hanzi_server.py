"""Serveur MCP HanziDB : expose les analyses des caractères chinois sous forme de tools.

Lancer (transport stdio, utilisé par agent.py) :  python mcp_hanzi_server.py
Tester à la main :                               npx @modelcontextprotocol/inspector python mcp_hanzi_server.py

Règles du fichier :
- aucun print() : stdout est réservé aux messages du protocole MCP ;
- toutes les requêtes SQL sont écrites en entier dans le code, les valeurs venant du LLM passent par des
  paramètres liés (?) ; aucune requête n'est construite par f-string ou concaténation ;
- chaque tool retourne une str, y compris en cas d'erreur.
"""
import os
import unicodedata

import duckdb
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("hanzi")

# chemin calculé depuis ce fichier : le client lance le serveur depuis n'importe quel dossier
DOSSIER = os.path.dirname(os.path.abspath(__file__))
CSV_PROPRE = os.path.join(DOSSIER, "data", "hanzidb_propre.csv")

NB_MAX_RANG = 9900          # rang le plus grand du fichier (borne des paramètres de rang)
TONS = {"̄", "́", "̌", "̀"}  # marques de ton ; le tréma du ü (U+0308) est gardé

# formes réduites courantes -> forme pleine utilisée dans le fichier (uniquement pour comprendre la demande)
FORMES_REDUITES = {"艹": "艸", "亻": "人", "氵": "水", "扌": "手", "忄": "心", "讠": "言",
                   "钅": "金", "纟": "糸", "辶": "辵", "刂": "刀", "犭": "犬", "礻": "示", "衤": "衣"}

DESCRIPTION_COLONNES = {
    "frequency_rank": "rang de fréquence (1 = caractère le plus fréquent, liste de Jun Da)",
    "caractere": "le caractère chinois (colonne « charcter » dans le fichier d'origine)",
    "pinyin": "prononciation en pinyin avec le ton (une seule lecture par caractère)",
    "pinyin_sans_ton": "pinyin sans les accents de ton (ü gardé), calculé pendant le nettoyage",
    "definition": "définition en anglais (vide pour 1 310 caractères)",
    "radical": "radical (clé de classement) en forme pleine, parmi les 214 clés de Kangxi",
    "radical_num": "numéro du radical (1 à 214), partie entière de radical_code",
    "traits_restants": "traits restants une fois le radical retiré, partie décimale de radical_code (convention kRSUnicode d'Unicode)",
    "radical_code": "code d'origine « numéro du radical.traits restants »",
    "stroke_count": "nombre de traits du caractère",
    "stroke_count_brut": "nombre de traits tel qu'écrit dans le fichier d'origine",
    "hsk_niveau": "niveau HSK 1 à 6 (ancien HSK 2010-2021), vide si hors HSK",
    "hsk_categorie": "niveau HSK en texte : HSK 1 ... HSK 6 ou Hors HSK",
    "general_standard_num": "numéro dans la Liste générale des caractères standard de 2013 (« General standard index number » de HanziDB.org), vide si absent",
}

# liste blanche : le LLM choisit une clé, jamais un morceau de SQL
STATS_PAR_HSK = {
    "frequency_rank": (
        "rang de fréquence (petit = fréquent)",
        """SELECT hsk_categorie, count(frequency_rank), min(frequency_rank),
                  quantile_cont(frequency_rank, 0.25), median(frequency_rank),
                  quantile_cont(frequency_rank, 0.75), max(frequency_rank), avg(frequency_rank)
           FROM hanzi GROUP BY hsk_categorie, hsk_niveau ORDER BY hsk_niveau NULLS LAST""",
    ),
    "stroke_count": (
        "nombre de traits",
        """SELECT hsk_categorie, count(stroke_count), min(stroke_count),
                  quantile_cont(stroke_count, 0.25), median(stroke_count),
                  quantile_cont(stroke_count, 0.75), max(stroke_count), avg(stroke_count)
           FROM hanzi GROUP BY hsk_categorie, hsk_niveau ORDER BY hsk_niveau NULLS LAST""",
    ),
}


def charger_base():
    """Charge le CSV nettoyé dans une base DuckDB en mémoire. Renvoie (connexion, message d'erreur)."""
    if not os.path.exists(CSV_PROPRE):
        return None, (f"Erreur : fichier {CSV_PROPRE} introuvable. Exécutez la section 4 du notebook "
                      "notebooks/01_exploration.ipynb, qui le crée à partir de data/hanzidb.csv.")
    try:
        con = duckdb.connect()
        # on force le texte pour garder les zéros de general_standard_num et la forme de radical_code
        con.execute("""CREATE TABLE hanzi AS
                       SELECT * FROM read_csv(?, header = true,
                            types = {'general_standard_num': 'VARCHAR', 'radical_code': 'VARCHAR',
                                     'stroke_count_brut': 'VARCHAR', 'hsk_niveau': 'INTEGER'})""",
                    [CSV_PROPRE])
        return con, None
    except Exception as e:
        return None, f"Erreur : lecture de {CSV_PROPRE} impossible ({e})."


# on charge une seule fois, au démarrage du serveur (ou à l'import depuis le notebook)
CON, ERREUR_CHARGEMENT = charger_base()
NB_CARACTERES = CON.execute("SELECT count(*) FROM hanzi").fetchone()[0] if CON else 0


def requete(sql: str, parametres: list | None = None) -> list[tuple]:
    """Exécute une requête fixe avec ses paramètres liés et renvoie toutes les lignes."""
    if CON is None:
        raise RuntimeError(ERREUR_CHARGEMENT)
    # un curseur par appel : plus sûr si deux tools tournent en même temps
    return CON.cursor().execute(sql, parametres or []).fetchall()


def entier_borne(valeur, mini: int, maxi: int, nom: str) -> int:
    """Convertit en entier et ramène dans [mini, maxi] ; lève ValueError si ce n'est pas un nombre."""
    try:
        n = int(valeur)
    except (TypeError, ValueError):
        raise ValueError(f"le paramètre « {nom} » doit être un nombre entier (reçu : {valeur!r}).")
    return max(mini, min(n, maxi))


def definition_courte(definition) -> str:
    """Premier sens de la définition anglaise, ou rien si elle est absente."""
    if not definition:
        return ""
    return definition.split(";")[0].split(",")[0].strip()[:40]


def libelle(caractere: str) -> str:
    """Caractère suivi de son pinyin et de son premier sens, tels qu'ils sont dans le fichier."""
    lignes = requete("SELECT pinyin, definition FROM hanzi WHERE caractere = ?", [caractere])
    if not lignes:
        return caractere
    pinyin, definition = lignes[0]
    morceaux = [m for m in (pinyin, definition_courte(definition)) if m]
    return f"{caractere} ({', '.join(morceaux)})" if morceaux else caractere


def libelle_radical(radical: str, numero) -> str:
    """Libellé d'un radical ; si le radical n'a pas sa propre ligne, on donne son numéro sans inventer de sens."""
    texte = libelle(radical)
    return texte if texte != radical else f"{radical} (radical n°{numero}, sens absent du fichier)"


def normaliser_pinyin(pinyin: str) -> str:
    """Minuscules, espaces retirés, forme Unicode NFC (comme pendant le nettoyage)."""
    return unicodedata.normalize("NFC", pinyin.strip().lower())


def enlever_ton(pinyin: str) -> str:
    """Retire les accents de ton mais garde le ü (lü et lu restent différents)."""
    lettres = unicodedata.normalize("NFD", pinyin)
    return unicodedata.normalize("NFC", "".join(c for c in lettres if c not in TONS))


@mcp.tool()
def resumer_donnees() -> str:
    """Décrit le jeu de données HanziDB : nombre de lignes, colonnes, sens des colonnes, valeurs manquantes.

    À utiliser en premier si la question porte sur le contenu du fichier, sur une colonne inconnue,
    ou pour savoir si le jeu de données permet de répondre.

    Returns:
        Un texte avec le nombre de caractères, la liste des colonnes expliquées et les valeurs vides.
    """
    try:
        total, sans_pinyin, sans_def, sans_radical, hors_hsk, sans_gsn = requete(
            """SELECT count(*), count(*) - count(pinyin), count(*) - count(definition),
                      count(*) - count(radical), count(*) - count(hsk_niveau),
                      count(*) - count(general_standard_num)
               FROM hanzi""")[0]
        colonnes = "\n".join(f"  - {nom} : {texte}" for nom, texte in DESCRIPTION_COLONNES.items())
        return (
            f"Jeu de données HanziDB (Kaggle, licence ODbL pour la base, contenu © HanziDB.org) : "
            f"{total} caractères chinois distincts, classés par fréquence (rangs 1 à {NB_MAX_RANG}).\n"
            f"Colonnes :\n{colonnes}\n"
            f"Valeurs vides : pinyin {sans_pinyin}, définition {sans_def}, radical {sans_radical}, "
            f"numéro de la liste standard {sans_gsn}. "
            f"{hors_hsk} caractères n'ont pas de niveau HSK : ils sont hors des niveaux 1 à 6, ce n'est pas une donnée perdue.\n"
            "Le fichier permet d'étudier : radicaux, prononciations et homophones, niveaux HSK, fréquence, "
            "nombre de traits. Il ne contient ni mots composés, ni exemples de phrases, ni étymologie."
        )
    except Exception as e:
        return f"Erreur dans resumer_donnees : {e}"


@mcp.tool()
def top_radicaux(n: int = 10, parmi_les_plus_frequents: int = 0) -> str:
    """Classe les radicaux selon le NOMBRE DE CARACTÈRES qui les utilisent.

    Args:
        n: nombre de radicaux à renvoyer (1 à 30, 10 par défaut).
        parmi_les_plus_frequents: 0 pour compter sur tous les caractères ; sinon on ne garde que les
            caractères de rang 1 à cette valeur (ex. 500 = les 500 caractères les plus fréquents), borné à 9900.

    Returns:
        Le classement avec, pour chaque radical, son pinyin et son sens s'ils existent, le nombre de
        caractères et le pourcentage. Ce n'est pas une fréquence d'usage pondérée.
    """
    try:
        n = entier_borne(n, 1, 30, "n")
        limite_rang = entier_borne(parmi_les_plus_frequents, 0, NB_MAX_RANG, "parmi_les_plus_frequents")
        # 0 = tous les caractères : la condition « ? = 0 » est vraie et le filtre ne s'applique pas
        total = requete("""SELECT count(*) FROM hanzi
                           WHERE radical IS NOT NULL AND (? = 0 OR frequency_rank <= ?)""",
                        [limite_rang, limite_rang])[0][0]
        lignes = requete("""SELECT radical, any_value(radical_num), count(*) AS nb
                            FROM hanzi
                            WHERE radical IS NOT NULL AND (? = 0 OR frequency_rank <= ?)
                            GROUP BY radical ORDER BY nb DESC, radical LIMIT ?""",
                         [limite_rang, limite_rang, n])
        perimetre = (f"les {limite_rang} caractères les plus fréquents" if limite_rang
                     else "tous les caractères du fichier")
        texte = f"Top {len(lignes)} des radicaux sur {perimetre} ({total} caractères avec un radical renseigné) :\n"
        for i, (radical, numero, nb) in enumerate(lignes, start=1):
            texte += f"{i}. {libelle_radical(radical, numero)} : {nb} caractères ({nb / total:.1%})\n"
        texte += ("Méthode : nombre de caractères par radical (forme pleine de Kangxi, ex. 艸 regroupe tous les "
                  "caractères écrits avec 艹). Ce n'est pas une mesure de fréquence d'usage.")
        return texte
    except Exception as e:
        return f"Erreur dans top_radicaux : {e}"


@mcp.tool()
def caracteres_par_radical(radical: str, n: int = 5) -> str:
    """Donne les caractères les plus fréquents qui utilisent un radical donné.

    Args:
        radical: un seul caractère chinois, le radical (ex. "艸" ou sa forme réduite "艹", "水" ou "氵").
        n: nombre de caractères à renvoyer, du plus fréquent au moins fréquent (1 à 30, 5 par défaut).

    Returns:
        La liste des caractères avec pinyin, sens, rang de fréquence et niveau HSK, et le nombre total
        de caractères qui ont ce radical.
    """
    try:
        n = entier_borne(n, 1, 30, "n")
        radical = unicodedata.normalize("NFC", (radical or "").strip())
        if len(radical) != 1:
            return "Erreur : donnez un seul caractère chinois pour le radical (ex. 艸 ou 水)."
        note = ""
        if radical in FORMES_REDUITES:
            note = f"(forme réduite {radical} convertie en forme pleine {FORMES_REDUITES[radical]}, utilisée dans le fichier)\n"
            radical = FORMES_REDUITES[radical]
        total = requete("SELECT count(*) FROM hanzi WHERE radical = ?", [radical])[0][0]
        if total == 0:
            # le caractère existe peut-être, mais n'est pas un radical : on indique son radical
            autre = requete("SELECT radical FROM hanzi WHERE caractere = ?", [radical])
            if autre and autre[0][0]:
                return (f"{radical} n'est pas un radical dans ce fichier. Le radical de {libelle(radical)} "
                        f"est {libelle(autre[0][0])}.")
            return f"Aucun caractère n'a le radical « {radical} » dans les {NB_CARACTERES} caractères du fichier."
        lignes = requete("""SELECT caractere, pinyin, definition, frequency_rank, hsk_categorie
                            FROM hanzi WHERE radical = ? ORDER BY frequency_rank LIMIT ?""", [radical, n])
        numero = requete("SELECT any_value(radical_num) FROM hanzi WHERE radical = ?", [radical])[0][0]
        texte = note + f"Radical {libelle_radical(radical, numero)} : {total} caractères au total. Les {len(lignes)} plus fréquents :\n"
        for caractere, pinyin, definition, rang, hsk in lignes:
            texte += (f"- {caractere} ({pinyin or 'pinyin absent'}) : {definition or 'définition absente du fichier'}"
                      f" | rang {rang} | {hsk}\n")
        return texte.strip()
    except Exception as e:
        return f"Erreur dans caracteres_par_radical : {e}"


@mcp.tool()
def homophones(pinyin: str, avec_ton: bool = True, limite: int = 20) -> str:
    """Compte et liste les caractères qui se prononcent d'une façon donnée.

    Args:
        pinyin: la syllabe en pinyin, avec accents de ton si avec_ton=True (ex. "shì", "mā", "lǜ"),
            ou sans accent si avec_ton=False (ex. "shi"). Les chiffres de ton (shi4) ne sont pas acceptés.
        avec_ton: True pour compter seulement la syllabe avec ce ton exact ; False pour regrouper tous les tons.
        limite: nombre de caractères affichés, du plus fréquent au moins fréquent (1 à 50, 20 par défaut).

    Returns:
        Le nombre de caractères concernés, la répartition par ton si avec_ton=False, et la liste des
        caractères les plus fréquents avec leur sens.
    """
    try:
        limite = entier_borne(limite, 1, 50, "limite")
        if not isinstance(pinyin, str) or not pinyin.strip():
            return "Erreur : le pinyin est vide. Donnez une syllabe, par exemple « shì » ou « ma »."
        if any(c.isdigit() for c in pinyin):
            return ("Erreur : les tons doivent être écrits avec des accents (shì), pas avec des chiffres (shi4). "
                    "Pour ignorer le ton, utilisez avec_ton=False avec « shi ».")
        cherche = normaliser_pinyin(pinyin)
        if not avec_ton:
            cherche = enlever_ton(cherche)
        # requête fixe : le premier paramètre ? choisit la colonne comparée (avec ou sans ton)
        total = requete("SELECT count(*) FROM hanzi WHERE CASE WHEN ? THEN pinyin ELSE pinyin_sans_ton END = ?",
                        [bool(avec_ton), cherche])[0][0]
        nb_avec_pinyin = requete("SELECT count(pinyin) FROM hanzi")[0][0]
        if total == 0:
            conseil = "" if not avec_ton else " Si vous vouliez ignorer le ton, réessayez avec avec_ton=False."
            return (f"Aucun caractère ne se prononce « {cherche} » "
                    f"({'avec exactement ce ton' if avec_ton else 'tous les tons réunis'}) parmi les {nb_avec_pinyin} caractères "
                    f"qui ont un pinyin.{conseil}")
        texte = (f"{total} caractères se prononcent « {cherche} » "
                 f"({'avec exactement ce ton' if avec_ton else 'tous les tons réunis'}), sur {nb_avec_pinyin} caractères avec pinyin.\n")
        if avec_ton:
            # on donne aussi le total tous tons confondus : l'agent n'a pas à le deviner
            sans = enlever_ton(cherche)
            nb_sans = requete("SELECT count(*) FROM hanzi WHERE pinyin_sans_ton = ?", [sans])[0][0]
            texte += f"Si on ignore le ton (« {sans} », tous les tons réunis) : {nb_sans} caractères.\n"
        if not avec_ton:
            par_ton = requete("""SELECT pinyin, count(*) AS nb FROM hanzi WHERE pinyin_sans_ton = ?
                                 GROUP BY pinyin ORDER BY nb DESC""", [cherche])
            texte += "Répartition par ton : " + ", ".join(f"{p} {nb}" for p, nb in par_ton) + "\n"
        lignes = requete("""SELECT caractere, pinyin, definition, frequency_rank FROM hanzi
                            WHERE CASE WHEN ? THEN pinyin ELSE pinyin_sans_ton END = ?
                            ORDER BY frequency_rank LIMIT ?""", [bool(avec_ton), cherche, limite])
        texte += f"Les {len(lignes)} plus fréquents :\n"
        for caractere, p, definition, rang in lignes:
            texte += f"- {caractere} ({p}) : {definition or 'définition absente du fichier'} | rang {rang}\n"
        texte += "Limite : le fichier ne garde qu'une prononciation par caractère, les autres lectures ne sont pas comptées."
        return texte
    except Exception as e:
        return f"Erreur dans homophones : {e}"


@mcp.tool()
def top_sons(n: int = 5, avec_ton: bool = True) -> str:
    """Classe les prononciations (syllabes) partagées par le plus grand nombre de caractères.

    Args:
        n: nombre de syllabes à renvoyer (1 à 20, 5 par défaut).
        avec_ton: True pour distinguer les tons (yì et yī sont deux syllabes différentes),
            False pour regrouper les tons (yi).

    Returns:
        Le classement avec le nombre de caractères par syllabe et trois exemples fréquents,
        ainsi que le nombre total de prononciations distinctes.
    """
    try:
        n = entier_borne(n, 1, 20, "n")
        avec_ton = bool(avec_ton)
        nb_avec_pinyin, nb_distinctes = requete(
            """SELECT count(pinyin),
                      count(DISTINCT CASE WHEN ? THEN pinyin ELSE pinyin_sans_ton END)
               FROM hanzi""", [avec_ton])[0]
        lignes = requete("""SELECT CASE WHEN ? THEN pinyin ELSE pinyin_sans_ton END AS son, count(*) AS nb,
                                   list(caractere ORDER BY frequency_rank)[1:3] AS exemples
                            FROM hanzi WHERE pinyin IS NOT NULL
                            GROUP BY son ORDER BY nb DESC, son LIMIT ?""", [avec_ton, n + 10])
        mode = "tons compris" if avec_ton else "sans tenir compte des tons"
        texte = (f"Top {n} des prononciations ({mode}) sur {nb_avec_pinyin} caractères avec pinyin "
                 f"({nb_distinctes} prononciations distinctes) :\n")
        for i, (son, nb, exemples) in enumerate(lignes[:n], start=1):
            texte += f"{i}. {son} : {nb} caractères, par exemple " + ", ".join(libelle(c) for c in exemples) + "\n"
        # on signale les syllabes ex aequo avec la dernière, pour ne pas cacher une égalité
        ex_aequo = [son for son, nb, _ in lignes[n:] if nb == lignes[n - 1][1]]
        if ex_aequo:
            texte += (f"Attention : {', '.join(ex_aequo)} ont aussi {lignes[n - 1][1]} caractères "
                      "(ex aequo avec le dernier ; l'ordre entre ex aequo est alphabétique).\n")
        texte += "Limite : une seule prononciation par caractère dans le fichier."
        return texte
    except Exception as e:
        return f"Erreur dans top_sons : {e}"


@mcp.tool()
def repartition_hsk() -> str:
    """Compte les caractères par niveau HSK (1 à 6) et ceux hors HSK.

    Returns:
        Le nombre et le pourcentage de caractères pour HSK 1 à HSK 6 et pour « Hors HSK ».
        Les niveaux sont ceux de l'ancien HSK (2010-2021, 6 niveaux), pas du nouveau HSK à 9 niveaux.
    """
    try:
        lignes = requete("""SELECT hsk_categorie, count(*) FROM hanzi
                            GROUP BY hsk_categorie, hsk_niveau ORDER BY hsk_niveau NULLS LAST""")
        total = sum(nb for _, nb in lignes)
        avec_niveau = sum(nb for cat, nb in lignes if cat != "Hors HSK")
        texte = f"Répartition des {total} caractères par niveau HSK ({avec_niveau} ont un niveau de 1 à 6) :\n"
        cumul = 0
        for categorie, nb in lignes:
            if categorie != "Hors HSK":
                cumul += nb
                texte += f"- {categorie} : {nb} caractères ({nb / total:.1%}), cumul {cumul}\n"
            else:
                texte += f"- {categorie} : {nb} caractères ({nb / total:.1%}), case vide dans le fichier d'origine\n"
        texte += ("Lecture : « Hors HSK » = caractère absent des niveaux 1 à 6 de ce fichier (ancien HSK), "
                  "pas une donnée perdue.")
        return texte
    except Exception as e:
        return f"Erreur dans repartition_hsk : {e}"


@mcp.tool()
def info_caractere(caractere: str) -> str:
    """Donne la fiche complète d'un caractère chinois.

    Args:
        caractere: un seul caractère chinois, copié tel quel (ex. "的", "妈"). Pas de pinyin ni de mot entier.

    Returns:
        Pinyin, définition, radical, nombre de traits, niveau HSK, rang de fréquence, numéro dans la liste
        standard de 2013, ou un message si le caractère n'est pas dans le fichier.
    """
    try:
        # NFC : une forme de compatibilité Unicode (ex. U+F995) devient le caractère standard (U+79CA)
        caractere = unicodedata.normalize("NFC", (caractere or "").strip())
        if len(caractere) != 1:
            return (f"Erreur : donnez un seul caractère chinois (reçu : {caractere!r}). "
                    "Pour un mot de plusieurs caractères, demandez la fiche de chaque caractère.")
        lignes = requete("""SELECT frequency_rank, pinyin, definition, radical, radical_num, traits_restants,
                                   stroke_count, hsk_categorie, general_standard_num
                            FROM hanzi WHERE caractere = ?""", [caractere])
        if not lignes:
            return (f"Le caractère « {caractere} » n'est pas dans HanziDB ({NB_CARACTERES} caractères). "
                    "Il peut être rare, traditionnel, ou ne pas être un caractère chinois.")
        rang, pinyin, definition, radical, num, restants, traits, hsk, gsn = lignes[0]
        # on ajoute l'effectif du niveau : l'agent n'a pas à l'estimer s'il en a besoin
        nb_niveau = requete("SELECT count(*) FROM hanzi WHERE hsk_categorie = ?", [hsk])[0][0]
        radical_txt = (f"{libelle_radical(radical, num)}, clé n°{num} de Kangxi, {restants} traits en plus du radical"
                       if radical else "non renseigné")
        return (
            f"Fiche du caractère {caractere} :\n"
            f"- pinyin : {pinyin or 'absent du fichier'}\n"
            f"- définition (anglais) : {definition or 'absente du fichier'}\n"
            f"- radical : {radical_txt}\n"
            f"- nombre de traits : {traits}\n"
            f"- niveau HSK : {hsk} ({nb_niveau} caractères du fichier sont dans cette catégorie)\n"
            f"- rang de fréquence : {rang} (rangs de 1 à {NB_MAX_RANG}, 1 = le plus fréquent)\n"
            f"- numéro dans la liste standard de 2013 : {gsn or 'absent de la liste'}"
        )
    except Exception as e:
        return f"Erreur dans info_caractere : {e}"


@mcp.tool()
def stats_par_hsk(colonne: str = "stroke_count") -> str:
    """Statistiques d'une colonne numérique par niveau HSK (médiane, quartiles, min, max, moyenne).

    Args:
        colonne: "frequency_rank" (rang de fréquence, petit = fréquent) ou "stroke_count" (nombre de traits).
            Aucune autre colonne n'est acceptée.

    Returns:
        Un tableau texte par niveau HSK (HSK 1 à 6 puis Hors HSK) avec le nombre de caractères utilisés.
    """
    try:
        if colonne not in STATS_PAR_HSK:
            return (f"Erreur : colonne « {colonne} » non autorisée. "
                    f"Colonnes possibles : {', '.join(STATS_PAR_HSK)}.")
        nom, sql = STATS_PAR_HSK[colonne]
        lignes = requete(sql)
        texte = f"{nom.capitalize()} par niveau HSK (n = nombre de caractères utilisés) :\n"
        for cat, nb, mini, q1, med, q3, maxi, moy in lignes:
            texte += (f"- {cat} : n={nb}, médiane={med:g}, quartiles {q1:g} à {q3:g}, "
                      f"min={mini}, max={maxi}, moyenne={moy:.1f}\n")
        if colonne == "frequency_rank":
            texte += "Lecture : un rang plus petit signifie un caractère plus fréquent."
        else:
            texte += "Lecture : moins de traits = caractère plus simple à écrire (au sens du nombre de traits)."
        texte += " Ce sont des corrélations, pas des causes."
        return texte
    except Exception as e:
        return f"Erreur dans stats_par_hsk : {e}"


if __name__ == "__main__":
    mcp.run()
