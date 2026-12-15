# Cog "feed" : /nourrir donne une carte graphique à manger à N3rdy.

import random
import time

import discord
from discord import app_commands
from discord.ext import commands

ATTENTE = 3600  # secondes entre deux repas offerts par la même personne
COULEUR = discord.Color.from_rgb(118, 185, 0)

# La note de base de chaque carte (le hasard ajoute ou enlève 1 point)
CARTES = {
    "GT 710": 1, "GTX 750 Ti": 2, "RX 580": 4, "GTX 1060": 4, "GTX 1650": 4,
    "RTX 2060": 5, "Arc A770": 6, "RTX 3060": 6, "RX 6700 XT": 6, "RTX 4060": 6,
    "RTX 3070": 7, "RTX 3080": 8, "RTX 4070": 8, "RX 7900 XTX": 9,
    "RTX 4090": 9, "RTX 5090": 10,
}

# (note minimale, réactions possibles), de la meilleure à la pire
REACTIONS = [
    (9, ["Un festin légendaire ! Je sens mes FPS monter au ciel.",
         "Ray tracing en entrée, DLSS en dessert. Chef, je t'aime."]),
    (7, ["Très bon ! Encore bien croustillant sous le ventirad.",
         "Miam, du 1440p bien assaisonné."]),
    (4, ["Ça cale, mais ce n'est pas un plat de rush.",
         "Correct... en réglages moyens."]),
    (0, ["C'est un grille-pain que tu me sers là ?",
         "J'ai mis à jour mes pilotes pour ÇA ?"]),
]


class Repas(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.dernier: dict[tuple[int, int], float] = {}

    @app_commands.command(name="nourrir", description="Donner une carte graphique à manger à N3rdy")
    @app_commands.describe(carte="Le plat du jour")
    @app_commands.choices(carte=[app_commands.Choice(name=c, value=c) for c in CARTES])
    @app_commands.guild_only()
    async def nourrir(self, interaction: discord.Interaction, carte: str):
        cle = (interaction.guild_id, interaction.user.id)
        maintenant = time.monotonic()
        reste = ATTENTE - (maintenant - self.dernier.get(cle, -ATTENTE))
        if reste > 0:
            await interaction.response.send_message(
                f"Je digère encore. Reviens dans {int(reste // 60) + 1} minute(s).",
                ephemeral=True,
            )
            return
        self.dernier[cle] = maintenant

        note = max(0, min(10, CARTES[carte] + random.randint(-1, 1)))
        reaction = next(random.choice(textes) for mini, textes in REACTIONS if note >= mini)
        await self.bot.db.ajouter_repas(
            interaction.guild_id, interaction.user.id, interaction.user.display_name, note
        )
        embed = discord.Embed(
            title=f"🍽️ N3rdy dévore une {carte}",
            description=f"{reaction}\n\n**Note : {note}/10**",
            color=COULEUR,
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="repas", description="Qui nourrit le mieux N3rdy ?")
    @app_commands.guild_only()
    async def repas(self, interaction: discord.Interaction):
        lignes = await self.bot.db.classement_repas(interaction.guild_id)
        texte = "\n".join(
            f"**{place}.** {discord.utils.escape_markdown(nom)} : "
            f"{points} points en {nombre} repas"
            for place, (nom, nombre, points) in enumerate(lignes, start=1)
        )
        embed = discord.Embed(
            title="👨‍🍳 Les meilleurs cuisiniers",
            description=texte or "Personne ne m'a encore nourri... j'ai faim.",
            color=COULEUR,
        )
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Repas(bot))
