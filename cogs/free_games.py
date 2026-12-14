# Cog "free_games" : prévient quand un jeu PC devient gratuit (Epic, Steam, GOG).
# Données fournies par GamerPower, qui demande qu'on le cite avec un lien.

import asyncio
import html
import logging

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

log = logging.getLogger("n3rdy.gratuits")

ADRESSE = "https://www.gamerpower.com/api/giveaways?type=game"
BOUTIQUES = ("Epic Games Store", "Steam", "GOG")
MINUTES = 60
MAX_PAR_PASSAGE = 5
CLE_SALON = "salon_gratuits"
COULEUR = discord.Color.from_rgb(118, 185, 0)


def jeux_utiles(donnees) -> list[dict]:
    """Ne garde que les jeux actifs des boutiques qui nous intéressent."""
    if not isinstance(donnees, list):  # "aucune offre" arrive sous une autre forme
        return []
    return [
        jeu for jeu in donnees
        if isinstance(jeu, dict)
        and jeu.get("status") == "Active"
        and any(b in jeu.get("platforms", "") for b in BOUTIQUES)
        and str(jeu.get("open_giveaway_url", "")).startswith("https://")
    ]


def creer_embed(jeu: dict) -> discord.Embed:
    description = html.unescape(jeu.get("description", ""))[:250]
    fin = jeu.get("end_date", "N/A")
    fin = "date de fin inconnue" if fin == "N/A" else f"jusqu'au {fin[8:10]}/{fin[5:7]}/{fin[:4]}"
    embed = discord.Embed(
        title=f"🎁 {html.unescape(jeu.get('title', 'Jeu gratuit'))}"[:256],
        url=jeu["open_giveaway_url"],
        description=(
            f"{description}\n\n**Gratuit {fin}** · {jeu.get('platforms', '')}\n"
            "Source : [GamerPower.com](https://www.gamerpower.com)"
        ),
        color=COULEUR,
    )
    if str(jeu.get("image", "")).startswith("https://"):
        embed.set_image(url=jeu["image"])
    return embed


class JeuxGratuits(commands.Cog):
    gratuits = app_commands.Group(
        name="gratuits",
        description="Alertes de jeux gratuits (administrateurs)",
        default_permissions=discord.Permissions(manage_guild=True),
        guild_only=True,
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None
        self.verrou = asyncio.Lock()

    async def cog_load(self):
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20), headers={"User-Agent": "N3rdyBot/1.0"}
        )
        self.boucle.start()

    async def cog_unload(self):
        self.boucle.cancel()
        await self.session.close()

    async def telecharger(self) -> list[dict]:
        async with self.session.get(ADRESSE) as reponse:
            reponse.raise_for_status()
            return jeux_utiles(await reponse.json(content_type=None))

    async def publier(self, guilds):
        """Envoie les nouveaux jeux gratuits aux serveurs qui ont choisi un salon."""
        async with self.verrou:
            salons = []
            for guild in guilds:
                salon_id = await self.bot.db.lire_config(guild.id, CLE_SALON)
                if salon_id and (salon := guild.get_channel(salon_id)):
                    salons.append((guild.id, salon))
            if not salons:
                return
            try:
                jeux = await self.telecharger()
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as erreur:
                log.warning("GamerPower indisponible : %s", type(erreur).__name__)
                return

            for guild_id, salon in salons:
                nouveaux = [
                    j for j in jeux
                    if not await self.bot.db.deja_publie(guild_id, f"jeu-gratuit:{j['id']}")
                ]
                # Les plus récents seulement ; le reste est noté comme déjà vu
                for jeu in nouveaux[MAX_PAR_PASSAGE:]:
                    await self.bot.db.marquer_publie(guild_id, f"jeu-gratuit:{jeu['id']}")
                for jeu in reversed(nouveaux[:MAX_PAR_PASSAGE]):
                    try:
                        await salon.send(embed=creer_embed(jeu))
                    except discord.HTTPException as erreur:
                        log.warning("Alerte impossible dans #%s : %s", salon, erreur)
                        break
                    await self.bot.db.marquer_publie(guild_id, f"jeu-gratuit:{jeu['id']}")

    @tasks.loop(minutes=MINUTES)
    async def boucle(self):
        try:
            await self.publier(self.bot.guilds)
        except Exception:
            log.exception("Erreur pendant la recherche de jeux gratuits")

    @boucle.before_loop
    async def avant_boucle(self):
        await self.bot.wait_until_ready()

    @gratuits.command(name="salon", description="Choisir le salon des jeux gratuits")
    async def salon(self, interaction: discord.Interaction, salon: discord.TextChannel):
        droits = salon.permissions_for(interaction.guild.me)
        if not (droits.view_channel and droits.send_messages and droits.embed_links):
            await interaction.response.send_message(
                f"Je ne peux pas écrire dans {salon.mention}.", ephemeral=True
            )
            return
        await self.bot.db.ecrire_config(interaction.guild_id, CLE_SALON, salon.id)
        await interaction.response.send_message(
            f"Les jeux gratuits arriveront dans {salon.mention}.", ephemeral=True
        )
        await self.publier([interaction.guild])

    @gratuits.command(name="stop", description="Arrêter les alertes")
    async def stop(self, interaction: discord.Interaction):
        await self.bot.db.ecrire_config(interaction.guild_id, CLE_SALON, None)
        await interaction.response.send_message("Alertes arrêtées.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(JeuxGratuits(bot))
