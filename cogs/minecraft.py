# Cog "minecraft" : état d'un serveur Java, annonce allumé / éteint, nombre de
# joueurs dans le statut de N3rdy et /skin.
# Services gratuits : mcsrvstat.us (garde sa réponse 5 minutes), Mojang et MCHeads.

import asyncio
import html
import logging
import re

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

log = logging.getLogger("n3rdy.minecraft")

ADRESSE_API = "https://api.mcsrvstat.us/3/"
CLE_SERVEUR = "minecraft_serveur"
CLE_ALERTE = "salon_minecraft"
MINUTES = 5                # temps entre deux vérifications du serveur
ECHECS_AVANT_ETEINT = 2    # évite d'annoncer "éteint" pour une simple coupure
ADRESSE_MOJANG = "https://api.mojang.com/users/profiles/minecraft/"
PSEUDO = re.compile(r"[A-Za-z0-9_]{1,16}")
# Une adresse de serveur : nom ou IP, avec un port facultatif
FORMAT = re.compile(r"[A-Za-z0-9_\-]+(\.[A-Za-z0-9_\-]+)+(:\d{1,5})?")


def creer_embed(adresse: str, etat: dict) -> discord.Embed:
    if not etat.get("online"):
        return discord.Embed(
            title=f"🔴 {adresse}",
            description="Serveur hors ligne ou introuvable.",
            color=discord.Color.red(),
        )
    joueurs = etat.get("players", {})
    description = "\n".join(etat.get("motd", {}).get("clean", []))
    embed = discord.Embed(
        title=f"🟢 {adresse}",
        description=discord.utils.escape_markdown(html.unescape(description).strip())[:500],
        color=discord.Color.green(),
    )
    embed.add_field(name="Joueurs", value=f"{joueurs.get('online', 0)} / {joueurs.get('max', '?')}")
    embed.add_field(name="Version", value=str(etat.get("version", "?"))[:100])
    noms = [j.get("name", "?") for j in joueurs.get("list", [])][:20]
    if noms:
        embed.add_field(
            name="Connectés",
            value=discord.utils.escape_markdown(", ".join(noms))[:1024],
            inline=False,
        )
    embed.set_footer(text="Données : mcsrvstat.us (actualisées toutes les 5 minutes)")
    return embed


class Minecraft(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None
        self.allume: dict[int, tuple[str, bool]] = {}  # serveur -> (adresse, allumé ?)
        self.echecs: dict[int, int] = {}
        self.statut_normal = None   # le statut de N3rdy avant qu'on le change
        self.statut_affiche = None  # le texte Minecraft affiché en ce moment

    async def cog_load(self):
        # Le service exige un "User-Agent" (le nom du programme qui appelle)
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20), headers={"User-Agent": "N3rdyBot/1.0"}
        )
        self.statut_normal = self.bot.activity
        self.boucle.start()

    async def cog_unload(self):
        self.boucle.cancel()
        await self.session.close()

    async def etat(self, adresse: str) -> dict:
        async with self.session.get(ADRESSE_API + adresse) as reponse:
            reponse.raise_for_status()
            return await reponse.json(content_type=None)

    async def annoncer(self, guild, adresse: str, allume: bool, etat: dict):
        salon_id = await self.bot.db.lire_config(guild.id, CLE_ALERTE)
        salon = guild.get_channel(salon_id) if salon_id else None
        if not salon:
            return
        embed = creer_embed(adresse, etat)
        embed.title = f"{'🟢' if allume else '🔴'} Le serveur Minecraft est " + (
            "allumé !" if allume else "éteint."
        )
        try:
            await salon.send(embed=embed)
        except discord.HTTPException as erreur:
            log.warning("Annonce impossible dans #%s : %s", salon, erreur)

    async def surveiller(self, guild) -> str | None:
        """Vérifie le serveur enregistré. Renvoie le texte à mettre dans le statut."""
        adresse = str(await self.bot.db.lire_config(guild.id, CLE_SERVEUR) or "")
        if not FORMAT.fullmatch(adresse):
            return None
        try:
            etat = await self.etat(adresse)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as erreur:
            # Le service est en panne : on ne sait rien, donc on n'annonce rien
            log.warning("mcsrvstat indisponible : %s", type(erreur).__name__)
            return self.statut_affiche

        ancienne, avant = self.allume.get(guild.id, (None, None))
        if ancienne != adresse:
            avant = None  # nouvelle adresse : la première vérification est silencieuse
        allume = bool(etat.get("online"))
        if allume:
            self.echecs[guild.id] = 0
        elif avant:
            self.echecs[guild.id] = self.echecs.get(guild.id, 0) + 1
            if self.echecs[guild.id] < ECHECS_AVANT_ETEINT:
                return self.statut_affiche  # on attend la vérification suivante
        self.allume[guild.id] = (adresse, allume)
        if avant is not None and avant != allume:
            await self.annoncer(guild, adresse, allume, etat)

        if not allume:
            return None
        joueurs = etat.get("players", {})
        return f"Minecraft : {joueurs.get('online', 0)}/{joueurs.get('max', '?')} joueurs ⛏️"

    async def actualiser(self):
        texte = None
        for guild in self.bot.guilds:
            resultat = await self.surveiller(guild)
            texte = texte or resultat  # un seul statut pour tout le bot
        if texte != self.statut_affiche:
            activite = discord.CustomActivity(name=texte) if texte else self.statut_normal
            await self.bot.change_presence(activity=activite)
            self.statut_affiche = texte

    @tasks.loop(minutes=MINUTES)
    async def boucle(self):
        try:
            await self.actualiser()
        except Exception:
            log.exception("Erreur pendant la surveillance Minecraft")

    @boucle.before_loop
    async def avant_boucle(self):
        await self.bot.wait_until_ready()

    async def chercher_joueur(self, pseudo: str) -> dict | None:
        """Demande à Mojang l'identifiant du compte. None si le pseudo n'existe pas."""
        async with self.session.get(ADRESSE_MOJANG + pseudo) as reponse:
            if reponse.status in (204, 404):
                return None
            reponse.raise_for_status()
            return await reponse.json(content_type=None)

    @app_commands.command(name="skin", description="Voir le skin d'un joueur Minecraft (Java)")
    @app_commands.checks.cooldown(1, 5)
    async def skin(self, interaction: discord.Interaction, pseudo: str):
        pseudo = pseudo.strip()
        if not PSEUDO.fullmatch(pseudo):
            await interaction.response.send_message(
                "Pseudo invalide : 16 lettres, chiffres ou _ au maximum.", ephemeral=True
            )
            return
        await interaction.response.defer()
        try:
            joueur = await self.chercher_joueur(pseudo)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as erreur:
            log.warning("Mojang indisponible : %s", type(erreur).__name__)
            await interaction.followup.send("Impossible de chercher ce joueur, réessaie plus tard.")
            return
        if not joueur:
            await interaction.followup.send("Aucun compte Java ne porte ce pseudo.")
            return
        identifiant = joueur["id"]
        embed = discord.Embed(
            title=f"Skin de {discord.utils.escape_markdown(joueur['name'])}",
            description="Images : [MCHeads](https://mc-heads.net)",
            color=discord.Color.from_rgb(118, 185, 0),
        )
        embed.set_thumbnail(url=f"https://mc-heads.net/avatar/{identifiant}/128")
        embed.set_image(url=f"https://mc-heads.net/player/{identifiant}/300")
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="mc", description="État d'un serveur Minecraft")
    @app_commands.describe(adresse="Adresse du serveur (sinon celui enregistré)")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 10)
    async def mc(self, interaction: discord.Interaction, adresse: str | None = None):
        adresse = adresse or await self.bot.db.lire_config(interaction.guild_id, CLE_SERVEUR)
        adresse = str(adresse or "").strip()
        if not FORMAT.fullmatch(adresse):
            await interaction.response.send_message(
                "Indique une adresse valide (ex. play.monserveur.fr), ou demande à un "
                "admin d'en enregistrer une avec /mcconfig.",
                ephemeral=True,
            )
            return
        await interaction.response.defer()
        try:
            etat = await self.etat(adresse)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as erreur:
            log.warning("mcsrvstat indisponible : %s", type(erreur).__name__)
            await interaction.followup.send("Impossible de vérifier le serveur, réessaie plus tard.")
            return
        await interaction.followup.send(embed=creer_embed(adresse, etat))

    async def cog_app_command_error(self, interaction, error):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Attends {int(error.retry_after) + 1} secondes.", ephemeral=True
            )
        else:
            log.error("Erreur dans une commande Minecraft", exc_info=error)

    @app_commands.command(name="mcconfig", description="Enregistrer le serveur Minecraft du groupe")
    @app_commands.default_permissions(discord.Permissions(manage_guild=True))
    @app_commands.guild_only()
    async def mcconfig(self, interaction: discord.Interaction, adresse: str):
        adresse = adresse.strip()
        if not FORMAT.fullmatch(adresse):
            await interaction.response.send_message("Adresse invalide.", ephemeral=True)
            return
        await self.bot.db.ecrire_config(interaction.guild_id, CLE_SERVEUR, adresse)
        await interaction.response.send_message(f"Serveur enregistré : {adresse}", ephemeral=True)

    @app_commands.command(name="mcalerte", description="Annoncer quand le serveur s'allume")
    @app_commands.describe(salon="Salon des annonces (vide pour arrêter)")
    @app_commands.default_permissions(discord.Permissions(manage_guild=True))
    @app_commands.guild_only()
    async def mcalerte(
        self, interaction: discord.Interaction, salon: discord.TextChannel | None = None
    ):
        if salon:
            droits = salon.permissions_for(interaction.guild.me)
            if not (droits.view_channel and droits.send_messages and droits.embed_links):
                await interaction.response.send_message(
                    f"Je ne peux pas écrire dans {salon.mention}.", ephemeral=True
                )
                return
        await self.bot.db.ecrire_config(
            interaction.guild_id, CLE_ALERTE, salon.id if salon else None
        )
        if not salon:
            message = "Annonces arrêtées."
        elif not await self.bot.db.lire_config(interaction.guild_id, CLE_SERVEUR):
            message = f"Annonces dans {salon.mention}. Enregistre aussi le serveur avec /mcconfig."
        else:
            message = f"Annonces dans {salon.mention} quand le serveur s'allume ou s'éteint."
        await interaction.response.send_message(message, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Minecraft(bot))
