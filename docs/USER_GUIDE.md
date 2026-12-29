# Guide Utilisateur — Feedback Intelligence Platform (PulseRH)

Ce guide explique comment utiliser **PulseRH** selon votre rôle : **Employé**, **Responsable RH** ou **Administrateur**.

> **Périmètre important :** PulseRH est dédié exclusivement à **l'amélioration collective et au climat interne**. Il ne s'agit **pas** d'un outil de suivi individuel (aucune gestion de paie, présence, congés, recrutement ou évaluation de performance).

---

## 1. Premiers pas (tous les rôles)

### Se connecter
1. Ouvrez l'application (par défaut [http://127.0.0.1:8000](http://127.0.0.1:8000) ou le port affiché au démarrage, ex. `8010`).
2. Saisissez votre identifiant et mot de passe. *(En mode démonstration `DEMO_MODE=True` uniquement, un panneau **Pré-remplir en un clic** est affiché à droite pour les comptes suivants ; il est masqué en production `DEMO_MODE=False`)* :
   - **Administrateur** : `admin` / `Admin1234!` (`ADM-001`)
   - **Responsable RH** : `rh` / `Rh123456!` (`RH-001`)
   - **Employé** : `employe` / `Employe123!` (`EMP-042`)
3. Cliquez sur **Se connecter**.

### Interface commune
- **Bouton Clair / Sombre** (en haut à droite, icône unique) :
  - Mode clair (**Precision Light**) : affiche l'icône **Lune** pour passer en mode sombre.
  - Mode sombre (**Obsidian Dark**) : affiche l'icône **Soleil** pour repasser en mode clair.
  - Votre choix est mémorisé automatiquement (`localStorage`) et met à jour le logo PulseRH (`pulserh-logo.png` en mode clair, `pulserh-logo-dark.png` en mode sombre) et les 6 graphiques.
- **Barre de recherche globale** (en haut) : tapez un mot-clé même **sans accent** (`teletravail`), avec une **petite faute de frappe** (`télétavail`), ou un **identifiant direct** (`FB-042`).
- **Menu latéral responsive** : s'affiche en permanence sur grand écran (`≥ 1024 px`) et se replie derrière le bouton **☰** sur mobile et tablette.
- **Bouton `+ Nouvelle suggestion`** : accessible depuis n'importe quelle page.
- **Modifier son mot de passe** : icône **clé** en bas à gauche du menu latéral (`/mot-de-passe/`), accessible à tous les rôles.
- **Déconnexion** : bouton flèche sortie à côté de l'icône clé, en bas à gauche du menu latéral.

---

## 2. Guide Employé (`Employé` — ex. `EMP-042`)

### Vos menus accessibles (6 sections)
1. **Tableau de bord**
2. **Toutes les suggestions**
3. **Groupes intelligents**
4. **Analyse des sentiments**
5. **Priorités**
6. **Suivi des réalisations**

*(Les sections `Rapports et exportations` et `Administration` sont réservées aux rôles RH / Administrateur.)*

### Rechercher, filtrer et explorer (`Toutes les suggestions`)
- **Recherche en direct** : résultats actualisés automatiquement sans recharger la page (HTMX).
- **Filtres combinables** : **Thème**, **Statut** (`Reçu`, `Étudié`, `Retenu`, `Réalisé`), **Sentiment** (`Positif`, `Neutre`, `Négatif`), **Priorité** (`Critique`, `Élevée`, `Moyenne`, `Faible`), **Date début / Date fin**.
- **Case `0 vote uniquement`** : met en avant les idées qui n'ont pas encore reçu de vote — les suggestions sans vote restent **toujours visibles et classées**.
- **Tri** : Priorité (↓/↑), Votes (↓/↑), Plus récentes, Plus anciennes, Titre A→Z.
- **Réinitialiser** : efface tous les filtres actifs.

### Voter pour une suggestion
- Cliquez sur le bouton **`↑ N`** dans le tableau ou sur la fiche détaillée.
- Le compteur s'incrémente instantanément (`✓ N+1`), le bouton passe en style **Indigo / Bleu** et une notification verte confirme votre vote.
- **Un seul vote par employé et par suggestion** : un second clic est refusé proprement (notification rouge + légère secousse du bouton), sans modifier le compteur.

### Soumettre une nouvelle suggestion (`+ Nouvelle suggestion`)
1. Renseignez le **Titre de la suggestion** (clair et concis).
2. Choisissez le **Thème** le plus adapté.
3. Rédigez la **Description détaillée** (constat, idée d'amélioration, bénéfice collectif attendu).
4. *(Optionnel)* Cochez **Soumettre de manière anonyme** :
   - Votre nom est masqué pour les autres employés (`Employé anonyme`).
   - Votre vote et l'intégrité du suivi restent préservés en base de données.
5. Cliquez sur **Publier la suggestion**.
   - Votre texte original est **immuable** : il ne sera jamais modifié ni écrasé par l'IA ou lors d'une fusion de groupes.
   - Le moteur IA extrait automatiquement les mots-clés, le sentiment et les suggestions similaires.

### Consulter une fiche suggestion (`/suggestions/<id>/`)
Vous y trouvez :
- Le **texte original immuable**, la date de soumission et les mots-clés extraits.
- Le **groupe intelligent** rattaché.
- L'**analyse de sentiment IA** (accompagnée de la mention obligatoire : *« Analyse IA indicative — ne constitue pas une validation humaine »*).
- Le **Calcul de priorité** transparent (score `/ 100` + tableau détaillé `Critère`, `Brut`, `Norm.`, `Pondéré`).
- La **Chronologie du workflow** en 4 étapes (`Reçu → Étudié → Retenu → Réalisé`) avec l'historique daté et commenté.
- Les **Suggestions similaires** (Top 5 calculé par distance cosinus `pgvector` avec pourcentage de similarité).

---

## 3. Guide Responsable RH (`Responsable RH` — ex. `RH-001`)

Vous disposez de **tout ce que voit l'Employé**, plus la section **`Pilotage`** (**`Rapports et exportations`**, **`Créer un compte`** et **`Importer un fichier`**) et des droits d'action sur le workflow, l'IA et les regroupements.

### 1. Analyser les tendances (`Tableau de bord` & `Analyse des sentiments`)
- Le **Tableau de bord** affiche les KPI calculés en temps réel depuis PostgreSQL : total des suggestions, total des votes, taux de réalisation (%), délai moyen global, répartition par statut, Top 5 des thèmes et priorités en cours.
- Les **6 graphiques interactifs Chart.js** : répartition des sentiments (anneau avec total centré), évolution mensuelle en aire dégradée (12 mois), suggestions par thème (couleurs par thème), délai moyen par thème (valeurs en jours affichées en bout de barre), répartition par statut (anneau avec total centré), distribution des priorités (effectifs affichés au-dessus de chaque barre). **Cliquez directement sur une portion ou une barre** (sentiment, thème, statut, priorité) pour filtrer `Toutes les suggestions` automatiquement.
- Dans **`Analyse des sentiments`** et sur chaque fiche suggestion, les RH voient en plus :
  - Le nom du modèle utilisé (`cmarkea/distilcamembert-base-sentiment` ou mode simulation).
  - La date d'analyse.
  - Les **probabilités agrégées** (`Négatif` / `Neutre` / `Positif` issues de la conversion `1–2★ / 3★ / 4–5★`).

### 2. Curater les regroupements (`Groupes intelligents`)
- **Renommer et verrouiller un groupe** : modifiez directement le titre en haut de la carte et cliquez sur l'icône crayon. Le groupe reçoit le badge **Protégé** (`is_manual_override=True`).
- **Fusionner plusieurs groupes** : dans le bandeau du haut, sélectionnez un ou plusieurs **Groupes sources à fusionner**, choisissez le **Groupe cible**, puis cliquez sur **Fusionner les groupes**.
  - Toutes les suggestions originales, leurs descriptions, dates de soumission et votes sont **intégralement préservés**.
  - Les statistiques du groupe cible sont recalculées automatiquement.
  - Chaque fusion est enregistrée dans l'**Historique des fusions et déplacements**.
- **Déplacer ou détacher une suggestion** : cliquez sur **Déplacer / Détacher** sous une suggestion pour ouvrir la modale :
  - Choisissez un autre groupe existant, **ou** *Détacher dans un nouveau groupe autonome* (nom personnalisable).
  - La suggestion est verrouillée (`is_manual_override=True`) afin qu'un futur regroupement automatique ne défasse jamais votre travail.
- **Relancer le regroupement IA** : réorganise automatiquement toutes les suggestions **non verrouillées** selon le seuil cosinus configuré, sans toucher aux groupes/suggestions protégés manuellement.

### 3. Faire avancer le workflow & suivre les délais (`Suivi des réalisations`)
- Depuis une **fiche suggestion** ou la colonne correspondante dans **`Suivi des réalisations`** :
  1. Choisissez le nouveau statut : `Reçu`, `Étudié`, `Retenu` ou `Réalisé`.
  2. Ajoutez un **commentaire de décision** (recommandé pour la transparence auprès des employés).
  3. Cliquez sur **Mettre à jour** (ou **OK**).
- Chaque transition met à jour les horodatages de jalons (`studied_at`, `accepted_at`, `implemented_at`) et ajoute une entrée immuable dans l'historique.
- Le tableau **Analyse des délais de traitement par thème** distingue clairement les suggestions **Réalisées** des suggestions **En cours** et affiche les durées moyennes exactes : `Reçu → Étudié`, `Étudié → Retenu`, `Retenu → Réalisé` et `Global`.

### 4. Générer et exporter des rapports (`Rapports et exportations`)
1. Combinez les filtres souhaités : **Date début**, **Date fin**, **Thème(s)** (sélection multiple), **Statut**, **Sentiment**.
2. La **prévisualisation** et le compteur de suggestions sélectionnées se mettent à jour en direct (HTMX).
3. Téléchargez le rapport correspondant exactement à vos filtres actifs :
   - **Export CSV (UTF-8)** : encodage `utf-8-sig` (séparateur `;`) préservant les accents français dans Excel.
   - **Export Excel (`.xlsx`)** : 2 onglets mis en forme (`Synthèse KPI` + `Suggestions filtrées`).
   - **Export PDF exécutif** : mise en page imprimable A4 en 2 pages (page 1 : KPI + graphiques `matplotlib` avec anneau des sentiments, légende comptages/pourcentages et étiquettes directes ; page 2 : comparaison des délais par thème + Top 20 priorités). Un indicateur de chargement et une notification s'affichent pendant la génération (~15–20 s sur offre gratuite Render Free).
4. Chaque export est archivé dans l'**Historique des rapports générés** (date, format, nombre de lignes, auteur).

### 5. Créer des comptes employés & importer des fichiers (CSV / Excel)
- **Créer un compte** (**Pilotage → Créer un compte**) : permet de créer de nouveaux comptes **Employé** (le rôle `Responsable RH` est réservé aux administrateurs).
- **Importer un fichier** (**Pilotage → Importer un fichier**) : téléchargez les modèles CSV ou `.xlsx` pour importer jusqu'à 100 lignes / 2 Mo de comptes employés ou de suggestions. Les rapports CSV/Excel PulseRH peuvent être ré-importés comme nouvelles suggestions (`Reçu`, `0` vote). Détails complets des colonnes et règles dans [IMPORTS.md](IMPORTS.md).

---

## 4. Guide Administrateur (`Administrateur` — ex. `ADM-001`)

Vous disposez de **tous les droits RH et Employé**, plus la section **`Administration`** (`/administration/`) et **`/django-admin/`**.

### Configurer les pondérations de priorité & l'IA
Dans **Paramètres IA & pondération des priorités** :
- **`Votes (w_v)`** (défaut `0,50`)
- **`Ancienneté (w_a)`** (défaut `0,20`)
- **`Thème (w_t)`** (défaut `0,30`)
- **Seuil similarité IA** (défaut `0,72` en mode simulation ; **recommandé `0,86–0,88` en vrai mode IA** `intfloat/multilingual-e5-small`, car les embeddings E5 réels ont une similarité cosinus concentrée entre `0,785` et `0,945`).
- L'indicateur **Somme** passe en **vert** lorsque la somme vaut exactement `1.00`, et en **rouge** sinon (la sauvegarde est refusée tant que la somme n'est pas égale à `1,00`).
- Cliquer sur **Enregistrer & recalculer** sauvegarde la configuration et relance immédiatement le recalcul global de toutes les priorités.

### Gérer les thèmes
- **Créer un thème** : renseignez le nom, la description et la couleur, puis cliquez sur **Ajouter**.
- **Activer / Désactiver** : utilisez le badge **`Actif` / `Inactif`** sur chaque carte de thème. Un thème désactivé n'est plus proposé lors de nouvelles soumissions tout en conservant les suggestions historiques.

### Gérer les utilisateurs et les rôles
Dans le tableau **Utilisateurs & rôles** :
- Utilisez les boutons **Créer un compte** ou **Importer des comptes** en en-tête pour provisionner de nouveaux comptes **Employé** ou **Responsable RH** (voir [IMPORTS.md](IMPORTS.md)).
- Modifiez le rôle de n'importe quel compte (`Employé`, `Responsable RH`, `Administrateur`).
- Activez ou désactivez un compte via la case **Actif**.
- Cliquez sur **Enregistrer** pour appliquer immédiatement.

### Administration avancée & maintenance
- Interface Django native : `/django-admin/` (ajout, modification et suppression d'utilisateurs réservés aux comptes `Administrateur`).
- Commandes utiles en ligne de commande (voir le [README.md](../README.md)) : `npm run seed:reset`, `npm run test`, `npm run kill` (ou `npm run stop` / `npm run demo:stop` pour libérer toute la RAM utilisée en local).

---

## 5. Questions fréquentes (FAQ)

- **Une suggestion à 0 vote est-elle cachée ou supprimée ?**
  Non. Elle reçoit $V_{\text{norm}} = 0$, obtient un score valide grâce à son ancienneté et à la fréquence de son thème, et reste visible dans `Toutes les suggestions` et `Priorités`.
- **Pourquoi le score d'une suggestion `Réalisée` ne continue-t-il pas d'augmenter ?**
  Pour éviter de polluer les priorités actives, son ancienneté est **figée** à `implemented_at - created_at` (badge vert `figé` dans `Priorités` et bandeau dédié sur sa fiche).
- **Pourquoi le score global baisse-t-il parfois quand j'ajoute une nouvelle suggestion ?**
  La formule utilise une **normalisation min-max** (`0` à `100`) sur l'ensemble des suggestions. Si un thème passe seul à `11` suggestions tandis que les autres restent à `10`, son score normalisé devient `100` et celui des autres `0`, ce qui reflète exactement la fréquence relative en temps réel.
- **L'analyse IA est-elle définitive ?**
  Non. Toutes les analyses de sentiment et regroupements automatiques portent la mention **indicative** : la validation humaine (RH / Admin) prime toujours.
- **Pourquoi beaucoup de suggestions polies ressortent-elles `Positif` en vrai mode IA ?**
  `cmarkea/distilcamembert-base-sentiment` a été entraîné sur des avis français 5 étoiles : les formulations constructives (« Proposer… », « Améliorer… ») obtiennent naturellement des scores 4–5★, tandis que les constats négatifs explicites (« pannes », « bloqué », « frustrant ») sont classés `Négatif` avec une très forte confiance (~87–99 %).
