# Cog "profile" : chacun enregistre ses identifiants de jeu (/profil) pour que les
# potes le retrouvent. /genshin affiche en plus les stats, grâce à Enka.Network
# (gratuit, sans clé).

import asyncio
import logging
import re
import time
from urllib.parse import quote

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from cogs.levels import calculer_niveau  # même formule que /rank

log =logging.getLogger("n3rdy.profil")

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

# Pour la carte de profil : l'ordre d'affichage, un emoji par jeu
ORDRE = ["minecraft", "genshin", "valorant", "osu", "lol", "steam"]
EMOJIS = {
    "minecraft": "⛏️", "genshin": "🌸", "valorant": "🎯",
    "osu": "🥁", "lol": "⚔️", "steam": "👻",
}


def lien_du_jeu(jeu: str, identifiant: str) -> tuple[str, str] | None:
    """Renvoie (texte, adresse) du lien cliquable, ou None s'il n'y en a pas."""
    if jeu == "genshin":
        return "stats", f"https://enka.network/u/{identifiant}/"
    if jeu == "osu":
        return "profil", f"https://osu.ppy.sh/users/{quote(identifiant)}"
    return None


def ordinal(rang: int) -> str:
    return "1er" if rang == 1 else f"{rang}e"


def creer_carte(membre: discord.Member, comptes: dict, niveau_xp) -> discord.Embed:
    """La carte de profil : avatar, niveau, rang et la liste des jeux."""
    if niveau_xp:
        xp, rang = niveau_xp
        niveau = calculer_niveau(xp)[0]
        entete = f"**Niveau {niveau}** · {ordinal(rang)} du serveur · {xp:,} XP".replace(",", " ")
    else:
        entete = "Pas encore d'XP : écris quelques messages !"

    lignes = []
    for jeu in ORDRE:
        nom = JEUX[jeu][0].split(" (")[0]
        if jeu in comptes:
            ligne = f"{EMOJIS[jeu]} **{nom}** · `{comptes[jeu]}`"
            if lien := lien_du_jeu(jeu, comptes[jeu]):
                ligne += f" · [{lien[0]}]({lien[1]})"
        else:
            ligne = f"-# {EMOJIS[jeu]} {nom} · pas encore lié"
        lignes.append(ligne)

    # La couleur du rôle du membre, ou le vert N3rdy s'il n'en a pas
    couleur = membre.color if membre.color.value else COULEUR
    embed = discord.Embed(
        title=f"🎮 {membre.display_name}"[:256],
        description=entete + "\n\n" + "\n".join(lignes),
        color=couleur,
    )
    embed.set_thumbnail(url=membre.display_avatar.url)
    embed.set_footer(text=f"{len(comptes)}/{len(JEUX)} jeux liés · /profil lier pour en ajouter")
    return embed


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
        niveau_xp = await self.bot.db.xp_et_rang(interaction.guild_id, membre.id)
        await interaction.response.send_message(embed=creer_carte(membre, comptes, niveau_xp))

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
