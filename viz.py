"""Visualisations Plotly du projet HanziDB et tool local make_dashboard (LangChain).

Les fonctions fig_* sont réutilisées par le notebook et par app.py ;
make_dashboard assemble les quatre analyses dans un seul fichier assets/dashboard.html.
"""
import os

import pandas as pd
import plotly.graph_objects as go
from langchain_core.tools import tool
from plotly.subplots import make_subplots

DOSSIER = os.path.dirname(os.path.abspath(__file__))
CSV_PROPRE = os.path.join(DOSSIER, "data", "hanzidb_propre.csv")
DASHBOARD_PATH = os.path.join(DOSSIER, "assets", "dashboard.html")

ORDRE_HSK = ["HSK 1", "HSK 2", "HSK 3", "HSK 4", "HSK 5", "HSK 6", "Hors HSK"]
BLEU = "#257de0"      # série principale
ORANGE = "#f47230"    # série de comparaison
GRIS = "#9c9c9c"      # « Hors HSK » : ce n'est pas un niveau, on le met en retrait
POLICE = "PingFang SC, Hiragino Sans GB, Noto Sans CJK SC, Microsoft YaHei, Arial, sans-serif"


def charger_donnees() -> pd.DataFrame:
    """Lit le CSV nettoyé par le notebook (section 4)."""
    if not os.path.exists(CSV_PROPRE):
        raise FileNotFoundError(f"{CSV_PROPRE} introuvable : exécutez la section 4 du notebook.")
    # seule la case vide est une valeur manquante : sinon pandas lit la syllabe « nan » (nán sans ton) comme NaN
    return pd.read_csv(CSV_PROPRE, keep_default_na=False, na_values=[""],
                       dtype={"general_standard_num": "string", "radical_code": "string"})


def sens_court(definition) -> str:
    """Premier sens de la définition anglaise (vide si absente)."""
    if pd.isna(definition):
        return ""
    return str(definition).split(";")[0].split(",")[0].strip()[:25]


def libelle_radical(df: pd.DataFrame, radical: str, numero) -> str:
    """« 艸 cǎo · grass » si le radical a sa propre ligne, sinon « 糸 (radical n°120) » sans inventer de sens."""
    ligne = df[df["caractere"] == radical]
    if ligne.empty:
        return f"{radical} (radical n°{int(numero)})"
    pinyin, sens = ligne.iloc[0]["pinyin"], sens_court(ligne.iloc[0]["definition"])
    return " · ".join([radical] + [m for m in (pinyin, sens) if isinstance(m, str) and m])


def compter_radicaux(df: pd.DataFrame, parmi_les_plus_frequents: int = 0, n: int = 10) -> pd.DataFrame:
    """Nombre de caractères par radical, sur tout le fichier (0) ou sur les N premiers rangs."""
    base = df if not parmi_les_plus_frequents else df[df["frequency_rank"] <= parmi_les_plus_frequents]
    base = base.dropna(subset=["radical"])
    top = (base.groupby("radical")
               .agg(nb=("caractere", "size"), numero=("radical_num", "first"))
               .sort_values(["nb", "radical"], ascending=[False, True]).head(n).reset_index())
    top["part"] = top["nb"] / len(base)
    top["libelle"] = [libelle_radical(df, r, num) for r, num in zip(top["radical"], top["numero"])]
    top["exemples"] = [", ".join(base[base["radical"] == r].nsmallest(3, "frequency_rank")["caractere"])
                       for r in top["radical"]]
    top.attrs["total"] = len(base)
    return top


def compter_sons(df: pd.DataFrame, avec_ton: bool = True, n: int = 5) -> pd.DataFrame:
    """Nombre de caractères par prononciation, avec ou sans le ton, et trois exemples fréquents."""
    colonne = "pinyin" if avec_ton else "pinyin_sans_ton"
    base = df.dropna(subset=[colonne])
    tous = (base.groupby(colonne).size().rename("nb").reset_index()
                .sort_values(["nb", colonne], ascending=[False, True]))
    top = tous.head(n).rename(columns={colonne: "son"})
    # syllabes ex aequo avec la dernière affichée : on les signale au lieu de les cacher
    ex_aequo = tous.iloc[n:].loc[lambda t: t["nb"] == top["nb"].iloc[-1], colonne].tolist()
    top["exemples"] = [
        "<br>".join(f"{r.caractere} {r.pinyin} · {sens_court(r.definition) or 'sens absent'}"
                    for r in base[base[colonne] == s].nsmallest(3, "frequency_rank").itertuples())
        for s in top["son"]]
    top.attrs["total"], top.attrs["distinctes"] = len(base), base[colonne].nunique()
    top.attrs["note"] = (f" — {', '.join(ex_aequo)} : aussi {top['nb'].iloc[-1]}, à égalité avec la {n}e place"
                         if ex_aequo else "")
    return top


def compter_hsk(df: pd.DataFrame) -> pd.DataFrame:
    """Nombre de caractères par niveau HSK, dans l'ordre HSK 1 → HSK 6 → Hors HSK."""
    comptes = df["hsk_categorie"].value_counts().reindex(ORDRE_HSK, fill_value=0)
    return pd.DataFrame({"niveau": comptes.index, "nb": comptes.values, "part": comptes.values / len(df)})


# --- traces : construites une fois, placées soit dans une figure seule, soit dans le dashboard ---

def barres_radicaux(top: pd.DataFrame, couleur: str, nom: str) -> go.Bar:
    # barres horizontales : les libellés chinois + pinyin + sens restent lisibles
    return go.Bar(x=top["nb"], y=top["libelle"], orientation="h", marker_color=couleur, name=nom,
                  text=top["nb"], textposition="outside", cliponaxis=False,
                  customdata=list(zip(top["part"] * 100, top["exemples"])),
                  hovertemplate="%{y}<br>%{x} caractères (%{customdata[0]:.1f} %)"
                                "<br>exemples fréquents : %{customdata[1]}<extra></extra>")


def barres_sons(top: pd.DataFrame, couleur: str, nom: str) -> go.Bar:
    return go.Bar(x=top["son"], y=top["nb"], marker_color=couleur, name=nom,
                  text=top["nb"], textposition="outside", cliponaxis=False, customdata=top["exemples"],
                  hovertemplate="<b>%{x}</b> : %{y} caractères<br>%{customdata}<extra></extra>")


def barres_hsk(comptes: pd.DataFrame) -> go.Bar:
    couleurs = [GRIS if n == "Hors HSK" else BLEU for n in comptes["niveau"]]
    return go.Bar(x=comptes["niveau"], y=comptes["nb"], marker_color=couleurs, name="caractères",
                  text=[f"{nb} ({p:.1%})" for nb, p in zip(comptes["nb"], comptes["part"])],
                  textposition="outside", cliponaxis=False,
                  hovertemplate="%{x} : %{y} caractères<extra></extra>")


def boites_hsk(df: pd.DataFrame, colonne: str) -> list[go.Box]:
    # une boîte par niveau, couleur fixe par niveau (Hors HSK en gris)
    return [go.Box(y=df.loc[df["hsk_categorie"] == niveau, colonne], name=niveau, boxpoints=False,
                   marker_color=GRIS if niveau == "Hors HSK" else BLEU, line_width=1.5, showlegend=False)
            for niveau in ORDRE_HSK]


def mise_en_page(fig: go.Figure, titre: str, hauteur: int) -> go.Figure:
    fig.update_layout(title=dict(text=titre, x=0.01), height=hauteur, template="plotly_white",
                      font=dict(family=POLICE, size=13), showlegend=False, bargap=0.25,
                      margin=dict(l=20, r=40, t=90, b=40))
    return fig


# --- figures seules : utilisées par le notebook et par app.py ---

def fig_radicaux(df: pd.DataFrame, parmi_les_plus_frequents: int = 500) -> go.Figure:
    """Question 1 : top 10 des radicaux, tous les caractères vs les N plus fréquents."""
    tous, frequents = compter_radicaux(df), compter_radicaux(df, parmi_les_plus_frequents)
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.22, subplot_titles=(
        f"Tous les caractères ({tous.attrs['total']})",
        f"Les {parmi_les_plus_frequents} caractères les plus fréquents"))
    fig.add_trace(barres_radicaux(tous, BLEU, "tous"), 1, 1)
    fig.add_trace(barres_radicaux(frequents, ORANGE, f"top {parmi_les_plus_frequents}"), 1, 2)
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(title_text="nombre de caractères")
    return mise_en_page(fig, "Q1 — Les 10 radicaux qui regroupent le plus de caractères", 480)


def fig_sons(df: pd.DataFrame, n: int = 5) -> go.Figure:
    """Question 2 : top des prononciations partagées, avec puis sans le ton."""
    avec, sans = compter_sons(df, True, n), compter_sons(df, False, n)
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.12, subplot_titles=(
        f"Tons compris ({avec.attrs['distinctes']} prononciations distinctes){avec.attrs['note']}",
        f"Sans les tons ({sans.attrs['distinctes']} prononciations distinctes){sans.attrs['note']}"))
    fig.add_trace(barres_sons(avec, BLEU, "avec ton"), 1, 1)
    fig.add_trace(barres_sons(sans, ORANGE, "sans ton"), 1, 2)
    fig.update_xaxes(title_text="syllabe en pinyin")
    fig.update_yaxes(title_text="nombre de caractères")
    return mise_en_page(fig, f"Q2 — Les {n} prononciations partagées par le plus de caractères", 440)


def fig_hsk(df: pd.DataFrame) -> go.Figure:
    """Question 3 : nombre de caractères par niveau HSK."""
    fig = go.Figure(barres_hsk(compter_hsk(df)))
    fig.update_xaxes(title_text="niveau HSK (ancien HSK, 2010-2021)")
    fig.update_yaxes(title_text="nombre de caractères")
    return mise_en_page(fig, f"Q3 — Répartition des {len(df)} caractères par niveau HSK", 420)


def fig_hsk_boites(df: pd.DataFrame) -> go.Figure:
    """Question 4 : rang de fréquence et nombre de traits par niveau HSK (deux graphiques, deux axes séparés)."""
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.1, subplot_titles=(
        "Rang de fréquence (1 = le plus fréquent)", "Nombre de traits"))
    for boite in boites_hsk(df, "frequency_rank"):
        fig.add_trace(boite, 1, 1)
    for boite in boites_hsk(df, "stroke_count"):
        fig.add_trace(boite, 1, 2)
    fig.update_yaxes(title_text="rang de fréquence", row=1, col=1)
    fig.update_yaxes(title_text="traits", row=1, col=2)
    fig.update_xaxes(title_text="niveau HSK")
    return mise_en_page(fig, "Q4 (complémentaire) — Fréquence et nombre de traits par niveau HSK", 460)


@tool
def make_dashboard(parmi_les_plus_frequents: int = 500, n_sons: int = 5) -> str:
    """Crée le dashboard HTML des quatre analyses HanziDB (radicaux, prononciations, niveaux HSK, fréquence et traits).

    À appeler uniquement quand l'utilisateur demande un graphique, un dashboard ou une visualisation.

    Args:
        parmi_les_plus_frequents: nombre de caractères les plus fréquents pour le 2e graphique des radicaux (50 à 5000, 500 par défaut).
        n_sons: nombre de prononciations affichées (3 à 10, 5 par défaut).

    Returns:
        Le chemin du fichier assets/dashboard.html, un résumé chiffré de chaque graphique et les limites.
    """
    try:
        parmi = max(50, min(int(parmi_les_plus_frequents), 5000))
        n_sons = max(3, min(int(n_sons), 10))
        df = charger_donnees()
        tous, frequents = compter_radicaux(df), compter_radicaux(df, parmi)
        avec, sans = compter_sons(df, True, n_sons), compter_sons(df, False, n_sons)
        hsk = compter_hsk(df)

        fig = make_subplots(
            rows=4, cols=2, vertical_spacing=0.08, horizontal_spacing=0.2,
            specs=[[{}, {}], [{}, {}], [{"colspan": 2}, None], [{}, {}]],
            subplot_titles=(
                "Q1 · Radicaux : tous les caractères", f"Q1 · Radicaux : les {parmi} plus fréquents",
                "Q2 · Prononciations partagées, tons compris" + avec.attrs["note"],
                "Q2 · Prononciations partagées, sans les tons" + sans.attrs["note"],
                "Q3 · Nombre de caractères par niveau HSK",
                "Q4 · Rang de fréquence par niveau HSK", "Q4 · Nombre de traits par niveau HSK"))
        fig.add_trace(barres_radicaux(tous, BLEU, "tous"), 1, 1)
        fig.add_trace(barres_radicaux(frequents, ORANGE, f"top {parmi}"), 1, 2)
        fig.add_trace(barres_sons(avec, BLEU, "avec ton"), 2, 1)
        fig.add_trace(barres_sons(sans, ORANGE, "sans ton"), 2, 2)
        fig.add_trace(barres_hsk(hsk), 3, 1)
        for boite in boites_hsk(df, "frequency_rank"):
            fig.add_trace(boite, 4, 1)
        for boite in boites_hsk(df, "stroke_count"):
            fig.add_trace(boite, 4, 2)

        # axes nommés, radicaux du plus grand au plus petit (de haut en bas)
        for col in (1, 2):
            fig.update_yaxes(autorange="reversed", row=1, col=col)
            fig.update_xaxes(title_text="nombre de caractères", row=1, col=col)
            fig.update_xaxes(title_text="syllabe (pinyin)", row=2, col=col)
            fig.update_yaxes(title_text="nombre de caractères", row=2, col=col)
            fig.update_xaxes(title_text="niveau HSK", row=4, col=col)
        fig.update_xaxes(title_text="niveau HSK (ancien HSK 2010-2021)", row=3, col=1)
        fig.update_yaxes(title_text="nombre de caractères", row=3, col=1)
        fig.update_yaxes(title_text="rang (1 = le plus fréquent)", row=4, col=1)
        fig.update_yaxes(title_text="nombre de traits", row=4, col=2)
        mise_en_page(fig, f"HanziDB — {len(df)} caractères chinois : radicaux, prononciations, niveaux HSK", 1900)

        os.makedirs(os.path.dirname(DASHBOARD_PATH), exist_ok=True)
        # plotly.js inclus dans le fichier : le dashboard s'ouvre sans connexion internet
        fig.write_html(DASHBOARD_PATH, include_plotlyjs=True, full_html=True)

        medianes = df.groupby("hsk_categorie", observed=True)[["frequency_rank", "stroke_count"]].median()
        lignes = [
            # chemin relatif au projet : la réponse ne dépend pas de la machine
            f"Dashboard enregistré : {os.path.relpath(DASHBOARD_PATH, DOSSIER)}",
            f"Q1 radicaux : 1er sur tous les caractères = {tous.iloc[0]['libelle']} ({tous.iloc[0]['nb']} caractères "
            f"sur {tous.attrs['total']}) ; 1er parmi les {parmi} plus fréquents = {frequents.iloc[0]['libelle']} "
            f"({frequents.iloc[0]['nb']}).",
            f"Q2 prononciations : 1re avec ton {avec.iloc[0]['son']} ({avec.iloc[0]['nb']} caractères), "
            f"1re sans ton {sans.iloc[0]['son']} ({sans.iloc[0]['nb']}) ; {avec.attrs['distinctes']} prononciations "
            f"distinctes avec ton, {sans.attrs['distinctes']} sans.",
        ]
        if avec.attrs["note"]:
            # on écrit l'égalité en clair pour que l'agent ne la confonde pas avec la 1re place
            lignes.append(f"Égalité avec ton (place {n_sons}, {avec.iloc[-1]['son']}) : {avec.attrs['note'][3:]}.")
        lignes += [
            "Q3 HSK : " + ", ".join(f"{r.niveau} {r.nb}" for r in hsk.itertuples()) + ".",
            f"Q4 médianes (rang / traits) : HSK 1 {medianes.loc['HSK 1', 'frequency_rank']:g} / "
            f"{medianes.loc['HSK 1', 'stroke_count']:g}, HSK 6 {medianes.loc['HSK 6', 'frequency_rank']:g} / "
            f"{medianes.loc['HSK 6', 'stroke_count']:g}, Hors HSK {medianes.loc['Hors HSK', 'frequency_rank']:g} / "
            f"{medianes.loc['Hors HSK', 'stroke_count']:g}.",
            "Limites : comptage de caractères (pas de fréquence pondérée), une seule prononciation par caractère, "
            "niveaux de l'ancien HSK.",
        ]
        return "\n".join(lignes)
    except Exception as e:
        return f"Erreur dans make_dashboard : {e}"
