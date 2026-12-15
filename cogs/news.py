# Cog "news" : publie les nouveaux articles de sites de jeux vidéo (flux RSS).
# Un flux RSS est une liste d'articles que les sites mettent à disposition.
# On n'affiche qu'un aperçu et le lien : l'article reste sur le site d'origine.

import asyncio
import calendar
import datetime
import html
import ipaddress
import logging
import re
import socket
from urllib.parse import urlsplit

import aiohttp
import discord
import feedparser
from discord import app_commands
from discord.ext import commands, tasks

log = logging.getLogger("n3rdy.news")

MINUTES = 25               # délai entre deux vérifications
MAX_PAR_SOURCE = 3         # pour éviter une avalanche après un PC éteint
MAX_SOURCES = 15
TAILLE_MAX = 3_000_000     # on refuse les fichiers de plus de 3 Mo
LONGUEUR_APERCU = 250
COULEUR = discord.Color.from_rgb(118, 185, 0)
CLE_SALON = "salon_actus"
CLE_PAUSE = "actus_pause"
CLE_INIT = "actus_sources_creees"

# Adresses vérifiées le 13/12/2026
SOURCES_PAR_DEFAUT = {
    "Jeuxvideo.com": "https://www.jeuxvideo.com/rss/rss-news.xml",
    "Gamekult": "https://www.gamekult.com/feed.xml",
    "ActuGaming": "https://www.actugaming.net/feed/",
    "Gameblog": "https://www.gameblog.fr/rssmap/rss_all.xml",
    "Eurogamer (EN)": "https://www.eurogamer.net/feed",
    "Rock Paper Shotgun (EN)": "https://www.rockpapershotgun.com/feed",
    "PC Gamer (EN)": "https://www.pcgamer.com/rss/",
}


# --- Lecture des articles ---

def est_web(url: str) -> bool:
    return urlsplit(url).scheme in ("http", "https") and bool(urlsplit(url).netloc)


async def adresse_publique(url: str) -> bool:
    """Refuse les adresses de ton propre réseau (localhost, box internet...)."""
    hote = urlsplit(url).hostname
    if not est_web(url) or not hote:
        return False
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(hote, None)
    except (socket.gaierror, UnicodeError):
        return False
    return all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos)


def apercu(texte_html: str) -> str:
    """Enlève les balises HTML et ne garde que le début du texte."""
    texte = re.sub(r"(?s)<(script|style).*?</\1>", " ", texte_html)
    texte = html.unescape(re.sub(r"<[^>]+>", " ", texte))
    texte = " ".join(texte.split())
    if len(texte) <= LONGUEUR_APERCU:
        return texte
    return texte[:LONGUEUR_APERCU].rsplit(" ", 1)[0] + "…"


def image_de(article) -> str | None:
    """Cherche une image fournie par le flux."""
    candidats = [m.get("url") for m in article.get("media_content", [])
                 if not m.get("type", "").startswith(("video", "audio"))]
    candidats += [m.get("url") for m in article.get("media_thumbnail", [])]
    candidats += [e.get("href") for e in article.get("enclosures", [])
                  if e.get("type", "").startswith("image")]
    contenu = article.get("summary", "") + "".join(
        c.get("value", "") for c in article.get("content", [])
    )
    trouve = re.search(r"""<img[^>]+src=["']([^"']+)""", contenu)
    if trouve:
        candidats.append(html.unescape(trouve.group(1)))
    return next((u for u in candidats if u and est_web(u) and " " not in u), None)


def creer_embed(article, source: str) -> discord.Embed:
    embed = discord.Embed(
        title=(html.unescape(article.get("title", "")).strip() or "Sans titre")[:256],
        url=article.link,
        description=apercu(article.get("summary", "")),
        color=COULEUR,
    )
    if image := image_de(article):
        embed.set_image(url=image)
    if date := article.get("published_parsed"):
        embed.timestamp = datetime.datetime.fromtimestamp(
            calendar.timegm(date), datetime.timezone.utc
        )
    embed.set_footer(text=source)
    return embed


class News(commands.Cog):
    actus = app_commands.Group(
        name="actus",
        description="Actus jeux vidéo (administrateurs)",
        default_permissions=discord.Permissions(manage_guild=True),
        guild_only=True,
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None
        # Empêche deux vérifications en même temps (donc des doublons)
        self.verrou = asyncio.Lock()

    async def cog_load(self):
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20),
            headers={"User-Agent": "N3rdyBot/1.0"},
        )
        self.boucle.start()

    async def cog_unload(self):
        self.boucle.cancel()
        await self.session.close()

    async def telecharger(self, url: str) -> list:
        """Renvoie les articles d'un flux. Lève une erreur si ça ne marche pas."""
        async with self.session.get(url) as reponse:
            reponse.raise_for_status()
            corps = bytearray()
            async for morceau in reponse.content.iter_chunked(65536):
                corps += morceau
                if len(corps) > TAILLE_MAX:
                    raise ValueError("flux trop gros")
        # L'analyse se fait à part pour ne pas bloquer le bot
        flux = await asyncio.to_thread(feedparser.parse, bytes(corps))
        articles = [a for a in flux.entries if est_web(a.get("link", ""))]
        if not articles:
            raise ValueError("aucun article : ce n'est peut-être pas un flux RSS")
        return articles

    async def sources(self, guild_id: int):
        """Les sources du serveur ; installe celles par défaut la première fois."""
        if not await self.bot.db.lire_config(guild_id, CLE_INIT):
            for nom, url in SOURCES_PAR_DEFAUT.items():
                await self.bot.db.ajouter_source(guild_id, nom, url)
            await self.bot.db.ecrire_config(guild_id, CLE_INIT, 1)
        return await self.bot.db.sources(guild_id)

    async def verifier_serveur(self, guild: discord.Guild):
        async with self.verrou:
            salon_id = await self.bot.db.lire_config(guild.id, CLE_SALON)
            salon = guild.get_channel(salon_id) if salon_id else None
            if salon is None or await self.bot.db.lire_config(guild.id, CLE_PAUSE):
                return
            for nom, url, amorcee in await self.sources(guild.id):
                try:
                    await self.publier_source(guild.id, salon, nom, url, amorcee)
                except discord.Forbidden:
                    log.warning("Je n'ai pas le droit d'écrire dans #%s", salon)
                    return
                except Exception as erreur:
                    # Une source en panne ne doit pas arrêter les autres
                    log.warning("Source %s indisponible : %s", nom, erreur or type(erreur).__name__)

    async def publier_source(self, guild_id, salon, nom, url, amorcee):
        articles = await self.telecharger(url)
        # Les flux vont du plus récent au plus ancien
        nouveaux = [a for a in articles if not await self.bot.db.deja_publie(guild_id, a.link)]
        # Premier passage : un seul article, sinon le salon serait inondé
        limite = MAX_PAR_SOURCE if amorcee else 1
        a_publier, a_ignorer = nouveaux[:limite], nouveaux[limite:]

        for article in a_ignorer:
            await self.bot.db.marquer_publie(guild_id, article.link)
        for article in reversed(a_publier):  # le plus ancien en premier
            try:
                await salon.send(embed=creer_embed(article, nom))
            except discord.Forbidden:
                raise
            except discord.HTTPException as erreur:
                # Article refusé par Discord : on le note pour ne pas réessayer sans fin
                if erreur.status != 400:
                    raise
                log.warning("Article refusé par Discord : %s", article.link)
            await self.bot.db.marquer_publie(guild_id, article.link)
        if not amorcee:
            await self.bot.db.marquer_amorcee(guild_id, nom)

    # --- Tâche en arrière-plan ---

    @tasks.loop(minutes=MINUTES)
    async def boucle(self):
        for guild in self.bot.guilds:
            try:
                await self.verifier_serveur(guild)
            except Exception:
                log.exception("Erreur pendant la vérification des actus")

    @boucle.before_loop
    async def avant_boucle(self):
        await self.bot.wait_until_ready()

    # --- Commandes ---

    @actus.command(name="salon", description="Choisir le salon des actus")
    async def salon(self, interaction: discord.Interaction, salon: discord.TextChannel):
        droits = salon.permissions_for(interaction.guild.me)
        if not (droits.view_channel and droits.send_messages and droits.embed_links):
            await interaction.response.send_message(
                f"Je ne peux pas écrire dans {salon.mention} : donne-moi les droits "
                "Voir le salon, Envoyer des messages et Intégrer des liens.",
                ephemeral=True,
            )
            return
        await self.bot.db.ecrire_config(interaction.guild_id, CLE_SALON, salon.id)
        await interaction.response.send_message(
            f"Les actus arriveront dans {salon.mention}. Vérification toutes les "
            f"{MINUTES} minutes, la première maintenant.",
            ephemeral=True,
        )
        await self.verifier_serveur(interaction.guild)

    @actus.command(name="sources", description="Voir la liste des sources")
    async def liste(self, interaction: discord.Interaction):
        sources = await self.sources(interaction.guild_id)
        salon_id = await self.bot.db.lire_config(interaction.guild_id, CLE_SALON)
        pause = await self.bot.db.lire_config(interaction.guild_id, CLE_PAUSE)
        lignes = [f"• **{nom}** : <{url}>" for nom, url, _ in sources]
        etat = "en pause" if pause else "actives"
        texte = (
            f"Salon : {f'<#{salon_id}>' if salon_id else 'aucun (/actus salon)'} "
            f"(actus {etat})\n" + ("\n".join(lignes) or "Aucune source.")
        )
        await interaction.response.send_message(texte[:2000], ephemeral=True)

    @actus.command(name="ajouter", description="Ajouter un flux RSS")
    @app_commands.describe(nom="Un nom court", url="L'adresse du flux RSS")
    async def ajouter(
        self,
        interaction: discord.Interaction,
        nom: app_commands.Range[str, 1, 40],
        url: app_commands.Range[str, 10, 300],
    ):
        await interaction.response.defer(ephemeral=True)
        sources = await self.sources(interaction.guild_id)
        if len(sources) >= MAX_SOURCES:
            texte = f"Maximum {MAX_SOURCES} sources : retires-en une d'abord."
        elif not await adresse_publique(url):
            texte = "Adresse refusée : il faut une adresse web publique (https://...)."
        else:
            try:
                await self.telecharger(url)
            except Exception as erreur:
                log.info("Flux refusé %s : %s", url, erreur)
                texte = "Ce flux ne répond pas ou ne contient aucun article."
            else:
                await self.bot.db.ajouter_source(interaction.guild_id, nom, url)
                texte = f"Source **{nom}** ajoutée."
        await interaction.followup.send(texte, ephemeral=True)

    @actus.command(name="retirer", description="Retirer une source")
    async def retirer(self, interaction: discord.Interaction, nom: str):
        noms = [s[0] for s in await self.sources(interaction.guild_id)]
        if nom not in noms:
            texte = "Aucune source de ce nom (voir /actus sources)."
        else:
            await self.bot.db.retirer_source(interaction.guild_id, nom)
            texte = f"Source **{nom}** retirée."
        await interaction.response.send_message(texte, ephemeral=True)

    # Propose les noms existants pendant qu'on tape
    @retirer.autocomplete("nom")
    async def proposer_noms(self, interaction: discord.Interaction, saisie: str):
        return [
            app_commands.Choice(name=nom, value=nom)
            for nom, _, _ in await self.sources(interaction.guild_id)
            if saisie.lower() in nom.lower()
        ][:25]

    @actus.command(name="pause", description="Mettre les actus en pause, ou les reprendre")
    async def pause(self, interaction: discord.Interaction):
        en_pause = await self.bot.db.lire_config(interaction.guild_id, CLE_PAUSE)
        await self.bot.db.ecrire_config(interaction.guild_id, CLE_PAUSE, None if en_pause else 1)
        texte = "▶️ Actus reprises." if en_pause else "⏸️ Actus en pause."
        await interaction.response.send_message(texte, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(News(bot))
