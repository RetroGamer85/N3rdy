# La base de données du bot (SQLite) : tout est rangé dans un seul fichier.
# Ici on ne fait que lire et écrire ; les règles du jeu sont dans les cogs.

import aiosqlite

# Les tables, créées au premier lancement. Les phases suivantes en ajouteront.
TABLES = """
CREATE TABLE IF NOT EXISTS levels (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    nom      TEXT    NOT NULL,
    xp       INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS level_rewards (
    guild_id INTEGER NOT NULL,
    niveau   INTEGER NOT NULL,
    role_id  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, niveau)
);
CREATE TABLE IF NOT EXISTS warnings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    raison       TEXT    NOT NULL,
    date         INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS news_sources (
    guild_id INTEGER NOT NULL,
    nom      TEXT    NOT NULL,
    url      TEXT    NOT NULL,
    amorcee  INTEGER NOT NULL DEFAULT 0,  -- 1 après le premier passage
    PRIMARY KEY (guild_id, nom)
);
CREATE TABLE IF NOT EXISTS news_published (
    guild_id INTEGER NOT NULL,
    lien     TEXT    NOT NULL,
    PRIMARY KEY (guild_id, lien)
);
CREATE TABLE IF NOT EXISTS ia_usage (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    jour     TEXT    NOT NULL,
    nombre   INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id, jour)
);
CREATE TABLE IF NOT EXISTS repas (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    nom      TEXT    NOT NULL,
    nombre   INTEGER NOT NULL,
    points   INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS comptes (
    guild_id    INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    jeu         TEXT    NOT NULL,
    identifiant TEXT    NOT NULL,
    PRIMARY KEY (guild_id, user_id, jeu)
);
CREATE TABLE IF NOT EXISTS config (
    guild_id INTEGER NOT NULL,
    cle      TEXT    NOT NULL,
    valeur   INTEGER NOT NULL,
    PRIMARY KEY (guild_id, cle)
);
"""


class Database:
    def __init__(self, chemin):
        self.chemin = chemin
        self.connexion: aiosqlite.Connection | None = None

    async def ouvrir(self):
        self.connexion = await aiosqlite.connect(self.chemin)
        await self.connexion.executescript(TABLES)
        await self.connexion.commit()

    async def fermer(self):
        if self.connexion:
            await self.connexion.close()
            self.connexion = None

    # Les "?" sont remplacés par les valeurs en toute sécurité par SQLite
    async def _lire(self, requete, *valeurs):
        async with self.connexion.execute(requete, valeurs) as curseur:
            return await curseur.fetchall()

    async def _ecrire(self, requete, *valeurs):
        await self.connexion.execute(requete, valeurs)
        await self.connexion.commit()

    # --- XP ---

    async def ajouter_xp(self, guild_id, user_id, nom, gain) -> int:
        """Ajoute de l'XP et renvoie le nouveau total."""
        lignes = await self._lire(
            "INSERT INTO levels (guild_id, user_id, nom, xp) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (guild_id, user_id) "
            "DO UPDATE SET xp = xp + excluded.xp, nom = excluded.nom "
            "RETURNING xp",
            guild_id, user_id, nom, gain,
        )
        await self.connexion.commit()
        return lignes[0][0]

    async def definir_xp(self, guild_id, user_id, nom, xp):
        await self._ecrire(
            "INSERT OR REPLACE INTO levels (guild_id, user_id, nom, xp) "
            "VALUES (?, ?, ?, ?)",
            guild_id, user_id, nom, xp,
        )

    async def effacer_xp(self, guild_id, user_id):
        await self._ecrire(
            "DELETE FROM levels WHERE guild_id = ? AND user_id = ?", guild_id, user_id
        )

    async def xp_et_rang(self, guild_id, user_id):
        """Renvoie (xp, place au classement), ou None si le membre n'a pas d'XP."""
        lignes = await self._lire(
            "SELECT xp, 1 + (SELECT COUNT(*) FROM levels b "
            "               WHERE b.guild_id = a.guild_id AND b.xp > a.xp) "
            "FROM levels a WHERE guild_id = ? AND user_id = ?",
            guild_id, user_id,
        )
        return tuple(lignes[0]) if lignes else None

    async def classement(self, guild_id, limite=10):
        """Renvoie une liste de (user_id, nom, xp), du meilleur au moins bon."""
        return await self._lire(
            "SELECT user_id, nom, xp FROM levels WHERE guild_id = ? "
            "ORDER BY xp DESC, user_id LIMIT ?",
            guild_id, limite,
        )

    # --- Rôles donnés à certains niveaux ---

    async def recompenses(self, guild_id) -> dict[int, int]:
        """Renvoie {niveau: identifiant du rôle}."""
        lignes = await self._lire(
            "SELECT niveau, role_id FROM level_rewards WHERE guild_id = ? "
            "ORDER BY niveau",
            guild_id,
        )
        return {niveau: role_id for niveau, role_id in lignes}

    async def ajouter_recompense(self, guild_id, niveau, role_id):
        await self._ecrire(
            "INSERT OR REPLACE INTO level_rewards (guild_id, niveau, role_id) "
            "VALUES (?, ?, ?)",
            guild_id, niveau, role_id,
        )

    async def retirer_recompense(self, guild_id, niveau):
        await self._ecrire(
            "DELETE FROM level_rewards WHERE guild_id = ? AND niveau = ?",
            guild_id, niveau,
        )

    # --- Avertissements ---

    async def ajouter_warn(self, guild_id, user_id, moderator_id, raison, date) -> int:
        """Enregistre un avertissement et renvoie le nombre total du membre."""
        await self._ecrire(
            "INSERT INTO warnings (guild_id, user_id, moderator_id, raison, date) "
            "VALUES (?, ?, ?, ?, ?)",
            guild_id, user_id, moderator_id, raison, date,
        )
        lignes = await self._lire(
            "SELECT COUNT(*) FROM warnings WHERE guild_id = ? AND user_id = ?",
            guild_id, user_id,
        )
        return lignes[0][0]

    async def warns(self, guild_id, user_id):
        """Renvoie une liste de (moderator_id, raison, date), du plus récent au plus ancien."""
        return await self._lire(
            "SELECT moderator_id, raison, date FROM warnings "
            "WHERE guild_id = ? AND user_id = ? ORDER BY id DESC",
            guild_id, user_id,
        )

    async def effacer_warns(self, guild_id, user_id):
        await self._ecrire(
            "DELETE FROM warnings WHERE guild_id = ? AND user_id = ?", guild_id, user_id
        )

    # --- Actus jeux vidéo ---

    async def sources(self, guild_id):
        """Renvoie une liste de (nom, url, amorcee)."""
        return await self._lire(
            "SELECT nom, url, amorcee FROM news_sources WHERE guild_id = ? ORDER BY nom",
            guild_id,
        )

    async def ajouter_source(self, guild_id, nom, url):
        await self._ecrire(
            "INSERT OR REPLACE INTO news_sources (guild_id, nom, url, amorcee) "
            "VALUES (?, ?, ?, 0)",
            guild_id, nom, url,
        )

    async def retirer_source(self, guild_id, nom):
        await self._ecrire(
            "DELETE FROM news_sources WHERE guild_id = ? AND nom = ?", guild_id, nom
        )

    async def marquer_amorcee(self, guild_id, nom):
        await self._ecrire(
            "UPDATE news_sources SET amorcee = 1 WHERE guild_id = ? AND nom = ?",
            guild_id, nom,
        )

    async def deja_publie(self, guild_id, lien) -> bool:
        return bool(await self._lire(
            "SELECT 1 FROM news_published WHERE guild_id = ? AND lien = ?", guild_id, lien
        ))

    async def marquer_publie(self, guild_id, lien):
        await self._ecrire(
            "INSERT OR IGNORE INTO news_published (guild_id, lien) VALUES (?, ?)",
            guild_id, lien,
        )

    # --- Questions posées à l'IA ---

    async def questions_ia(self, guild_id, user_id, jour) -> tuple[int, int]:
        """Renvoie (questions du membre, questions du serveur) pour ce jour."""
        lignes = await self._lire(
            "SELECT COALESCE(SUM(CASE WHEN user_id = ? THEN nombre END), 0), "
            "       COALESCE(SUM(nombre), 0) "
            "FROM ia_usage WHERE guild_id = ? AND jour = ?",
            user_id, guild_id, jour,
        )
        return tuple(lignes[0])

    async def compter_question_ia(self, guild_id, user_id, jour, variation=1):
        """Ajoute (1) ou rend (-1) une question au compteur."""
        await self._ecrire(
            "INSERT INTO ia_usage (guild_id, user_id, jour, nombre) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (guild_id, user_id, jour) "
            "DO UPDATE SET nombre = nombre + excluded.nombre",
            guild_id, user_id, jour, variation,
        )

    # --- Repas de N3rdy (/nourrir) ---

    async def ajouter_repas(self, guild_id, user_id, nom, points):
        await self._ecrire(
            "INSERT INTO repas (guild_id, user_id, nom, nombre, points) "
            "VALUES (?, ?, ?, 1, ?) "
            "ON CONFLICT (guild_id, user_id) DO UPDATE SET "
            "nom = excluded.nom, nombre = nombre + 1, points = points + excluded.points",
            guild_id, user_id, nom, points,
        )

    async def classement_repas(self, guild_id, limite=10):
        """Renvoie une liste de (nom, nombre de repas, points)."""
        return await self._lire(
            "SELECT nom, nombre, points FROM repas WHERE guild_id = ? "
            "ORDER BY points DESC, user_id LIMIT ?",
            guild_id, limite,
        )

    # --- Identifiants de jeu (/profil) ---

    async def lier_compte(self, guild_id, user_id, jeu, identifiant):
        await self._ecrire(
            "INSERT INTO comptes (guild_id, user_id, jeu, identifiant) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (guild_id, user_id, jeu) "
            "DO UPDATE SET identifiant = excluded.identifiant",
            guild_id, user_id, jeu, identifiant,
        )

    async def delier_compte(self, guild_id, user_id, jeu):
        await self._ecrire(
            "DELETE FROM comptes WHERE guild_id = ? AND user_id = ? AND jeu = ?",
            guild_id, user_id, jeu,
        )

    async def comptes(self, guild_id, user_id) -> dict[str, str]:
        """Renvoie {jeu: identifiant} pour un membre."""
        lignes = await self._lire(
            "SELECT jeu, identifiant FROM comptes WHERE guild_id = ? AND user_id = ?",
            guild_id, user_id,
        )
        return {jeu: identifiant for jeu, identifiant in lignes}

    # --- Réglages (salons, seuils...) ---

    async def lire_config(self, guild_id, cle):
        lignes = await self._lire(
            "SELECT valeur FROM config WHERE guild_id = ? AND cle = ?", guild_id, cle
        )
        return lignes[0][0] if lignes else None

    async def ecrire_config(self, guild_id, cle, valeur):
        """valeur = None efface le réglage."""
        if valeur is None:
            await self._ecrire(
                "DELETE FROM config WHERE guild_id = ? AND cle = ?", guild_id, cle
            )
        else:
            await self._ecrire(
                "INSERT OR REPLACE INTO config (guild_id, cle, valeur) VALUES (?, ?, ?)",
                guild_id, cle, valeur,
            )
