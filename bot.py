print("Démarrage de N3rdy...")

import logging
import os
import sys
from pathlib import Path

try:
    import discord
    from discord.ext import commands
    from dotenv import load_dotenv

    from database import Database
except ImportError as erreur:
    sys.exit(
        f"Bibliothèque manquante ({erreur.name}). Lance : "
        r".\.venv\Scripts\python.exe -m pip install -r requirements.txt"
    )

# Le dossier où se trouve ce fichier (pour trouver .env et cogs/ à coup sûr)
DOSSIER = Path(__file__).parent
STATUT = "Joue à dévorer des cartes graphiques 🔥"

log = logging.getLogger("n3rdy")


class N3rdy(commands.Bot):
    def __init__(self, guild_id: int | None):
        super().__init__(
            # Obligatoire pour discord.py, mais on n'utilise que les commandes slash
            command_prefix=commands.when_mentioned,
            help_command=None,
            # Les "intents" de base : aucun intent privilégié
            intents=discord.Intents.default(),
            activity=discord.CustomActivity(name=STATUT),
        )
        self.guild_id = guild_id
        self.db = Database(DOSSIER / "n3rdy.db")

    async def setup_hook(self):
        """Appelée une seule fois par discord.py, avant que le bot soit en ligne."""
        await self.db.ouvrir()
        await self.charger_cogs()
        await self.synchroniser()

    async def close(self):
        await super().close()
        await self.db.fermer()

    async def charger_cogs(self):
        """Charge chaque fichier .py du dossier cogs/."""
        for fichier in sorted((DOSSIER / "cogs").glob("*.py")):
            if fichier.name.startswith("_"):
                continue
            try:
                await self.load_extension(f"cogs.{fichier.stem}")
                log.info("Cog chargé : %s", fichier.stem)
            except commands.ExtensionError:
                # Un cog cassé n'empêche pas les autres de fonctionner
                log.exception("Impossible de charger le cog %s", fichier.stem)

    async def synchroniser(self):
        """Envoie la liste des commandes slash à Discord."""
        try:
            if self.guild_id:
                serveur = discord.Object(id=self.guild_id)
                self.tree.copy_global_to(guild=serveur)
                envoyees = await self.tree.sync(guild=serveur)
            else:
                envoyees = await self.tree.sync()
            log.info("%d commande(s) slash synchronisée(s)", len(envoyees))
        except discord.Forbidden:
            log.error(
                "Synchronisation refusée : vérifie GUILD_ID dans .env, ou réinvite "
                "le bot avec ce lien : %s",
                self.lien_invitation(),
            )
        except discord.HTTPException as erreur:
            log.error("Synchronisation impossible : %s", erreur)

    def lien_invitation(self) -> str:
        """Le lien pour inviter le bot, avec le droit de créer des commandes slash."""
        return discord.utils.oauth_url(
            self.application_id,
            permissions=discord.Permissions(
                view_channel=True,
                send_messages=True,
                embed_links=True,
                manage_roles=True,  # pour les rôles de niveau et à boutons
                moderate_members=True,  # pour le timeout après des avertissements
                connect=True,  # pour la radio en vocal
                speak=True,
            ),
            scopes=("bot", "applications.commands"),
        )

    async def on_ready(self):
        log.info("N3rdy est en ligne : %s", self.user)
        # Liste les serveurs du bot, pour repérer un GUILD_ID qui ne correspond pas
        for serveur in self.guilds:
            log.info("Présent sur le serveur : %s (ID %s)", serveur.name, serveur.id)
        if self.guild_id and not self.get_guild(self.guild_id):
            log.error(
                "Le bot n'est pas sur le serveur indiqué par GUILD_ID (%s). "
                "Lien d'invitation : %s",
                self.guild_id,
                self.lien_invitation(),
            )


def main():
    # "utf-8-sig" : marche même si Windows a ajouté un caractère invisible au début
    load_dotenv(DOSSIER / ".env", encoding="utf-8-sig")

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token or token == "colle_ton_token_ici":
        sys.exit("Token introuvable : vérifie ton fichier .env")

    guild_id = os.getenv("GUILD_ID", "").strip()
    if guild_id and not guild_id.isdecimal():
        sys.exit("GUILD_ID incorrect dans .env : il ne doit contenir que des chiffres.")

    bot = N3rdy(int(guild_id) if guild_id else None)
    try:
        # root_logger=True : affiche les messages de discord.py ET les nôtres
        bot.run(token, root_logger=True)
    except discord.LoginFailure:
        sys.exit("Token refusé par Discord : vérifie DISCORD_TOKEN dans ton fichier .env")
    except OSError as erreur:
        sys.exit(f"Connexion à Discord impossible, vérifie ta connexion internet. ({erreur})")


if __name__ == "__main__":
    main()
