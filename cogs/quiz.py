# Cog "quiz" : un quiz gaming en événement. Tout le monde répond avec des boutons,
# et les bonnes réponses rapportent de l'XP. Les questions sont dans questions.json.

import asyncio
import json
import logging
import random
from pathlib import Path
from types import SimpleNamespace

import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("n3rdy.quiz")

FICHIER = Path(__file__).parent.parent / "questions.json"
SECONDES = 20              # temps pour répondre
PAUSE = 4                  # temps entre deux questions
XP_PAR_BONNE_REPONSE = 20
COULEUR = discord.Color.from_rgb(118, 185, 0)


def charger_questions() -> list[dict]:
    """Relit le fichier à chaque quiz et ignore les questions mal écrites."""
    try:
        donnees = json.loads(FICHIER.read_text(encoding="utf-8-sig"))
        return [
            q for q in donnees
            if q.get("question") and q.get("bonne") and len(q.get("fausses", [])) == 3
        ]
    except (OSError, ValueError, AttributeError, TypeError) as erreur:
        log.error("questions.json illisible : %s", erreur)
        return []


class Reponses(discord.ui.View):
    """Les 4 boutons d'une question. Chacun ne répond qu'une fois."""

    def __init__(self, choix: list[str]):
        super().__init__(timeout=None)
        self.reponses: dict[int, tuple[str, discord.abc.User]] = {}
        for texte in choix:
            bouton = discord.ui.Button(label=texte[:80], style=discord.ButtonStyle.secondary)
            bouton.callback = self.creer_reaction(texte)
            self.add_item(bouton)

    def creer_reaction(self, texte: str):
        async def reaction(interaction: discord.Interaction):
            if interaction.user.id in self.reponses:
                message = "Tu as déjà répondu à cette question."
            else:
                self.reponses[interaction.user.id] = (texte, interaction.user)
                message = f"Réponse enregistrée : {texte}"
            await interaction.response.send_message(message, ephemeral=True)

        return reaction


class Quiz(commands.Cog):
    quiz = app_commands.Group(
        name="quiz",
        description="Quiz gaming en événement (administrateurs)",
        default_permissions=discord.Permissions(manage_guild=True),
        guild_only=True,
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.en_cours: dict[int, asyncio.Event] = {}  # serveur -> signal d'arrêt

    async def patienter(self, arret: asyncio.Event, secondes: float):
        """Attend, mais s'interrompt tout de suite si on demande l'arrêt."""
        try:
            await asyncio.wait_for(arret.wait(), secondes)
        except asyncio.TimeoutError:
            pass

    async def poser(self, salon, q: dict, numero: int, total: int, arret) -> list:
        """Pose une question et renvoie les membres qui ont bien répondu."""
        choix = [q["bonne"], *q["fausses"]]
        random.shuffle(choix)
        vue = Reponses(choix)
        embed = discord.Embed(
            title=f"Question {numero}/{total}", description=q["question"], color=COULEUR
        )
        embed.set_footer(text=f"{SECONDES} secondes pour répondre")
        message = await salon.send(embed=embed, view=vue)

        await self.patienter(arret, SECONDES)
        vue.stop()
        gagnants = [membre for texte, membre in vue.reponses.values() if texte == q["bonne"]]
        embed.set_footer(
            text=f"Bonne réponse : {q['bonne']} · "
            f"{len(gagnants)}/{len(vue.reponses)} ont trouvé"
        )
        await message.edit(embed=embed, view=None)
        return gagnants

    async def donner_xp(self, guild, salon, scores: dict, membres: dict):
        for user_id, points in scores.items():
            membre = membres[user_id]
            gain = points * XP_PAR_BONNE_REPONSE
            total = await self.bot.db.ajouter_xp(guild.id, user_id, membre.display_name, gain)
            # Si le cog des niveaux est là, il annonce les montées de niveau
            niveaux = self.bot.get_cog("Levels")
            if niveaux:
                from cogs.levels import calculer_niveau

                nouveau = calculer_niveau(total)[0]
                if nouveau > calculer_niveau(total - gain)[0]:
                    faux_message = SimpleNamespace(author=membre, guild=guild, channel=salon)
                    await niveaux.feliciter(faux_message, nouveau)

    async def derouler(self, guild, salon, questions, arret):
        scores: dict[int, int] = {}
        membres: dict = {}
        for numero, q in enumerate(questions, start=1):
            for membre in await self.poser(salon, q, numero, len(questions), arret):
                scores[membre.id] = scores.get(membre.id, 0) + 1
                membres[membre.id] = membre
            if arret.is_set():
                break
            await self.patienter(arret, PAUSE)

        classement = sorted(scores.items(), key=lambda s: s[1], reverse=True)
        lignes = [
            f"**{place}.** {membres[uid].mention} : {points} point(s), "
            f"+{points * XP_PAR_BONNE_REPONSE} XP"
            for place, (uid, points) in enumerate(classement[:10], start=1)
        ]
        await salon.send(embed=discord.Embed(
            title="🏁 Résultats du quiz",
            description="\n".join(lignes) or "Personne n'a marqué de point.",
            color=COULEUR,
        ))
        await self.donner_xp(guild, salon, scores, membres)

    @quiz.command(name="lancer", description="Lancer un quiz dans ce salon")
    @app_commands.describe(questions="Nombre de questions")
    async def lancer(
        self, interaction: discord.Interaction, questions: app_commands.Range[int, 1, 20] = 5
    ):
        guild, salon = interaction.guild, interaction.channel
        banque = charger_questions()
        droits = salon.permissions_for(guild.me)
        probleme = None
        if guild.id in self.en_cours:
            probleme = "Un quiz est déjà en cours."
        elif not banque:
            probleme = "Aucune question lisible dans questions.json."
        elif not (droits.view_channel and droits.send_messages and droits.embed_links):
            probleme = "Je ne peux pas écrire dans ce salon."
        if probleme:
            await interaction.response.send_message(probleme, ephemeral=True)
            return

        arret = self.en_cours[guild.id] = asyncio.Event()
        choisies = random.sample(banque, min(questions, len(banque)))
        try:
            await interaction.response.send_message(
                f"🎮 **Quiz gaming !** {len(choisies)} questions, à vos claviers."
            )
            await self.patienter(arret, PAUSE)
            await self.derouler(guild, salon, choisies, arret)
        except discord.HTTPException as erreur:
            log.warning("Quiz interrompu : %s", erreur)
        finally:
            self.en_cours.pop(guild.id, None)

    @quiz.command(name="stop", description="Arrêter le quiz en cours")
    async def stop(self, interaction: discord.Interaction):
        arret = self.en_cours.get(interaction.guild_id)
        if arret:
            arret.set()
        await interaction.response.send_message(
            "Quiz arrêté." if arret else "Aucun quiz en cours.", ephemeral=True
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Quiz(bot))
