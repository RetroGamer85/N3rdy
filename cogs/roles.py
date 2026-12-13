# Cog "roles" : un message avec des boutons pour choisir soi-même ses rôles.
# L'identifiant du rôle est rangé dans le bouton, donc les boutons continuent
# de marcher après un redémarrage du bot.

import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("n3rdy.roles")

COULEUR = discord.Color.from_rgb(118, 185, 0)

# Sécurité : un rôle qui a l'un de ces droits ne peut pas être pris par un bouton
DROITS_SENSIBLES = discord.Permissions(
    administrator=True,
    manage_guild=True,
    manage_roles=True,
    manage_channels=True,
    manage_messages=True,
    manage_threads=True,
    manage_nicknames=True,
    manage_webhooks=True,
    manage_expressions=True,
    kick_members=True,
    ban_members=True,
    moderate_members=True,
    mute_members=True,
    deafen_members=True,
    move_members=True,
    mention_everyone=True,
    view_audit_log=True,
)


def raison_du_refus(role: discord.Role) -> str | None:
    """Renvoie pourquoi ce rôle ne peut pas être proposé, ou None s'il est correct."""
    if role.permissions.value & DROITS_SENSIBLES.value:
        return "il donne des droits de modération ou d'administration"
    if not role.guild.me.guild_permissions.manage_roles:
        return "il me manque le droit « Gérer les rôles »"
    if not role.is_assignable():
        return "il est au-dessus de mon rôle, ou géré automatiquement par Discord"
    return None


class BoutonRole(
    discord.ui.DynamicItem[discord.ui.Button], template=r"n3rdy:role:(?P<role_id>\d+)"
):
    def __init__(self, role_id: int, libelle: str):
        super().__init__(
            discord.ui.Button(
                label=libelle[:80],
                style=discord.ButtonStyle.secondary,
                custom_id=f"n3rdy:role:{role_id}",
            )
        )
        self.role_id = role_id

    # Appelée par discord.py quand quelqu'un clique sur un bouton déjà publié
    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match):
        return cls(int(match["role_id"]), item.label or "Rôle")

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        role = interaction.guild.get_role(self.role_id)
        if role is None:
            texte = "Ce rôle n'existe plus."
        elif refus := raison_du_refus(role):
            texte = f"Impossible pour le rôle {role.name} : {refus}."
        else:
            membre = interaction.user
            try:
                # Un clic ajoute le rôle, un deuxième clic le retire
                if role in membre.roles:
                    await membre.remove_roles(role, reason="Bouton de rôle")
                    texte = f"Rôle **{role.name}** retiré."
                else:
                    await membre.add_roles(role, reason="Bouton de rôle")
                    texte = f"Rôle **{role.name}** ajouté."
            except discord.HTTPException as erreur:
                log.warning("Rôle %s non modifié : %s", role.name, erreur)
                texte = "Discord a refusé de modifier ce rôle."
        await interaction.followup.send(texte, ephemeral=True)


class Roles(commands.Cog):
    roles = app_commands.Group(
        name="roles",
        description="Rôles à choisir soi-même (administrateurs)",
        default_permissions=discord.Permissions(manage_roles=True),
        guild_only=True,
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_dynamic_items(BoutonRole)

    async def cog_unload(self):
        self.bot.remove_dynamic_items(BoutonRole)

    @roles.command(name="publier", description="Publier un message avec des boutons de rôles")
    @app_commands.describe(titre="Le titre du message", salon="Où le publier (ici par défaut)")
    async def publier(
        self,
        interaction: discord.Interaction,
        titre: app_commands.Range[str, 1, 200],
        role1: discord.Role,
        role2: discord.Role | None = None,
        role3: discord.Role | None = None,
        role4: discord.Role | None = None,
        role5: discord.Role | None = None,
        role6: discord.Role | None = None,
        role7: discord.Role | None = None,
        role8: discord.Role | None = None,
        salon: discord.TextChannel | None = None,
    ):
        await interaction.response.defer(ephemeral=True)
        auteur = interaction.user
        salon = salon or interaction.channel
        # dict.fromkeys enlève les doublons en gardant l'ordre
        choisis = dict.fromkeys(
            r for r in (role1, role2, role3, role4, role5, role6, role7, role8) if r
        )

        erreurs = []
        for role in choisis:
            refus = raison_du_refus(role)
            if not refus and auteur.id != interaction.guild.owner_id and role >= auteur.top_role:
                refus = "il n'est pas en dessous de ton rôle"
            if refus:
                erreurs.append(f"• {role.name} : {refus}")
        if erreurs:
            await interaction.followup.send(
                "Rien n'a été publié :\n" + "\n".join(erreurs), ephemeral=True
            )
            return

        vue = discord.ui.View(timeout=None)
        for role in choisis:
            vue.add_item(BoutonRole(role.id, role.name))
        embed = discord.Embed(
            title=titre,
            description="Clique sur un bouton pour prendre un rôle, reclique pour le retirer.",
            color=COULEUR,
        )
        try:
            await salon.send(embed=embed, view=vue)
        except discord.HTTPException:
            await interaction.followup.send(
                "Je ne peux pas écrire dans ce salon : vérifie mes droits "
                "(voir, envoyer des messages, intégrer des liens).",
                ephemeral=True,
            )
            return
        await interaction.followup.send("Message publié ✅", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Roles(bot))
