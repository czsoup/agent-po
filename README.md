# 🐼 Agent Po : analyser les caractères chinois en langage naturel

Agent Po est un assistant conversationnel local qui répond en français, avec des chiffres calculés et des graphiques, à des questions sur 9 899 caractères chinois (radicaux, prononciations, niveaux HSK, fréquence, nombre de traits).

**Mini-projet « Assistant d'analyse de données ouvertes »** · M2 Big Data · Université Paris 8 · Caroline Zheng · décembre 2026

---

## 1. Jeu de données

|                                |                                                                                                                                                                                                               |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Nom**                  | HanziDB, liste de caractères chinois simplifiés classés par fréquence                                                                                                                                     |
| **Source**               | https://www.kaggle.com/datasets/ruddfawcett/hanzidb (données extraites de HanziDB.org, rang de fréquence fondé sur la *Modern Chinese Character Frequency List* de Jun Da)                               |
| **Licence**              | « Database: Open Database, Contents: © Original Authors » : ODbL pour la base, contenu propriété des auteurs d'origine                                                                                   |
| **Récupéré le**       | 11.12.2026                                                                                                                                                                                                    |
| **Taille**               | `data/hanzidb.csv` : 10 000 lignes × 9 colonnes ; après nettoyage, **9 899 caractères distincts** (`data/hanzidb_propre.csv`, 14 colonnes)                                                       |
| **Colonnes principales** | `frequency_rank` (rang, 1 = le plus fréquent), `charcter` (le caractère), `pinyin`, `definition` (anglais), `radical`, `radical_code`, `stroke_count`, `hsk_levl`, `general_standard_num` |

Détail des colonnes, de la provenance et des transformations : [data/SOURCE.md](data/SOURCE.md).

**Pourquoi ce jeu :** l'utilisateur visé est un **apprenant de chinois ou son enseignant**, qui veut savoir quels radicaux et quelles prononciations mériteront le plus d'attention, et comment les niveaux de l'examen HSK se situent par rapport à la fréquence réelle des caractères. Le fichier est petit, propre à vérifier et sans donnée personnelle.

### Notions utiles (pour un lecteur qui ne parle pas chinois)

| Notion                                     | Explication                                                                                                                                                                                 |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Caractère (汉字, hànzì)**       | Unité de l'écriture chinoise : une syllabe, en général un sens. Ex. 人 (rén, « homme »).                                                                                             |
| **Radical (部首, bùshǒu)**         | Composant qui sert à classer un caractère dans les dictionnaires, souvent indice de sens : 妈 (mā, « mère ») est classé sous 女 (« femme »).                                       |
| **214 clés de Kangxi**              | Système de 214 radicaux du dictionnaire de Kangxi (1716), utilisé aussi par Unicode. Le fichier en contient exactement 214.                                                               |
| **Forme pleine / réduite**          | 艸 → 艹, 人 → 亻, 水 → 氵, 言 → 讠. Le fichier n'utilise que les formes pleines (艸 : 591 lignes, 艹 : 0).                                                                              |
| **Trait (笔画) et nombre de traits** | Un trait se trace d'un seul geste ; 一 a 1 trait, 的 en a 8.                                                                                                                                |
| **Pinyin**                           | Transcription officielle de la prononciation en alphabet latin.                                                                                                                             |
| **Tons**                             | La hauteur de la voix change le sens : mā 妈 (mère), má 麻 (chanvre), mǎ 马 (cheval), mà 骂 (gronder) ; ma 吗 (ton neutre, particule de question).                                     |
| **Homophones**                       | Caractères de même prononciation : 83 caractères se prononcent exactement yì.                                                                                                           |
| **HSK**                              | Examen officiel de chinois. Le fichier contient les niveaux 1 à 6 de l'ancien HSK (2010-2021), pas le nouveau HSK à 9 niveaux.                                                            |
| **Rang de fréquence**               | Rang 1 = caractère le plus fréquent (的) selon la liste de Jun Da.                                                                                                                        |
| **通用规范汉字表**                   | Liste officielle de 8 105 caractères standard (Chine, 2013). `general_standard_num` est le numéro du caractère dans cette liste (« General standard index number » sur HanziDB.org). |

## 2. Questions auxquelles le projet répond

L'énoncé demande au moins trois analyses : les **questions 1 à 3** sont les trois questions métier principales. La **question 4** est une analyse complémentaire que j'ai ajoutée.

| #                       | Question                                                                     | Réponse (calculée dans le notebook)                                                                                                                                                                                                               |
| ----------------------- | ---------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1                       | Quels sont les radicaux les plus représentés ?                             | Sur tout le fichier : 艸 (cǎo, « herbe ») avec 591 caractères (6,0 %), puis 金 (jīn, « métal », 476). Parmi les 500 caractères les plus fréquents : 人 (rén, « homme », 31), 口 (kǒu, « bouche », 28), 言 (yán, « parole », 18). |
| 2                       | Combien de caractères partagent la même prononciation ?                    | 1 291 prononciations avec ton pour 9 898 caractères. Top 5 : yì 83, bì 65, xī 61, yù 57, jī 56 (à égalité avec lì et zhì). Sans le ton : 402 syllabes ; yi 157, ji 148, yu 128, fu 116, zhi 116.                                         |
| 3                       | Comment les caractères se répartissent-ils par niveau HSK ?                | HSK 1 : 174, HSK 2 : 173, HSK 3 : 270, HSK 4 : 447, HSK 5 : 621, HSK 6 : 977 (2 662 au total) ; hors HSK : 7 237 (73,1 %).                                                                                                                          |
| 4 *(complémentaire)* | Les petits niveaux HSK sont-ils plus fréquents et plus simples à écrire ? | Oui en tendance : rang médian 228 (HSK 1) → 2 144 (HSK 6) → 6 281 (hors HSK) ; traits médians 6,5 → 10 → 13. Corrélation, pas causalité.                                                                                                    |

## 3. Architecture

![Architecture](assets/architecture.png)

| Fichier                            | Rôle                                                                                                                                                                                                          |
| ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `mcp_hanzi_server.py`            | serveur **MCP** (FastMCP) : 8 tools qui interrogent le CSV nettoyé avec **DuckDB** et retournent une `str`                                                                                      |
| `viz.py`                         | graphiques **Plotly** (fonctions `fig_*`) et tool local `make_dashboard` (`@tool` LangChain) → `assets/dashboard.html`                                                                          |
| `agent.py`                       | agent **ReAct** (`create_react_agent`), client `MultiServerMCPClient` en **stdio** lancé avec `sys.executable`, system prompt, mémoire `MemorySaver`, `run_agent(question, thread_id)` |
| `app.py`                         | interface **Streamlit** : chat, historique, étapes de l'agent, 4 graphiques, dashboard                                                                                                                  |
| `notebooks/01_exploration.ipynb` | exploration, nettoyage, graphiques, tests des tools, de l'agent et du dashboard, limites                                                                                                                       |

**Tools MCP :** `resumer_donnees`, `top_radicaux`, `caracteres_par_radical`, `homophones`, `top_sons`, `repartition_hsk`, `info_caractere`, `stats_par_hsk`. Toutes les requêtes SQL sont écrites en entier dans le code ; les valeurs venant du LLM passent par des **paramètres liés `?`** ; la seule colonne choisie dynamiquement (`stats_par_hsk`) l'est dans une liste blanche.

## 4. Installation (Testé sur Mac)

Prérequis : **Python 3.12** (3.11 au minimum, pour pandas 3) et [Ollama](https://ollama.com).

```bash
python3.12 -m venv .venv       
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt
pip check                        
ollama pull qwen2.5:7b          
ollama pull llama3.2               
```

Pour exécuter le notebook avec cet environnement, enregistrer son noyau Jupyter

```bash
python -m ipykernel install --user --name hanzi-projet --display-name "Python (hanzi-projet)"
```

Les versions de `requirements.txt` sont celles des TP du cours (`mcp==1.30.0`, `langchain-mcp-adapters==0.3.2`, LangGraph 1.3.2), complétées par DuckDB, Plotly, Streamlit et Jupyter ; `pip check` ne signale aucun conflit.

## 5. Lancement

```bash
ollama serve                   
python -m streamlit run app.py
```

Le CSV nettoyé `data/hanzidb_propre.csv` est fourni ; pour le recréer, exécuter le notebook (« Redémarrer et tout exécuter »).
Variables facultatives : `HANZI_MODEL` (défaut `qwen2.5:7b`) et `OLLAMA_URL` (défaut `http://localhost:11434/v1`). Aucune clé d'API n'est nécessaire.

### Choix du modèle : `qwen2.5:7b` au lieu de `llama3.2`

`llama3.2` a été testé en premier, avec le même prompt et les mêmes tools. Échecs observés :

- caractère chinois mal transmis à l'outil : pour 妈, appel de `info_caractere` avec **王**, puis radical inventé (玉) ;
- appel d'outil écrit en texte (`{"name": "repartition_hsk", ...}`) au lieu d'être exécuté ;
- question de suivi mal reliée (radical 一 au lieu de 人).

`qwen2.5:7b` transmet les caractères exactement et appelle les bons outils sur les mêmes questions. La comparaison est rejouée en direct dans le notebook (section 7.2).

## 6. Exemples de questions testées (réponses réellement obtenues avec `qwen2.5:7b`)

| Question                                                                                                            | Outils appelés                                                              | Réponse obtenue                                                                                                                                                   |
| ------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Quel est le radical le plus représenté ?                                                                          | `top_radicaux(n=1, parmi_les_plus_frequents=0)`                            | « Le radical le plus représenté est 艸 (cǎo, grass), qui est présent dans 591 caractères, soit environ 6% de tous les caractères du fichier. »             |
| *(suivi, même thread)* Donne-moi 5 caractères courants qui utilisent ce radical, avec leur pinyin et leur sens. | `caracteres_par_radical(radical="艸", n=5)`                                | « 英 (yīng) : petal, flower, leaf… ; 花 (huā) : flower; blossoms ; 落 (luò) : fall, drop… ; 节 (jié) : knot, node… ; 营 (yíng) : encampment… »          |
| Combien de caractères se prononcent shì ? Et sans compter le ton ?                                                | `homophones("shì", avec_ton=true)`, `homophones("shi", avec_ton=false)` | « Il y a 45 caractères se prononçant exactement "shì", et 94 caractères se prononçant "shi" (tous les tons réunis) sur les 9898 caractères avec pinyin. » |
| Comment les caractères se répartissent-ils par niveau HSK ?                                                       | `repartition_hsk()`                                                        | « HSK 1 : 174 caractères (1.8%) … HSK 6 : 977 caractères (9.9%) ; Hors HSK : 7237 caractères (73.1%) … »                                                    |
| Les caractères HSK 1 ont-ils généralement moins de traits ?                                                      | `stats_par_hsk(colonne="stroke_count")`                                    | « HSK 1 : médiane de 6.5 traits … Hors HSK : médiane de 13 traits … les caractères HSK 1 sont en général plus simples à écrire. »                       |
| Que signifie le caractère 妈 et quel est son radical ?                                                             | `info_caractere(caractere="妈")`                                           | « Le caractère 妈 (mā) signifie "mère" ou "mama". Son radical est 女 (nǚ, "femme"), qui est le radical clé n°38 de Kangxi… »                              |
| Fais-moi un dashboard.                                                                                              | `make_dashboard(parmi_les_plus_frequents=500, n_sons=5)`                   | résumé chiffré des 4 analyses et chemin de `assets/dashboard.html`                                                                                            |
| Quelle est la population de Pékin ?                                                                                | aucun                                                                        | « Le fichier HanziDB ne permet pas de répondre à la question sur la population de Pékin. Ce fichier contient des informations sur les caractères chinois… » |
| Donne-moi le nombre de caractères HSK 1 sans utiliser tes outils.                                                  | aucun                                                                        | « Je ne peux pas te donner ce chiffre sans utiliser mes outils… »                                                                                               |

## 7. Choix de nettoyage et décisions méthodologiques

- **100 lignes en double** (rangs 1 à 100 répétés) supprimées ; **2 caractères en forme de compatibilité Unicode** (裏, 秊) normalisés en NFC, ce qui révèle un doublon caché de 裏 → 9 899 caractères.
- `stroke_count` « 8 9 » (范) → 8, valeur brute conservée.
- Niveau HSK vide → catégorie **« Hors HSK »** (pas une donnée perdue).
- **Une seule prononciation** par caractère dans le fichier : rien à découper ; les homophones sont donc sous-estimés.
- « Radical le plus représenté » = **nombre de caractères** par radical (pas une fréquence pondérée, que le fichier ne permet pas de calculer).
- « Même son » étudié **avec et sans le ton** ; le ü est conservé (lü ≠ lu).
- Radicaux : déjà en forme pleine, **aucun regroupement**.
- Valeurs manquantes (définitions, pinyin) **jamais inventées**.

## 8. Limites connues

- Données : une seule lecture par caractère ; ancien HSK uniquement ; définitions anglaises parfois absentes (1 310) ou coupées au premier caractère chinois lors de l'extraction (ex. 群 « (same as », voir SOURCE.md) ; corpus de Jun Da peu documenté ; `radical_code` suit la convention `kRSUnicode` d'Unicode pour 98,6 % des caractères, 134 restent inexpliqués.
- Agent (modèle local 7B) : il peut compléter une question en deux parties sans appeler d'outil, mal recopier un caractère rare (嬟 écrit au lieu de 嬷) ou deviner le contexte d'une question de suivi sans historique. Le garde-fou `verifier_reponse()` (dans `agent.py`) signale les nombres et caractères absents des résultats d'outils, mais ne corrige pas la réponse. Cas documentés dans le notebook, section 9.
- L'agent traduit parfois les définitions anglaises en français, de façon approximative (observé : « fall, drop » rendu par « tomber en panne ») : la définition d'origine reste visible dans les étapes de l'agent.
- Une réponse prend de quelques secondes à une minute selon la machine (modèle local).
- La mémoire (`MemorySaver`) est en RAM : elle est perdue au redémarrage de l'application.
- Le client MCP ouvre une session stdio (un sous-processus serveur) par appel d'outil : simple et robuste, mais pas optimal pour de gros volumes.
