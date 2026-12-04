# Ton profil GitHub : comment ça marche et comment le publier

## 1. Ce qui rend le profil de zenitsu93 impressionnant

Ce n'est pas un README « classique » avec des badges shields.io. C'est **un petit moteur graphique** :

| Technique | Ce que ça apporte |
| --- | --- |
| **Tout est en SVG, aucun texte Markdown visible** (sauf un paragraphe) | Contrôle total de la mise en page, comme une page web |
| **Animations SMIL** (`<animate>`, `<animateTransform>`) dans les SVG | GitHub bloque JS et CSS, mais laisse jouer les animations SVG natives : terminal qui tape, compteurs qui défilent, faisceau lumineux autour du bouton |
| **Texte vectorisé** (fontTools transforme chaque lettre en tracé) | GitHub affiche les images via un proxy : les polices web ne chargent pas. En vectorisant, le rendu est identique pour tout le monde |
| **`<picture>` + `prefers-color-scheme`** | Une version claire et une version sombre de chaque section, GitHub choisit selon le thème du visiteur |
| **Données en YAML** (`outils.yml`, `mode-d-emploi.yml`) | On modifie une ligne de texte, pas du SVG |
| **GitHub Action planifiée** | Toutes les heures, un script Python relit l'API GitHub (GraphQL), redessine les chiffres et commit les images |
| **Une identité de marque cohérente** | Palette (marine + orange), une police (Inter), un monogramme : tout le profil semble « designé » |

## 2. Ce que j'ai construit pour toi (et en quoi c'est différent)

Un moteur écrit pour toi (pas une copie du sien), sur la même technique, avec une identité **ingénieur ML** :

- **Héros = un entraînement de modèle.** `python train.py --model=landry` : chaque *epoch* est un de tes domaines (data, vision/GANs, NLP, RAG/AWS), la barre se remplit et la **courbe de loss descend en direct**. Un petit réseau de neurones fait circuler des signaux en haut à droite.
- **Études de cas STAR** (tirées de ton document) : 6 cartes Situation / Action / Résultat, avec un chiffre clé, cliquables vers le dépôt correspondant. C'est la partie la plus utile pour un recruteur, et personne ne la présente comme ça.
- **Stack** en pastilles avec les logos officiels (Simple Icons, CC0).
- **Chiffres live** : contributions, commits, dépôts, plus longue série, **ta grille de contributions redessinée** à tes couleurs avec une vague animée, et la barre des langages.
- **Pied de page** « got data? let's talk. » sur un réseau de neurones animé.
- Polices : Space Grotesk (titres) + JetBrains Mono (terminal), licence OFL. Couleur d'accent : vert menthe `#2EE6A6`.

Tout se règle dans **`profile/profile.yml`** : nom, liens, epochs, à propos, cas STAR, stack.

## 3. À faire avant de publier

1. **Remplis les deux TODO** dans `profile/profile.yml` : ton URL LinkedIn et ton e-mail de contact.
2. **Relis les cartes STAR** : je les ai condensées depuis ton document. Les résultats de la carte « RoBERTa + Graph Transformer » étaient incomplets : ajoute un vrai chiffre (accuracy, F1…) si tu l'as, c'est ce qui accroche le plus.
3. Pas de chiffres inventés : `metric` doit rester vrai et vérifiable.

## 4. Publier

Ton dépôt de profil existe déjà : `LandryJoelYvesSEBEOGO/LandryJoelYvesSEBEOGO`. Copie dedans le contenu de ce dossier (sauf `preview.html`), puis :

```powershell
git add -A
git commit -m "New animated profile"
git push
```

Ensuite sur GitHub : **Settings > Actions > General > Workflow permissions > Read and write**, puis **Actions > Profile > Run workflow**. Les chiffres se mettent à jour toutes les 6 heures.

## 5. Le modifier en local

```powershell
pip install fonttools pyyaml
```

```powershell
python profile/engine/generate.py
```

Pour voir le rendu clair/sombre : `python -m http.server`, puis ouvrir `http://localhost:8000/preview.html`.

## 6. Idées pour aller plus loin

- Un **monogramme « LS »** animé et une palette déclinée sur LinkedIn et ton portfolio (même kit = même marque).
- Une carte **« currently training »** : le dernier dépôt mis à jour, lu depuis l'API.
- Une version **française** : change simplement les textes dans `profile.yml` (et les libellés dans `generate.py`).
