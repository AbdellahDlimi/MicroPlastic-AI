# Audit initial de SLoPP et SLoPP-E

La copie locale de `slopp-and-slopp-e.zip` correspond à l'original avec le SHA-256 `9b856add3c56dc892a42e119f4c411ef05e2e3112a069849923c22e2afb265c7`. L'audit lit l'archive directement. Elle contient 261 TXT, 261 fichiers instrumentaux L6S appariés par nom, deux fichiers SDBX, un inventaire XLSX et une notice PDF.

## Distribution des libellés de dossier

| Libellé d'origine | SLoPP | SLoPP-E | Total |
| --- | ---: | ---: | ---: |
| Acrylic | 10 | 3 | 13 |
| Acrylonitrile Butadiene Styrene | 10 | 1 | 11 |
| Cellulose Acetate | 4 | 3 | 7 |
| Cotton | 16 | 0 | 16 |
| Dyed Cellulose | 0 | 5 | 5 |
| Polyamide | 7 | 7 | 14 |
| Polybutylene Terephthalate | 0 | 1 | 1 |
| Polycarbonate | 7 | 2 | 9 |
| Polyester | 10 | 12 | 22 |
| Polyethylene | 24 | 26 | 50 |
| Polyethylene Terephthalate | 9 | 1 | 10 |
| Polyethylene Terephthalate-co-Polycarbonate | 0 | 1 | 1 |
| Polyethylene Vinyl Acetate | 5 | 0 | 5 |
| Polyethylene-co-Polypropylene | 0 | 3 | 3 |
| Polymethyl Methacrylate | 1 | 3 | 4 |
| Polypropylene | 17 | 21 | 38 |
| Polystyrene | 11 | 9 | 20 |
| Polystyrene-co-Polyvinyl Chloride | 0 | 1 | 1 |
| Polysulfone | 0 | 1 | 1 |
| Polyurethane | 6 | 6 | 12 |
| Polyvinyl Chloride | 11 | 3 | 14 |
| Rubber | 0 | 4 | 4 |
| **Total** | **148** | **113** | **261** |

Les 22 libellés incluent du coton, de la cellulose teinte et des copolymères. Quatre libellés ont un seul spectre. Ces effectifs contraignent une séparation stratifiée et le nombre de plis de validation.

## Contrôles spectraux

Les 261 TXT sont lisibles et contiennent deux colonnes séparées par tabulation, sans en-tête. Toutes les valeurs lues sont finies. Chaque axe est strictement croissant et chaque vecteur d'intensité varie. L'audit observe 710 à 1 846 points par spectre, 24 grilles distinctes et une couverture commune de **202,587 à 1 998,27 cm⁻¹**. Une intensité négative apparaît dans 51 spectres. Aucun doublon binaire ou numérique exact n'a été détecté. Des mesures d'un même matériau ou objet peuvent toutefois rester très proches.

## Rapprochement avec l'inventaire Excel

Le rapprochement utilise le couple bibliothèque et `Library ID`, avec harmonisation de la casse et des espaces de l'identifiant. Il établit 257 correspondances sur 261. Les quatre cas non résolus sont dans SLoPP.

| Nom du TXT sans extension | Entrée Excel possiblement liée |
| --- | --- |
| Acrylonitrile Butadiene Styrene 3. Light Blue LEGO | Acrylonitrile Butadiene Styrene 4. Light Blue LEGO |
| Cellulose Acetate 1. Red Sphere | Cellulose Acetate 1. Red Microsphere |
| Polyethylene 7. Clear Cling Wrap | Polyethylene 9. Clear Cling Wrap |
| Polyethylene 9. White Grocery Bag | Polyethylene 7. White Grocery Bag |

Ces rapprochements possibles restent à confirmer. La colonne `Polymer` emploie des formes différentes entre bibliothèques, par exemple `Polyethylene` et `PE`. Certains dossiers regroupent plusieurs libellés Excel, par exemple `Dyed Cellulose` contient `Cellulose` et `Modal`, et `Rubber` contient notamment `Tall Oil Rosin`. Le tableau des effectifs reprend les libellés de dossier. La définition des classes cibles et des groupes d'échantillons pour le futur découpage reste à valider.
