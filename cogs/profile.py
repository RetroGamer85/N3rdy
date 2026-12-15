# Cog "profile" : chacun enregistre ses identifiants de jeu (/profil) pour que les
# potes le retrouvent. /genshin affiche en plus les stats, grâce à Enka.Network
# (gratuit, sans clé).

import asyncio
import logging
import re
import time

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("n3rdy.profil")

ADRESSE_ENKA = "https://enka.network/api/uid/{uid}/?info"
COULEUR = discord.Color.from_rgb(118, 185, 0)

# jeu : (nom affiché, forme attendue, exemple montré en cas d'erreur)
JEUX = {
    "genshin": ("Genshin Impact", r"\d{9,10}", "ton UID : 9 ou 10 chiffres, en bas de l'écran"),
    "valorant": ("Valorant", r"[^#`\n]{3,16}#[^#`\s]{3,5}", "ton Riot ID, ex. Pseudo#EUW"),
    "lol": ("League of Legends", r"[^#`\n]{3,16}#[^#`\s]{3,5}", "ton Riot ID, ex. Pseudo#EUW"),
    "osu": ("osu!", r"[A-Za-z0-9_\-\[\] ]{2,15}", "ton pseudo osu!"),
    "minecraft": ("Minecraft", r"[A-Za-z0-9_]{1,16}", "ton pseudo Minecraft"),
    "steam": ("Steam (Phasmophobia...)", r"\d{6,10}", "ton code ami Steam (des chiffres)"),
}
CHOIX = [app_commands.Choice(name=nom, value=cle) for cle, (nom, _, _) in JEUX.items()]


def creer_embed_genshin(uid: str, joueur: dict) -> discord.Embed:
    embed = discord.Embed(
        title=f"Genshin Impact : {discord.utils.escape_markdown(str(joueur.get('nickname', '?')))}",
        url=f"https://enka.network/u/{uid}/",
        description=discord.utils.escape_markdown(str(joueur.get("signature", "")))[:200],
        color=COULEUR,
    )
    embed.add_field(name="Rang d'aventure", value=str(joueur.get("level", "?")))
    embed.add_field(name="Niveau du monde", value=str(joueur.get("worldLevel", 0)))
    embed.add_field(name="Succès", value=str(joueur.get("finishAchievementNum", 0)))
    if joueur.get("towerFloorIndex"):
        embed.add_field(
            name="Profondeurs spiralées",
            value=f"{joueur['towerFloorIndex']}-{joueur.get('towerLevelIndex', 0)}",
        )
    embed.set_footer(text=f"UID {uid} · Données : Enka.Network")
    return embed


class Profil(commands.Cog):
    profil = app_commands.Group(
        name="profil", description="Tes identifiants de jeu", guild_only=True
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None
        self.cache: dict[str, tuple[float, dict]] = {}  # uid -> (expiration, joueur)

    async def cog_load(self):
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20), headers={"User-Agent": "N3rdyBot/1.0"}
        )

    async def cog_unload(self):
        await self.session.close()

    @profil.command(name="lier", description="Enregistrer un identifiant de jeu")
    @app_commands.describe(identifiant="UID, Riot ID, pseudo... selon le jeu")
    @app_commands.choices(jeu=CHOIX)
    async def lier(self, interaction: discord.Interaction, jeu: str, identifiant: str):
        nom, forme, exemple = JEUX[jeu]
        identifiant = identifiant.strip()
        if not re.fullmatch(forme, identifiant):
            await interaction.response.send_message(
                f"Ce n'est pas le bon format. Il faut {exemple}.", ephemeral=True
            )
            return
        await self.bot.db.lier_compte(
            interaction.guild_id, interaction.user.id, jeu, identifiant
        )
        await interaction.response.send_message(
            f"Enregistré pour {nom}. Les membres du serveur pourront le voir avec /profil voir.",
            ephemeral=True,
        )

    @profil.command(name="delier", description="Effacer un identifiant de jeu")
    @app_commands.choices(jeu=CHOIX)
    async def delier(self, interaction: discord.Interaction, jeu: str):
        await self.bot.db.delier_compte(interaction.guild_id, interaction.user.id, jeu)
        await interaction.response.send_message(
            f"Identifiant {JEUX[jeu][0]} effacé.", ephemeral=True
        )

    @profil.command(name="voir", description="Voir les identifiants d'un membre")
    async def voir(
        self, interaction: discord.Interaction, membre: discord.Member | None = None
    ):
        membre = membre or interaction.user
        comptes = await self.bot.db.comptes(interaction.guild_id, membre.id)
        lignes = [
            f"**{nom}** : {discord.utils.escape_markdown(comptes[cle])}"
            for cle, (nom, _, _) in JEUX.items()
            if cle in comptes
        ]
        embed = discord.Embed(
            title=f"🎮 Profil de {membre.display_name}"[:256],
            description="\n".join(lignes) or "Rien d'enregistré. Utilise /profil lier.",
            color=COULEUR,
        )
        await interaction.response.send_message(embed=embed)

    async def chercher_genshin(self, uid: str) -> dict | str:
        """Renvoie les infos du joueur, ou un message d'erreur."""
        expiration, joueur = self.cache.get(uid, (0, None))
        if time.monotonic() < expiration:
            return joueur
        try:
            async with self.session.get(ADRESSE_ENKA.format(uid=uid)) as reponse:
                if reponse.status in (400, 404):
                    return "Aucun joueur avec cet UID."
                if reponse.status == 429:
                    return "Trop de demandes à Enka.Network, réessaie dans une minute."
                if reponse.status != 200:
                    return "Le jeu ou Enka.Network est indisponible, réessaie plus tard."
                donnees = await reponse.json(content_type=None)
            joueur = donnees["playerInfo"]
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError) as erreur:
            log.warning("Enka indisponible : %s", type(erreur).__name__)
            return "Impossible de joindre Enka.Network, réessaie plus tard."
        # Le service indique combien de temps garder la réponse avant de redemander
        self.cache[uid] = (time.monotonic() + donnees.get("ttl", 60), joueur)
        return joueur

    @app_commands.command(name="genshin", description="Stats Genshin Impact d'un joueur")
    @app_commands.describe(membre="Un membre qui a lié son UID", uid="Ou un UID directement")
    @app_commands.guild_only()
    async def genshin(
        self,
        interaction: discord.Interaction,
        membre: discord.Member | None = None,
        uid: str | None = None,
    ):
        if not uid:
            cible = membre or interaction.user
            uid = (await self.bot.db.comptes(interaction.guild_id, cible.id)).get("genshin")
        uid = (uid or "").strip()
        if not re.fullmatch(JEUX["genshin"][1], uid):
            await interaction.response.send_message(
                "Aucun UID valide. Enregistre-le avec /profil lier.", ephemeral=True
            )
            return
        await interaction.response.defer()
        joueur = await self.chercher_genshin(uid)
        if isinstance(joueur, str):
            await interaction.followup.send(joueur)
            return
        await interaction.followup.send(embed=creer_embed_genshin(uid, joueur))


async def setup(bot: commands.Bot):
    await bot.add_cog(Profil(bot))
