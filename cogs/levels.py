# Cog "levels" : les membres gagnent de l'XP en écrivant et montent de niveau.
# On ne lit jamais le contenu des messages : on sait seulement qui en envoie.

import logging
import random
import time

import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("n3rdy.levels")

# Réglages du jeu
ATTENTE = 60          # secondes entre deux gains d'XP pour une même personne
XP_MIN, XP_MAX = 15, 25
NIVEAU_MAX = 500      # limite pour les commandes d'administration
COULEUR = discord.Color.from_rgb(118, 185, 0)  # vert "carte graphique"
CLE_SALON = "salon_niveaux"


# --- La formule des niveaux ---

def xp_pour_passer(niveau: int) -> int:
    """XP nécessaire pour passer de ce niveau au suivant (100, 155, 220...)."""
    return 5 * niveau**2 + 50 * niveau + 100


def xp_total(niveau: int) -> int:
    """XP totale nécessaire pour atteindre un niveau en partant de zéro."""
    return sum(xp_pour_passer(n) for n in range(niveau))


def calculer_niveau(xp: int) -> tuple[int, int]:
    """Renvoie (niveau, XP déjà gagnée dans ce niveau)."""
    niveau = 0
    while xp >= xp_pour_passer(niveau):
        xp -= xp_pour_passer(niveau)
        niveau += 1
    return niveau, xp


def barre(actuel: int, total: int, cases: int = 15) -> str:
    """Une barre de progression en caractères."""
    pleines = actuel * cases // total
    return "▰" * pleines + "▱" * (cases - pleines)


class Levels(commands.Cog):
    # La commande /level et son sous-groupe /level reward, réservés aux admins
    level = app_commands.Group(
        name="level",
        description="Réglages des niveaux (administrateurs)",
        default_permissions=discord.Permissions(manage_guild=True),
        guild_only=True,
    )
    reward = app_commands.Group(
        name="reward", description="Rôles donnés à certains niveaux", parent=level
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # (serveur, membre) -> moment du dernier gain d'XP
        self.dernier_gain: dict[tuple[int, int], float] = {}

    @property
    def db(self):
        return self.bot.db

    # --- Gain d'XP ---

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        # Pas d'XP : messages privés, bots, webhooks, messages automatiques
        if (
            message.guild is None
            or message.author.bot
            or message.webhook_id
            or message.is_system()
        ):
            return

        cle = (message.guild.id, message.author.id)
        maintenant = time.monotonic()
        if cle in self.dernier_gain and maintenant - self.dernier_gain[cle] < ATTENTE:
            return
        self.dernier_gain[cle] = maintenant

        gain = random.randint(XP_MIN, XP_MAX)
        total = await self.db.ajouter_xp(
            message.guild.id, message.author.id, message.author.display_name, gain
        )

        ancien, _ = calculer_niveau(total - gain)
        nouveau, _ = calculer_niveau(total)
        if nouveau > ancien:
            await self.feliciter(message, nouveau)

    async def feliciter(self, message: discord.Message, niveau: int):
        membre = message.author
        await self.appliquer_roles(membre, niveau, retirer=False)

        # Le salon choisi avec /level config, sinon celui du message
        salon_id = await self.db.lire_config(message.guild.id, CLE_SALON)
        salon = message.guild.get_channel(salon_id) if salon_id else None
        salon = salon or message.channel

        embed = discord.Embed(
            title="⬆️ Niveau supérieur !",
            description=f"{membre.mention} passe au **niveau {niveau}**.",
            color=COULEUR,
        )
        embed.set_thumbnail(url=membre.display_avatar.url)
        try:
            await salon.send(embed=embed)
        except discord.HTTPException as erreur:
            log.warning("Message de niveau impossible dans #%s : %s", salon, erreur)

    async def appliquer_roles(self, membre, niveau: int, retirer: bool) -> list[str]:
        """Donne les rôles mérités (et retire les autres si demandé).
        Renvoie les noms des rôles que le bot n'a pas pu modifier."""
        recompenses = await self.db.recompenses(membre.guild.id)
        merites = {role_id for n, role_id in recompenses.items() if n <= niveau}
        echecs = []

        for role_id in set(recompenses.values()):
            role = membre.guild.get_role(role_id)
            if role is None:  # rôle supprimé du serveur
                continue
            a_le_role = role in membre.roles
            try:
                if role_id in merites and not a_le_role:
                    await membre.add_roles(role, reason="Récompense de niveau")
                elif retirer and role_id not in merites and a_le_role:
                    await membre.remove_roles(role, reason="Niveau modifié")
            except discord.HTTPException as erreur:
                log.warning("Rôle %s non modifié : %s", role.name, erreur)
                echecs.append(role.name)
        return echecs

    # --- Commandes pour tout le monde ---

    @app_commands.command(name="rank", description="Affiche un niveau et une place au classement")
    @app_commands.describe(membre="La personne à regarder (toi par défaut)")
    @app_commands.guild_only()
    async def rank(self, interaction: discord.Interaction, membre: discord.Member | None = None):
        membre = membre or interaction.user
        resultat = await self.db.xp_et_rang(interaction.guild_id, membre.id)
        if resultat is None:
            await interaction.response.send_message(
                f"{membre.display_name} n'a pas encore d'XP.", ephemeral=True
            )
            return

        xp, rang = resultat
        niveau, dans_niveau = calculer_niveau(xp)
        requis = xp_pour_passer(niveau)

        embed = discord.Embed(color=COULEUR)
        embed.set_author(name=membre.display_name, icon_url=membre.display_avatar.url)
        embed.add_field(name="Niveau", value=str(niveau))
        embed.add_field(name="Classement", value=f"#{rang}")
        embed.add_field(name="XP totale", value=str(xp))
        embed.add_field(
            name="Progression",
            value=f"{barre(dans_niveau, requis)}\n{dans_niveau} / {requis} XP",
            inline=False,
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="leaderboard", description="Le top 10 du serveur")
    @app_commands.guild_only()
    async def leaderboard(self, interaction: discord.Interaction):
        lignes = await self.db.classement(interaction.guild_id)
        if not lignes:
            await interaction.response.send_message("Personne n'a encore d'XP.")
            return

        medailles = {1: "🥇", 2: "🥈", 3: "🥉"}
        texte = []
        for place, (_, nom, xp) in enumerate(lignes, start=1):
            nom = discord.utils.escape_markdown(nom)
            niveau, _ = calculer_niveau(xp)
            texte.append(
                f"{medailles.get(place, f'**{place}.**')} {nom} : niveau {niveau} ({xp} XP)"
            )
        embed = discord.Embed(title="🏆 Classement", description="\n".join(texte), color=COULEUR)
        await interaction.response.send_message(embed=embed)

    # --- Commandes d'administration (réponses visibles par l'admin seulement) ---

    async def repondre(self, interaction: discord.Interaction, texte: str):
        if interaction.response.is_done():
            await interaction.followup.send(texte, ephemeral=True)
        else:
            await interaction.response.send_message(texte, ephemeral=True)

    @level.command(name="config", description="Voir les réglages ou choisir le salon des annonces")
    @app_commands.describe(
        salon="Le salon des annonces de niveau",
        salon_du_message="Annoncer là où la personne a écrit (réglage par défaut)",
    )
    async def config(
        self,
        interaction: discord.Interaction,
        salon: discord.TextChannel | None = None,
        salon_du_message: bool = False,
    ):
        guild = interaction.guild
        if salon:
            droits = salon.permissions_for(guild.me)
            if not (droits.view_channel and droits.send_messages and droits.embed_links):
                await self.repondre(
                    interaction,
                    f"Je ne peux pas écrire dans {salon.mention} : donne-moi les droits "
                    "Voir le salon, Envoyer des messages et Intégrer des liens.",
                )
                return
            await self.db.ecrire_config(guild.id, CLE_SALON, salon.id)
        elif salon_du_message:
            await self.db.ecrire_config(guild.id, CLE_SALON, None)

        salon_id = await self.db.lire_config(guild.id, CLE_SALON)
        ou = f"<#{salon_id}>" if salon_id else "le salon où la personne a écrit"
        recompenses = await self.db.recompenses(guild.id)
        roles = "\n".join(f"Niveau {n} : <@&{r}>" for n, r in recompenses.items())
        await self.repondre(
            interaction,
            f"**Annonces de niveau :** {ou}\n**Rôles :**\n{roles or 'aucun'}",
        )

    @reward.command(name="add", description="Donner un rôle à partir d'un niveau")
    async def reward_add(
        self,
        interaction: discord.Interaction,
        niveau: app_commands.Range[int, 1, NIVEAU_MAX],
        role: discord.Role,
    ):
        auteur = interaction.user
        # Sécurité : on ne peut pas distribuer un rôle aussi haut que le sien
        if not auteur.guild_permissions.manage_roles or (
            auteur.id != interaction.guild.owner_id and role >= auteur.top_role
        ):
            await self.repondre(
                interaction,
                "Il te faut le droit « Gérer les rôles », et le rôle choisi doit être "
                "en dessous du tien.",
            )
            return
        if not interaction.guild.me.guild_permissions.manage_roles or not role.is_assignable():
            await self.repondre(
                interaction,
                "Je ne peux pas donner ce rôle. Donne-moi le droit « Gérer les rôles » "
                "et place mon rôle au-dessus de celui-ci dans les réglages du serveur.",
            )
            return
        await self.db.ajouter_recompense(interaction.guild_id, niveau, role.id)
        await self.repondre(interaction, f"Niveau {niveau} : {role.mention} enregistré.")

    @reward.command(name="remove", description="Ne plus donner de rôle à un niveau")
    async def reward_remove(
        self,
        interaction: discord.Interaction,
        niveau: app_commands.Range[int, 1, NIVEAU_MAX],
    ):
        if niveau not in await self.db.recompenses(interaction.guild_id):
            await self.repondre(interaction, f"Aucun rôle n'est prévu au niveau {niveau}.")
            return
        await self.db.retirer_recompense(interaction.guild_id, niveau)
        await self.repondre(interaction, f"Plus de rôle au niveau {niveau}.")

    @level.command(name="set", description="Fixer le niveau d'un membre")
    async def set_level(
        self,
        interaction: discord.Interaction,
        membre: discord.Member,
        niveau: app_commands.Range[int, 0, NIVEAU_MAX],
    ):
        if membre.bot:
            await self.repondre(interaction, "Les bots ne gagnent pas d'XP.")
            return
        # Modifier des rôles peut prendre du temps : on fait patienter Discord
        await interaction.response.defer(ephemeral=True)
        await self.db.definir_xp(
            interaction.guild_id, membre.id, membre.display_name, xp_total(niveau)
        )
        echecs = await self.appliquer_roles(membre, niveau, retirer=True)
        texte = f"{membre.display_name} est maintenant au niveau {niveau}."
        if echecs:
            texte += f" Rôles non modifiés : {', '.join(echecs)}."
        await self.repondre(interaction, texte)

    @level.command(name="reset", description="Remettre un membre à zéro")
    async def reset(self, interaction: discord.Interaction, membre: discord.Member):
        await interaction.response.defer(ephemeral=True)
        await self.db.effacer_xp(interaction.guild_id, membre.id)
        echecs = await self.appliquer_roles(membre, 0, retirer=True)
        texte = f"XP de {membre.display_name} remise à zéro."
        if echecs:
            texte += f" Rôles non retirés : {', '.join(echecs)}."
        await self.repondre(interaction, texte)


async def setup(bot: commands.Bot):
    await bot.add_cog(Levels(bot))
