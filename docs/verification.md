# Rapport de tests et de validation

## En bref

| | |
|---|---|
| Exigences du cahier des charges | 38 sur 38 ont une preuve. EF8.1 et EF9.4 attendent l'hébergement pour être complètes |
| Règles de gestion | 11 sur 11 |
| Tests automatiques | 562 : 425 pour l'API, 119 pour l'application, 18 pour la page web. Tous réussis, à des dates différentes (voir ci-dessous) |
| Bugs trouvés pendant la validation | 3, tous corrigés |
| Pas encore vérifié | L'usage sur un vrai téléphone et dans la rue, et l'application publiée avec un vrai serveur en `https` |

Fait le 26 décembre 2026, sur un PC Windows 11 avec PostgreSQL 18, Valhalla 3.9.3 et la carte OpenStreetMap du Togo.

**Mis à jour le 30 décembre 2026**, avec l'API de l'application Flutter. Ce jour-là, 419 tests de l'API sur 425 ont été relancés et réussis. N'ont pas été relancés : les 6 qui demandent le vrai Valhalla, et ceux de `mobile/` et `web/`, dont seule une limite de réglage a changé.

## Comment nous avons testé

- **Tests de l'API** : `api/tests/`, cités `fichier::test`.
- **Tests du mobile** : `mobile/test/`, cités par leur nom entre guillemets.
- **Tests du web** : `web/src/tests/`.
- **Scénario** : la démonstration (`python -m app.demonstration`), jouée dans deux applications de livreurs et la page d'administration ouvertes en même temps, avec les vraies rues de Lomé.
- **À la main** : chaque écran dans Chrome ; la position, la navigation et le mode avion aussi dans l'émulateur Android.

Pour relancer les tests : [documentation technique](documentation_technique.md#vérifier-linstallation).

## Exigences fonctionnelles

| Réf. | Exigence | Preuve |
|---|---|---|
| EF1.1 | Rien sans compte | `test_comptes::test_toutes_les_autres_routes_sont_fermees` ; les 57 routes fermées de l'API essayées sans jeton et avec un faux jeton répondent 401 |
| EF1.2 | Inscription, connexion, profil | `test_comptes::test_inscription`, `test_comptes::test_modifier_le_profil`, « avec la position, puis réouverture déjà connecté » |
| EF1.3 | Engin déclaré et modifiable | `test_comptes::test_modifier_le_profil`, « changer de nom et d’engin », « changer d’engin demande un nouveau calcul » |
| EF1.4 | Consentement explicite et information sur les données | `test_comptes::test_retirer_puis_redonner_le_consentement`, « le refus du téléphone n’est pas pris pour un accord », « sans accord, rien n’est lu ni envoyé », « les écrans sans compte tiennent » |
| EF1.5 | Compte suspendu bloqué | `test_comptes::test_compte_suspendu`, « en cours d’usage, tout est bloqué jusqu’à la levée », scénario |
| EF2.1 | Point saisi par lieu ou sur la carte | `test_lieux::test_recherche`, « dix colis à la suite, puis leur ordre », « en touchant la carte, avec le nom de la rue » |
| EF2.2 | Urgent ou non | `test_tournees::test_priorite_par_defaut`, « un geste sur « Urgent », puis un nouveau calcul » |
| EF2.3 | Ajout ou retrait en route | `test_calcul::test_retirer_puis_recalculer`, « ajouter ou retirer en route recalcule au retour » |
| EF2.4 | Livré ou client absent | `test_tournees::test_marquer_garde_l_ordre`, « un trajet complet, du premier au dernier colis » |
| EF2.5 | Tournée finie archivée | `test_tournees::test_vie_complete`, `test_tournees::test_tournee_archivee_figee` |
| EF3.1 | Position de départ | `test_calcul::test_calcul`, « chaque panne du GPS a son explication » |
| EF3.2 | Position et heure jointes au signalement | `test_signalements::test_contenu_de_la_reponse`, « une rue se signale en trois gestes » |
| EF3.3 | Écart au chemin transmis | « il faut trois constats de suite », « un écart provoque un seul recalcul » |
| EF4.1 | Fond de carte d'un tiers | « la carte s’ouvre sur Lomé et nomme ses auteurs » |
| EF4.2 | Points, ordre, chemin et position tracés | « un trajet complet, du premier au dernier colis », scénario |
| EF4.3 | Guidage léger, sans voix | « la carte suit le livreur jusqu’à ce qu’il la déplace », scénario |
| EF4.4 | Rue choisie sans quitter la navigation | `test_carte::test_rue_touchee`, « on change de rue ou on renonce sans quitter la carte » |
| EF4.5 | Routes écartées visibles | `test_calcul::test_routes_ecartees_selon_l_engin`, « confirmée, la route apparaît écartée » |
| EF5.1 | Quatre choix, quelques gestes | « une rue se signale en trois gestes », « une voie interdite demande à quel engin » |
| EF5.2 | Auteur, rue, position, heure | `test_signalements::test_contenu_de_la_reponse` |
| EF5.3 | Seulement avec une connexion | « sans réseau, rien ne part et rien n’attend » |
| EF6.1 | Plusieurs livreurs différents | `test_signalements::test_scenario_complet`, `test_signalements::test_un_livreur_seul_ne_valide_rien`, scénario |
| EF6.2 | États, interdictions et plages à jour | `test_signalements::test_voie_interdite_selon_l_engin`, `test_signalements::test_embouteillage_meme_jour_et_meme_heure` |
| EF6.3 | Heures d'embouteillage déduites | `test_signalements::test_embouteillage_meme_jour_et_meme_heure`, `test_demonstration::test_donnees_de_demonstration` |
| EF6.4 | Comptes contredits repérés | `test_signalements::test_comptes_contredits`, `test_administration::test_comptes_reperes`, scénario |
| EF7.1 | Ordre et chemin calculés | `test_calcul::test_calcul`, `test_moteur::test_contre_un_calcul_naif` |
| EF7.2 | Urgents, puis le plus vite atteint | `test_moteur::test_urgents_d_abord_puis_le_plus_vite_atteint` |
| EF7.3 | Routes dégradées et interdites évitées | `test_moteur::test_routes_ecartees_contournees`, `test_carte_reelle::test_rue_evitee`, scénario |
| EF7.4 | Embouteillage comparé au détour | `test_moteur::test_exemple_du_dossier`, `test_moteur::test_traverser_l_embouteillage_peut_etre_plus_rapide` |
| EF7.5 | Recalcul | `test_calcul::test_recalcul`, « un écart provoque un seul recalcul » |
| EF7.6 | Calcul sur le serveur | `test_calcul::test_calcul`, « sans réseau, le calcul attend » |
| EF8.1 | Tout est en base | `test_modeles::test_la_base_refuse`, sauvegarde et restauration ci-dessous. L'hébergeur n'est pas encore choisi |
| EF8.2 | Historique du livreur | `test_tournees::test_historique`, « la liste, puis le détail d’une tournée » |
| EF8.3 | Le passé affine les calculs | `test_signalements::test_scenario_complet`, `test_administration::test_statistiques` (durée d'arrêt conseillée) |
| EF9.1 | Seuils réglables | `test_administration::test_changer_un_seuil_change_la_validation` |
| EF9.2 | Suspension | `test_administration::test_suspendre_puis_reactiver`, scénario |
| EF9.3 | Paramètres de l'algorithme | `test_calcul::test_embouteillage_et_parametres_lus_en_base`, `web/src/tests/App.test.tsx` |
| EF9.4 | Statistiques et mises à jour | `test_administration::test_statistiques`, `test_socle::test_une_mise_a_jour_ne_perd_rien`. La publication attend l'hébergement |

## Application Flutter (`/v1`)

Livra a son propre dépôt. Ses adresses passent par le même moteur et la même validation, déjà couverts ci-dessus ; ces tests vérifient ce qui lui est propre. T désigne `test_v1_livreur`, A `test_v1_administration` ; les phrases entre guillemets sont les tests de Livra, dans son dépôt (95 tests, tous réussis le 30 décembre 2026).

| Sujet | Preuve |
|---|---|
| Compte avec un téléphone (EF1.1, EF1.2) | `T::test_inscription`, `T::test_connexion`, `T::test_modifier_le_profil`, `T::test_changer_d_email` |
| Mot de passe oublié (EF1.2) | `T::test_mot_de_passe_oublie`, « mot de passe oublié » |
| Session renouvelée | `T::test_renouveler_la_session`, `T::test_renouvellement_refuse` |
| Rien sans consentement, accord retiré (EF1.4) | `T::test_consentement_exige`, `T::test_retirer_son_accord`, « retirer son accord, puis fermer son compte » |
| Fermeture du compte | `T::test_fermer_son_compte`, `T::test_fermer_le_compte_efface_le_telephone` |
| Compte suspendu : seul le motif est lisible (EF1.5) | `T::test_compte_suspendu` |
| Urgence de 1 à 5 (EF2.2, RG2) | `T::test_creer_une_tournee`, `test_moteur`, `test_modeles::test_la_base_refuse` |
| Recalcul, ajout, retrait (EF2.3, RG8) | `T::test_recalculer_apres_un_ecart_un_ajout_ou_un_retrait`, `T::test_marquage_pendant_un_recalcul` |
| Marquer, annuler, terminer (EF2.4, EF2.5) | `T::test_marquer_annuler_terminer` |
| Kilomètres mesurés et heure de fin (EF8.2) | `T::test_terminer_avec_ses_mesures`, « un trajet s’additionne » |
| Hors connexion (RG9) | « sans réseau, les statuts attendent puis partent », « rouverte sans réseau, l’application garde la tournée », « un statut refusé est annoncé » |
| Carte en panne : rien d'enregistré à moitié | `T::test_carte_en_panne` |
| Signaler puis réintégrer (EF5.1, EF6.1, RG3, RG4) | `T::test_signaler_puis_reintegrer`, `T::test_voie_interdite_a_un_engin` |
| Embouteillage et tranche horaire (RG6) | `T::test_embouteillage_traverse`, `T::test_tranche_de_deux_heures` |
| Historique et bilan (EF8.2) | `T::test_historique_et_resume` |
| Données d'un autre livreur | `T::test_tournee_d_un_autre` |
| Journal sans position | `T::test_le_journal_ne_garde_pas_la_position` |
| Suspension décidée par l'équipe (EF9.2, RG11) | `A::test_suspendre_avec_un_motif`, `A::test_un_livreur_n_ouvre_pas_l_administration` |
| Réglages (EF9.1, EF9.3) | `A::test_reglages`, `A::test_reglage_refuse`, `A::test_facteur_et_duree_d_arret` |
| Statistiques et signalements (EF9.4) | `A::test_statistiques`, `A::test_signalements_groupes` |

**Essai réel** : le code de Livra qui parle au serveur a été lancé contre cette API et une vraie base, du compte jusqu'à la suspension, avec le mot de passe oublié, l'accord retiré et la fermeture du compte. L'envoi par Gmail était remplacé par un fichier. Valhalla y était remplacé par un faux et la ville était inventée. Dans Chrome, sur les vrais écrans : inscription, accord, fiche d'une rue, recherche de « deckon », calcul d'une tournée, tableau de bord et réglages de l'équipe. Réseau coupé pendant la navigation : le colis marqué « livré » est parti seul au retour, puis la tournée s'est archivée. Mot de passe oublié, accord retiré et compte fermé, de bout en bout, sur le fond de carte d'OpenStreetMap.

## Règles de gestion

| Réf. | Règle | Preuve |
|---|---|---|
| RG1 | Compte actif seulement | `test_comptes::test_toutes_les_autres_routes_sont_fermees`, `test_comptes::test_compte_suspendu` |
| RG2 | Urgents d'abord, puis le plus vite atteint | `test_moteur::test_urgents_d_abord_puis_le_plus_vite_atteint`, `test_moteur::test_le_plus_proche_n_est_pas_la_tournee_la_plus_courte` |
| RG3 | Validation par plusieurs comptes | `test_signalements::test_un_livreur_seul_ne_valide_rien`, `test_signalements::test_types_differents_ne_s_additionnent_pas`, `test_signalements::test_seuils_lus_en_base` |
| RG4 | Réintégration par les livreurs | `test_signalements::test_un_livreur_seul_ne_reintegre_rien`, `test_signalements::test_praticable_leve_l_etat_degrade_pour_tous` |
| RG5 | Aucun signalement effacé | `test_modeles::test_un_signalement_ne_se_supprime_pas`, `test_chargement::test_recharger_garde_ce_que_les_livreurs_ont_dit`. Encore refusé dans une base restaurée |
| RG6 | Embouteillage : pénalité, pas exclusion | `test_moteur::test_exemple_du_dossier`, `test_moteur::test_embouteillage_sans_detour` |
| RG7 | Interdiction selon l'engin | `test_calcul::test_routes_ecartees_selon_l_engin`, `test_signalements::test_voie_interdite_selon_l_engin` |
| RG8 | Recalcul | « un écart provoque un seul recalcul », « ajouter ou retirer en route recalcule au retour » |
| RG9 | Hors connexion | « en mode avion, tout arrive au serveur plus tard », « une réponse perdue ne crée pas de doublon », et l'étape 17 dans l'émulateur Android en mode avion |
| RG10 | Trois statuts | `test_modeles::test_la_base_refuse_une_valeur_inconnue`, `test_tournees::test_corriger_un_marquage` |
| RG11 | Suspension décidée par le groupe | `test_administration::test_suspendre_puis_reactiver`, `test_administration::test_suspension_refusee` |

## Performance

Sur le PC de développement, tournées tirées au hasard dans Lomé.

| Calcul | Quelques rues signalées | 110 rues signalées |
|---|---|---|
| 10 colis | 0,3 à 0,5 s | 1 s |
| 20 colis | 0,7 s | 1,7 s |
| 40 colis, le maximum | 1,6 s | 4,6 s |
| 40 colis, 5 livreurs en même temps | 2 à 3 s | 5 à 6 s |
| 40 colis, 10 livreurs en même temps | 4 à 5 s | 10 à 11 s |

Pendant ces calculs, les autres demandes répondent toujours en moins de 0,4 s.

## Sécurité

| Contrôle | Résultat |
|---|---|
| Données d'un autre livreur | 404 partout, et sa tournée reste intacte (`test_tournees::test_tournee_d_un_autre`) |
| Administration avec un jeton de livreur | 401 partout (`test_administration::test_les_deux_sortes_de_comptes_sont_separees`) |
| Journal du serveur après 2 000 demandes | Ni mot de passe, ni jeton, ni position, ni email |
| Journal du serveur après une erreur de la base | Il écrivait les valeurs : corrigé (`test_socle::test_une_erreur_de_la_base_ne_montre_pas_les_valeurs`) |
| Journal de l'application publiée | Ni adresse de carte, ni email, ni lieu, dans Chrome comme dans l'émulateur Android |
| Serveur au certificat inconnu | L'application publiée refuse de s'y connecter |
| Mise à jour signée avec une autre clé | Android la refuse |
| Historique de Git | Aucun secret |
| Suspensions et réactivations | L'auteur, l'heure et le motif sont gardés (`test_administration::test_chaque_decision_garde_son_auteur`) |
| Failles connues des paquets | Aucune, en Python (`pip-audit`) comme en JavaScript (`pnpm audit`) |

## Données conservées

- **Sauvegarde puis restauration** : toutes les lignes et les 167 règles de la base sont retrouvées à l'identique (commandes dans `api/README.md`).
- **Mise à jour d'une base remplie** : aucun signalement, aucune tournée, aucun réglage perdu (`test_socle::test_une_mise_a_jour_ne_perd_rien`).
- **Lieux effacés après 12 mois ou à la fermeture du compte** : l'historique et les statistiques ne changent pas (`test_conservation`). Vérifié aussi dans la démonstration, avec trois tournées vieillies de 400 jours.

## Bugs trouvés et corrigés

1. **En voiture, aucun calcul possible à partir de 20 colis.** Valhalla accepte par défaut moins d'arrêts en voiture qu'à moto. Corrigé dans `valhalla/reglages.json`, avec `test_carte_reelle::test_tournee_pleine`.
2. **Une erreur de la base écrivait des emails ou des positions dans le journal du serveur.** Corrigé dans `app/base.py` et `app/erreurs.py`.
3. **Dans la démonstration, le détail d'une ancienne tournée ne s'ouvrait jamais.** Ses données inventées étaient incomplètes. Corrigé dans `app/demonstration.py`, avec `test_demonstration::test_donnees_de_demonstration`.

## Ce qui reste à vérifier

| Quoi | Pourquoi |
|---|---|
| Livra avec le vrai Valhalla et les rues de Lomé | L'essai du 30 décembre utilisait une petite ville inventée |
| Livra sur Android | Essayée seulement dans Chrome |
| Une vraie tournée dans Lomé, à moto et en voiture | Il faut un téléphone Android. À vérifier surtout : la précision du GPS, la lecture au soleil, la batterie et les données mobiles consommées |
| L'application publiée avec un vrai serveur | Il n'y a pas encore d'hébergement en `https`. La version 1.0.0 a été essayée dans l'émulateur avec une copie identique, sauf l'adresse de l'API : calcul, navigation, marquage en mode avion, fermeture forcée, envoi au retour du réseau |
| Les temps de trajet et la durée d'un arrêt | Valeurs de départ, à comparer avec de vraies tournées. La page d'administration calcule l'écart |
| L'avis de vrais livreurs | Aucun ne l'a encore essayée |
| Le serveur chez un hébergeur | Il n'est pas encore choisi : vitesse, sauvegarde quotidienne et envoi des emails sont à revoir |
