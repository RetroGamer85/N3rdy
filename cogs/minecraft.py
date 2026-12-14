# Cog "minecraft" : dit si un serveur Minecraft (Java) est en ligne.
# On passe par le service gratuit mcsrvstat.us, qui garde sa réponse 5 minutes.

import asyncio
import html
import logging
import re

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("n3rdy.minecraft")

ADRESSE_API = "https://api.mcsrvstat.us/3/"
CLE_SERVEUR = "minecraft_serveur"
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

    async def cog_load(self):
        # Le service exige un "User-Agent" (le nom du programme qui appelle)
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20), headers={"User-Agent": "N3rdyBot/1.0"}
        )

    async def cog_unload(self):
        await self.session.close()

    async def etat(self, adresse: str) -> dict:
        async with self.session.get(ADRESSE_API + adresse) as reponse:
            reponse.raise_for_status()
            return await reponse.json(content_type=None)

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
            log.error("Erreur dans /mc", exc_info=error)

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


async def setup(bot: commands.Bot):
    await bot.add_cog(Minecraft(bot))
