import random
import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from SarefAcademy.models import (
    Archive,
    Candidats,
    ChapitreTermine,
    Chapitres,
    ConfigVague,
    Etudiants,
    Formation,
    Formateurs,
    Modules,
    Notification,
    Paiement,
    Resultat,
)


def pdf_demo(titre="Support SAREF Academy"):
    stream = f"BT /F1 16 Tf 72 720 Td ({titre}) Tj ET".encode("latin-1", "ignore")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode())
    return bytes(pdf)


PRENOMS = [
    "Aïcha", "Koffi", "Mariam", "Sènan", "Yannick", "Ruth", "Abel", "Nadine", "Oscar", "Fati",
    "Junior", "Blandine", "Ismaël", "Grâce", "Roméo", "Merveille", "Ulrich", "Prisca", "Sèdjro", "Mawulom",
    "Chantal", "Didier", "Noëlie", "Arnaud", "Judicaël", "Estelle", "Kevin", "Nafissatou", "Roland", "Bénédicte",
]
NOMS = [
    "Mensah", "Adjovi", "Hounkpè", "Kiki", "Dossou", "Agossou", "Soglo", "Zinsou", "Ahoyo", "Akplogan",
    "Gnonlonfoun", "Ahouansou", "Tossou", "Houngbédji", "Sossou", "Assogba", "Alabi", "Chabi", "Dansi", "Gbènou",
]
NIVEAUX = ["Baccalauréat", "Licence", "Master", "BTS", "Doctorat", "Autodidacte"]
MODES = ["mobile_money", "especes", "virement"]
DOMAINES = [
    ("Développement Web Full-Stack", "Créer des sites et applications web modernes.", 150000, 6, "active"),
    ("Marketing Digital", "Maîtriser l'acquisition et la communication en ligne.", 90000, 4, "active"),
    ("Data Analyse", "Analyser des données pour prendre de meilleures décisions.", 180000, 5, "active"),
    ("Design UI/UX", "Concevoir des interfaces claires et attractives.", 120000, 4, "active"),
    ("Gestion de projet", "Planifier et piloter des projets avec méthode.", 100000, 4, "active"),
    ("Community Management", "Animer et faire grandir une communauté en ligne.", 75000, 3, "active"),
    ("Excel Avancé & Reporting", "Automatiser les tableaux de bord et rapports.", 80000, 3, "active"),
    ("Cybersécurité de base", "Protéger les systèmes et les données.", 160000, 5, "active"),
    ("Montage vidéo", "Monter des vidéos percutantes pour le web.", 110000, 4, "brouillon"),
    ("Infographie", "Créer des visuels professionnels pour la communication.", 95000, 4, "active"),
    ("Comptabilité pratique", "Gérer la comptabilité quotidienne d'une structure.", 130000, 5, "archivee"),
    ("No-Code & Automatisation", "Construire des outils sans coder.", 140000, 4, "active"),
]

MODULES_MODELES = [
    "Fondamentaux et prise en main",
    "Pratique guidée",
    "Projet intermédiaire",
    "Méthodes professionnelles",
    "Projet final",
    "Aller plus loin",
]

CHAPITRES_MODELES = [
    ("Comprendre les bases", "Poser les fondations du sujet.", 20),
    ("Outils et environnement", "Installer et prendre en main les outils.", 25),
    ("Mise en pratique", "Appliquer les notions sur un cas concret.", 35),
    ("Bonnes pratiques", "Adopter les réflexes professionnels.", 30),
    ("Atelier guidé", "Construire un livrable étape par étape.", 45),
    ("Évaluation et synthèse", "Consolider les acquis du module.", 20),
]


class Command(BaseCommand):
    help = "Charge un volume massif de données de démonstration (idempotent, sans toucher aux données existantes utiles)."

    def add_arguments(self, parser):
        parser.add_argument("--etudiants", type=int, default=80, help="Nombre d'étudiants à créer (défaut: 80)")
        parser.add_argument("--reset-demo", action="store_true", help="Supprime aussi les anciennes données seed_massif (préfixe [DEMO]) avant de recréer")

    def handle(self, *args, **options):
        random.seed(20261221)
        self.now = timezone.now()
        nb_etudiants = max(10, options["etudiants"])
        with transaction.atomic():
            if options["reset_demo"]:
                self._reset_demo()
            vague_courante = self._creer_vagues()
            formations = self._creer_formations()
            self._creer_modules_chapitres(formations)
            formateurs = self._creer_formateurs(formations)
            etudiants = self._creer_etudiants(nb_etudiants)
            candidatures = self._creer_candidatures(etudiants, formations)
            self._creer_paiements(candidatures, vague_courante)
            self._creer_resultats(candidatures, formations)
            self._creer_progression(candidatures)
            self._creer_notifications(etudiants)
        self.stdout.write(self.style.SUCCESS(
            f"Seed massif terminé : {Formation.objects.count()} formations, {Etudiants.actifs.count()} étudiants actifs, "
            f"{Candidats.objects.count()} candidatures, {Paiement.objects.count()} paiements, {Formateurs.objects.count()} formateurs."
        ))

    def _reset_demo(self):
        # Ne supprime que ce qui est clairement marqué DEMO.
        Candidats.objects.filter(motif_inscription__startswith="[DEMO]").delete()
        Etudiants.objects.filter(email__endswith="@demo.saref.test").delete()
        Formation.objects.filter(nom__startswith="[DEMO]").delete()
        Formateurs.objects.filter(email__endswith="@demo.saref.test").delete()
        ConfigVague.objects.filter(nom__startswith="[DEMO]").delete()
        # Comptes utilisateurs formateurs demo orphelins
        User = get_user_model()
        User.objects.filter(username__endswith="@demo.saref.test").delete()

    def _creer_vagues(self):
        # S'assurer qu'il y a une vague courante.
        courante = ConfigVague.objects.filter(est_courante=True).first()
        if not courante:
            courante = ConfigVague.objects.create(
                nom="Vague en cours 2026",
                date_debut=self.now - timedelta(days=30),
                date_fin=self.now + timedelta(days=120),
                est_courante=True,
                annee_academique="2025-2026",
            )
        specs = [
            ("[DEMO] Vague Janvier 2025", self.now - timedelta(days=520), self.now - timedelta(days=400), False, "2024-2025", True),
            ("[DEMO] Vague Mai 2025", self.now - timedelta(days=380), self.now - timedelta(days=260), False, "2024-2025", True),
            ("[DEMO] Vague Septembre 2025", self.now - timedelta(days=240), self.now - timedelta(days=120), False, "2025-2026", True),
            ("[DEMO] Vague Janvier 2026", self.now - timedelta(days=120), self.now - timedelta(days=10), False, "2025-2026", False),
            ("[DEMO] Vague Avril 2026", self.now - timedelta(days=15), self.now + timedelta(days=100), False, "2025-2026", False),
            ("[DEMO] Vague Juillet 2026", self.now + timedelta(days=30), self.now + timedelta(days=150), False, "2026-2027", False),
        ]
        for nom, debut, fin, courante_flag, annee, archiver in specs:
            v, _ = ConfigVague.objects.get_or_create(
                nom=nom,
                defaults={"date_debut": debut, "date_fin": fin, "est_courante": False, "annee_academique": annee},
            )
            # jamais toucher au flag courante existant d'une autre vague
            if archiver and not Archive.objects.filter(configVague=v).exists() and not v.est_courante:
                Archive.objects.create(configVague=v, date=fin + timedelta(days=5))
        return courante

    def _creer_formations(self):
        formations = []
        for i, (nom, desc, prix, modules_prevus, statut) in enumerate(DOMAINES, start=1):
            nom_demo = f"[DEMO] {nom}"
            f, _ = Formation.objects.get_or_create(
                nom=nom_demo,
                defaults={
                    "duree": random.choice([2, 3, 4, 5, 6]),
                    "prix": Decimal(prix),
                    "nb_modules_prevus": modules_prevus,
                    "description": desc,
                    "statut": statut,
                    "lien_whatsapp": "https://chat.whatsapp.com/demo-saref" if statut == "active" else "",
                },
            )
            formations.append(f)
        # inclure aussi les formations existantes actives pour mélanger
        for f in Formation.objects.filter(statut="active").exclude(nom__startswith="[DEMO]"):
            if f not in formations:
                formations.append(f)
        return formations

    def _creer_modules_chapitres(self, formations):
        pdf_bytes = pdf_demo()
        for f in formations:
            nb_modules = f.nb_modules_prevus or random.randint(3, 5)
            for ordre in range(1, nb_modules + 1):
                titre = MODULES_MODELES[(ordre - 1) % len(MODULES_MODELES)]
                module, _ = Modules.objects.get_or_create(
                    formation=f,
                    ordre=ordre,
                    defaults={
                        "titre": f"{titre} — {f.nom.replace('[DEMO] ', '')[:30]}",
                        "description": f"Module {ordre} du parcours {f.nom.replace('[DEMO] ', '')}.",
                        "est_active": ordre <= max(1, nb_modules - 1),
                    },
                )
                nb_chap = random.randint(2, 4)
                for c_ordre in range(1, nb_chap + 1):
                    nom_chap, desc_chap, duree = CHAPITRES_MODELES[(c_ordre - 1) % len(CHAPITRES_MODELES)]
                    chapitre, created = Chapitres.objects.get_or_create(
                        modules=module,
                        ordre=c_ordre,
                        defaults={
                            "nom": f"{nom_chap} {ordre}.{c_ordre}",
                            "description": desc_chap,
                            "duree": duree + random.randint(0, 15),
                            "support_video_url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ" if c_ordre % 2 == 1 else "",
                            "est_active": module.est_active and c_ordre <= 3,
                        },
                    )
                    if created and c_ordre % 2 == 1:
                        chapitre.support_pdf.save(
                            f"support-{f.pk}-{module.ordre}-{c_ordre}.pdf",
                            ContentFile(pdf_bytes),
                            save=True,
                        )

    def _creer_formateurs(self, formations):
        formateurs = []
        User = get_user_model()
        noms = [
            ("Marie", "Hounkpè", "marie.hounkpe"),
            ("Jean", "Kiki", "jean.kiki"),
            ("Ablavi", "Sossou", "ablavi.sossou"),
            ("Kodjo", "Dansi", "kodjo.dansi"),
            ("Nadine", "Agossou", "nadine.agossou"),
            ("Olivier", "Zinsou", "olivier.zinsou"),
        ]
        actives = [f for f in formations if f.statut == "active"]
        for i, (prenom, nom, slug) in enumerate(noms):
            email = f"{slug}@demo.saref.test"
            formateur, _ = Formateurs.objects.get_or_create(
                email=email,
                defaults={
                    "nom": nom,
                    "prenom": prenom,
                    "telephone": f"+229 90 10 2{i:02d} 0{i}",
                    "actif": i != 5,  # un suspendu
                },
            )
            # assigner 1-3 formations actives
            if actives:
                picks = random.sample(actives, k=min(len(actives), 1 + (i % 3)))
                formateur.formations.add(*picks)
            # compte utilisateur
            if formateur.user is None:
                user, created = User.objects.get_or_create(
                    username=email,
                    defaults={"email": email, "first_name": prenom, "last_name": nom},
                )
                if created:
                    user.set_password("SarefDemo2026!")
                    user.save(update_fields=["password"])
                formateur.user = user
                formateur.doit_changer_mot_de_passe = False
                formateur.save(update_fields=["user", "doit_changer_mot_de_passe"])
            formateurs.append(formateur)
        return formateurs

    def _creer_etudiants(self, nb):
        etudiants = []
        for i in range(nb):
            prenom = PRENOMS[i % len(PRENOMS)]
            nom = NOMS[(i // 2) % len(NOMS)]
            email = f"etudiant{i+1:03d}@demo.saref.test"
            etu, created = Etudiants.objects.get_or_create(
                email=email,
                defaults={
                    "nom": nom,
                    "prenom": prenom,
                    "telephone": f"+229 97 {i//100:02d} {i%100:02d} {(i*7)%100:02d}",
                    "niveau_etudes": NIVEAUX[i % len(NIVEAUX)],
                    "mot_de_passe": make_password("SarefDemo2026!"),
                    "est_bloque": (i % 17 == 0),  # quelques bloqués
                },
            )
            if created:
                # répartir les dates d'inscription
                Etudiants.objects.filter(pk=etu.pk).update(
                    date_inscription=self.now - timedelta(days=random.randint(5, 360))
                )
                etu.refresh_from_db()
            etudiants.append(etu)
        # quelques comptes supprimés (soft delete) pour réalisme
        for i in range(3):
            email = f"supprime{i+1}@demo.saref.test"
            e, created = Etudiants.objects.get_or_create(
                email=email,
                defaults={
                    "nom": "Ancien",
                    "prenom": f"Compte{i+1}",
                    "telephone": f"+229 90 00 99 0{i}",
                    "niveau_etudes": "Licence",
                    "mot_de_passe": make_password("SarefDemo2026!"),
                    "supprime_le": self.now - timedelta(days=30 + i * 10),
                },
            )
            if not created and e.supprime_le is None:
                e.supprime_le = self.now - timedelta(days=30 + i * 10)
                e.save(update_fields=["supprime_le"])
        return etudiants

    def _creer_candidatures(self, etudiants, formations):
        vagues = list(ConfigVague.objects.all().order_by("date_debut"))
        if not vagues:
            return []
        actives = [f for f in formations if f.statut == "active"] or formations
        candidatures = []
        statuts = ["en_attente", "accepte", "refuse", "accepte", "accepte", "en_attente"]
        for i, etu in enumerate(etudiants):
            # 1 à 3 candidatures par étudiant (formations différentes)
            nb = 1 + (i % 3)
            picks = random.sample(actives, k=min(nb, len(actives)))
            for j, formation in enumerate(picks):
                vague = vagues[(i + j) % len(vagues)]
                statut = statuts[(i + j) % len(statuts)]
                # éviter conflit contrainte (une non-refusée par formation)
                existe = Candidats.objects.filter(etudiant=etu, formation=formation).exclude(statut="refuse").exists()
                if existe:
                    continue
                defaults = {
                    "motif_inscription": f"[DEMO] Je souhaite suivre {formation.nom.replace('[DEMO] ', '')} pour progresser.",
                    "statut": statut,
                }
                if statut in ("accepte", "refuse"):
                    defaults["date_decision"] = self.now - timedelta(days=random.randint(1, 120))
                    defaults["commentaire_admin"] = "Dossier complet." if statut == "accepte" else "Profil pas encore adapté à cette session."
                if statut == "accepte":
                    defaults["prix_inscription"] = formation.prix
                cand, created = Candidats.objects.get_or_create(
                    etudiant=etu,
                    formation=formation,
                    configVague=vague,
                    defaults=defaults,
                )
                # si existe déjà mais en refus, permettre une nouvelle candidature sur une autre vague? contrainte est sur etudiant+formation excl refus
                candidatures.append(cand)
        # ajouter une vague de candidatures en attente sur vague courante
        courante = ConfigVague.objects.filter(est_courante=True).first()
        if courante:
            for etu in etudiants[:15]:
                formation = actives[(etu.pk) % len(actives)]
                if Candidats.objects.filter(etudiant=etu, formation=formation).exclude(statut="refuse").exists():
                    continue
                cand, _ = Candidats.objects.get_or_create(
                    etudiant=etu, formation=formation, configVague=courante,
                    defaults={
                        "motif_inscription": "[DEMO] Candidature récente en attente de traitement.",
                        "statut": "en_attente",
                    },
                )
                candidatures.append(cand)
        return candidatures

    def _creer_paiements(self, candidatures, vague_courante):
        User = get_user_model()
        admin = User.objects.filter(is_superuser=True).first()
        acceptees = [c for c in Candidats.objects.filter(statut="accepte").select_related("formation", "configVague")]
        for idx, cand in enumerate(acceptees):
            prix = Decimal(cand.prix_inscription or cand.formation.prix)
            # profil de paiement: soldé / partiel / aucun
            profil = idx % 4
            montants = []
            if profil == 0:
                montants = [prix]  # soldé
            elif profil == 1:
                montants = [prix / 2]  # partiel
            elif profil == 2:
                montants = [prix / 3, prix / 3]  # partiel 2 versements
            else:
                montants = []  # aucun
            for k, montant in enumerate(montants):
                montant = montant.quantize(Decimal("1"))
                if montant <= 0:
                    continue
                jeton = uuid.uuid5(uuid.NAMESPACE_URL, f"demo-paiement-{cand.pk}-{k}")
                Paiement.objects.get_or_create(
                    jeton=jeton,
                    defaults={
                        "candidats": cand,
                        "configVague": cand.configVague,
                        "formation": cand.formation,
                        "montant": montant,
                        "date": self.now - timedelta(days=random.randint(1, 90), hours=k * 3),
                        "mode": MODES[(idx + k) % len(MODES)],
                    },
                )
            # quelques paiements annulés
            if idx % 9 == 0 and montants:
                jeton_annule = uuid.uuid5(uuid.NAMESPACE_URL, f"demo-paiement-annule-{cand.pk}")
                Paiement.objects.get_or_create(
                    jeton=jeton_annule,
                    defaults={
                        "candidats": cand,
                        "configVague": cand.configVague,
                        "formation": cand.formation,
                        "montant": Decimal("5000"),
                        "date": self.now - timedelta(days=20),
                        "mode": "mobile_money",
                        "annule_le": self.now - timedelta(days=10),
                        "annule_motif": "[DEMO] Erreur de saisie de montant.",
                        "annule_par": admin,
                    },
                )

    def _creer_resultats(self, candidatures, formations):
        decisions = ["admis", "admis", "non_admis", "abandon"]
        acceptees = list(Candidats.objects.filter(statut="accepte").select_related("configVague"))
        for i, cand in enumerate(acceptees):
            # résultats surtout pour anciennes vagues / une partie
            if i % 3 == 0:
                continue
            decision = decisions[i % len(decisions)]
            Resultat.objects.get_or_create(
                candidats=cand,
                defaults={
                    "configVague": cand.configVague,
                    "decision": decision,
                },
            )

    def _creer_progression(self, candidatures):
        acceptees = Candidats.objects.filter(statut="accepte").select_related("formation")
        for i, cand in enumerate(acceptees):
            chapitres = list(Chapitres.objects.filter(modules__formation=cand.formation, est_active=True).order_by("modules__ordre", "ordre")[:12])
            if not chapitres:
                continue
            # terminer une partie des chapitres
            ratio = [0.0, 0.25, 0.5, 0.75, 1.0][i % 5]
            n = int(len(chapitres) * ratio)
            for chap in chapitres[:n]:
                ChapitreTermine.objects.get_or_create(candidats=cand, chapitre=chap)

    def _creer_notifications(self, etudiants):
        messages = [
            ("Votre candidature a été acceptée. Bienvenue à SAREF Academy !", "/etudiant/candidatures/"),
            ("Votre paiement a bien été enregistré.", "/etudiant/paiements/"),
            ("Un nouveau chapitre est disponible dans votre formation.", "/etudiant/formations/"),
            ("N'oubliez pas de continuer votre progression cette semaine.", "/etudiant/"),
            ("Votre résultat est disponible.", "/etudiant/candidatures/"),
        ]
        for i, etu in enumerate(etudiants[:50]):
            msg, lien = messages[i % len(messages)]
            Notification.objects.get_or_create(
                etudiant=etu,
                message=f"[DEMO] {msg}",
                defaults={"lien": lien, "lu": (i % 3 != 0)},
            )
