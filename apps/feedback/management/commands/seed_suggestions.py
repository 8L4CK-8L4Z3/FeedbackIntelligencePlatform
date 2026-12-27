"""Idempotent seed command generating 100 realistic French suggestions across 10 themes."""

from __future__ import annotations

import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from ai_engine.clustering_service import run_semantic_clustering
from ai_engine.embedding_service import embed_passages
from ai_engine.priority_engine import recalculate_all_priorities
from ai_engine.sentiment_analyzer import analyze_sentiment
from ai_engine.text_preprocessor import extract_keywords_tfidf, preprocess_text
from apps.accounts.models import User
from apps.feedback.models import (
    GroupMergeHistory,
    PriorityCalculation,
    PriorityConfig,
    SentimentAnalysis,
    StatusHistory,
    Suggestion,
    SuggestionGroup,
    Theme,
    Vote,
)

THEMES_DATA = [
    ("Communication interne", "Circuits d'information, newsletters, transparence des décisions.", "#6366F1"),
    ("Conditions de travail", "Télétravail, horaires flexibles, équilibre vie pro/vie perso.", "#0891B2"),
    ("Environnement de travail", "Locaux, acoustique, éclairage, espaces détente et mobilité.", "#059669"),
    ("Outils numériques", "Matériel informatique, logiciels métiers, réseau et automatisation.", "#2563EB"),
    ("Formation", "Montée en compétences, mentorat, certifications et onboarding.", "#7C3AED"),
    ("Organisation des réunions", "Durée, ordres du jour, plages sans réunion et comptes rendus.", "#D97706"),
    ("Collaboration", "Travail inter-équipes, partage documentaire et entraide.", "#0D9488"),
    ("Bien-être au travail", "Santé, ergonomie, convivialité et prévention du stress.", "#EC4899"),
    ("Processus internes", "Simplification administrative, validations et achats internes.", "#64748B"),
    ("Innovation", "Idées produit, veille technologique, IA interne et hackathons.", "#F59E0B"),
]

# Exactly 100 realistic French suggestions (10 per theme) with intentional semantic clusters
SUGGESTIONS_BY_THEME: dict[str, list[tuple[str, str]]] = {
    "Communication interne": [
        ("Newsletter mensuelle synthétique", "Lancer une newsletter mensuelle claire résumant les avancées clés de chaque équipe et les décisions stratégiques."),
        ("Digest hebdomadaire interne", "Créer un bulletin interne hebdomadaire de cinq points pour mieux informer les équipes des projets en cours."),
        ("Clarifier la feuille de route trimestrielle", "Partager une roadmap trimestrielle visuelle et accessible à tous pour renforcer la transparence interne."),
        ("Manque de visibilité inter-services", "La communication entre la direction et les équipes opérationnelles reste trop lente lors des changements majeurs."),
        ("Retransmettre les réunions plénières en direct", "Diffuser les town halls en vidéo enregistrée pour permettre aux équipes distantes et absentes de suivre facilement."),
        ("Centraliser les annonces sur l'intranet", "Les informations importantes sont dispersées entre emails et messagerie instantanée, créant de la confusion."),
        ("Sessions questions-réponses ouvertes", "Organiser chaque trimestre une séance de questions ouvertes et constructives avec le comité de direction."),
        ("Glossaire interne des acronymes métiers", "Mettre à disposition un lexique partagé des acronymes internes pour faciliter l'intégration des nouveaux arrivants."),
        ("Alertes maintenance mieux anticipées", "Prévenir au moins 48 heures à l'avance avant toute coupure ou maintenance des outils internes."),
        ("Valoriser les réussites collectives", "Créer un canal dédié pour remercier et mettre en lumière les initiatives collectives réussies."),
    ],
    "Conditions de travail": [
        ("Harmoniser les jours de télétravail", "Harmoniser les jours de télétravail entre les équipes produit et support pour faciliter la coordination hebdomadaire."),
        ("Assouplir la charte de télétravail hybride", "Permettre davantage de flexibilité sur les jours de télétravail hybride selon les pics d'activité de chaque équipe."),
        ("Télétravail depuis une autre ville", "Autoriser deux semaines par an de télétravail occasionnel depuis une autre région pour améliorer l'équilibre vie pro."),
        ("Plages horaires flexibles le matin", "Adapter les horaires d'arrivée entre 8h et 10h afin de fluidifier les trajets domicile-travail."),
        ("Indemnité équipement bureau à domicile", "Proposer une participation matérielle pour l'achat d'une chaise ergonomique et d'un écran de télétravail."),
        ("Temps partiel choisi mieux accompagné", "Simplifier les demandes de passage temporaire à temps partiel pour soutenir l'équilibre personnel."),
        ("Droit à la déconnexion renforcé", "Bloquer l'envoi automatique de messages non urgents après 19h et durant les week-ends."),
        ("Surcharge lors des clôtures trimestrielles", "La charge de travail devient difficile et génère trop de fatigue pendant les périodes de clôture."),
        ("Congés de récupération mieux planifiés", "Améliorer l'anticipation des remplacements pour prendre des repos sans stress au retour."),
        ("Créneaux dédiés au travail de fond", "Réserver deux matinées par semaine au deep work sans sollicitations ni réunions imprévues."),
    ],
    "Environnement de travail": [
        ("Installer des cabines acoustiques isolées", "Ajouter deux phone boxes insonorisées dans l'open space nord pour réduire le bruit des appels."),
        ("Réduire le bruit dans l'open space", "Le niveau sonore constant dans l'open space principal est très fatigant et pénalise la concentration."),
        ("Casques à réduction de bruit partagés", "Mettre à disposition des casques antibruit confortables pour travailler sereinement dans les zones ouvertes."),
        ("Améliorer l'éclairage naturel des bureaux", "Remplacer les néons trop agressifs du troisième étage par un éclairage LED chaleureux et réglable."),
        ("Régler la climatisation de la salle Est", "Il fait systématiquement trop froid l'été et trop chaud l'hiver dans l'aile Est des locaux."),
        ("Parking vélos sécurisé et abrité", "Agrandir le local vélos sécurisé avec des bornes de recharge électrique pour encourager la mobilité durable."),
        ("Créer un espace détente silencieux", "Aménager une zone de pause calme avec des fauteuils confortables et de la lumière douce."),
        ("Tri sélectif clair en cuisine", "Installer des bacs de recyclage bien étiquetés avec composteur pour renforcer notre démarche écologique."),
        ("Plus de plantes vertes dans les couloirs", "Végétaliser les espaces communs et salles de réunion pour rendre le cadre de travail plus convivial."),
        ("Signalétique des salles de réunion", "Actualiser les panneaux et tablettes devant chaque salle pour éviter les occupations par erreur."),
    ],
    "Outils numériques": [
        ("Remplacer les écrans qui scintillent", "Mettre à niveau les écrans doubles des postes développeurs qui scintillent et causent de la fatigue visuelle."),
        ("Renouveler les ordinateurs portables lents", "Certains ordinateurs anciens sont très lents au démarrage et provoquent des blocages quotidiens."),
        ("Améliorer la stabilité du réseau Wi-Fi", "Le Wi-Fi subit des coupures fréquentes dans les salles du rez-de-chaussée pendant les visioconférences."),
        ("Authentification unique SSO unifiée", "Déployer le SSO sur les derniers outils internes pour simplifier les connexions et renforcer la sécurité."),
        ("Automatiser la synchronisation des tickets", "Connecter automatiquement notre outil de support et le tableau produit pour éviter la double saisie."),
        ("Licences collaboratives de tableau blanc", "Étendre les licences d'outil de whiteboard interactif à toutes les équipes transverses."),
        ("Moteur de recherche documentaire interne", "Améliorer la recherche dans la base de connaissances qui reste imprécise et obsolète."),
        ("Tablettes de réservation aux salles", "Connecter les écrans de porte au calendrier d'entreprise pour libérer automatiquement les salles vides."),
        ("Raccourcir le délai de support informatique", "Réduire le temps d'attente pour le remplacement d'un chargeur ou d'un périphérique défectueux."),
        ("Formation rapide aux nouveaux logiciels", "Proposer des capsules vidéo de trois minutes lors du déploiement de chaque nouvel outil numérique."),
    ],
    "Formation": [
        ("Atelier trimestriel de mentorat croisé", "Proposer un atelier trimestriel de mentorat croisé entre collaborateurs seniors et nouveaux arrivants."),
        ("Programme de parrainage onboarding", "Associer chaque nouvelle recrue à un mentor dédié pendant ses trois premiers mois pour faciliter son intégration."),
        ("Budget annuel d'auto-formation flexible", "Accorder un crédit individuel clair pour suivre des cours en ligne, conférences ou livres techniques."),
        ("Sessions internes de partage de savoirs", "Organiser des brown-bag lunches mensuels permettant à chacun de présenter un sujet métier passionnant."),
        ("Parcours certifiant gestion de projet", "Ouvrir des places de certification agile et gestion de projet pour accompagner l'évolution professionnelle."),
        ("Ateliers pratiques d'analyse de données", "Mettre en place des ateliers SQL et visualisation de données accessibles aux métiers non techniques."),
        ("Catalogue de formations mieux lisible", "Centraliser toutes les offres de formation disponibles sur une page claire avec dates et prérequis."),
        ("Cours de langues en petits groupes", "Relancer les ateliers d'anglais professionnel en petits groupes de niveau homogène."),
        ("Temps protégé pour se former", "Réserver une demi-journée par mois dédiée exclusivement à l'apprentissage et à la montée en compétences."),
        ("Manque de parcours pour profils experts", "Les formations actuelles ciblent surtout les débutants et manquent de modules avancés pour les experts."),
    ],
    "Organisation des réunions": [
        ("Limiter les réunions à 45 minutes max", "Passer la durée par défaut des réunions de 60 à 45 minutes pour garder des pauses entre deux échanges."),
        ("Ordre du jour obligatoire 24h avant", "Exiger un ordre du jour clair et un objectif précis avant d'accepter une invitation de réunion."),
        ("Instaurer le mercredi après-midi sans réunion", "Créer une demi-journée hebdomadaire sans réunions pour avancer sereinement sur les dossiers de fond."),
        ("Comptes rendus synthétiques systématiques", "Partager sous 24 heures les décisions prises et les actions assignées après chaque réunion clé."),
        ("Réduire les réunions récurrentes inutiles", "Auditer chaque trimestre les comités récurrents pour supprimer ceux devenus redondants."),
        ("Meilleur respect des horaires de fin", "Terminer les réunions à l'heure prévue afin d'éviter les retards en chaîne sur l'agenda."),
        ("Favoriser les points asynchrones écrits", "Remplacer certains statuts hebdomadaires répétitifs par un résumé asynchrone concis."),
        ("Équiper les salles pour l'hybride", "Installer des micros omnidirectionnels de qualité pour mieux intégrer les participants à distance."),
        ("Limiter le nombre de participants invités", "Inviter uniquement les personnes directement concernées et partager le résumé aux observateurs."),
        ("Rôles tournants d'animation et de suivi", "Désigner un animateur et un gardien du temps à chaque atelier pour gagner en efficacité."),
    ],
    "Collaboration": [
        ("Ateliers de co-conception inter-équipes", "Organiser des sessions trimestrielles entre produit, support et commerce pour aligner nos priorités."),
        ("Répertoire clair des experts internes", "Créer un annuaire listant les compétences et référents de chaque domaine pour faciliter l'entraide."),
        ("Standardiser la structure documentaire", "Définir une arborescence commune sur l'espace collaboratif pour retrouver les livrables plus vite."),
        ("Journées d'immersion croisée volontaire", "Permettre de passer une demi-journée en observation dans une autre équipe pour mieux comprendre ses contraintes."),
        ("Rétrospectives transverses après lancement", "Réunir les équipes concernées après chaque projet majeur pour capitaliser sur les bonnes pratiques."),
        ("Canaux de projet mieux organisés", "Archiver régulièrement les canaux de messagerie inactifs pour garder une navigation fluide."),
        ("Silos persistants entre tech et métier", "Les échanges restent compliqués entre les équipes techniques et les métiers, générant des retards."),
        ("Modèles partagés de présentations", "Fournir des templates communs de slides et notes projet pour harmoniser nos supports."),
        ("Binômes temporaires sur les sujets complexes", "Encourager le pair-working ponctuel pour accélérer la résolution des problèmes transverses."),
        ("Tableau visuel des dépendances projets", "Partager une vue unique des dépendances inter-équipes pour anticiper les blocages."),
    ],
    "Bien-être au travail": [
        ("Séances de méditation et gestion du stress", "Proposer un atelier hebdomadaire facultatif de respiration et relaxation pour prévenir la fatigue."),
        ("Bilan ergonomique individuel des postes", "Offrir un diagnostic ergonomique complet afin d'ajuster hauteur d'écran, clavier et siège."),
        ("Corbeilles de fruits frais et thés variés", "Compléter la cafétéria avec des fruits de saison et des infusions de qualité chaque semaine."),
        ("Événements conviviaux inclusifs", "Alterner petits-déjeuners matinaux et activités culturelles afin que chacun puisse participer."),
        ("Remboursement partiel sport et santé", "Mettre en place une aide annuelle pour les abonnements sportifs ou activités de bien-être."),
        ("Prévention du burn-out managérial", "Sensibiliser davantage les managers aux signaux faibles de surcharge et d'épuisement."),
        ("Pause déjeuner réellement préservée", "Éviter de planifier des réunions entre 12h30 et 14h pour respecter la pause repas de tous."),
        ("Coin lecture et déconnexion rapide", "Installer un petit espace sans écran avec quelques ouvrages inspirants pour couper dix minutes."),
        ("Qualité du café en baisse constante", "La machine à café du second étage tombe souvent en panne et génère de la frustration."),
        ("Journée annuelle solidaire d'équipe", "Permettre une journée dédiée à un projet associatif choisi collectivement par chaque équipe."),
    ],
    "Processus internes": [
        ("Simplifier la validation des notes de frais", "Réduire le nombre d'étapes manuelles pour le remboursement des frais professionnels courants."),
        ("Circuit d'achat logiciel plus rapide", "Accélérer l'approbation des petits outils logiciels qui bloque aujourd'hui pendant plusieurs semaines."),
        ("Checklist automatisée d'arrivée et départ", "Fiabiliser les créations de comptes et commandes matériel grâce à une checklist numérique partagée."),
        ("Clarifier le processus de demande interne", "Indiquer clairement quel formulaire utiliser selon le besoin pour éviter les allers-retours."),
        ("Réduire les validations redondantes", "Supprimer les doubles signatures inutiles sur les demandes inférieures à un faible montant."),
        ("Documentation des procédures mise à jour", "Planifier une revue semestrielle des procédures obsolètes afin de supprimer les consignes périmées."),
        ("Suivi transparent de l'avancement des tickets", "Afficher un statut clair et un délai estimé sur chaque demande administrative."),
        ("Standardiser les comptes rendus qualité", "Utiliser un formulaire unique court pour faciliter la lecture et l'archivage des audits internes."),
        ("Retards récurrents de signature contrat", "Les délais de validation juridique ralentissent inutilement les projets avec nos partenaires."),
        ("Boîte à idées continue accessible", "Conserver un espace simple et transparent pour soumettre des améliorations au fil de l'eau."),
    ],
    "Innovation": [
        ("Hackathon interne semestriel de 24h", "Organiser deux fois par an un hackathon ouvert à tous les métiers pour prototyper des idées neuves."),
        ("Laboratoire de veille sur l'IA générative", "Créer un groupe pilote pour tester des cas d'usage IA utiles, éthiques et sécurisés."),
        ("Prototypes rapides sur budget d'essai", "Allouer une petite enveloppe mensuelle pour expérimenter de nouvelles solutions sans lourdeur."),
        ("Rencontres trimestrielles avec des startups", "Inviter des acteurs innovants externes pour partager des retours d'expérience inspirants."),
        ("Concours interne d'améliorations clients", "Valoriser et tester les meilleures propositions innovantes améliorant l'expérience utilisateur."),
        ("Partage de veille technologique mensuel", "Publier un condensé des tendances clés et outils prometteurs observés par les équipes."),
        ("Espace sandbox pour tester des idées", "Fournir un environnement isolé permettant de valider un prototype avant de lancer un projet complet."),
        ("Encourager l'échec constructif", "Communiquer sur les leçons tirées des expérimentations non retenues pour stimuler la créativité."),
        ("Ateliers créativité design thinking", "Animer des ateliers rapides pour explorer de nouvelles réponses aux défis métiers récurrents."),
        ("Manque de temps dédié à l'expérimentation", "Le quotidien opérationnel absorbe tout le temps et rend l'innovation interne presque impossible."),
    ],
}


class Command(BaseCommand):
    help = "Génère 100 suggestions fictives réalistes en français sur 10 thèmes (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Supprime les suggestions, votes, groupes et historiques avant de réinsérer.",
        )

    def handle(self, *args, **options):
        rng = random.Random(42)

        # Ensure config singleton exists
        PriorityConfig.get_solo()

        # 1. Seed demo accounts + 15 employee accounts for realistic votes
        admin_user, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@pulserh.local",
                "first_name": "Claire",
                "last_name": "Martin",
                "role": User.Role.ADMIN,
                "employee_code": "ADM-001",
                "department": "Direction",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            admin_user.set_password("Admin1234!")
            admin_user.save()

        rh_user, created = User.objects.get_or_create(
            username="rh",
            defaults={
                "email": "rh@pulserh.local",
                "first_name": "Sophie",
                "last_name": "Durand",
                "role": User.Role.HR_MANAGER,
                "employee_code": "RH-001",
                "department": "Ressources Humaines",
            },
        )
        if created:
            rh_user.set_password("Rh123456!")
            rh_user.save()

        emp_user, created = User.objects.get_or_create(
            username="employe",
            defaults={
                "email": "employe@pulserh.local",
                "first_name": "Lucas",
                "last_name": "Bernard",
                "role": User.Role.EMPLOYEE,
                "employee_code": "EMP-042",
                "department": "Produit",
            },
        )
        if created:
            emp_user.set_password("Employe123!")
            emp_user.save()

        voter_pool: list[User] = [emp_user]
        first_names = [
            "Amine", "Camille", "Thomas", "Léa", "Hugo", "Manon", "Nicolas",
            "Chloé", "Maxime", "Sarah", "Antoine", "Inès", "Julien", "Nadia", "Paul",
        ]
        departments = ["Produit", "Ingénierie", "Support", "Marketing", "Opérations", "Finance"]
        for i, fname in enumerate(first_names, start=1):
            u, u_created = User.objects.get_or_create(
                username=f"emp{i:02d}",
                defaults={
                    "email": f"emp{i:02d}@pulserh.local",
                    "first_name": fname,
                    "last_name": f"Collaborateur{i:02d}",
                    "role": User.Role.EMPLOYEE,
                    "employee_code": f"EMP-{100 + i}",
                    "department": departments[i % len(departments)],
                },
            )
            if u_created:
                u.set_password("DemoPass123!")
                u.save()
            voter_pool.append(u)

        # 2. Seed exact 10 themes
        theme_map: dict[str, Theme] = {}
        for name, desc, color in THEMES_DATA:
            theme, _ = Theme.objects.get_or_create(
                name=name,
                defaults={"description": desc, "color": color, "is_active": True},
            )
            theme_map[name] = theme

        # Handle --reset or idempotency skip
        if options["reset"]:
            with transaction.atomic():
                GroupMergeHistory.objects.all().delete()
                PriorityCalculation.objects.all().delete()
                SentimentAnalysis.objects.all().delete()
                StatusHistory.objects.all().delete()
                Vote.objects.all().delete()
                Suggestion.objects.all().delete()
                SuggestionGroup.objects.all().delete()
            self.stdout.write(self.style.WARNING("Données existantes réinitialisées."))
        elif Suggestion.objects.exists():
            count = Suggestion.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"Seed ignoré (idempotent) : {count} suggestions déjà présentes."
                )
            )
            return

        now = timezone.now()
        # Status distribution totaling 100: 25 RECU, 25 ETUDIE, 25 RETENU, 25 REALISE
        statuses = (
            [Suggestion.Status.RECU] * 25
            + [Suggestion.Status.ETUDIE] * 25
            + [Suggestion.Status.RETENU] * 25
            + [Suggestion.Status.REALISE] * 25
        )
        rng.shuffle(statuses)

        created_suggestions: list[Suggestion] = []
        idx = 0

        with transaction.atomic():
            for theme_name, items in SUGGESTIONS_BY_THEME.items():
                theme = theme_map[theme_name]
                for title, desc in items:
                    status = statuses[idx]
                    author = voter_pool[idx % len(voter_pool)]
                    is_anon = (idx % 7 == 0)

                    # Distribute created_at realistically over the last 12 months
                    days_ago = rng.randint(5, 355)
                    if status == Suggestion.Status.REALISE:
                        days_ago = rng.randint(70, 355)
                    elif status == Suggestion.Status.RETENU:
                        days_ago = rng.randint(40, 300)
                    elif status == Suggestion.Status.ETUDIE:
                        days_ago = rng.randint(15, 220)
                    created_at = now - timedelta(days=days_ago, hours=rng.randint(1, 20))

                    # Guarantee at least 10 zero-vote suggestions (every 10th item)
                    if idx % 10 == 9:
                        target_votes = 0
                    else:
                        target_votes = rng.randint(1, 14)

                    studied_at = None
                    accepted_at = None
                    implemented_at = None

                    if status in (
                        Suggestion.Status.ETUDIE,
                        Suggestion.Status.RETENU,
                        Suggestion.Status.REALISE,
                    ):
                        studied_at = min(now - timedelta(days=2), created_at + timedelta(days=rng.randint(2, 14)))
                    if status in (Suggestion.Status.RETENU, Suggestion.Status.REALISE):
                        accepted_at = min(now - timedelta(days=1), studied_at + timedelta(days=rng.randint(4, 21)))
                    if status == Suggestion.Status.REALISE:
                        implemented_at = min(now, accepted_at + timedelta(days=rng.randint(6, 35)))

                    suggestion = Suggestion.objects.create(
                        original_title=title,
                        original_description=desc,
                        theme=theme,
                        author=author,
                        is_anonymous=is_anon,
                        vote_count=target_votes,
                        status=status,
                        created_at=created_at,
                        studied_at=studied_at,
                        accepted_at=accepted_at,
                        implemented_at=implemented_at,
                    )

                    # Consistent StatusHistory
                    StatusHistory.objects.create(
                        suggestion=suggestion,
                        previous_status=None,
                        new_status=Suggestion.Status.RECU,
                        changed_at=created_at,
                        changed_by=author,
                        comment="Soumission initiale.",
                    )
                    if studied_at:
                        StatusHistory.objects.create(
                            suggestion=suggestion,
                            previous_status=Suggestion.Status.RECU,
                            new_status=Suggestion.Status.ETUDIE,
                            changed_at=studied_at,
                            changed_by=rh_user,
                            comment="Analyse initiale effectuée par l'équipe RH.",
                        )
                    if accepted_at:
                        StatusHistory.objects.create(
                            suggestion=suggestion,
                            previous_status=Suggestion.Status.ETUDIE,
                            new_status=Suggestion.Status.RETENU,
                            changed_at=accepted_at,
                            changed_by=rh_user,
                            comment="Proposition retenue pour le plan d'action collectif.",
                        )
                    if implemented_at:
                        StatusHistory.objects.create(
                            suggestion=suggestion,
                            previous_status=Suggestion.Status.RETENU,
                            new_status=Suggestion.Status.REALISE,
                            changed_at=implemented_at,
                            changed_by=admin_user,
                            comment="Mesure déployée et communiquée aux équipes.",
                        )

                    # Actual Vote rows matching vote_count
                    if target_votes > 0:
                        voters = rng.sample(voter_pool, k=min(target_votes, len(voter_pool)))
                        Vote.objects.bulk_create(
                            [Vote(suggestion=suggestion, user=v) for v in voters],
                            ignore_conflicts=True,
                        )
                        if len(voters) != target_votes:
                            Suggestion.objects.filter(pk=suggestion.pk).update(vote_count=len(voters))

                    created_suggestions.append(suggestion)
                    idx += 1

        # 3. AI preprocessing, TF-IDF keywords, sentiment, and E5 passage embeddings
        combined_texts = [f"{s.original_title}. {s.original_description}" for s in created_suggestions]
        kw_lists = extract_keywords_tfidf(combined_texts, top_k=5)
        embeddings = embed_passages(combined_texts)

        for s, text, kws, vec in zip(created_suggestions, combined_texts, kw_lists, embeddings):
            preprocessed = preprocess_text(text, remove_stop_words=True)
            sent = analyze_sentiment(text)
            Suggestion.objects.filter(pk=s.pk).update(
                preprocessed_text=preprocessed,
                keywords=kws,
                embedding=vec,
            )
            SentimentAnalysis.objects.update_or_create(
                suggestion=s,
                defaults={
                    "label": sent.label,
                    "confidence": sent.confidence,
                    "raw_probabilities": sent.raw_probabilities,
                    "model_name": sent.model_name,
                    "analyzed_at": now,
                },
            )

        # 4. Priority scoring + semantic clustering
        recalculate_all_priorities()
        cluster_stats = run_semantic_clustering()

        zero_votes = Suggestion.objects.filter(vote_count=0).count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Seed terminé : {len(created_suggestions)} suggestions, "
                f"{len(theme_map)} thèmes, {zero_votes} suggestions à 0 vote, "
                f"{cluster_stats['groups_created']} groupes intelligents créés."
            )
        )
