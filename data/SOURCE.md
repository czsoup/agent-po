# Source des données : HanziDB

## 1. Identification

| Élément              | Valeur                                                                         |
| ---------------------- | ------------------------------------------------------------------------------ |
| Nom                    | HanziDB - *List of simplified Chinese characters ordered by frequency rank* |
| Page Kaggle            | https://www.kaggle.com/datasets/ruddfawcett/hanzidb                            |
| Auteur du jeu Kaggle   | Rudd Fawcett                                                                   |
| Fichier                | `data/hanzidb.csv`                                                          |
| Date de récupération | 11.12.2026                                                                     |
| Licence affichée      | Database: Open Database et Contents: © Original Authors                       |

## 2. Colonnes


| Colonne d'origine        | Nom après nettoyage                                           | Description                                                                                                                                                         |
| ------------------------ | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `frequency_rank`       | `frequency_rank`                                             | rang de fréquence, 1 = caractère le plus fréquent selon la liste de Jun Da (Article d'où vient le dataset). Rangs 1 à 9 900.                                   |
| `charcter`            | `caractere`                                                  | le caractère chinois (simplifié)                                                                                                                                  |
| `pinyin`               | `pinyin`                                                     | prononciation des caractères "romanisé appelée "pinyin" avec accents de ton. <br />**une seule lecture par caractère**, aucun séparateur ; 1 case vide |
| —                       | `pinyin_sans_ton`                                            | pinyin sans les accents de ton, ü conservé                                                                                                                        |
| `definition`           | `definition`                                                 | définition en anglais, vide pour 1 310 caractères                                                                                                                |
| `radical`              | `radical`                                                    | radical de classement, toujours en forme pleine (艸 : 591 lignes, 艹 : 0) ; 214 valeurs distinctes ; vide pour 22 caractères                                       |
| `radical_code`         | `radical_code` (texte), `radical_num`, `traits_restants` | code composé du numéro du radical et du nombre de traits supplémentaires du caractère                                                                           |
| `stroke_count`         | `stroke_count`, `stroke_count_brut`                        | nombre de traits du caractère ; une valeur non entière : « 8 9 » (范)                                                                                          |
| `hsk_levl`            | `hsk_niveau`, `hsk_categorie`                              | niveau HSK 1 à 6 ; case vide = hors des niveaux 1 à 6 (catégorie « Hors HSK »)                                                                                 |
| `general_standard_num` | `general_standard_num` (texte)                               | numéro d'ordre du caractère dans la liste officielle chinoise des 8 105 caractères standard (2013) ; une valeur vide indique son absence de la liste             |

### 3. Transformations effectuées (notebook, section 4)

Le notebook écrit `data/hanzidb_propre.csv`, lu par le serveur MCP et par `viz.py`.

| Étape                                                                                                                                                                     | Effet                             |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------- |
| Renommage `charcter` à `caractere`, `hsk_levl` à `hsk_niveau`                                                                                                  | 2 colonnes                        |
| Suppression des lignes entièrement dupliquées (lignes 100 à 199 = rangs 1 à 100 répétés)                                                                            | 10 000 à 9 900 lignes           |
| Normalisation Unicode NFC de `caractere` (裏 U+F9E7 et 秊 U+F995 sont des formes de compatibilité) ; 裏 du rang 8 220 devient un doublon de 裏 du rang 7 432, supprimé | 9 900 → **9 899 lignes**   |
| `stroke_count` en entier (« 8 9 » → 8, valeur brute gardée)                                                                                                          | 1 valeur, la premiere             |
| HSK en catégorie ordonnée de HSK 1 à HSK 6 à Hors HSK                                                                                                                  | 2 662 avec niveau, 7 237 hors HSK |
| Pinyin : vérification NFC, casse, espaces ; ajout de `pinyin_sans_ton`                                                                                                  | 0 valeur modifiée                |
| `radical_code` découpé en `radical_num` et `traits_restants`                                                                                                       | 2 colonnes                        |
| Valeurs manquantes (pinyin, définition, radical) laissées vides, jamais inventées                                                                                       | —                                |

**Point technique :** à la relecture du CSV avec pandas, il faut `keep_default_na=False, na_values=[""]`, sinon la syllabe sans ton « nan » (nán) est lue comme une valeur manquante (DuckDB, lui, ne traite que la case vide comme manquante).

## 4. Vérifications auprès des sources (11.12.2026)

La page Kaggle ne décrit pas les colonnes. On a donc vérifié auprès du site d'origine et de la base Unihan d'Unicode, dont HanziDB reprend les données.

- **`general_standard_num`** : la fiche de chaque caractère sur http://hanzidb.org l'affiche comme « **General standard index number** » (ex. 的 : 1155), dans la rubrique « PRC's standard ». C'est donc bien le numéro du caractère dans la liste officielle de 2013.
- **`radical_code`** : HanziDB.org l'affiche à côté du radical (« Radical : 白 106.3 ») sans l'expliquer. Comparé au champ `kRSUnicode` de la base Unihan (format « numéro de radical Kangxi.traits restants », norme UAX #38), il est **identique pour 9 743 caractères sur 9 877 (98,6 %)**. Les 134 autres (ex. 成, 军, 电) ont un radical ou un compte différent dans HanziDB, sans explication trouvée.
- **`definition`** : identique au champ `kDefinition` d'Unihan (version 10.0, 2017) pour **8 537 définitions sur 8 589 (99,4 %)**. Les définitions coupées s'expliquent : Unihan écrit « (same as U+7FA3 羣) group, crowd… » pour 群, et le fichier s'arrête à « (same as » ; même chose pour 运 (« run; simplified form of 運 luck… »). **L'extraction a coupé chaque définition au premier caractère chinois rencontré.**
- **`pinyin`** : HanziDB.org donne plusieurs prononciations (的 : de, dì, dí), mais le fichier Kaggle n'en garde qu'une : la perte vient de l'extraction.

## 5. Limites de compréhension et de couverture

- **Période et périmètre :** caractères simplifiés du chinois moderne, classés selon la liste de Jun Da (données de 2004) ; niveaux de l'ancien HSK (2010-2021).
- **Une seule prononciation** par caractère : les caractères à lectures multiples (了 le/liǎo, 行 xíng/háng) ne sont comptés qu'une fois.
- **Biais du corpus de fréquence :** non documentés sur les pages consultées (taille, genres, période) : à approfondir.
- **Définitions** en anglais, absentes (1 310) ou coupées au premier caractère chinois lors de l'extraction (voir section 4) : rien n'est complété ni traduit.
- **Reste inexpliqué :** 134 caractères (1,4 %) dont le `radical_code` diffère d'Unicode ; la composition exacte du corpus de Jun Da.
- **Données personnelles :** aucune (le fichier décrit des caractères d'écriture).
