# Cog "lofi" : joue une radio en continu dans un salon vocal.
# L'adresse vient de LOFI_URL dans .env : n'y mets qu'une source que tu as
# le droit de diffuser. FFmpeg (un programme à part) lit le son.

import asyncio
import logging
import os
import shutil
import time

import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("n3rdy.lofi")

DELAI_SEUL = 180           # secondes avant de partir si le bot est seul
DELAI_RELANCE = 5          # attente avant de relancer le son après une coupure
ESSAIS_MAX = 5             # coupures rapides d'affilée avant d'abandonner
DUREE_STABLE = 10          # au-delà, une coupure ne compte plus comme "rapide"
EXTENSIONS = (".mp3", ".ogg", ".opus", ".m4a", ".flac", ".wav")
VOLUME_PAR_DEFAUT = 40
CLE_VOLUME = "lofi_volume"
FFMPEG_MANQUANT = (
    "FFmpeg est introuvable. Installe-le (winget install Gyan.FFmpeg), "
    "puis ferme et rouvre VS Code."
)


def lire_adresse() -> str:
    # "Copier en tant que chemin" de Windows ajoute des guillemets : on les enlève
    return os.getenv("LOFI_URL", "").strip().strip("\"'")


def est_web(adresse: str) -> bool:
    return adresse.startswith(("http://", "https://"))


def pistes(adresse: str) -> list[str]:
    """Ce qu'il y a à jouer : une radio, un fichier, ou les fichiers d'un dossier."""
    if est_web(adresse) or os.path.isfile(adresse):
        return [adresse]
    if os.path.isdir(adresse):
        return [
            os.path.join(adresse, nom)
            for nom in sorted(os.listdir(adresse))
            if nom.lower().endswith(EXTENSIONS)
        ]
    return []


def creer_source(adresse: str, en_boucle: bool) -> discord.AudioSource:
    avant = None
    if est_web(adresse):
        # Demande à FFmpeg de se reconnecter tout seul si la radio coupe
        avant = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
    elif en_boucle:
        avant = "-stream_loop -1"  # un seul fichier : FFmpeg le répète
    return discord.FFmpegPCMAudio(adresse, before_options=avant, options="-vn")


class Lofi(commands.Cog):
    lofi = app_commands.Group(
        name="lofi", description="Radio lo-fi en vocal", guild_only=True
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.actifs: set[int] = set()            # serveurs où la radio doit jouer
        self.debuts: dict[int, float] = {}       # moment du dernier démarrage
        self.essais: dict[int, int] = {}         # coupures rapides d'affilée
        self.piste: dict[int, int] = {}          # position dans le dossier de musiques
        self.minuteurs: dict[int, asyncio.Task] = {}  # départ quand le bot est seul

    async def cog_load(self):
        if shutil.which("ffmpeg") is None:
            log.error(FFMPEG_MANQUANT)

    async def cog_unload(self):
        for voix in list(self.bot.voice_clients):
            await self.quitter(voix.guild)

    # --- Lecture ---

    async def jouer(self, guild: discord.Guild):
        voix = guild.voice_client
        if guild.id not in self.actifs or voix is None or voix.is_playing():
            return
        volume = await self.bot.db.lire_config(guild.id, CLE_VOLUME)
        volume = VOLUME_PAR_DEFAUT if volume is None else volume
        liste = pistes(lire_adresse())
        if not liste:
            log.error("Rien à jouer : vérifie LOFI_URL dans .env.")
            await self.quitter(guild)
            return
        numero = self.piste.get(guild.id, 0)
        self.piste[guild.id] = numero + 1  # le morceau suivant, au prochain tour
        source = discord.PCMVolumeTransformer(
            creer_source(liste[numero % len(liste)], len(liste) == 1), volume / 100
        )
        boucle = asyncio.get_running_loop()

        # Appelée par discord.py (depuis un autre fil) quand le son s'arrête
        def fini(erreur):
            if erreur:
                log.warning("Erreur de lecture : %s", erreur)
            asyncio.run_coroutine_threadsafe(self.relancer(guild), boucle)

        self.debuts[guild.id] = time.monotonic()
        voix.play(source, after=fini)

    async def relancer(self, guild: discord.Guild):
        if guild.id not in self.actifs:
            return  # arrêt demandé
        if time.monotonic() - self.debuts.get(guild.id, 0) > DUREE_STABLE:
            self.essais[guild.id] = 0
        self.essais[guild.id] = self.essais.get(guild.id, 0) + 1
        if self.essais[guild.id] > ESSAIS_MAX:
            log.error("La radio coupe sans arrêt : vérifie LOFI_URL. J'arrête.")
            await self.quitter(guild)
            return
        # Fin normale d'un morceau : on enchaîne. Coupures répétées : on attend.
        if self.essais[guild.id] > 1:
            await asyncio.sleep(DELAI_RELANCE)
        voix = guild.voice_client
        if voix is None:
            return
        if not voix.is_connected():
            # discord.py essaie de se reconnecter : on repasse un peu plus tard
            await asyncio.sleep(DELAI_RELANCE)
            await self.relancer(guild)
            return
        try:
            await self.jouer(guild)
        except discord.ClientException as erreur:
            log.warning("Relance impossible : %s", erreur)
            await self.quitter(guild)

    async def quitter(self, guild: discord.Guild):
        self.actifs.discard(guild.id)
        self.essais.pop(guild.id, None)
        minuteur = self.minuteurs.pop(guild.id, None)
        if minuteur and minuteur is not asyncio.current_task():
            minuteur.cancel()
        if guild.voice_client:
            await guild.voice_client.disconnect(force=True)

    # --- Partir quand il n'y a plus personne ---

    def bot_seul(self, salon) -> bool:
        for user_id in salon.voice_states:
            membre = salon.guild.get_member(user_id)
            if user_id != self.bot.user.id and not (membre and membre.bot):
                return False
        return True

    async def partir_si_seul(self, guild: discord.Guild):
        await asyncio.sleep(DELAI_SEUL)
        voix = guild.voice_client
        if voix and self.bot_seul(voix.channel):
            log.info("Seul dans le salon vocal : je me déconnecte.")
            await self.quitter(guild)

    def surveiller(self, guild: discord.Guild):
        """Lance ou annule le compte à rebours selon qu'il reste du monde."""
        voix = guild.voice_client
        minuteur = self.minuteurs.get(guild.id)
        if voix is None or not self.bot_seul(voix.channel):
            if minuteur:
                minuteur.cancel()
                del self.minuteurs[guild.id]
        elif minuteur is None or minuteur.done():
            self.minuteurs[guild.id] = asyncio.create_task(self.partir_si_seul(guild))

    @commands.Cog.listener()
    async def on_voice_state_update(self, membre, avant, apres):
        # Si on déconnecte le bot à la main, il ne doit pas revenir tout seul
        if membre.id == self.bot.user.id and apres.channel is None:
            await self.quitter(membre.guild)
        elif membre.guild.voice_client:
            self.surveiller(membre.guild)

    # --- Commandes ---

    def peut_commander(self, interaction: discord.Interaction) -> bool:
        """Il faut être dans le même salon vocal que le bot (ou être admin)."""
        voix = interaction.guild.voice_client
        etat = interaction.user.voice
        return interaction.user.guild_permissions.manage_guild or bool(
            voix and etat and etat.channel == voix.channel
        )

    @lofi.command(name="play", description="Jouer la radio dans ton salon vocal")
    async def play(self, interaction: discord.Interaction):
        guild = interaction.guild
        etat = interaction.user.voice
        probleme = None
        if not lire_adresse():
            probleme = "Aucune radio configurée : remplis LOFI_URL dans .env."
        elif not pistes(lire_adresse()):
            probleme = "Musique introuvable : vérifie le chemin LOFI_URL dans .env."
        elif shutil.which("ffmpeg") is None:
            probleme = FFMPEG_MANQUANT
        elif etat is None or not isinstance(etat.channel, discord.VoiceChannel):
            probleme = "Rejoins d'abord un salon vocal."
        elif guild.voice_client and guild.voice_client.channel != etat.channel \
                and not self.bot_seul(guild.voice_client.channel):
            probleme = "La radio est déjà écoutée dans un autre salon."
        else:
            droits = etat.channel.permissions_for(guild.me)
            if not (droits.view_channel and droits.connect and droits.speak):
                probleme = "Il me faut les droits Voir le salon, Se connecter et Parler."
        if probleme:
            await interaction.response.send_message(probleme, ephemeral=True)
            return

        await interaction.response.defer()
        try:
            if guild.voice_client is None:
                await etat.channel.connect(self_deaf=True)
            elif guild.voice_client.channel != etat.channel:
                await guild.voice_client.move_to(etat.channel)
            self.actifs.add(guild.id)
            self.essais[guild.id] = 0
            await self.jouer(guild)
        except (discord.DiscordException, asyncio.TimeoutError, RuntimeError) as erreur:
            log.exception("Connexion vocale impossible : %s", erreur)
            await self.quitter(guild)
            await interaction.followup.send("Impossible de lancer la radio (voir le terminal).")
            return
        self.surveiller(guild)
        await interaction.followup.send(f"🎧 Radio lancée dans {etat.channel.mention}.")

    @lofi.command(name="stop", description="Arrêter la radio")
    async def stop(self, interaction: discord.Interaction):
        if interaction.guild.voice_client is None:
            texte = "La radio ne joue pas."
        elif not self.peut_commander(interaction):
            texte = "Rejoins mon salon vocal pour m'arrêter."
        else:
            await interaction.response.defer()
            await self.quitter(interaction.guild)
            await interaction.followup.send("⏹️ Radio arrêtée.")
            return
        await interaction.response.send_message(texte, ephemeral=True)

    @lofi.command(name="volume", description="Régler le volume (0 à 100)")
    async def volume(
        self, interaction: discord.Interaction, niveau: app_commands.Range[int, 0, 100]
    ):
        voix = interaction.guild.voice_client
        if voix and not self.peut_commander(interaction):
            await interaction.response.send_message(
                "Rejoins mon salon vocal pour régler le volume.", ephemeral=True
            )
            return
        await self.bot.db.ecrire_config(interaction.guild_id, CLE_VOLUME, niveau)
        if voix and isinstance(voix.source, discord.PCMVolumeTransformer):
            voix.source.volume = niveau / 100
        await interaction.response.send_message(f"🔊 Volume : {niveau} %")


async def setup(bot: commands.Bot):
    await bot.add_cog(Lofi(bot))
