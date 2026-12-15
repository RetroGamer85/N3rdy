# Cog "moderation" : avertissements, avec mute temporaire automatique.
# Le "timeout" de Discord empêche un membre d'écrire et de parler un moment.

import datetime
import logging

import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("n3rdy.moderation")

CLE_SEUIL = "warn_seuil"          # nombre d'avertissements avant sanction (0 = jamais)
CLE_DUREE = "warn_duree_minutes"  # durée du timeout
SEUIL_PAR_DEFAUT = 3
DUREE_PAR_DEFAUT = 60
DUREE_MAX = 28 * 24 * 60          # Discord limite le timeout à 28 jours
COULEUR = discord.Color.orange()
DROITS_MODERATEUR = discord.Permissions(moderate_members=True)


def raison_du_refus(moderateur: discord.Member, cible: discord.Member) -> str | None:
    """Renvoie pourquoi on ne peut pas agir sur ce membre, ou None si c'est permis."""
    guild = cible.guild
    if cible.bot:
        return "On n'avertit pas un bot."
    if cible.id == moderateur.id:
        return "Tu ne peux pas faire ça sur toi-même."
    if cible.id == guild.owner_id:
        return "Impossible d'agir sur le propriétaire du serveur."
    if moderateur.id != guild.owner_id and cible.top_role >= moderateur.top_role:
        return "Cette personne est au même rang que toi ou au-dessus."
    if cible.top_role >= guild.me.top_role:
        return "Cette personne est au même rang que moi ou au-dessus."
    return None


class Moderation(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def reglages(self, guild_id: int) -> tuple[int, int]:
        """Renvoie (seuil, durée en minutes)."""
        seuil = await self.bot.db.lire_config(guild_id, CLE_SEUIL)
        duree = await self.bot.db.lire_config(guild_id, CLE_DUREE)
        return (
            SEUIL_PAR_DEFAUT if seuil is None else seuil,
            DUREE_PAR_DEFAUT if duree is None else duree,
        )

    async def sanctionner(self, membre: discord.Member, minutes: int) -> str:
        """Applique le timeout et renvoie une phrase qui dit ce qui s'est passé."""
        try:
            await membre.timeout(
                datetime.timedelta(minutes=minutes),
                reason="Trop d'avertissements",
            )
        except discord.HTTPException as erreur:
            log.warning("Timeout impossible sur %s : %s", membre, erreur)
            return (
                "⚠️ Sanction impossible : il me faut le droit « Exclure temporairement "
                "des membres », et un administrateur ne peut pas être exclu."
            )
        return f"🔇 Exclu temporairement pendant {minutes} minute(s)."

    @app_commands.command(name="warn", description="Avertir un membre")
    @app_commands.describe(membre="La personne à avertir", raison="Pourquoi")
    @app_commands.default_permissions(DROITS_MODERATEUR)
    @app_commands.guild_only()
    async def warn(
        self,
        interaction: discord.Interaction,
        membre: discord.Member,
        raison: app_commands.Range[str, 1, 400],
    ):
        refus = raison_du_refus(interaction.user, membre)
        if refus:
            await interaction.response.send_message(refus, ephemeral=True)
            return

        await interaction.response.defer()
        total = await self.bot.db.ajouter_warn(
            interaction.guild_id,
            membre.id,
            interaction.user.id,
            raison,
            int(discord.utils.utcnow().timestamp()),
        )
        seuil, duree = await self.reglages(interaction.guild_id)

        embed = discord.Embed(
            title="⚠️ Avertissement",
            description=f"{membre.mention} a reçu un avertissement.",
            color=COULEUR,
        )
        embed.add_field(name="Raison", value=discord.utils.escape_markdown(raison)[:1024], inline=False)
        embed.add_field(name="Total", value=str(total))
        embed.add_field(name="Par", value=interaction.user.mention)
        if seuil and total >= seuil:
            embed.add_field(
                name="Sanction", value=await self.sanctionner(membre, duree), inline=False
            )
        # Le "content" prévient la personne avertie
        await interaction.followup.send(content=membre.mention, embed=embed)

    @app_commands.command(name="warnings", description="Voir les avertissements d'un membre")
    @app_commands.default_permissions(DROITS_MODERATEUR)
    @app_commands.guild_only()
    async def warnings(self, interaction: discord.Interaction, membre: discord.Member):
        lignes = await self.bot.db.warns(interaction.guild_id, membre.id)
        if not lignes:
            await interaction.response.send_message(
                f"{membre.display_name} n'a aucun avertissement.", ephemeral=True
            )
            return

        embed = discord.Embed(
            title=f"Avertissements de {membre.display_name} : {len(lignes)}"[:256],
            color=COULEUR,
        )
        # Les 10 plus récents, pour ne pas dépasser la taille permise par Discord
        for modo, raison, date in lignes[:10]:
            quand = datetime.datetime.fromtimestamp(date, datetime.timezone.utc)
            embed.add_field(
                name="•",
                value=(
                    f"{discord.utils.format_dt(quand, 'f')} par <@{modo}>\n"
                    f"{discord.utils.escape_markdown(raison)[:300]}"
                ),
                inline=False,
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="clearwarns", description="Effacer les avertissements d'un membre")
    @app_commands.default_permissions(DROITS_MODERATEUR)
    @app_commands.guild_only()
    async def clearwarns(self, interaction: discord.Interaction, membre: discord.Member):
        refus = raison_du_refus(interaction.user, membre)
        if refus:
            await interaction.response.send_message(refus, ephemeral=True)
            return
        await self.bot.db.effacer_warns(interaction.guild_id, membre.id)
        await interaction.response.send_message(
            f"Avertissements de {membre.display_name} effacés.", ephemeral=True
        )

    @app_commands.command(name="warnconfig", description="Régler la sanction automatique")
    @app_commands.describe(
        seuil="Nombre d'avertissements avant le timeout (0 = jamais)",
        duree="Durée du timeout en minutes",
    )
    @app_commands.default_permissions(discord.Permissions(manage_guild=True))
    @app_commands.guild_only()
    async def warnconfig(
        self,
        interaction: discord.Interaction,
        seuil: app_commands.Range[int, 0, 20] | None = None,
        duree: app_commands.Range[int, 1, DUREE_MAX] | None = None,
    ):
        if seuil is not None:
            await self.bot.db.ecrire_config(interaction.guild_id, CLE_SEUIL, seuil)
        if duree is not None:
            await self.bot.db.ecrire_config(interaction.guild_id, CLE_DUREE, duree)
        seuil, duree = await self.reglages(interaction.guild_id)
        if seuil:
            texte = f"Timeout de {duree} minute(s) à partir de {seuil} avertissement(s)."
        else:
            texte = "La sanction automatique est désactivée."
        await interaction.response.send_message(texte, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Moderation(bot))
