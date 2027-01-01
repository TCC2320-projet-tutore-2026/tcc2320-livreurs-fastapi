# Données personnelles

Ce que l'application garde sur les personnes, pourquoi, et ce qui reste à faire avant de l'ouvrir au public. Mis à jour le 31 décembre 2026 pour Livra, notre application. Relu le 26 décembre 2026 avec le texte officiel de la loi togolaise n° 2019-014 du 29 octobre 2019 ([Journal officiel n° 26 ter, PDF](https://www.afapdp.org/wp-content/uploads/2020/02/TOGO-JOS_29_10_2019-64E-ANNEE-N%C2%B026-TER.pdf)).

Ce document a été écrit par notre groupe. Ce n'est pas l'avis d'un juriste.

## Qui est responsable

Le groupe TCC2320, qui a créé l'application. L'adresse où écrire n'est pas encore choisie. Elle est à ajouter avant la publication, par le réglage `CONTACT` de Livra.

## Ce que nous gardons

### Sur le serveur

| Donnée | Pourquoi | Combien de temps |
|---|---|---|
| Nom | S'adresser au livreur, le reconnaître dans l'administration | Jusqu'à la fermeture du compte |
| Téléphone | Se connecter | Jusqu'à la fermeture du compte |
| Email, facultatif | Recevoir un code en cas de mot de passe oublié. Les comptes de la première application s'en servaient pour se connecter | Jusqu'à la fermeture du compte |
| Mot de passe, haché | Se connecter. Personne ne peut le lire | Jusqu'à la fermeture du compte |
| Engin | Écarter les voies interdites | Sans limite |
| Date d'inscription | Compter les nouveaux comptes | Sans limite, sans nom après la fermeture du compte |
| Accord à la géolocalisation, sa date et la version du texte accepté | Prouver l'accord | Sans limite |
| Suspensions et réactivations : motif, date, nom de l'administrateur | Les expliquer au livreur, savoir qui a décidé | Motif : jusqu'à la fermeture du compte. Le reste : sans limite |
| Tournées : lieux de livraison, leur quartier, description des colis si le livreur en écrit une, et chemin calculé depuis la position du livreur | Guider, montrer l'historique | 12 mois après la fin de la tournée, ou jusqu'à la fermeture du compte |
| Tournées : dates, nombre de colis, kilomètres | Montrer l'historique, établir les statistiques | Sans limite, sans nom après la fermeture du compte |
| Signalements : rue, position du livreur, heure | Connaître l'état des routes | Sans limite : rien ne s'efface (RG5) |
| Session, sous forme d'empreinte | Rester connecté | 30 jours après le dernier usage, jeton de renouvellement compris ; 12 heures pour un administrateur |
| Code par email, haché | Changer de mot de passe | 15 minutes, puis effacé à une demande suivante ; 24 heures pour une invitation |
| Mots de passe refusés, email ou téléphone illisible | Bloquer les essais répétés | 15 minutes, puis effacés à la connexion suivante |
| Nom et email des administrateurs | Ouvrir la page d'administration | Jusqu'à leur retrait. Le nom reste à côté des suspensions qu'ils ont décidées |

Le numéro de téléphone ne sert qu'à se connecter : l'API n'appelle pas et n'envoie pas de SMS. Nous ne demandons ni pièce d'identité, ni aucune des données dites sensibles par la loi.

### Dans le téléphone

La session, le profil, la tournée en cours et les livraisons à envoyer, chiffrés. Ils s'effacent à la déconnexion ; les livraisons pas encore envoyées restent jusqu'à leur envoi, sans nom ni position, comme les kilomètres de la tournée en cours. La fermeture du compte efface tout. Les morceaux de carte déjà vus restent un temps dans le téléphone.

### La position

- Elle n'est lue que si le livreur a donné son accord, en cochant une case vide au départ.
- Pendant la navigation, elle reste dans le téléphone. L'application ne la lit jamais en arrière-plan.
- Elle ne part au serveur que pour un calcul, un signalement, une recherche de lieu ou les rues proches, jamais en continu. Pour les deux derniers, le serveur s'en sert pour répondre et ne la garde pas.
- Le livreur peut retirer son accord à tout moment dans son profil. Le calcul, le guidage et le signalement s'arrêtent alors : l'application reste sur l'écran qui demande l'accord. Le livreur peut y fermer son compte, ou revenir au profil en le redonnant.

### Les clients

L'application ne demande rien sur eux. Un livreur pourrait écrire un nom dans le libellé d'un colis : l'application et le [guide](guide_livreur.md) lui demandent de ne pas le faire.

## Qui les reçoit

| Qui | Quoi |
|---|---|
| Les administrateurs, membres de notre groupe | Sur la page d'administration : le nom, l'email et les signalements des comptes contredits ou suspendus, et des statistiques sans nom. Dans celle de Livra : le nom et le téléphone de tous les livreurs |
| Les autres livreurs | Rien sur la personne. Ils voient seulement les routes écartées |
| OpenFreeMap, qui fournit le fond de carte, hors du Togo | L'adresse Internet du téléphone et la zone de carte affichée |
| Google (Gmail), hors du Togo | L'email du livreur et le message qui contient son code |
| Render, l'hébergeur prévu, hors du Togo (serveur à Francfort, en Allemagne) | Tout ce que l'application envoie au serveur. Par son réseau passent aussi les adresses demandées, qui contiennent une position dans deux cas : chercher un lieu, ou toucher une rue |
| Neon, qui garde la base, hors du Togo (serveur à Francfort, en Allemagne) | Toutes les données enregistrées |

Rien n'est vendu ni utilisé pour de la publicité. Valhalla tourne sur notre serveur : les positions du calcul ne sortent pas.

## Les droits du livreur

| Droit | Comment |
|---|---|
| Être informé (art. 18 et 35) | La politique de données personnelles, avant de donner son accord et dans le profil |
| Consentir et changer d'avis (art. 14) | La case à cocher après l'inscription ; « Retirer mon accord à la géolocalisation » dans le profil |
| Accéder à ses données, en recevoir une copie (art. 39 et 40) | Profil et historique dans l'application ; copie complète sur demande écrite |
| Rectifier (art. 46) | Nom, téléphone, email et engin dans le profil ; le reste sur demande, réponse sous un mois |
| S'opposer, faire effacer (art. 45 à 48) | « Fermer mon compte » ; le reste sur demande, réponse sous un mois |
| Se plaindre | À l'IPDCP, l'Instance de protection des données à caractère personnel (art. 13 et 47) |

### Répondre à une demande de copie

Vérifier d'abord que la demande vient bien de l'adresse email ou du téléphone du compte. Pour un compte ouvert avec un téléphone, remplacer `lower(email)` par `telephone` et l'adresse par le numéro (`+228...`). Puis, dans `psql`, sur la base :

```sql
\set email 'adresse@exemple.tg'
SELECT nom, email, telephone, date_inscription, engin, statut_compte, motif_suspension,
       consentement_gps, date_consentement, version_consentement
  FROM livreur WHERE lower(email) = lower(:'email');
SELECT t.date_creation, t.date_fin, t.engin, t.distance_parcourue_km,
       p.libelle_repere, p.quartier, p.description, p.latitude, p.longitude, p.statut
  FROM tournee t JOIN livreur l ON l.id = t.livreur_id
  LEFT JOIN point_livraison p ON p.tournee_id = t.id
  WHERE lower(l.email) = lower(:'email') ORDER BY t.date_creation, p.rang_passage;
SELECT s.horodatage, s.type, r.nom_voie, s.latitude, s.longitude, s.statut
  FROM signalement s JOIN livreur l ON l.id = s.livreur_id JOIN route r ON r.id = s.route_id
  WHERE lower(l.email) = lower(:'email') ORDER BY s.horodatage;
SELECT d.prise_le, d.type, d.motif
  FROM decision_compte d JOIN livreur l ON l.id = d.livreur_id
  WHERE lower(l.email) = lower(:'email') ORDER BY d.prise_le;
```

## La sécurité

- Mots de passe, codes et sessions ne sont gardés que sous une forme illisible.
- Un livreur n'accède qu'à ses propres données. Un compte suspendu n'accède plus à rien.
- La page d'administration a ses propres comptes, qu'aucune inscription publique ne crée.
- Ni mot de passe, ni session, ni position dans le journal du serveur. Il contient en revanche l'adresse Internet des téléphones et la page demandée. Ce qui suit le « ? » d'une adresse, comme un lieu cherché ou une position, en est retiré.
- **À faire dans Livra avant la publication** : refuser une adresse de serveur sans `https`.

Les contrôles faits sont dans le [rapport de tests](verification.md#sécurité).

## Où nous en sommes avec la loi

| Article | Ce qu'il demande | État |
|---|---|---|
| 6 et 10 | Déclarer l'application à l'IPDCP et attendre son récépissé, un mois au plus, renouvelable une fois | **À faire** avant la mise en service |
| 14 | L'accord de la personne | Fait |
| 16 | Garder le strict nécessaire, pas plus longtemps que nécessaire | **Partiel** : les lieux et les trajets s'effacent, mais un compte qui ne sert plus reste ouvert (voir plus bas) |
| 18 et 35 | Informer avant de recueillir les données | Fait, sauf l'adresse du responsable, **à ajouter** avant la publication |
| 20 | Un contrat écrit avec l'hébergeur | **À faire** avec Render et Neon, avant de vrais livreurs |
| 28 à 30 | Un transfert hors du Togo demande un pays qui protège assez les données et l'information préalable de l'IPDCP, qui rend un avis ; sinon, son autorisation | **À faire**, pour Render, Neon, Google et OpenFreeMap |
| 39 à 48 | Accès, rectification, opposition, effacement | Fait dans l'application ou sur demande |
| 51 | Un engagement écrit de chaque personne qui accède aux données | **À faire** : à signer par les administrateurs |
| 52 | Protéger les données, les sauvegarder, savoir qui y a accédé | **Partiel** : la base note qui suspend ou réactive un compte, pas qui le consulte. L'offre gratuite de Neon ne permet de revenir que 6 heures en arrière : sans sauvegarde quotidienne, n'y mettre que des comptes d'essai |

## Décidé par le groupe

Le 26 décembre 2026 :

1. **Responsable** : le groupe TCC2320. Son adresse de contact sera ajoutée avant la publication.
2. **Compte fermé** : on efface les lieux et les trajets, on garde les chiffres.
3. **Anciennes tournées** : les lieux et les trajets s'effacent après 12 mois.
4. **Suspensions** : on garde qui a décidé, quand et pourquoi.

## Reste à trancher

**Que faire d'un compte qui ne sert plus ?** Il reste ouvert, avec son nom et son email. S'il a laissé une tournée non terminée, les lieux de cette tournée restent aussi.
