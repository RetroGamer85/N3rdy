# Cog "ai" : la commande /ask, qui interroge une IA via Groq.
# La clé GROQ_API_KEY reste dans .env ; la personnalité est dans personnalite.txt.

import asyncio
import datetime
import logging
import os
import time
from pathlib import Path

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("n3rdy.ai")

ADRESSE = "https://api.groq.com/openai/v1/chat/completions"
MODELE_PAR_DEFAUT = "openai/gpt-oss-120b"
FICHE = Path(__file__).parent.parent / "personnalite.txt"
FICHE_PAR_DEFAUT = "Tu es N3rdy, un bot Discord nerd et drôle. Réponds en français, brièvement."

# --- Les garde-fous : tu peux changer ces nombres ---
MAX_PAR_PERSONNE = 10      # questions par personne et par jour
MAX_PAR_SERVEUR = 50       # questions au total par jour
ATTENTE = 30               # secondes entre deux questions d'une personne
TOKENS_MAX = 1200          # longueur maximale produite par l'IA (réflexion comprise)
CARACTERES_MAX = 1500      # longueur maximale affichée dans Discord

COULEUR = discord.Color.from_rgb(118, 185, 0)


class ErreurIA(Exception):
    """Une erreur avec un message clair à montrer dans Discord."""


def lire_cle() -> str:
    cle = os.getenv("GROQ_API_KEY", "").strip()
    return "" if cle == "colle_ta_cle_ici" else cle


def lire_personnalite() -> str:
    # Relue à chaque question : pas besoin de redémarrer après une modification
    try:
        texte = FICHE.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeDecodeError) as erreur:
        log.warning("personnalite.txt illisible : %s", erreur)
        texte = ""
    return texte[:2000] or FICHE_PAR_DEFAUT


def message_erreur(statut: int, attente: str | None = None) -> str:
    """Traduit le code d'erreur de Groq en français."""
    if statut in (401, 403):
        return "Clé refusée par Groq : vérifie GROQ_API_KEY dans .env."
    if statut == 429:
        quand = f" Réessaie dans {attente} secondes." if attente else " Réessaie plus tard."
        return "Le quota gratuit de Groq est atteint." + quand
    if statut in (400, 404):
        return "Groq refuse la demande : le modèle n'est peut-être plus disponible (GROQ_MODEL)."
    return "Groq a un problème en ce moment, réessaie dans un instant."


class IA(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None
        self.derniere: dict[int, float] = {}  # moment de la dernière question
        self.verrou = asyncio.Lock()          # un seul comptage à la fois

    async def cog_load(self):
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45))
        if not lire_cle():
            log.warning("GROQ_API_KEY absente de .env : /ask ne répondra pas.")

    async def cog_unload(self):
        await self.session.close()

    async def interroger(self, question: str) -> tuple[str, bool]:
        """Renvoie (réponse, coupée ?). Lève ErreurIA si ça ne marche pas."""
        modele = os.getenv("GROQ_MODEL", "").strip() or MODELE_PAR_DEFAUT
        demande = {
            "model": modele,
            "messages": [
                {"role": "system", "content": lire_personnalite()},
                {"role": "user", "content": question},
            ],
            "max_completion_tokens": TOKENS_MAX,
        }
        if modele.startswith("openai/gpt-oss"):
            # Réflexion courte, et on ne la demande pas dans la réponse
            demande.update(reasoning_effort="low", include_reasoning=False)

        try:
            async with self.session.post(
                ADRESSE,
                json=demande,
                headers={"Authorization": f"Bearer {lire_cle()}"},
            ) as reponse:
                if reponse.status != 200:
                    log.warning("Groq %s : %s", reponse.status, (await reponse.text())[:300])
                    raise ErreurIA(
                        message_erreur(reponse.status, reponse.headers.get("retry-after"))
                    )
                donnees = await reponse.json()
            choix = donnees["choices"][0]
            texte = (choix["message"].get("content") or "").strip()
        except asyncio.TimeoutError:
            raise ErreurIA("L'IA met trop de temps à répondre, réessaie.")
        except (aiohttp.ClientError, ValueError, KeyError, IndexError, TypeError) as erreur:
            log.warning("Appel à Groq impossible : %s", type(erreur).__name__)
            raise ErreurIA("Impossible de joindre l'IA (connexion ou réponse illisible).")

        if not texte:
            raise ErreurIA("L'IA n'a rien répondu : reformule ta question.")
        coupee = choix.get("finish_reason") == "length"
        if len(texte) > CARACTERES_MAX:
            texte, coupee = texte[:CARACTERES_MAX].rsplit(" ", 1)[0], True
        return texte, coupee

    async def reserver(self, interaction: discord.Interaction, jour: str) -> str | None:
        """Vérifie les limites et compte la question. Renvoie le motif d'un refus."""
        async with self.verrou:
            membre = interaction.user.id
            reste = ATTENTE - (time.monotonic() - self.derniere.get(membre, -ATTENTE))
            if reste > 0:
                return f"Doucement ! Réessaie dans {int(reste) + 1} secondes."
            a_moi, a_tous = await self.bot.db.questions_ia(interaction.guild_id, membre, jour)
            if a_moi >= MAX_PAR_PERSONNE:
                return f"Tu as posé tes {MAX_PAR_PERSONNE} questions du jour. Reviens demain !"
            if a_tous >= MAX_PAR_SERVEUR:
                return "Le serveur a atteint sa limite de questions du jour."
            self.derniere[membre] = time.monotonic()
            await self.bot.db.compter_question_ia(interaction.guild_id, membre, jour)
        return None

    @app_commands.command(name="ask", description="Pose une question à N3rdy")
    @app_commands.describe(question="Ta question (envoyée au service d'IA Groq)")
    @app_commands.guild_only()
    async def ask(
        self,
        interaction: discord.Interaction,
        question: app_commands.Range[str, 2, 500],
    ):
        if not lire_cle():
            await interaction.response.send_message(
                "L'IA n'est pas configurée : ajoute GROQ_API_KEY dans .env.", ephemeral=True
            )
            return
        jour = datetime.date.today().isoformat()
        refus = await self.reserver(interaction, jour)
        if refus:
            await interaction.response.send_message(refus, ephemeral=True)
            return

        await interaction.response.defer()  # l'IA peut prendre quelques secondes
        membre = interaction.user.id
        try:
            texte, coupee = await self.interroger(question)
        except ErreurIA as erreur:
            # Une erreur ne doit pas compter dans le quota
            await self.bot.db.compter_question_ia(interaction.guild_id, membre, jour, -1)
            await interaction.followup.send(f"⚠️ {erreur}")
            return

        a_moi, _ = await self.bot.db.questions_ia(interaction.guild_id, membre, jour)
        embed = discord.Embed(
            title=question[:256],
            description=texte + ("\n\n*(réponse coupée)*" if coupee else ""),
            color=COULEUR,
        )
        embed.set_footer(
            text=f"Il te reste {MAX_PAR_PERSONNE - a_moi} question(s) aujourd'hui · "
            "L'IA peut se tromper"
        )
        await interaction.followup.send(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(IA(bot))
