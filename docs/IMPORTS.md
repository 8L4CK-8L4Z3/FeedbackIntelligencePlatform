# Création de comptes et import de fichiers — PulseRH

Ce guide décrit les fonctionnalités intégrées de **création de comptes**, de **modification de mot de passe** et d'**import en masse CSV / Excel (`.xlsx`)** pour les comptes et les suggestions.

Voir aussi : [README.md](../README.md) · [Guide utilisateur](USER_GUIDE.md) · [Documentation technique & API](API_DOCS.md)

---

## 1. Déploiement & migrations

Ces fonctionnalités sont directement intégrées au dépôt et ne nécessitent **aucune nouvelle migration de base de données** ni réinitialisation des données existantes.

- **Docker Compose** : `docker compose up --build -d web worker` (mettez à jour `web` et `worker` ensemble afin que le worker Celery dispose de `analyze_import_task`).
- **Render + Neon** : auto-déployé à chaque push sur `main`.

---

## 2. Matrice d'accès (RBAC)

| Action | Employé | Responsable RH | Administrateur |
| :--- | :---: | :---: | :---: |
| Modifier son propre mot de passe (`/mot-de-passe/`) | Oui | Oui | Oui |
| Créer ou importer des comptes **Employé** | Non (`403`) | Oui | Oui |
| Créer ou importer des comptes **Responsable RH** | Non (`403`) | Non (`403`) | Oui |
| Créer un compte **Administrateur** via ces interfaces | Non | Non | Non |
| Importer des suggestions (`/importer/suggestions/`) | Non (`403`) | Oui | Oui |
| Modifier les rôles existants (`/administration/`) | Non (`403`) | Non (`403`) | Oui |
| Ajouter / modifier / supprimer via `/django-admin/` | Non | Non | Oui (`is_admin`) |

Les superutilisateurs Django conservent les droits d'administration. Un compte `Responsable RH` même marqué `is_staff` ne peut pas modifier les utilisateurs via `/django-admin/`.

---

## 3. Créer un compte (`/comptes/nouveau/`)

1. Ouvrez **Pilotage → Créer un compte** (ou le bouton **Créer un compte** dans **Administration → Utilisateurs & rôles**).
2. Saisissez un identifiant unique, sélectionnez le rôle autorisé (`Employé` pour RH ; `Employé` ou `Responsable RH` pour Admin), complétez les informations optionnelles et confirmez le mot de passe.
3. Si le champ **Matricule** est laissé vide, un matricule unique est attribué automatiquement. Si le champ **Département** est vide, la valeur `Général` est utilisée.
4. Communiquez les accès de manière confidentielle. Chaque utilisateur peut ensuite modifier son mot de passe via l'icône **clé** en bas de la barre latérale (`/mot-de-passe/`).

---

## 4. Importer un fichier (`/importer/<kind>/`)

Ouvrez **Pilotage → Importer un fichier** puis choisissez **Importer des comptes** (`/importer/comptes/`) ou **Importer des suggestions** (`/importer/suggestions/`).

### Contraintes & sécurités appliquées
- **Modèles téléchargeables :** CSV UTF-8 (`modele-<kind>.csv`, séparateur `;`) et Excel `.xlsx` (`modele-<kind>.xlsx`).
- **Formats acceptés :** CSV UTF-8 (avec ou sans BOM ; séparateur `;`, `,` ou tabulation) et Excel `.xlsx` uniquement (les fichiers `.xls` sont refusés).
- **Limites strictes :** **100 lignes de données**, **24 colonnes** et **2 Mo** maximum par fichier ; archive `.xlsx` décompressée limitée à **12 Mo** et **300 entrées**.
- **Protection XML / macros / formules :** rejet automatique des macros (`vbaProject.bin`), des déclarations `<!DOCTYPE` (XXE), et des cellules Excel contenant des formules ou erreurs (`data_type` `"f"` / `"e"`).
- **Feuille Excel lue :** onglet `Suggestions filtrées` (pour les suggestions), onglet `Comptes` (pour les comptes), ou la première feuille par défaut.
- **Transaction tout-ou-rien :** si une seule ligne est invalide ou en doublon, tout l'import est annulé avec la liste exacte des numéros de ligne en erreur. Aucune donnée existante n'est écrasée.

### 4.1 Import de comptes (`comptes`)

| Colonne | Règle |
| :--- | :--- |
| `Identifiant` | **Obligatoire**, unique (insensible à la casse dans le fichier) |
| `Prénom`, `Nom`, `Département` | Facultatifs |
| `Email`, `Matricule` | Facultatifs, uniques si renseignés (saisir les matricules au format texte dans Excel pour préserver les zéros initiaux) |
| `Rôle` | `Employé` par défaut ; seul un Administrateur peut indiquer `RH` ou `Responsable RH` (`ADMIN` refusé) |

Un mot de passe aléatoire individuel (`secrets.token_urlsafe(18)`) est généré par compte et affiché **une seule fois** sur la page de confirmation (`Cache-Control: no-store`). Transmettez-le en privé et invitez les utilisateurs à le changer dès leur première connexion.

### 4.2 Import de suggestions (`suggestions`)

| Colonne | Règle |
| :--- | :--- |
| `Titre`, `Description` | **Obligatoires** (textes originaux immuables après import) |
| `Thème` | **Obligatoire** — nom exact (insensible à la casse) d'un thème actif (liste consultable sur la page) |
| `Auteur` | Facultatif — identifiant d'un **employé actif** (`role=EMPLOYEE`). Si vide, le compte qui importe est utilisé |
| `Anonyme` | Facultatif — `Oui` / `Non` (accepte aussi `1`/`0`, `true`/`false`, `vrai`/`faux`). `Non` par défaut |

- **Audit & déduplication :** `StatusHistory` enregistre `changed_by = <importateur>` avec le commentaire `"Import de fichier."`. Deux suggestions ayant les mêmes `(auteur, thème, titre, description)` sont refusées comme doublons.
- **Analyse IA par lot :** après validation de la transaction, une unique tâche `analyze_import_task` est planifiée via `transaction.on_commit(..., robust=True)` pour analyser toutes les suggestions importées, ajuster TF-IDF et recalculer les priorités **une seule fois** pour le lot.
- **Ré-import des rapports PulseRH :** les exports CSV et Excel de PulseRH sont directement acceptés. Les colonnes de suivi (`ID`, `Date`, `Statut`, `Votes`, `Sentiment`, `Confiance IA`, scores, groupe, mots-clés, jalons) sont volontairement ignorées : les suggestions importées démarrent au statut **`Reçu`**, à la date du jour, avec **`0` vote**.
- **Protection contre l'injection de formules à l'export :** les exports CSV préfixent d'une apostrophe (`'`) les champs texte débutant par `=`, `+`, `-` ou `@`, et les exports Excel forcent `cell.data_type = "s"` pour conserver les chaînes littérales sans exécution.
