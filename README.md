<p align="center">
  <img src="assets/banner.png" alt="N3rdy, le bot mangeur de cartes graphiques" width="100%">
</p>

# N3rdy

**N3rdy** est un bot Discord privé, pensé pour un serveur entre potes qui jouent à plein de jeux
(Minecraft, League of Legends, Valorant, osu!, Phasmophobia, Genshin Impact…).
Il gère les niveaux, l'accueil, les rôles, la modération, les actus gaming, une radio lo-fi,
une IA au caractère de nerd, des quiz, et plein de petits services pour les joueurs.

> Slogan : « le bot mangeur de cartes graphiques »

- Écrit en **Python 3.11+** avec **discord.py 2.x**
- **Uniquement des commandes slash** (tape `/` dans Discord)
- Données enregistrées dans une base **SQLite** (`n3rdy.db`)
- **Aucun « intent privilégié »** : il ne lit pas le contenu des messages et ne demande ni
  « Server Members » ni « Presence »

---

## Sommaire

1. [Ce que sait faire N3rdy](#ce-que-sait-faire-n3rdy)
2. [Installation](#installation)
3. [Configuration (.env)](#configuration-env)
4. [Lancer le bot](#lancer-le-bot)
5. [Inviter le bot sur ton serveur](#inviter-le-bot-sur-ton-serveur)
6. [Personnaliser N3rdy](#personnaliser-n3rdy)
7. [Structure du projet](#structure-du-projet)
8. [Sécurité](#sécurité)
9. [Services et sources de données](#services-et-sources-de-données)

---

## Ce que sait faire N3rdy

Les commandes marquées 🔒 sont réservées aux administrateurs (le bot les cache aux autres membres).
Les noms entre `[crochets]` sont des options facultatives.

### 🏆 Niveaux et XP

Chaque message rapporte de l'XP (entre 15 et 25, avec une pause de 60 secondes entre deux gains
pour éviter le spam). Les messages des bots, les messages privés et les messages système ne comptent pas.

| Commande | Ce qu'elle fait |
|---|---|
| `/rank [membre]` | Affiche le niveau, l'XP et la place au classement |
| `/leaderboard` | Le top 10 du serveur |
| `/level config [salon]` 🔒 | Voir les réglages ou choisir le salon des annonces de niveau |
| `/level set membre niveau` 🔒 | Fixer le niveau d'un membre |
| `/level reset membre` 🔒 | Remettre un membre à zéro |
| `/level reward add niveau role` 🔒 | Donner automatiquement un rôle à partir d'un niveau |
| `/level reward remove niveau` 🔒 | Retirer cette récompense |

### 👋 Bienvenue

N3rdy souhaite la bienvenue aux nouveaux membres dans le salon de ton choix.

| Commande | Ce qu'elle fait |
|---|---|
| `/welcome config [salon] [desactiver]` 🔒 | Choisir le salon de bienvenue (ou le désactiver) |
| `/welcome test` 🔒 | Voir le message de bienvenue avec ton propre profil |

### 🎭 Rôles à boutons

| Commande | Ce qu'elle fait |
|---|---|
| `/roles publier titre role1 [role2 … role8]` 🔒 | Publie un message avec un bouton par rôle : un clic donne ou retire le rôle |

Les rôles qui donnent des permissions sensibles (administrateur, bannir, etc.) sont refusés.
Les boutons continuent de marcher après un redémarrage du bot.

### 🛡️ Modération

| Commande | Ce qu'elle fait |
|---|---|
| `/warn membre raison` 🔒 | Avertit un membre (la raison est enregistrée) |
| `/warnings membre` 🔒 | Liste les avertissements d'un membre |
| `/clearwarns membre` 🔒 | Efface ses avertissements |
| `/warnconfig [seuil] [duree]` 🔒 | Règle la sanction automatique : par défaut, **3 avertissements = 60 minutes d'exclusion temporaire** (`0` pour désactiver) |

Le bot refuse d'agir sur les bots, sur le propriétaire du serveur et sur les membres plus gradés que lui.

### 📰 Actus gaming

N3rdy lit des flux RSS (Jeuxvideo.com, Gamekult, ActuGaming, Gameblog, Eurogamer, Rock Paper Shotgun,
PC Gamer) et publie les nouveaux articles dans un salon, sans doublons. Vérification toutes les 25 minutes.

| Commande | Ce qu'elle fait |
|---|---|
| `/actus salon salon` 🔒 | Choisir le salon des actus |
| `/actus sources` 🔒 | Voir la liste des sources |
| `/actus ajouter nom url` 🔒 | Ajouter un flux RSS |
| `/actus retirer nom` 🔒 | Retirer une source |
| `/actus pause` 🔒 | Mettre les actus en pause, ou les reprendre |

### 🎁 Jeux gratuits

Une alerte dans un salon quand un jeu PC devient gratuit (Epic Games Store, Steam, GOG).
Vérification toutes les heures.

| Commande | Ce qu'elle fait |
|---|---|
| `/gratuits salon salon` 🔒 | Choisir le salon des alertes |
| `/gratuits stop` 🔒 | Arrêter les alertes |

### 🎵 Radio lo-fi

N3rdy rejoint ton salon vocal et joue de la musique : un flux autorisé, un fichier, ou un dossier entier.
Il repart tout seul après 3 minutes sans personne, et se reconnecte en cas de coupure.

| Commande | Ce qu'elle fait |
|---|---|
| `/lofi play` | Joue la radio dans ton salon vocal |
| `/lofi stop` | Arrête la radio |
| `/lofi volume niveau` | Règle le volume (0 à 100) |

### 🤖 Intelligence artificielle

| Commande | Ce qu'elle fait |
|---|---|
| `/ask question` | Pose une question à N3rdy, qui répond dans un encadré avec son caractère de nerd |

L'IA passe par [Groq](https://groq.com) (modèle `openai/gpt-oss-120b` par défaut) et **les questions
sont envoyées à ce service** : n'y mets pas d'informations personnelles.
Garde-fous qui contrôlent le coût :

- **10 questions par personne et par jour**, **50 pour tout le serveur** (le compteur repart à minuit)
- **30 secondes d'attente** entre deux questions
- réponses courtes, et message clair si le quota gratuit de Groq est atteint
- une question qui échoue ne compte pas dans le quota

### 🧠 Quiz gaming

Un quiz à boutons pour animer une soirée : 29 questions sur Minecraft, LoL, Valorant, osu!,
Phasmophobia, Genshin Impact et le matériel PC. Chaque bonne réponse rapporte de l'XP.

| Commande | Ce qu'elle fait |
|---|---|
| `/quiz lancer [questions]` 🔒 | Lance un quiz de 1 à 20 questions dans le salon (20 secondes par question) |
| `/quiz stop` 🔒 | Arrête le quiz en cours |

Chaque bonne réponse vaut **20 XP**, ajoutés au niveau du membre à la fin du quiz.

### 🍽️ N3rdy mange des cartes graphiques

| Commande | Ce qu'elle fait |
|---|---|
| `/nourrir carte` | Tu donnes une carte graphique à manger à N3rdy (de la GT 710 à la RTX 5090) et il la note sur 10 |
| `/repas` | Le classement des meilleurs cuisiniers |

Une carte par heure et par personne.

### ⛏️ Minecraft

| Commande | Ce qu'elle fait |
|---|---|
| `/mc [adresse]` | État d'un serveur Java : en ligne ou non, joueurs, version, message d'accueil |
| `/skin pseudo` | Le skin d'un joueur Java |
| `/mcconfig adresse` 🔒 | Enregistre le serveur du groupe (utilisé par `/mc`) |
| `/mcalerte [salon]` 🔒 | Annonce quand le serveur s'allume ou s'éteint (sans salon : arrête) |

Quand le serveur enregistré est allumé, le statut de N3rdy affiche le nombre de joueurs.
Le serveur doit être accessible par Internet, et les informations peuvent avoir jusqu'à 5 minutes de retard.

### 🎮 Profils de jeu

Chacun enregistre ses identifiants pour que les potes puissent s'ajouter facilement.
Jeux gérés : Genshin Impact (UID), Valorant et League of Legends (Riot ID), osu! et Minecraft (pseudo),
Steam (code ami, pratique pour Phasmophobia).

| Commande | Ce qu'elle fait |
|---|---|
| `/profil lier jeu identifiant` | Enregistre un identifiant |
| `/profil voir [membre]` | Affiche la carte de profil : avatar, niveau, rang et tous les jeux liés |
| `/profil delier jeu` | Efface un identifiant |
| `/genshin [membre] [uid]` | Stats Genshin Impact : rang d'aventure, niveau du monde, succès, Profondeurs spiralées |

Les identifiants enregistrés sont visibles par les membres du serveur.

### 🔧 Divers

| Commande | Ce qu'elle fait |
|---|---|
| `/ping` | Vérifie que N3rdy répond |

---

## Installation

Il te faut **Python 3.11 ou plus récent**. Les commandes ci-dessous sont pour **PowerShell** sous Windows,
depuis le dossier du projet.

**1. Créer l'environnement et installer les dépendances**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**2. Installer FFmpeg** (seulement pour la radio lo-fi)

```powershell
winget install Gyan.FFmpeg
```

Ferme puis rouvre ton terminal après l'installation.

**3. Créer ton application Discord**

1. Va sur le [portail développeur Discord](https://discord.com/developers/applications) et clique sur **New Application**.
2. Dans l'onglet **Bot**, clique sur **Reset Token** puis copie le token (tu n'en auras besoin qu'à l'étape suivante).
3. **Ne coche aucun « Privileged Gateway Intent »** : N3rdy n'en a pas besoin.

---

## Configuration (.env)

Le token et les clés vont **uniquement** dans un fichier `.env`, qui n'est jamais envoyé sur GitHub.

```powershell
Copy-Item .env.example .env
code .env
```

| Variable | Rôle | Obligatoire |
|---|---|---|
| `DISCORD_TOKEN` | Le token de ton bot | Oui |
| `GUILD_ID` | L'identifiant de ton serveur : les commandes apparaissent tout de suite | Conseillé |
| `LOFI_URL` | La radio : une adresse de flux autorisé, un fichier ou un dossier de musique | Pour `/lofi` |
| `GROQ_API_KEY` | La clé de l'IA, à créer sur [console.groq.com/keys](https://console.groq.com/keys) | Pour `/ask` |
| `GROQ_MODEL` | Un autre modèle Groq que celui par défaut | Non |

> Pour obtenir `GUILD_ID` : active le **mode développeur** de Discord (Paramètres → Avancés),
> puis fais un clic droit sur ton serveur → **Copier l'identifiant**.

---

## Lancer le bot

```powershell
.\.venv\Scripts\python.exe bot.py
```

Tu dois voir `Démarrage de N3rdy...`, la liste des modules chargés, puis le nombre de commandes
synchronisées. Tape `/ping` dans ton serveur pour vérifier.
Pour arrêter le bot : `Ctrl+C`.

> Ne lance qu'**une seule copie** du bot à la fois, sinon chaque commande répond deux fois.

---

## Inviter le bot sur ton serveur

Au démarrage, si le bot n'est pas sur ton serveur, il affiche dans le terminal un **lien d'invitation**
avec les bonnes permissions (voir les salons, écrire, intégrer des liens, gérer les rôles, exclure
temporairement des membres, se connecter et parler en vocal). Ouvre-le dans ton navigateur et choisis ton serveur.

---

## Personnaliser N3rdy

| Ce que tu veux changer | Où |
|---|---|
| Le **caractère** de l'IA | `personnalite.txt` : modifie le texte, la question suivante l'utilise sans redémarrer |
| Les **questions du quiz** | `questions.json` : une question, la bonne réponse et 3 fausses réponses |
| Les **limites de l'IA** (questions par jour, attente) | Début de `cogs/ai.py` |
| Les **cartes graphiques** de `/nourrir` | Début de `cogs/feed.py` |
| Le **statut** du bot | `STATUT` dans `bot.py` |

---

## Structure du projet

```
N3rdy/
├── bot.py              # Démarre le bot, charge les modules et synchronise les commandes
├── database.py         # Base SQLite : niveaux, avertissements, réglages, actus, profils...
├── personnalite.txt    # Le caractère de l'IA
├── questions.json      # Les questions du quiz
├── requirements.txt    # Les dépendances Python
├── .env.example        # Les noms des variables (avec des valeurs bidon)
├── assets/             # La bannière et l'avatar de N3rdy
└── cogs/               # Un fichier par fonctionnalité
    ├── general.py      # /ping
    ├── levels.py       # XP, /rank, /leaderboard, /level
    ├── welcome.py      # Bienvenue
    ├── roles.py        # Rôles à boutons
    ├── moderation.py   # Avertissements et sanctions
    ├── news.py         # Actus gaming (RSS)
    ├── free_games.py   # Jeux gratuits
    ├── lofi.py         # Radio lo-fi
    ├── ai.py           # /ask
    ├── quiz.py         # Quiz gaming
    ├── feed.py         # /nourrir et /repas
    ├── minecraft.py    # /mc, /skin, alertes
    └── profile.py      # /profil et /genshin
```

Tous les fichiers du dossier `cogs/` sont chargés automatiquement : pour ajouter une fonctionnalité,
il suffit de créer un nouveau fichier dedans.

---

## Sécurité

- Le **token** et les **clés d'API** restent dans `.env`, jamais dans le code ni dans un message.
- `.gitignore` exclut `.env`, `.venv/`, `__pycache__/` et `*.db` : la base de données et les secrets ne partent pas sur GitHub.
- **Si un token a été partagé par erreur**, réinitialise-le tout de suite (portail développeur → Bot → Reset Token).
- Les commandes d'administration sont cachées aux membres sans la permission, et le bot refuse
  les rôles ou les cibles qui dépasseraient ses droits.

---

## Services et sources de données

N3rdy s'appuie sur des services gratuits. Merci à eux :

- [GamerPower](https://www.gamerpower.com) : les jeux gratuits (source citée dans chaque alerte)
- [mcsrvstat.us](https://mcsrvstat.us) : l'état des serveurs Minecraft
- [Mojang](https://www.mojang.com) et [MCHeads](https://mc-heads.net) : les pseudos et les images de skins
- [Enka.Network](https://enka.network) : les stats Genshin Impact
- [Groq](https://groq.com) : l'intelligence artificielle de `/ask`
- Les flux RSS des sites d'actus listés plus haut

---

<p align="center"><sub>N3rdy, un bot fait maison avec discord.py</sub></p>
