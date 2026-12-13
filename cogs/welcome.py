# Cog "welcome" : souhaite la bienvenue aux nouveaux membres.
#
# Pas besoin de l'intent privilégié "Server Members" : quand quelqu'un arrive,
# Discord écrit lui-même un message automatique dans le "salon des messages
# système". N3rdy voit passer ce message et envoie sa bienvenue.

import logging

import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("n3rdy.welcome")

CLE_SALON = "salon_bienvenue"
COULEUR = discord.Color.from_rgb(118, 185, 0)


def verifier_arrivees(guild: discord.Guild) -> str | None:
    """Renvoie un texte d'alerte si le bot ne pourra pas voir les arrivées."""
    salon = guild.system_channel
    if salon is None or not guild.system_channel_flags.join_notifications:
        return (
            "⚠️ Active les messages d'arrivée de Discord : Paramètres du serveur → "
            "Engagement → Messages système (choisis un salon et coche le message "
            "quand quelqu'un rejoint)."
        )
    if not salon.permissions_for(guild.me).view_channel:
        return f"⚠️ Je ne vois pas {salon.mention} : donne-moi le droit de voir ce salon."
    return None


class Welcome(commands.Cog):
    welcome = app_commands.Group(
        name="welcome",
        description="Message de bienvenue (administrateurs)",
        default_permissions=discord.Permissions(manage_guild=True),
        guild_only=True,
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def souhaiter(self, membre, guild: discord.Guild) -> discord.TextChannel | None:
        """Envoie la bienvenue. Renvoie le salon utilisé, ou None si rien n'est parti."""
        salon_id = await self.bot.db.lire_config(guild.id, CLE_SALON)
        salon = guild.get_channel(salon_id) if salon_id else None
        if salon is None:
            return None

        embed = discord.Embed(
            title="👋 Bienvenue !",
            description=f"{membre.mention} vient d'arriver sur **{guild.name}**.",
            color=COULEUR,
        )
        embed.set_thumbnail(url=membre.display_avatar.url)
        try:
            await salon.send(content=membre.mention, embed=embed)
        except discord.HTTPException as erreur:
            log.warning("Bienvenue impossible dans #%s : %s", salon, erreur)
            return None
        return salon

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        # "new_member" = le message automatique d'arrivée de Discord
        if (
            message.guild is None
            or message.type is not discord.MessageType.new_member
            or message.author.bot
        ):
            return
        await self.souhaiter(message.author, message.guild)

    @welcome.command(name="config", description="Choisir le salon de bienvenue")
    @app_commands.describe(
        salon="Le salon où souhaiter la bienvenue",
        desactiver="Ne plus souhaiter la bienvenue",
    )
    async def config(
        self,
        interaction: discord.Interaction,
        salon: discord.TextChannel | None = None,
        desactiver: bool = False,
    ):
        guild = interaction.guild
        if salon:
            droits = salon.permissions_for(guild.me)
            if not (droits.view_channel and droits.send_messages and droits.embed_links):
                await interaction.response.send_message(
                    f"Je ne peux pas écrire dans {salon.mention} : donne-moi les droits "
                    "Voir le salon, Envoyer des messages et Intégrer des liens.",
                    ephemeral=True,
                )
                return
            await self.bot.db.ecrire_config(guild.id, CLE_SALON, salon.id)
        elif desactiver:
            await self.bot.db.ecrire_config(guild.id, CLE_SALON, None)

        salon_id = await self.bot.db.lire_config(guild.id, CLE_SALON)
        texte = f"**Salon de bienvenue :** {f'<#{salon_id}>' if salon_id else 'désactivé'}"
        alerte = verifier_arrivees(guild)
        if salon_id and alerte:
            texte += f"\n{alerte}"
        await interaction.response.send_message(texte, ephemeral=True)

    @welcome.command(name="test", description="Voir le message de bienvenue avec ton profil")
    async def test(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        salon = await self.souhaiter(interaction.user, interaction.guild)
        if salon is None:
            texte = "Rien envoyé : choisis d'abord un salon avec /welcome config."
        else:
            texte = f"Message envoyé dans {salon.mention}."
            alerte = verifier_arrivees(interaction.guild)
            if alerte:
                texte += f"\n{alerte}"
        await interaction.followup.send(texte, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Welcome(bot))
