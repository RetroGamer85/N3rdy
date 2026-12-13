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

    # --- Réglages (salons...) ---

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
