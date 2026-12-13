# Cog "general" : les commandes de base du bot.
# Un "cog" est un module qu'on peut ajouter ou enlever sans toucher au reste.

import discord
from discord import app_commands
from discord.ext import commands


class General(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # Une commande slash : elle apparaît quand on tape "/" dans Discord
    @app_commands.command(name="ping", description="Vérifie que N3rdy répond")
    async def ping(self, interaction: discord.Interaction):
        # latency est en secondes, on la convertit en millisecondes
        latence = round(self.bot.latency * 1000)
        await interaction.response.send_message(f"🏓 Pong ! Latence : {latence} ms")


# discord.py appelle cette fonction quand il charge le fichier
async def setup(bot: commands.Bot):
    await bot.add_cog(General(bot))
